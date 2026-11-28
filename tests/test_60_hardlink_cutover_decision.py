"""N1 evidence and Windows architecture experiments on synthetic fixtures only.

Native transaction/replacement here are TEST experiments, not production APIs.
No integration into runtime, scheduler, UI, config or approval transport.
"""
import ctypes
import errno
import json
import os
import sqlite3
import subprocess
import sys
from contextlib import closing
from pathlib import Path

import pytest

from core.models import DDL_STATEMENTS, REQUIRED_TABLES
from core.schema_only_migration import (SchemaOnlyMigrationExecutor, data_fingerprint,
    file_hash, memory_database, production_gate, schema)
from core.sqlite_file_identity import PinnedFile
from tests.test_57_schema_only_executor import NOW
from tests.test_58_identity_race_fixes import grant
from tests.test_59_crash_safe_generations import MISSING, synthetic, generation


def native_identity(pin):
    info=pin.Info()
    assert pin.k.GetFileInformationByHandle(pin.handle,ctypes.byref(info))
    return (info.volume,info.id_hi,info.id_lo),info.links


@pytest.mark.parametrize('role',['backup','input'])
def test_preexisting_source_alias_blocks_before_staging(synthetic,tmp_path,role):
    e=SchemaOnlyMigrationExecutor(production_path=tmp_path/'FAKE_PROTECTED.db',now=lambda:NOW,authorized_operator='TEST_FIXTURE_ONLY')
    before=file_hash(synthetic)
    try:
        if role=='backup':
            os.link(synthetic,tmp_path/'source_alias.db')
            with pytest.raises(PermissionError,match='HARDLINK'):
                e.prepare_copy(synthetic,tmp_path/'input.db',expected_backup_sha256=before)
            assert not (tmp_path/'input.db').exists()
        else:
            p=e.plan(e.prepare_copy(synthetic,tmp_path/'input.db',expected_backup_sha256=before))
            os.link(p.target_path,tmp_path/'input_alias.db')
            identity,links=native_identity(e._copies[p.copy_id]['pin'])
            assert links==2 and identity==p.file_identity
            with pytest.raises(PermissionError,match='HARDLINK'):e.apply(p,approval=grant(p),dry_run=False)
            assert not Path(p.output_path).exists()
        assert file_hash(synthetic)==before
    finally:e.close()


@pytest.mark.parametrize('boundary',['after_write_validation','during_write','after_generation_validation'])
def test_staging_alias_reads_actual_bytes_before_rejection(generation,tmp_path,monkeypatch,boundary):
    e,p,a,backup=generation;alias=tmp_path/'staging_alias.db';observed=[]
    raw_init=PinnedFile.__init__
    def init(pin,*args,**kwargs):
        raw_init(pin,*args,**kwargs)
        if str(pin.path)!=p.output_path:return
        seek,write=pin.k.SetFilePointerEx,pin.k.WriteFile
        def after_validation(*args):
            if boundary=='after_write_validation' and not alias.exists():os.link(pin.path,alias)
            return seek(*args)
        def write_hook(*args):
            if boundary=='during_write' and not alias.exists():os.link(pin.path,alias)
            result=write(*args)
            if alias.exists():
                raw=alias.read_bytes();identity,links=native_identity(pin)
                assert links==2 and identity==pin.identity
                assert raw==ctypes.string_at(args[1],args[2])
                assert b'category_snapshots' in raw and b'fixed-fixture-time' in raw
                assert p.copy_id not in e._completed
                observed.append('READ_BEFORE_POSTWRITE_VALIDATION_AND_RECEIPT')
            return result
        monkeypatch.setattr(pin.k,'SetFilePointerEx',after_validation)
        monkeypatch.setattr(pin.k,'WriteFile',write_hook)
    monkeypatch.setattr(PinnedFile,'__init__',init)
    def phase(name):
        if boundary=='after_generation_validation' and name=='generation_flushed':
            os.link(p.output_path,alias)
            raw=alias.read_bytes()
            with closing(memory_database(raw)) as c:assert MISSING.issubset(schema(c))
            assert p.copy_id not in e._completed
            observed.append('READ_AFTER_VALIDATION_BEFORE_RECEIPT')
    with pytest.raises(PermissionError,match='HARDLINK'):e.apply(p,approval=a,dry_run=False,on_phase=phase)
    assert observed and not e._completed
    assert file_hash(p.target_path)==p.file_sha256 and file_hash(backup)==p.backup_sha256


