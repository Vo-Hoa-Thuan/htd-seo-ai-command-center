"""P7-DB-005 regressions; fake production files ONLY, never real DB."""
import inspect,json,os,sqlite3
from contextlib import closing
from datetime import timedelta
from pathlib import Path
import pytest
import core.schema_only_migration as module
from core.schema_only_migration import SchemaOnlyMigrationExecutor,file_hash
from tests.test_57_schema_only_executor import case,NOW,fixture_write

def executor(fake):
    kwargs={'production_path':fake,'now':lambda:NOW}
    if 'authorized_operator' in inspect.signature(SchemaOnlyMigrationExecutor).parameters:kwargs['authorized_operator']='TEST_FIXTURE_ONLY'
    return SchemaOnlyMigrationExecutor(**kwargs)

def grant(p):
    return {'scope':'COPY_ONLY_SCHEMA_MIGRATION','decision':'APPROVED','confirmed':True,'actor':'TEST_FIXTURE_ONLY',
        'authorized_operator':'TEST_FIXTURE_ONLY','target_path':p.target_path,'output_path':getattr(p,'output_path',None),'plan_hash':p.plan_hash,
        'maintenance_start':(NOW-timedelta(minutes=1)).isoformat(),'maintenance_end':(NOW+timedelta(minutes=20)).isoformat(),
        'expires_at':(NOW+timedelta(minutes=10)).isoformat(),
        'backup_sha256':getattr(p,'backup_sha256',None),'backup_verified_at':getattr(p,'backup_verified_at',None),
        'writers_verified_stopped':True,'task_scheduler_verified_stopped':True,'rollback_ready':True}

def test_f1_backup_target_replacement_cannot_change_fake_production(case,tmp_path,monkeypatch):
    _,_,_,backup,m=case;fake=tmp_path/'FAKE_production.db';target=tmp_path/'new_private_copy.db';raw=sqlite3.connect
    with closing(raw(fake)) as c:c.execute('CREATE TABLE sentinel(id)');c.commit()
    before=file_hash(fake);e=executor(fake);attempted=[]
    def intercept(database,*args,**kwargs):
        if isinstance(database,Path) and database==target and not attempted:
            attempted.append(True);target.unlink();os.link(fake,target)
        return raw(database,*args,**kwargs)
    with monkeypatch.context() as context:
        context.setattr(module.sqlite3,'connect',intercept)
        try:e.prepare_copy(backup,target,expected_backup_sha256=m['backup_sha256'])
        except (PermissionError,OSError,ValueError):pass
    assert file_hash(fake)==before,'F1: backup wrote protected fake-production identity'

def test_f2_apply_target_replacement_cannot_change_fake_production(case,tmp_path,monkeypatch):
    _,_,_,backup,m=case;fake=tmp_path/'FAKE_clone.db';target=tmp_path/'owned_copy.db';raw=sqlite3.connect;e=executor(fake)
    token=e.prepare_copy(backup,target,expected_backup_sha256=m['backup_sha256']);p=e.plan(token)
    with closing(raw(target.as_uri()+'?mode=ro',uri=True)) as src,closing(raw(fake)) as dst:src.backup(dst)
    before=file_hash(fake);attempted=[]
    def intercept(database,*args,**kwargs):
        if isinstance(database,Path) and database==target and not attempted:
            attempted.append(True);target.unlink();os.link(fake,target)
        return raw(database,*args,**kwargs)
    with monkeypatch.context() as context:
        context.setattr(module.sqlite3,'connect',intercept)
        try:e.apply(p,approval=grant(p),dry_run=False)
        except (PermissionError,OSError,ValueError):pass
    assert file_hash(fake)==before,'F2: schema DDL wrote protected fake-production identity'

@pytest.mark.parametrize('fault',['pending','operator','actor','window_missing','window_future','window_past','expiry_outside_window','backup_missing','backup_time','writers','scheduler','rollback'])
def test_copy_operational_grant_fails_closed(case,fault):
    e,p,a,_,_=case;before=file_hash(p.target_path)
    if fault=='pending':a['decision']='PENDING'
    elif fault=='operator':a['authorized_operator']='OTHER'
    elif fault=='actor':a['actor']='OTHER'
    elif fault=='window_missing':a['maintenance_start']=None
    elif fault=='window_future':a['maintenance_start']=(NOW+timedelta(hours=1)).isoformat()
    elif fault=='window_past':a['maintenance_end']=(NOW-timedelta(seconds=1)).isoformat()
    elif fault=='expiry_outside_window':a['expires_at']=(NOW+timedelta(days=1)).isoformat()
    elif fault=='backup_missing':a['backup_sha256']=None
    elif fault=='backup_time':a['backup_verified_at']=None
    elif fault=='writers':a['writers_verified_stopped']=False
    elif fault=='scheduler':a['task_scheduler_verified_stopped']=None
    else:a['rollback_ready']=False
    with pytest.raises(PermissionError):e.apply(p,approval=a,dry_run=False)
    assert file_hash(p.target_path)==before

