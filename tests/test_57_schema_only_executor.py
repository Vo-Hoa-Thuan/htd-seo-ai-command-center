"""P7-DB-003 copy-only executor acceptance. No production approval or writes."""
import json,sqlite3
from contextlib import closing
from pathlib import Path
from datetime import datetime,timedelta,timezone
from dataclasses import replace
import pytest
from core.schema_only_migration import SchemaOnlyMigrationExecutor,file_hash,schema,data_fingerprint,VERSION,memory_database
from core.models import DDL_STATEMENTS,REQUIRED_TABLES

ROOT=Path(__file__).resolve().parents[1]
NOW=datetime(2026,11,13,4,tzinfo=timezone.utc)

def fixture_write(pin,image):
    # Deliberately bypass API seal for adversarial fixture drift only.
    pin.writable=True
    try:pin.write(image)
    finally:pin.seal()

@pytest.fixture
def case(tmp_path):
    # Synthetic baseline: portable and independent of historical operator paths.
    from tests.test_59_crash_safe_generations import MISSING
    backup=tmp_path/'synthetic_baseline.db'
    with closing(sqlite3.connect(backup)) as c:
        for table in REQUIRED_TABLES:
            if table not in MISSING:c.execute(DDL_STATEMENTS[table])
        c.execute("INSERT INTO websites(domain,name,updated_at) VALUES ('fixture.invalid','Synthetic baseline','unchanged')")
        c.commit()
    manifest={'backup_path':str(backup),'production_path':str(tmp_path/'FAKE_PROTECTED.db'),'backup_sha256':file_hash(backup)}
    e=SchemaOnlyMigrationExecutor(production_path=manifest['production_path'],now=lambda:NOW,authorized_operator='TEST_FIXTURE_ONLY')
    token=e.prepare_copy(backup,tmp_path/'private_copy.db',expected_backup_sha256=manifest['backup_sha256'])
    plan=e.plan(token)
    approval={'decision':'APPROVED','authorized_operator':'TEST_FIXTURE_ONLY','maintenance_start':(NOW-timedelta(minutes=1)).isoformat(),'maintenance_end':(NOW+timedelta(minutes=20)).isoformat(),'backup_sha256':plan.backup_sha256,'backup_verified_at':plan.backup_verified_at,'writers_verified_stopped':True,'task_scheduler_verified_stopped':True,'rollback_ready':True,'scope':'COPY_ONLY_SCHEMA_MIGRATION','confirmed':True,'actor':'TEST_FIXTURE_ONLY','plan_hash':plan.plan_hash,
        'target_path':plan.target_path,'output_path':plan.output_path,'expires_at':(NOW+timedelta(minutes=10)).isoformat()}
    try:yield e,plan,approval,backup,manifest
    finally:e.close()

def test_dry_run_is_default_and_no_approval_is_created(case):
    e,p,a,backup,m=case;before=file_hash(p.target_path)
    r=e.apply(p)
    assert r['status']=='DRY_RUN_FRESHLY_VALIDATED' and not r['writes'] and not r['production_authorized']
    assert file_hash(p.target_path)==before and len(p.missing_tables)==16
    assert file_hash(backup)==m['backup_sha256']

def test_adds_only_missing_tables_preserves_every_old_byte_value_and_idempotent(case):
    e,p,a,backup,m=case
    with closing(memory_database(e._cap(p.copy_id)['pin'].read())) as c:old=data_fingerprint(c);old_schema=schema(c);version=c.execute('PRAGMA user_version').fetchone()[0]
    r=e.apply(p,approval=a,dry_run=False);assert r['status']=='APPLIED_PRIVATE_COPY' and r['version']==VERSION
    with closing(memory_database(e.read_output(p))) as c:
        new=data_fingerprint(c);new_schema=schema(c)
        assert all(new[t]==v for t,v in old.items()) and all(new_schema[t]==v for t,v in old_schema.items())
        assert all(new[t]['rows']==0 for t in p.missing_tables)
        assert c.execute('PRAGMA user_version').fetchone()[0]==version
        assert c.execute('PRAGMA integrity_check').fetchone()[0]=='ok' and not c.execute('PRAGMA foreign_key_check').fetchall()
        assert set(REQUIRED_TABLES)<=set(new_schema)
        c.execute('PRAGMA foreign_keys=ON')
        with pytest.raises(sqlite3.IntegrityError):c.execute("INSERT INTO growth_experiments(id,baseline_id,binding_json,state,updated_at) VALUES ('test','orphan','{}','DRAFT','now')")
    h=file_hash(p.target_path);assert e.apply(p,approval=a,dry_run=False)['status']=='ALREADY_APPLIED'
    assert file_hash(p.target_path)==h and file_hash(backup)==m['backup_sha256']