def test_alias_after_last_validation_can_outlive_copy_receipt(generation,tmp_path):
    e,p,a,backup=generation;alias=tmp_path/'late_alias.db';observed=[]
    def phase(name):
        if name=='after_receipt':
            os.link(p.output_path,alias)
            with closing(memory_database(alias.read_bytes())) as c:assert MISSING.issubset(schema(c))
            observed.append('ALIAS_AFTER_FINAL_CHECK')
    result=e.apply(p,approval=a,dry_run=False,on_phase=phase)
    assert observed and result['status']=='APPLIED_PRIVATE_COPY'
    assert not result['production_authorized'] and not result['production_committed']
    with pytest.raises(PermissionError,match='HARDLINK'):e.read_output(p)
    assert file_hash(p.target_path)==p.file_sha256 and file_hash(backup)==p.backup_sha256
    # A receipt is not a continuing namespace-isolation guarantee. N1 stays OPEN.


def test_input_alias_during_staging_never_receives_migrated_schema(generation,tmp_path,monkeypatch):
    e,p,a,backup=generation;alias=tmp_path/'input_alias.db';raw_init=PinnedFile.__init__;observed=[]
    def init(pin,*args,**kwargs):
        raw_init(pin,*args,**kwargs)
        if str(pin.path)!=p.output_path:return
        write=pin.k.WriteFile
        def inject(*args):
            os.link(p.target_path,alias)
            result=write(*args)
            assert file_hash(alias)==p.file_sha256
            with closing(memory_database(alias.read_bytes())) as c:assert not MISSING.intersection(schema(c))
            observed.append(True);return result
        monkeypatch.setattr(pin.k,'WriteFile',inject)
    monkeypatch.setattr(PinnedFile,'__init__',init)
    with pytest.raises(PermissionError,match='HARDLINK'):e.apply(p,approval=a,dry_run=False)
    assert observed and not e._completed
    assert file_hash(p.target_path)==p.file_sha256 and file_hash(backup)==p.backup_sha256


def test_backup_alias_created_after_snapshot_does_not_receive_generation(generation,tmp_path):
    e,p,a,backup=generation;alias=tmp_path/'backup_alias.db';os.link(backup,alias)
    result=e.apply(p,approval=a,dry_run=False)
    assert result['old_data_preserved'] and file_hash(alias)==p.backup_sha256
    assert file_hash(p.target_path)==p.file_sha256


@pytest.mark.parametrize('fault',['identity','symlink_attribute'])
def test_uncertain_native_identity_fails_before_output(generation,monkeypatch,fault):
    e,p,a,_=generation;pin=e._cap(p.copy_id)['pin']
    if fault=='identity':pin.identity=(0,0,0)
    else:
        verify=pin._verify
        def reject(handle,path,*,directory=False):
            if not directory:raise PermissionError('IDENTITY_PIN_REPARSE_OR_HARDLINK')
            return verify(handle,path,directory=directory)
        monkeypatch.setattr(pin,'_verify',reject)
    with pytest.raises(PermissionError,match='IDENTITY'):e.apply(p,approval=a,dry_run=False)
    assert not Path(p.output_path).exists()


@pytest.mark.parametrize('sidecar',['-wal','-shm','-journal'])
def test_sidecar_is_never_removed_or_silently_ignored(generation,sidecar):
    e,p,a,_=generation;path=Path(p.target_path+sidecar);path.write_bytes(b'fixture-sidecar')
    with pytest.raises(PermissionError,match='SIDECAR'):e.apply(p,approval=a,dry_run=False)
    assert path.read_bytes()==b'fixture-sidecar' and not Path(p.output_path).exists()


NATIVE_CHILD=r'''
import os,sqlite3,sys
from core.models import DDL_STATEMENTS
from tests.test_59_crash_safe_generations import MISSING
c=sqlite3.connect(sys.argv[1],timeout=0)
assert c.execute('PRAGMA journal_mode=DELETE').fetchone()[0]=='delete'
c.execute('PRAGMA synchronous=FULL')
c.execute('PRAGMA foreign_keys=ON');c.execute('BEGIN EXCLUSIVE')
for i,table in enumerate(sorted(MISSING)):
    c.execute(DDL_STATEMENTS[table])
    if sys.argv[2]=='during_transaction' and i==4:os._exit(73)
if sys.argv[2]=='before_commit':os._exit(73)
c.commit()
if sys.argv[2]=='after_commit':os._exit(73)
raise SystemExit(99)
'''


@pytest.mark.parametrize('phase',['during_transaction','before_commit','after_commit'])
def test_option_a_native_journal_process_crash_fixture_only(synthetic,phase):
    with closing(sqlite3.connect(synthetic)) as c:old=data_fingerprint(c)
    result=subprocess.run([sys.executable,'-B','-c',NATIVE_CHILD,str(synthetic),phase],
        cwd=Path(__file__).resolve().parents[1],capture_output=True,timeout=15)
    assert result.returncode==73,result.stderr.decode(errors='replace')
    # Writable FIXTURE connection permits SQLite hot-journal recovery if needed.
    with closing(sqlite3.connect(synthetic)) as c:
        assert c.execute('PRAGMA integrity_check').fetchall()==[('ok',)]
        assert c.execute('PRAGMA foreign_key_check').fetchall()==[]
        current=data_fingerprint(c)
        assert all(current[t]==v for t,v in old.items())
        assert MISSING.intersection(schema(c))==(MISSING if phase=='after_commit' else set())