@pytest.mark.parametrize('missing',['explicit_approval','authorized_operator','maintenance_window','approval_unexpired','exact_identity','manifest_hash','fresh_verified_backup','writers_stopped','task_scheduler_stopped','rollback_ready',None])
def test_production_gate_never_grants_permission(missing):
    fields=('explicit_approval','authorized_operator','maintenance_window','approval_unexpired','exact_identity','manifest_hash','fresh_verified_backup','writers_stopped','task_scheduler_stopped','rollback_ready')
    evidence={k:True for k in fields}
    if missing:evidence[missing]=None
    result=module.production_gate(evidence)
    assert result['status']=='BLOCKED' and not result['production_authorized']
    assert 'COPY_ONLY_EXECUTOR_NO_PRODUCTION_CAPABILITY' in result['reasons']

def test_sqlite_never_opens_any_file_or_sidecar(case,tmp_path,monkeypatch):
    e,_,_,backup,m=case;raw=sqlite3.connect;opened=[]
    def connect(database,*args,**kwargs):
        opened.append(database);assert database==':memory:','File path passed to SQLite'
        return raw(database,*args,**kwargs)
    with monkeypatch.context() as context:
        context.setattr(module.sqlite3,'connect',connect)
        token=e.prepare_copy(backup,tmp_path/'only_memory.db',expected_backup_sha256=m['backup_sha256'])
        p=e.plan(token);e.apply(p,approval=grant(p),dry_run=False)
    assert opened and all(x==':memory:' for x in opened)

def test_actual_concurrent_replacement_and_writer_are_denied(case,tmp_path):
    import threading
    e,p,a,_,_=case;replacement=tmp_path/'replace.db';replacement.write_bytes(b'private replacement');results=[]
    def other_process_role():
        try:os.replace(replacement,p.target_path);results.append('REPLACED')
        except PermissionError:results.append('RENAME_DENIED')
        try:
            with open(p.target_path,'r+b') as f:f.write(b'bad')
            results.append('WROTE')
        except PermissionError:results.append('WRITER_DENIED')
    def race(_):
        if results:return
        t=threading.Thread(target=other_process_role);t.start();t.join(5);assert not t.is_alive()
    assert e.apply(p,approval=a,dry_run=False,on_step=race)['status']=='APPLIED_PRIVATE_COPY'
    assert results==['RENAME_DENIED','WRITER_DENIED']

def test_junction_ancestor_rejected_before_target_write(case,tmp_path):
    import subprocess
    e,_,_,backup,m=case;directory=tmp_path/'real';directory.mkdir();link=tmp_path/'junction'
    result=subprocess.run(['cmd','/c','mklink','/J',str(link),str(directory)],capture_output=True,timeout=5)
    assert result.returncode==0,'Fixture junction creation unavailable'
    with pytest.raises((PermissionError,OSError)):e.prepare_copy(backup,link/'new.db',expected_backup_sha256=m['backup_sha256'])
    assert not (directory/'new.db').exists()

def test_mocked_file_symlink_attribute_rejected(tmp_path,monkeypatch):
    from core.sqlite_file_identity import PinnedFile
    path=tmp_path/'new.db'
    original=PinnedFile._verify
    def reparse(self,handle,path,*,directory=False):
        if not directory:raise PermissionError('IDENTITY_PIN_REPARSE_OR_HARDLINK')
        return original(self,handle,path,directory=directory)
    monkeypatch.setattr(PinnedFile,'_verify',reparse)
    with pytest.raises(PermissionError):PinnedFile(path,create=True)

def test_sidecar_presence_fails_closed_without_reading_it(case):
    e,p,a,_,_=case;sidecar=Path(p.target_path+'-journal');sidecar.write_bytes(b'fixture')
    try:
        with pytest.raises(PermissionError,match='SIDECAR'):e.apply(p,approval=a,dry_run=False)
    finally:sidecar.unlink()

