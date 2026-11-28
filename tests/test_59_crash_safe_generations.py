"""Crash/failure fixtures only. No production path, data, services or network."""
import errno
import json
import os
import sqlite3
import subprocess
import sys
from contextlib import closing
from dataclasses import asdict
from pathlib import Path

import pytest

from core.models import DDL_STATEMENTS, REQUIRED_TABLES
from core.schema_only_migration import (MigrationPlan, SchemaOnlyMigrationExecutor,
    data_fingerprint, file_hash, memory_database, production_gate, schema)
from core.sqlite_file_identity import PinnedFile
from tests.test_57_schema_only_executor import NOW
from tests.test_58_identity_race_fixes import grant

MISSING = frozenset('category_snapshots category_proposals category_approvals category_deployments '
    'keyword_intelligence_runs keyword_editorial_roadmaps ai_search_observations ai_search_proposals '
    'distribution_channels distribution_campaigns distribution_items distribution_receipts '
    'distribution_attribution_snapshots growth_baselines growth_experiments growth_comparisons'.split())


@pytest.fixture
def synthetic(tmp_path):
    backup = tmp_path / 'synthetic_backup.db'
    with closing(sqlite3.connect(backup)) as c:
        for table in REQUIRED_TABLES:
            if table not in MISSING:c.execute(DDL_STATEMENTS[table])
        c.execute("INSERT INTO websites(domain,name,updated_at) VALUES ('fixture.invalid','Synthetic','fixed-fixture-time')")
        c.commit()
    return backup


@pytest.fixture
def generation(synthetic, tmp_path):
    e = SchemaOnlyMigrationExecutor(production_path=tmp_path/'FAKE_PROTECTED.db',
        now=lambda:NOW, authorized_operator='TEST_FIXTURE_ONLY')
    token = e.prepare_copy(synthetic,tmp_path/'input.db',expected_backup_sha256=file_hash(synthetic))
    p = e.plan(token)
    try:yield e,p,grant(p),synthetic
    finally:e.close()


def test_generation_preserves_input_and_sequence_and_replay_is_same_artifact(generation):
    e,p,a,backup=generation;before=file_hash(p.target_path);source=file_hash(backup)
    with closing(memory_database(e._cap(p.copy_id)['pin'].read())) as c:
        old=data_fingerprint(c);old_schema=schema(c)
    r=e.apply(p,approval=a,dry_run=False)
    assert r['output_path']==p.output_path and r['output_path']!=p.target_path
    assert r['input_unchanged'] and not r['production_committed']
    assert file_hash(p.target_path)==before and file_hash(backup)==source
    with closing(memory_database(e.read_output(p))) as c:
        new=data_fingerprint(c);new_schema=schema(c)
        assert set(REQUIRED_TABLES)<=set(new_schema)
        assert all(old[t]==new[t] and old_schema[t]==new_schema[t] for t in old)
        assert all(new[t]['rows']==0 for t in MISSING)
        assert c.execute('PRAGMA integrity_check').fetchall()==[('ok',)]
        assert c.execute('PRAGMA foreign_key_check').fetchall()==[]
    assert e.apply(p,approval=a,dry_run=False)==dict(r,status='ALREADY_APPLIED',writes=False)
    assert len(list(Path(p.target_path).parent.glob('*.generation-*.db')))==1


def test_input_and_output_write_capabilities_are_sealed(generation):
    e,p,a,_=generation
    with pytest.raises(PermissionError):e._cap(p.copy_id)['pin'].write(b'bad')
    e.apply(p,approval=a,dry_run=False)
    with pytest.raises(PermissionError):e._outputs[p.copy_id].write(b'bad')


def test_absent_protected_output_role_is_denied_before_create(generation):
    e,p,a,_=generation;e.protected.add(Path(p.output_path))
    with pytest.raises(PermissionError,match='OUTPUT_PRODUCTION_ROLE_FORBIDDEN'):e.apply(p,approval=a,dry_run=False)
    assert not Path(p.output_path).exists() and file_hash(p.target_path)==p.file_sha256