@pytest.mark.parametrize('fault',['none','scope','confirmed','actor','hash','path','expiry','naive_time'])
def test_separate_copy_approval_fail_closed(case,fault):
    e,p,a,_,_=case;before=file_hash(p.target_path)
    if fault=='none':a=None
    elif fault=='scope':a['scope']='PRODUCTION_DB_CUTOVER'
    elif fault=='confirmed':a['confirmed']=False
    elif fault=='actor':a['actor']=''
    elif fault=='hash':a['plan_hash']='wrong'
    elif fault=='path':a['target_path']='different.db'
    elif fault=='expiry':a['expires_at']=(NOW-timedelta(seconds=1)).isoformat()
    else:a['expires_at']='2027-01-01T00:00:00'
    with pytest.raises(PermissionError):e.apply(p,approval=a,dry_run=False)
    assert file_hash(p.target_path)==before

@pytest.mark.parametrize('step',[1,5,16])
def test_crash_rolls_back_entire_schema_transaction_without_seed(case,step):
    e,p,a,_,_=case;count=[]
    def interrupt(table):
        count.append(table)
        if len(count)==step:raise RuntimeError('TEST_CRASH')
    with pytest.raises(RuntimeError):e.apply(p,approval=a,dry_run=False,on_step=interrupt)
    with closing(memory_database(e._cap(p.copy_id)['pin'].read())) as c:
        assert not (set(p.missing_tables)&set(schema(c)))
        assert c.execute('PRAGMA integrity_check').fetchone()[0]=='ok'
    assert e.apply(p,approval=a,dry_run=False)['status']=='APPLIED_PRIVATE_COPY'

@pytest.mark.parametrize('fault',['data','schema','trigger'])
def test_post_plan_drift_blocks_before_migration(case,fault):
    e,p,a,_,_=case
    with closing(memory_database(e._cap(p.copy_id)['pin'].read())) as c:
        if fault=='data':c.execute("UPDATE websites SET updated_at='TEST_CHANGED'")
        elif fault=='schema':c.execute('CREATE TABLE changed(id)')
        else:c.execute('CREATE TRIGGER changed AFTER UPDATE ON websites BEGIN SELECT 1; END')
        c.commit();fixture_write(e._cap(p.copy_id)['pin'],c.serialize())
    with pytest.raises(ValueError,match='CHANGED_AFTER_PLAN'):e.apply(p,approval=a,dry_run=False)
    with closing(memory_database(e._cap(p.copy_id)['pin'].read())) as c:assert not (set(p.missing_tables)&set(schema(c)))

@pytest.mark.parametrize('fault',['version','path','source','ddl'])
def test_plan_version_target_and_implementation_binding(case,fault,monkeypatch):
    e,p,a,_,_=case
    if fault=='version':p=replace(p,version='other')
    elif fault=='path':p=replace(p,target_path='other.db')
    elif fault=='source':p=replace(p,executor_sha256='0'*64)
    else:monkeypatch.setitem(DDL_STATEMENTS,p.missing_tables[0],DDL_STATEMENTS[p.missing_tables[0]]+' ')
    with pytest.raises(ValueError):e.apply(p,approval=a,dry_run=False)

@pytest.mark.parametrize('fault',['journal','user_version','missing_set'])
def test_unknown_state_rejected_without_changes(case,fault):
    e,p,a,_,_=case
    with closing(memory_database(e._cap(p.copy_id)['pin'].read())) as c:
        if fault=='journal':
            image=bytearray(c.serialize());image[18:20]=bytes((2,2));fixture_write(e._cap(p.copy_id)['pin'],bytes(image))
        elif fault=='user_version':c.execute('PRAGMA user_version=99')
        else:c.execute(DDL_STATEMENTS[p.missing_tables[0]])
        c.commit()
        if fault!='journal':fixture_write(e._cap(p.copy_id)['pin'],c.serialize())
    with pytest.raises(ValueError):e.plan(p.copy_id)

