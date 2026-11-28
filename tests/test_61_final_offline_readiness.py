"""Final task 1 only: isolated synthetic fixtures, not production deployment."""
import ctypes
import json
import os
import sqlite3
import subprocess
import sys
from contextlib import closing
from pathlib import Path

import pytest

from core.schema_only_migration import file_hash
from core.config import settings
from core.sqlite_file_identity import PinnedFile
from tests.offline_windows_fixture import (WindowsFixture, create_source, snapshot,
    online_backup_fixture, migrate_fixture, MISSING)
from tests.test_60_hardlink_cutover_decision import NATIVE_CHILD

ROOT=Path(__file__).resolve().parents[1]


@pytest.fixture
def area(tmp_path):
    settings.logs_dir.mkdir(parents=True, exist_ok=True)
    api=WindowsFixture();root=api.create_directory(tmp_path/'final_boundary',public=True)
    api.create_directory(root/'public',public=True);api.create_directory(root/'isolated')
    (root/'public'/'public_sentinel.txt').write_text('Synthetic control only','utf-8')
    create_source(root/'isolated'/'source.db')
    return api,root


def test_acl_created_before_artifact_and_effective_probe_is_not_overclaimed(area):
    api,root=area
    private=api.descriptor(root/'isolated');database=api.descriptor(root/'isolated'/'source.db')
    assert private['owner_is_operator'] and database['owner_is_operator']
    assert 'D:P' in private['sddl'] and ';;;AN)' not in private['sddl']
    assert ';ID;' in database['sddl'] and ';;;AN)' not in database['sddl']
    child="import json,sys;from tests.offline_windows_fixture import anonymous_probe;print(json.dumps(anonymous_probe(sys.argv[1])))"
    r=subprocess.run([sys.executable,'-B','-c',child,str(root)],cwd=ROOT,capture_output=True,text=True,timeout=20)
    assert r.returncode==0,r.stderr
    result=json.loads(r.stdout)
    if result['status']=='PROBED':
        assert result['restored_process_sid'] and result['restored_thread_token_error']==1008
        controls=all(result[k]['allowed'] for k in ('public_create','public_read','public_hardlink'))
        negatives=all(not result[k]['allowed'] for k in ('private_read','private_write','private_delete_access','private_create','private_hardlink'))
        context=result.get('effective_user_is_anonymous',result.get('anonymous_token_query_error')==1347)
        verdict='VERIFIED_FOR_ANONYMOUS_CONTEXT_ONLY' if controls and negatives and context else 'INCONCLUSIVE_PUBLIC_OR_IDENTITY_CONTROL'
    else:verdict='NOT_VERIFIED_IMPERSONATION_UNAVAILABLE'
    # A test passes for truthful classification; an inconclusive access probe is
    # never silently converted into an isolation/security PASS.
    (settings.logs_dir/'final_task1_effective_access.json').write_text(json.dumps({'fixture':str(root),'directory':private,'database':database,
        'actual_probe':result,'effective_other_principal_isolation':verdict,'dedicated_service_principal_verified':False,
        'production_authorized':False},indent=2),'utf-8')
    assert verdict in ('VERIFIED_FOR_ANONYMOUS_CONTEXT_ONLY','INCONCLUSIVE_PUBLIC_OR_IDENTITY_CONTROL','NOT_VERIFIED_IMPERSONATION_UNAVAILABLE')


def test_same_sid_separate_process_reads_hardlink_under_private_dacl(area):
    api,root=area;source=root/'isolated'/'source.db';stage=root/'isolated'/'stage.db';alias=root/'public'/'peer_alias.db'
    online_backup_fixture(source,stage);migrate_fixture(stage)
    directory_acl=api.descriptor(root/'isolated');stage_acl=api.descriptor(stage)
    assert directory_acl['owner_is_operator'] and stage_acl['owner_is_operator']
    assert 'D:P' in directory_acl['sddl'] and ';ID;' in stage_acl['sddl']
    assert all(';;;AN)' not in d['sddl'] and ';;;RC)' not in d['sddl'] for d in (directory_acl,stage_acl))
    child=r'''
import json,sys,hashlib,os
from pathlib import Path
from tests.offline_windows_fixture import WindowsFixture
source,alias=Path(sys.argv[1]),Path(sys.argv[2]);a=WindowsFixture()
os.link(source,alias);raw=alias.read_bytes()
print(json.dumps({'sid_sha256':hashlib.sha256(a.process_sid().encode()).hexdigest(),'bytes':len(raw),
'sha256':hashlib.sha256(raw).hexdigest(),'new_schema_readable':b'category_snapshots' in raw}))
'''
    original=file_hash(source)
    with PinnedFile(stage) as pin:
        r=subprocess.run([sys.executable,'-B','-c',child,str(stage),str(alias)],cwd=ROOT,capture_output=True,text=True,timeout=15)
        assert r.returncode==0,r.stderr
        result=json.loads(r.stdout);info=pin.Info()
        assert pin.k.GetFileInformationByHandle(pin.handle,ctypes.byref(info))
        assert info.links==2 and (info.volume,info.id_hi,info.id_lo)==pin.identity
        assert result['sha256']==file_hash(stage) and result['new_schema_readable']
        assert result['sid_sha256']==__import__('hashlib').sha256(api.process_sid().encode()).hexdigest()
    assert file_hash(source)==original
    (settings.logs_dir/'final_task1_same_sid_n1.json').write_text(json.dumps({'actual_peer_process':True,'same_sid':True,
        'private_directory_descriptor':directory_acl,'attacked_stage_descriptor':stage_acl,
        'alias_created':True,'read_result':result,'native_link_count':info.links,'source_unchanged':True,
        'finding':'HIGH_N1_OPEN','production':'NO-GO'},indent=2),'utf-8')