def test_interrupted_final_handle_write_quarantines_copy(case,monkeypatch):
    from core.sqlite_file_identity import PinnedFile
    e,p,a,backup,m=case;original=PinnedFile.write
    def fail(self,data):
        original(self,data[:1024]);raise OSError('INJECTED_FINAL_WRITE_FAILURE')
    monkeypatch.setattr(PinnedFile,'write',fail)
    with pytest.raises(OSError):e.apply(p,approval=a,dry_run=False)
    with pytest.raises(PermissionError,match='QUARANTINED'):e.apply(p,approval=a,dry_run=False)
    assert p.copy_id not in e._completed and file_hash(backup)==m['backup_sha256']

def test_prepare_write_failure_never_registers_or_deletes_partial_copy(case,tmp_path,monkeypatch):
    from core.sqlite_file_identity import PinnedFile
    e,_,_,backup,m=case;target=tmp_path/'failed_copy.db';original=PinnedFile.write;count=len(e._copies)
    def fail(self,data):original(self,data[:1024]);raise OSError('INJECTED_PREPARE_FAILURE')
    monkeypatch.setattr(PinnedFile,'write',fail)
    with pytest.raises(OSError):e.prepare_copy(backup,target,expected_backup_sha256=m['backup_sha256'])
    assert target.exists() and len(e._copies)==count and file_hash(backup)==m['backup_sha256']

def test_stale_dry_run_now_revalidates_current_identity_bytes(case):
    e,p,_,_,_=case;pin=e._cap(p.copy_id)['pin'];image=bytearray(pin.read());image[-1]^=1;fixture_write(pin,bytes(image))
    with pytest.raises(ValueError,match='CHANGED_AFTER_PLAN'):e.apply(p)

def test_unsupported_platform_fails_closed(tmp_path,monkeypatch):
    import core.sqlite_file_identity as native
    try:
        original=native.os.name;native.os.name='posix'
        with pytest.raises(PermissionError,match='UNSUPPORTED'):native.PinnedFile(str(tmp_path/'no.db'),create=True)
    finally:native.os.name=original

def test_reentrant_executor_operations_fail_before_mutation(case):
    e,p,a,_,_=case;checked=[]
    def nested(_):
        if checked:return
        for call in (lambda:e.plan(p.copy_id),lambda:e.apply(p,approval=a,dry_run=False),e.close):
            with pytest.raises(PermissionError,match='CONCURRENT_OR_REENTRANT'):call()
        checked.append(True)
    assert e.apply(p,approval=a,dry_run=False,on_step=nested)['status']=='APPLIED_PRIVATE_COPY'
    assert checked

def test_concurrent_same_executor_apply_rejected_before_mutation(case):
    import threading
    e,p,a,_,_=case;outcomes=[]
    def concurrent():
        try:e.apply(p,approval=a,dry_run=False);outcomes.append('APPLIED')
        except PermissionError:outcomes.append('BLOCKED')
    def nested(_):
        if outcomes:return
        t=threading.Thread(target=concurrent);t.start();t.join(3);assert not t.is_alive()
    assert e.apply(p,approval=a,dry_run=False,on_step=nested)['status']=='APPLIED_PRIVATE_COPY'
    assert outcomes==['BLOCKED']

def test_pin_close_cannot_reenter_write(tmp_path,monkeypatch):
    from core.sqlite_file_identity import PinnedFile
    with PinnedFile(tmp_path/'owned_close.db',create=True) as pin:
        raw=pin.k.WriteFile
        def intercept(*args):
            with pytest.raises(PermissionError,match='CONCURRENT_OR_REENTRANT'):pin.close()
            return raw(*args)
        monkeypatch.setattr(pin.k,'WriteFile',intercept)
        pin.write(b'owned');assert pin.read()==b'owned'


def test_concurrent_read_cannot_move_write_pointer(tmp_path,monkeypatch):
    import threading
    from core.sqlite_file_identity import PinnedFile
    path=tmp_path/'owned.db'
    with PinnedFile(path,create=True) as pin:
        pin.write(b'OLD_OWNED_BYTES')
        raw=pin.k.WriteFile;results=[]
        def interleave(*args):
            def reader():
                try:pin.read();results.append('READ_ALLOWED')
                except PermissionError:results.append('READ_BLOCKED')
            t=threading.Thread(target=reader);t.start();t.join(3);assert not t.is_alive()
            return raw(*args)
        monkeypatch.setattr(pin.k,'WriteFile',interleave)
        pin.write(b'NEW_OWNED_BYTES')
        assert pin.read()==b'NEW_OWNED_BYTES'
        assert results==['READ_BLOCKED']