@pytest.mark.parametrize('fault',['approval_output','plan_output','existing_output','hardlink_output'])
def test_explicit_output_bound_and_never_overwritten(generation,tmp_path,fault):
    from dataclasses import replace
    e,p,a,backup=generation;before=file_hash(p.target_path);old=None
    if fault=='approval_output':a['output_path']=str(tmp_path/'other.db')
    elif fault=='plan_output':p=replace(p,output_path=str(tmp_path/'other.db'));a=grant(p)
    elif fault=='existing_output':Path(p.output_path).write_bytes(b'existing sentinel');old=file_hash(p.output_path)
    else:os.link(backup,p.output_path);old=file_hash(p.output_path)
    with pytest.raises((PermissionError,ValueError,OSError)):e.apply(p,approval=a,dry_run=False)
    assert file_hash(p.target_path)==before
    if old:assert file_hash(p.output_path)==old
    assert not e._completed


@pytest.mark.parametrize('stage',['generation_created','generation_flushed','before_receipt','after_receipt'])
def test_exception_does_not_leave_usable_receipt_or_change_input(generation,stage):
    e,p,a,backup=generation;before=file_hash(p.target_path);source=file_hash(backup)
    def stop(phase):
        if phase==stage:raise RuntimeError('INJECTED_STAGE_FAILURE')
    with pytest.raises(RuntimeError):e.apply(p,approval=a,dry_run=False,on_phase=stop)
    assert file_hash(p.target_path)==before and file_hash(backup)==source
    assert not e._completed and not e._outputs
    with pytest.raises(PermissionError):e.read_output(p)
    assert Path(p.output_path).exists() # no blind deletion of possible aliases


@pytest.mark.parametrize('kind',['disk_full','permission','short_write','flush_failure'])
def test_io_failure_orphans_only_new_generation(generation,monkeypatch,kind):
    e,p,a,backup=generation;before=file_hash(p.target_path);original=PinnedFile.write
    def fail(pin,image):
        if kind in ('disk_full','short_write'):original(pin,image[:1024])
        if kind=='permission':raise PermissionError(errno.EACCES,'fixture')
        raise OSError(errno.ENOSPC if kind=='disk_full' else errno.EIO,'fixture')
    if kind=='flush_failure':
        # Exercise real low-level failed FlushFileBuffers after actual WriteFile.
        raw=PinnedFile.__init__
        def init(pin,*args,**kwargs):
            raw(pin,*args,**kwargs)
            if str(pin.path)==p.output_path:monkeypatch.setattr(pin.k,'FlushFileBuffers',lambda *_:0)
        monkeypatch.setattr(PinnedFile,'__init__',init)
    else:monkeypatch.setattr(PinnedFile,'write',fail)
    with pytest.raises(OSError):e.apply(p,approval=a,dry_run=False)
    assert file_hash(p.target_path)==before and file_hash(backup)==p.backup_sha256
    assert not e._completed


def test_hardlink_added_at_generation_write_detected_but_alias_exposure_remains(generation,tmp_path,monkeypatch):
    e,p,a,backup=generation;before=file_hash(p.target_path);alias=tmp_path/'alias.db'
    raw_init=PinnedFile.__init__;observed=[]
    def init(pin,*args,**kwargs):
        raw_init(pin,*args,**kwargs)
        if str(pin.path)==p.output_path:
            raw_write=pin.k.WriteFile
            def alias_write(*args):
                if not alias.exists():os.link(pin.path,alias)
                result=raw_write(*args)
                observed.append(alias.stat().st_size>0)
                return result
            monkeypatch.setattr(pin.k,'WriteFile',alias_write)
    monkeypatch.setattr(PinnedFile,'__init__',init)
    with pytest.raises(PermissionError,match='HARDLINK'):e.apply(p,approval=a,dry_run=False)
    assert any(observed),'Proves residual alias visibility, not universal identity safety'
    assert file_hash(p.target_path)==before and file_hash(backup)==p.backup_sha256
    assert not e._completed and production_gate({})['status']=='BLOCKED'


def test_concurrent_reader_allowed_writer_and_path_replacement_denied(generation,tmp_path):
    import threading
    e,p,a,_=generation;observed=[];other=tmp_path/'other.db';other.write_bytes(b'fixture')
    def attempt():
        with open(p.target_path,'rb') as f:assert f.read(16)==b'SQLite format 3\x00'
        observed.append('reader')
        for name,fn in [('writer',lambda:open(p.target_path,'r+b')),('replace',lambda:os.replace(other,p.target_path))]:
            try:fn();observed.append(name+' permitted')
            except PermissionError:observed.append(name+' denied')
    def phase(name):
        if name=='generation_flushed':
            t=threading.Thread(target=attempt);t.start();t.join(3);assert not t.is_alive()
    e.apply(p,approval=a,dry_run=False,on_phase=phase)
    assert observed==['reader','writer denied','replace denied']