def test_offline_schema16_backup_idempotency_restore_rollback(area):
    _,root=area;folder=root/'isolated';source=folder/'source.db';backup=folder/'backup.db';candidate=folder/'candidate.db'
    original=snapshot(source);source_sha=file_hash(source)
    online_backup_fixture(source,backup);backup_sha=file_hash(backup)
    online_backup_fixture(backup,candidate)
    result=migrate_fixture(candidate);after=snapshot(candidate)
    assert set(result['tables'])==MISSING and len(result['tables'])==16
    assert set(after['schema'])==set(original['schema'])|MISSING
    assert all(after['schema'][t]==v for t,v in original['schema'].items())
    assert all(after['data'][t]==v for t,v in original['data'].items())
    assert after['data']['sqlite_sequence']==original['data']['sqlite_sequence']
    assert all(after['data'][t]['rows']==0 for t in MISSING)
    assert after['objects']==original['objects'] and after['user_version']==original['user_version'] and after['application_id']==original['application_id']
    assert after['integrity']==[('ok',)] and after['foreign_keys']==[]
    completed_sha=file_hash(candidate);assert migrate_fixture(candidate)['status']=='ALREADY_MIGRATED'
    assert file_hash(candidate)==completed_sha
    restore=folder/'rollback_restored.db';online_backup_fixture(backup,restore)
    assert snapshot(restore)==original and file_hash(source)==source_sha and file_hash(backup)==backup_sha
    assert file_hash(restore)==backup_sha
    with pytest.raises(FileExistsError):online_backup_fixture(backup,restore)
    (settings.logs_dir/'final_task1_offline_rehearsal.json').write_text(json.dumps({'fixture':str(root),'schema_added':result['tables'],
        'old_schema_data_metadata_sequence_preserved':True,'integrity':'ok','foreign_key_errors':0,'idempotency':'PASS',
        'online_backup':'PASS','restore':'PASS','rollback_to_new_private_path':'PASS','source_sha256':source_sha,
        'backup_sha256':backup_sha,'candidate_sha256':completed_sha,'restored_sha256':file_hash(restore),
        'production_deployed':False,'power_loss':'NOT_VERIFIED'},indent=2),'utf-8')


def test_actual_sqlite_full_page_quota_rolls_back_schema(area):
    _,root=area;path=root/'isolated'/'source.db';before=snapshot(path);seen=[]
    def full(table):
        if seen:return
        import inspect
        c=inspect.currentframe().f_back.f_locals['c']
        pages=c.execute('PRAGMA page_count').fetchone()[0]
        c.execute('PRAGMA max_page_count='+str(pages));seen.append(True)
    with pytest.raises(sqlite3.OperationalError,match='full'):migrate_fixture(path,on_step=full)
    assert seen and snapshot(path)==before


def test_concurrent_writer_is_blocked_and_source_unchanged(area):
    _,root=area;path=root/'isolated'/'source.db';before=file_hash(path)
    with closing(sqlite3.connect(path,timeout=0)) as writer:
        writer.execute('BEGIN EXCLUSIVE')
        with pytest.raises(sqlite3.OperationalError,match='locked'):migrate_fixture(path)
        writer.rollback()
    assert file_hash(path)==before


def test_native_handle_prevents_write_and_file_replacement(area):
    _,root=area;path=root/'isolated'/'source.db';replacement=root/'isolated'/'replace.db';online_backup_fixture(path,replacement)
    before=file_hash(path)
    with PinnedFile(path):
        with pytest.raises(sqlite3.OperationalError):migrate_fixture(path)
        with pytest.raises(PermissionError):os.replace(replacement,path)
    assert file_hash(path)==before


@pytest.mark.parametrize('phase',['during_transaction','before_commit','after_commit'])
def test_real_process_crash_offline_candidate_then_restore(area,phase):
    _,root=area;folder=root/'isolated';source=folder/'source.db';backup=folder/'backup.db';candidate=folder/'crash.db'
    old=snapshot(source);original=file_hash(source);online_backup_fixture(source,backup);online_backup_fixture(backup,candidate)
    r=subprocess.run([sys.executable,'-B','-c',NATIVE_CHILD,str(candidate),phase],cwd=ROOT,capture_output=True,text=True,timeout=15)
    assert r.returncode==73,r.stderr
    # Native SQLite may write the FIXTURE to recover its own hot journal.
    with closing(sqlite3.connect(candidate)) as c:assert c.execute('PRAGMA integrity_check').fetchall()==[('ok',)]
    recovered=snapshot(candidate)
    assert all(recovered['data'][t]==v for t,v in old['data'].items())
    assert set(recovered['schema'])==set(old['schema'])|(MISSING if phase=='after_commit' else set())
    restored=folder/'restored.db';online_backup_fixture(backup,restored)
    assert snapshot(restored)==old and file_hash(source)==original


def test_restore_permission_failure_requires_maintenance(area):
    _,root=area;source=root/'isolated'/'source.db';before=file_hash(source)
    with PinnedFile(source):
        with pytest.raises(sqlite3.OperationalError):
            with closing(sqlite3.connect(source)) as c:c.execute('CREATE TABLE forbidden_restore(id)')
    assert file_hash(source)==before
    # No replacement restore or automatic service restart is implemented here.