def test_option_a_sqlite_lock_does_not_prevent_namespace_alias(synthetic,tmp_path):
    alias=tmp_path/'alias.db'
    with closing(sqlite3.connect(synthetic,timeout=0)) as writer:
        writer.execute('BEGIN EXCLUSIVE');os.link(synthetic,alias)
        assert alias.exists() # SQLite maintenance lock is not NTFS namespace isolation.
        with closing(sqlite3.connect(synthetic,timeout=0)) as other:
            with pytest.raises(sqlite3.OperationalError,match='locked'):other.execute('BEGIN IMMEDIATE')
        writer.rollback()


@pytest.mark.parametrize('held_role',['replacement','destination'])
def test_option_b_open_handle_blocks_replacement_without_mutating_either(synthetic,tmp_path,held_role):
    replacement=tmp_path/'new.db'
    with closing(sqlite3.connect(synthetic)) as src,closing(sqlite3.connect(replacement)) as dst:src.backup(dst)
    with closing(sqlite3.connect(replacement)) as c:c.execute('CREATE TABLE fixture_candidate(id)');c.commit()
    old,new=file_hash(synthetic),file_hash(replacement)
    with PinnedFile(replacement if held_role=='replacement' else synthetic):
        with pytest.raises(PermissionError):os.replace(replacement,synthetic)
    assert file_hash(synthetic)==old and file_hash(replacement)==new


REPLACE_CHILD=r'''
import os,sys
if sys.argv[3]=='before_fixture_replace':os._exit(73)
os.replace(sys.argv[1],sys.argv[2])
os._exit(73)
'''


@pytest.mark.parametrize('phase',['before_fixture_replace','after_fixture_replace'])
def test_option_b_observed_process_exit_around_replace_is_not_power_loss_proof(synthetic,tmp_path,phase):
    candidate=tmp_path/'candidate.db'
    with closing(sqlite3.connect(synthetic)) as src,closing(sqlite3.connect(candidate)) as dst:src.backup(dst)
    with closing(sqlite3.connect(candidate)) as c:c.execute('CREATE TABLE fixture_candidate(id)');c.commit()
    old,new=file_hash(synthetic),file_hash(candidate)
    result=subprocess.run([sys.executable,'-B','-c',REPLACE_CHILD,str(candidate),str(synthetic),phase],capture_output=True,timeout=10)
    assert result.returncode==73
    assert file_hash(synthetic)==(old if phase=='before_fixture_replace' else new)
    with closing(sqlite3.connect(synthetic)) as c:assert c.execute('PRAGMA integrity_check').fetchall()==[('ok',)]
    # Does not inject inside the kernel or test OS crash/durable rename semantics.


@pytest.mark.parametrize('failure',['permission_denied','disk_full'])
def test_restore_failure_preserves_active_fixture_and_does_not_authorize_restart(generation,tmp_path,monkeypatch,failure):
    e,p,a,backup=generation;target=tmp_path/'restore_attempt.db';raw_write=PinnedFile.write
    def fail(pin,image):
        if failure=='disk_full':raw_write(pin,image[:1024])
        raise OSError(errno.EACCES if failure=='permission_denied' else errno.ENOSPC,'injected_restore_failure')
    monkeypatch.setattr(PinnedFile,'write',fail);count=len(e._copies)
    with pytest.raises(OSError):e.prepare_copy(backup,target,expected_backup_sha256=p.backup_sha256)
    assert len(e._copies)==count and file_hash(p.target_path)==p.file_sha256
    assert file_hash(backup)==p.backup_sha256
    assert production_gate({k:True for k in ('explicit_approval','writers_stopped','rollback_ready')})['status']=='BLOCKED'


def test_offline_candidate_is_not_deployment_permission(generation):
    e,p,a,backup=generation;r=e.apply(p,approval=a,dry_run=False)
    evidence={k:True for k in ('explicit_approval','authorized_operator','maintenance_window','approval_unexpired','exact_identity',
        'manifest_hash','fresh_verified_backup','writers_stopped','task_scheduler_stopped','rollback_ready')}
    assert production_gate(evidence)['status']=='BLOCKED'
    assert not r['production_committed'] and not hasattr(e,'commit_production')
    assert file_hash(p.target_path)==p.file_sha256 and file_hash(backup)==p.backup_sha256