CHILD = r'''
import json,os,sys
from pathlib import Path
from dataclasses import asdict
from core.schema_only_migration import SchemaOnlyMigrationExecutor,file_hash
from core.sqlite_file_identity import PinnedFile
from tests.test_57_schema_only_executor import NOW
from tests.test_58_identity_race_fixes import grant
backup,root,crash=Path(sys.argv[1]),Path(sys.argv[2]),sys.argv[3]
e=SchemaOnlyMigrationExecutor(production_path=root/'FAKE.db',now=lambda:NOW,authorized_operator='TEST_FIXTURE_ONLY')
p=e.plan(e.prepare_copy(backup,root/'input.db',expected_backup_sha256=file_hash(backup)))
(root/'fixture_state.json').write_text(json.dumps({'plan':asdict(p),'input_sha256':file_hash(p.target_path)}))
raw=PinnedFile.write
def write(pin,image):
    if crash=='during_generation_write' and '.generation-' in str(pin.path):
        raw(pin,image[:1024]);os._exit(73)
    return raw(pin,image)
PinnedFile.write=write
def phase(name):
    if name==crash:os._exit(73)
count=[]
def step(table):
    count.append(table)
    if crash=='during_migration' and len(count)==5:os._exit(73)
e.apply(p,approval=grant(p),dry_run=False,on_phase=phase,on_step=step)
raise SystemExit(99)
'''


@pytest.mark.parametrize('phase',['before_migration','during_migration','before_memory_commit',
    'after_memory_commit','generation_created','during_generation_write','generation_flushed',
    'before_receipt','after_receipt'])
def test_real_process_crash_preserves_original_restore_and_rejects_orphans(synthetic,tmp_path,phase):
    root=tmp_path/'crash';root.mkdir();original=file_hash(synthetic)
    result=subprocess.run([sys.executable,'-B','-c',CHILD,str(synthetic),str(root),phase],
        cwd=Path(__file__).resolve().parents[1],capture_output=True,timeout=20)
    assert result.returncode==73,result.stderr.decode(errors='replace')
    state=json.loads((root/'fixture_state.json').read_text());p=MigrationPlan(**state['plan'])
    assert file_hash(p.target_path)==state['input_sha256'] and file_hash(synthetic)==original
    with closing(sqlite3.connect(Path(p.target_path).as_uri()+'?mode=ro',uri=True)) as c:
        assert c.execute('PRAGMA integrity_check').fetchall()==[('ok',)]
        assert c.execute('PRAGMA foreign_key_check').fetchall()==[]
        assert not MISSING.intersection(schema(c))
        before=data_fingerprint(c)
    restarted=SchemaOnlyMigrationExecutor(production_path=root/'FAKE.db',now=lambda:NOW,authorized_operator='TEST_FIXTURE_ONLY')
    try:
        with pytest.raises(PermissionError,match='NOT_OWNED'):restarted.apply(p,approval=grant(p),dry_run=False)
        with pytest.raises(PermissionError):restarted.read_output(p)
        with pytest.raises(PermissionError):restarted.prepare_copy(synthetic,p.target_path,expected_backup_sha256=original)
        # Restore is a new copy, never replacement of an existing/orphan path.
        restored=restarted.prepare_copy(synthetic,root/'restored.db',expected_backup_sha256=original)
        with closing(memory_database(restarted._cap(restored)['pin'].read())) as c:
            assert data_fingerprint(c)==before
        new_plan=restarted.plan(restored);restarted.apply(new_plan,approval=grant(new_plan),dry_run=False)
        with closing(memory_database(restarted.read_output(new_plan))) as c:
            assert MISSING.issubset(schema(c))
    finally:restarted.close()


def test_replacement_architecture_intentionally_has_no_commit_api(generation,monkeypatch):
    import inspect
    import core.schema_only_migration as module
    e,p,a,_=generation
    def forbidden(*args,**kwargs):raise AssertionError('No replacement operation is authorized')
    monkeypatch.setattr(os,'replace',forbidden);monkeypatch.setattr(os,'rename',forbidden)
    e.apply(p,approval=a,dry_run=False)
    assert 'init_db(' not in inspect.getsource(module)
    assert not hasattr(e,'commit_production') and production_gate({})['production_authorized'] is False