def test_production_paths_and_existing_targets_never_opened(case,tmp_path,monkeypatch):
    e,p,a,backup,m=case
    with pytest.raises(PermissionError):e.prepare_copy(m['production_path'],tmp_path/'never.db',expected_backup_sha256=m['backup_sha256'])
    with pytest.raises(PermissionError):e.prepare_copy(backup,m['production_path'],expected_backup_sha256=m['backup_sha256'])
    with pytest.raises(PermissionError):e.prepare_copy(backup,p.target_path,expected_backup_sha256=m['backup_sha256'])
    with pytest.raises(PermissionError):e.apply(replace(p,copy_id='unknown'),approval=a,dry_run=False)

def test_checksum_or_outside_private_root_is_rejected(case,tmp_path):
    e,p,a,backup,m=case
    with pytest.raises(ValueError):e.prepare_copy(backup,tmp_path/'bad.db',expected_backup_sha256='0'*64)
    with pytest.raises(PermissionError):e.prepare_copy(backup,ROOT/'data/forbidden_copy.db',expected_backup_sha256=m['backup_sha256'])

def test_restart_cannot_adopt_existing_file_or_reuse_receipt(case):
    e,p,a,backup,m=case;e.apply(p,approval=a,dry_run=False)
    restarted=SchemaOnlyMigrationExecutor(production_path=m['production_path'])
    with pytest.raises(PermissionError):restarted.apply(p,approval=a,dry_run=False)
    with pytest.raises(PermissionError):restarted.prepare_copy(backup,p.target_path,expected_backup_sha256=m['backup_sha256'])

def test_completed_copy_changed_does_not_get_false_already_applied(case):
    e,p,a,_,_=case;e.apply(p,approval=a,dry_run=False)
    with closing(memory_database(e._cap(p.copy_id)['pin'].read())) as c:
        c.execute('CREATE TABLE after_receipt(id)');c.commit();fixture_write(e._cap(p.copy_id)['pin'],c.serialize())
    with pytest.raises(ValueError,match='COMPLETED_COPY_CHANGED'):e.apply(p,approval=a,dry_run=False)

def test_no_init_db_no_startup_or_worker_import(case,monkeypatch):
    from core.db import DatabaseManager
    monkeypatch.setattr(DatabaseManager,'init_db',lambda *_:(_ for _ in ()).throw(AssertionError('No full init')))
    e,p,a,_,_=case;assert e.apply(p,approval=a,dry_run=False)['old_data_preserved']

def test_copy_hardlink_is_not_accepted(case,tmp_path):
    import os
    e,p,a,_,_=case
    os.link(p.target_path,tmp_path/'extra_link.db')
    with pytest.raises(PermissionError,match='IDENTITY'):e.apply(p,approval=a,dry_run=False)

def test_replaced_copy_file_identity_is_not_accepted(case,tmp_path):
    import os
    e,p,a,_,_=case;other=tmp_path/'replacement.db';other.write_bytes(b'not the owned file')
    with pytest.raises(PermissionError):os.replace(other,p.target_path)
    assert e.apply(p,approval=a,dry_run=False)['status']=='APPLIED_PRIVATE_COPY'

def test_expiry_during_migration_rolls_back_before_commit(case):
    e,p,a,_,_=case;clock=[NOW];e.now=lambda:clock[0]
    def expire(table):
        if table==p.missing_tables[-1]:clock[0]=NOW+timedelta(days=1)
    with pytest.raises(PermissionError,match='EXPIRED'):e.apply(p,approval=a,dry_run=False,on_step=expire)
    with closing(memory_database(e._cap(p.copy_id)['pin'].read())) as c:assert not (set(p.missing_tables)&set(schema(c)))

def test_authorizer_rejects_business_dml_and_restores_copy(case):
    e,p,a,_,_=case;before=file_hash(p.target_path)
    def forbidden(table):
        # Caller hook cannot modify business data through this transaction.
        import inspect
        c=inspect.currentframe().f_back.f_locals['c']
        c.execute("UPDATE websites SET updated_at='forbidden'")
    with pytest.raises(sqlite3.DatabaseError):e.apply(p,approval=a,dry_run=False,on_step=forbidden)
    assert file_hash(p.target_path)==before
