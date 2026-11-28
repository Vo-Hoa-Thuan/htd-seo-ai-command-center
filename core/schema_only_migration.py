"""Dry-run-first schema executor for newly owned PRIVATE COPIES only.

No DatabaseManager/init_db, configuration, seed, worker or production transport.
This API cannot resume/open arbitrary existing targets or authorize production.
"""
from dataclasses import dataclass,asdict
from datetime import datetime,timezone
from pathlib import Path
from contextlib import closing
import hashlib,json,sqlite3,tempfile,uuid,re,time,threading
from core.sqlite_file_identity import exclusive_operation

from core.models import REQUIRED_TABLES,DDL_STATEMENTS

VERSION='P7-DB-006-IMMUTABLE-GENERATION-V1'
ROOT=Path(__file__).resolve().parents[1]

def digest(value):return hashlib.sha256(json.dumps(value,sort_keys=True,ensure_ascii=True,separators=(',',':')).encode()).hexdigest()
def file_hash(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()
def quoted(name):return '"'+name.replace('"','""')+'"'
def timestamp(value):
    if not isinstance(value,str):return None
    try:
        result=datetime.fromisoformat(value.replace('Z','+00:00'))
        return result.astimezone(timezone.utc) if result.tzinfo else None
    except ValueError:return None

def schema(conn):
    result={}
    for name,sql in conn.execute("SELECT name,sql FROM sqlite_master WHERE type='table' ORDER BY name").fetchall():
        indices=[]
        for row in conn.execute('PRAGMA index_list('+quoted(name)+')'):
            indices.append([list(row),[list(r) for r in conn.execute('PRAGMA index_xinfo('+quoted(row[1])+')')]])
        result[name]={'sql':' '.join((sql or '').split()),'columns':[list(r) for r in conn.execute('PRAGMA table_xinfo('+quoted(name)+')')],
                      'foreign_keys':[list(r) for r in conn.execute('PRAGMA foreign_key_list('+quoted(name)+')')],'indices':indices}
    return result

def data_fingerprint(conn):
    result={}
    for table in schema(conn):
        h=hashlib.sha256();rows=conn.execute('SELECT * FROM '+quoted(table)).fetchall()
        encoded=sorted(json.dumps(list(r),ensure_ascii=True,separators=(',',':'),default=lambda v:{'bytes':v.hex()}).encode() for r in rows)
        for r in encoded:h.update(len(r).to_bytes(8,'big'));h.update(r)
        result[table]={'rows':len(rows),'sha256':h.hexdigest()}
    return result

def other_objects(conn):
    return [list(r) for r in conn.execute("SELECT type,name,tbl_name,sql FROM sqlite_master WHERE type IN ('view','trigger') ORDER BY type,name")]

@dataclass(frozen=True)
class MigrationPlan:
    copy_id:str
    target_path:str
    version:str
    file_sha256:str
    schema_sha256:str
    data_sha256:str
    objects_sha256:str
    model_source_sha256:str
    executor_sha256:str
    ddl_sha256:str
    missing_tables:tuple
    file_identity:tuple
    backup_sha256:str
    backup_verified_at:str
    output_path:str
    @property
    def plan_hash(self):return digest(asdict(self))


def only_memory(c):
    rows=c.execute('PRAGMA database_list').fetchall()
    return bool(rows) and any(name=='main' for _,name,_ in rows) and all(name in ('main','temp') and path=='' for _,name,path in rows) and c.execute('PRAGMA temp_store').fetchone()[0]==2


def memory_database(image):
    if not hasattr(sqlite3.Connection,'deserialize') or not hasattr(sqlite3.Connection,'serialize'):raise PermissionError('SQLITE_IMAGE_API_UNSUPPORTED')
    if not image.startswith(b'SQLite format 3') or image[18:20]!=bytes((1,1)):raise ValueError('UNREHEARSED_JOURNAL_MODE')
    c=sqlite3.connect(':memory:')
    try:
        c.deserialize(image);c.execute('PRAGMA temp_store=MEMORY');c.execute('PRAGMA journal_mode=MEMORY')
        if not only_memory(c):raise PermissionError('SQLITE_FILE_ATTACHMENT_FORBIDDEN')
        return c
    except BaseException:c.close();raise


def production_gate(evidence):
    """No production capability: even apparently complete claims never authorize."""
    evidence=evidence if isinstance(evidence,dict) else {}
    required=('explicit_approval','authorized_operator','maintenance_window','approval_unexpired','exact_identity',
              'manifest_hash','fresh_verified_backup','writers_stopped','task_scheduler_stopped','rollback_ready')
    return {'status':'BLOCKED','production_authorized':False,
        'reasons':['COPY_ONLY_EXECUTOR_NO_PRODUCTION_CAPABILITY']+[k.upper()+'_NOT_VERIFIED' for k in required if evidence.get(k) is not True]}


class SchemaOnlyMigrationExecutor:
    """Windows NTFS private copies, pinned lifetime; SQLite uses memory only."""
    def __init__(self,*,production_path,now=None,authorized_operator=None):
        self._operation_lock=threading.Lock()
        self.protected={Path(production_path).resolve(),(ROOT/'data/htd_seo.db').resolve()}
        self.now=now or (lambda:datetime.now(timezone.utc));self.authorized_operator=authorized_operator
        self._copies={};self._completed={};self._outputs={}

    @exclusive_operation
    def prepare_copy(self,backup_path,target_path,*,expected_backup_sha256):
        from core.sqlite_file_identity import PinnedFile
        source=Path(backup_path).absolute();target=Path(target_path).absolute()
        if source.resolve() in self.protected:raise PermissionError('USE_PREVIOUSLY_VERIFIED_BACKUP_NOT_PRODUCTION')
        if target.resolve() in self.protected or source==target or target.exists():raise PermissionError('TARGET_MUST_BE_NEW_PRIVATE_COPY')
        allowed=((ROOT/'data/rehearsals').resolve(),Path(tempfile.gettempdir()).resolve())
        if not any(target.is_relative_to(p) for p in allowed):raise PermissionError('PRIVATE_COPY_ROOT_REQUIRED')
        pin=None
        try:
            with PinnedFile(source) as source_pin:
                source_image=source_pin.read()
                if hashlib.sha256(source_image).hexdigest()!=expected_backup_sha256:raise ValueError('BACKUP_CHECKSUM_MISMATCH')
                with closing(memory_database(source_image)) as src,closing(sqlite3.connect(':memory:')) as dst:
                    self._check_database(src)
                    dst.execute('PRAGMA temp_store=MEMORY')
                    src.backup(dst,pages=128)
                    if not only_memory(dst):raise PermissionError('SQLITE_FILE_ATTACHMENT_FORBIDDEN')
                    self._check_database(dst)
                    if schema(src)!=schema(dst) or data_fingerprint(src)!=data_fingerprint(dst) or other_objects(src)!=other_objects(dst):raise ValueError('BACKUP_LOGICAL_MISMATCH')
                    image=dst.serialize()
                # CREATE_NEW and retain handle BEFORE any destination write.
                pin=PinnedFile(target,create=True);pin.write(image);pin.seal()
                if source_pin.read()!=source_image:raise ValueError('BACKUP_CHANGED_DURING_COPY')
            token=uuid.uuid4().hex
            self._copies[token]={'path':target,'pin':pin,'valid':True,'backup_sha256':expected_backup_sha256,'verified_at':self.now().isoformat(),
                'output_path':target.with_name(target.name+'.generation-'+token+'.db')}
            return token
        except BaseException:
            if pin:pin.close() # never delete a partial or substituted path
            raise

    def _cap(self,copy_id):
        if copy_id not in self._copies:raise PermissionError('COPY_NOT_OWNED_BY_THIS_EXECUTOR')
        cap=self._copies[copy_id]
        if not cap['valid']:raise PermissionError('COPY_QUARANTINED')
        cap['pin'].verify()
        if cap['path'].resolve()!=cap['path'] or cap['path'] in self.protected:raise PermissionError('COPY_PATH_CHANGED')
        return cap

    def _target(self,copy_id):return self._cap(copy_id)['path']

    def _check_database(self,c):
        if not only_memory(c):raise PermissionError('SQLITE_FILE_ATTACHMENT_FORBIDDEN')
        if c.execute('PRAGMA user_version').fetchone()[0]!=0:raise ValueError('UNKNOWN_APPLICATION_SCHEMA_VERSION')
        if c.execute('PRAGMA integrity_check').fetchall()!=[('ok',)] or c.execute('PRAGMA foreign_key_check').fetchall():raise ValueError('DATABASE_INTEGRITY_OR_FK_FAILED')

    @exclusive_operation
    def plan(self,copy_id):
        cap=self._cap(copy_id);image=cap['pin'].read()
        with closing(memory_database(image)) as c:
            self._check_database(c);s=schema(c);missing=tuple(t for t in REQUIRED_TABLES if t not in s)
            if len(missing)!=16:raise ValueError('EXPECTED_EXACT_16_TABLE_BASELINE')
            return MigrationPlan(copy_id,str(cap['path']),VERSION,hashlib.sha256(image).hexdigest(),digest(s),digest(data_fingerprint(c)),digest(other_objects(c)),
                file_hash(Path(__file__).with_name('models.py')),self._implementation_hash(),digest([(t,DDL_STATEMENTS[t]) for t in missing]),missing,
                cap['pin'].identity,cap['backup_sha256'],cap['verified_at'],str(cap['output_path']))

    def _implementation_hash(self):
        return digest([file_hash(__file__),file_hash(Path(__file__).with_name('sqlite_file_identity.py'))])

    def _approval(self,plan,approval):
        if not isinstance(approval,dict) or approval.get('scope')!='COPY_ONLY_SCHEMA_MIGRATION' or approval.get('decision')!='APPROVED' or approval.get('confirmed') is not True:raise PermissionError('EXPLICIT_COPY_ONLY_APPROVAL_REQUIRED')
        if approval.get('plan_hash')!=plan.plan_hash or approval.get('target_path')!=plan.target_path or approval.get('output_path')!=plan.output_path:raise PermissionError('COPY_APPROVAL_SCOPE_MISMATCH')
        if not self.authorized_operator or approval.get('actor')!=self.authorized_operator or approval.get('authorized_operator')!=self.authorized_operator:raise PermissionError('COPY_AUTHORIZED_OPERATOR_MISMATCH')
        now=self.now();expiry=timestamp(approval.get('expires_at'));start=timestamp(approval.get('maintenance_start'));end=timestamp(approval.get('maintenance_end'))
        if not expiry or now>=expiry:raise PermissionError('COPY_APPROVAL_EXPIRED')
        if not start or not end or not start<=now<end or expiry>end:raise PermissionError('COPY_MAINTENANCE_WINDOW_INVALID')
        verified=timestamp(plan.backup_verified_at)
        if approval.get('backup_sha256')!=plan.backup_sha256 or approval.get('backup_verified_at')!=plan.backup_verified_at or not verified or not 0<=(now-verified).total_seconds()<=3600:raise PermissionError('COPY_FRESH_VERIFIED_BACKUP_REQUIRED')
        for field in ('writers_verified_stopped','task_scheduler_verified_stopped','rollback_ready'):
            if approval.get(field) is not True:raise PermissionError('COPY_'+field.upper()+'_REQUIRED')

    @exclusive_operation
    def apply(self,plan,*,approval=None,dry_run=True,on_step=None,on_phase=None):
        """Stage a NEW generation, never replace the input. Hooks are fixture-only.

        A receipt is a same-instance capability, not a durable production commit.
        Restarted/unreceipted files require manual reconciliation; no adoption API.
        """
        cap=self._cap(plan.copy_id);pin=cap['pin']
        phase=on_phase or (lambda _:None)
        if plan.target_path!=str(cap['path']) or plan.output_path!=str(cap['output_path']) or plan.version!=VERSION or plan.file_identity!=pin.identity:raise ValueError('PLAN_TARGET_OR_VERSION_MISMATCH')
        if cap['output_path'].resolve() in self.protected:raise PermissionError('OUTPUT_PRODUCTION_ROLE_FORBIDDEN')
        if plan.model_source_sha256!=file_hash(Path(__file__).with_name('models.py')) or plan.executor_sha256!=self._implementation_hash():raise ValueError('MIGRATION_SOURCE_CHANGED')
        if plan.ddl_sha256!=digest([(t,DDL_STATEMENTS[t]) for t in plan.missing_tables]):raise ValueError('DDL_SPEC_CHANGED')
        image=pin.read();current_hash=hashlib.sha256(image).hexdigest()
        if plan.copy_id in self._completed:
            self._approval(plan,approval)
            receipt=self._completed[plan.copy_id]
            output=self._outputs[plan.copy_id]
            if receipt['plan_hash']!=plan.plan_hash or current_hash!=plan.file_sha256 or hashlib.sha256(output.read()).hexdigest()!=receipt['after_file_sha256']:raise ValueError('COMPLETED_COPY_CHANGED')
            return dict(receipt,status='ALREADY_APPLIED',writes=False)
        if current_hash!=plan.file_sha256:raise ValueError('COPY_CHANGED_AFTER_PLAN')
        if dry_run:
            with closing(memory_database(image)) as c:
                self._check_database(c)
                if digest(schema(c))!=plan.schema_sha256 or digest(data_fingerprint(c))!=plan.data_sha256:raise ValueError('COPY_CHANGED_AFTER_PLAN')
            return {'status':'DRY_RUN_FRESHLY_VALIDATED','plan_hash':plan.plan_hash,'missing_tables':list(plan.missing_tables),'writes':False,'production_authorized':False}
        self._approval(plan,approval)
        phase('before_migration')
        with closing(memory_database(image)) as c:
            self._check_database(c);c.execute('PRAGMA foreign_keys=ON');c.execute('BEGIN IMMEDIATE')
            try:
                old_schema=schema(c);old_data=data_fingerprint(c);objects=other_objects(c)
                if digest(old_schema)!=plan.schema_sha256 or digest(old_data)!=plan.data_sha256 or digest(objects)!=plan.objects_sha256:raise ValueError('COPY_CHANGED_AFTER_PLAN')
                missing=tuple(t for t in REQUIRED_TABLES if t not in old_schema)
                if missing!=plan.missing_tables or len(missing)!=16:raise ValueError('MISSING_SET_CHANGED')
                with closing(sqlite3.connect(':memory:')) as ref:
                    ref.execute('PRAGMA temp_store=MEMORY')
                    for t in REQUIRED_TABLES:ref.execute(DDL_STATEMENTS[t])
                    expected=schema(ref)
                def authorize(action,arg1,arg2,*_):
                    if action in (sqlite3.SQLITE_INSERT,sqlite3.SQLITE_UPDATE,sqlite3.SQLITE_DELETE):return sqlite3.SQLITE_OK if arg1 in ('sqlite_master','sqlite_schema') else sqlite3.SQLITE_DENY
                    forbidden=(sqlite3.SQLITE_ATTACH,sqlite3.SQLITE_DETACH,sqlite3.SQLITE_ALTER_TABLE,sqlite3.SQLITE_DROP_TABLE,sqlite3.SQLITE_DROP_INDEX,sqlite3.SQLITE_CREATE_TRIGGER,sqlite3.SQLITE_DROP_TRIGGER,sqlite3.SQLITE_CREATE_VTABLE,sqlite3.SQLITE_DROP_VTABLE)
                    if action in forbidden or (action==sqlite3.SQLITE_CREATE_TABLE and arg1 not in missing):return sqlite3.SQLITE_DENY
                    if action==sqlite3.SQLITE_PRAGMA and arg2 is not None:return sqlite3.SQLITE_DENY
                    return sqlite3.SQLITE_OK
                c.set_authorizer(authorize)
                for table in missing:
                    sql=DDL_STATEMENTS[table]
                    if not re.match(r'^\s*CREATE TABLE IF NOT EXISTS\s+'+re.escape(table)+r'\s*\(',sql,re.I):raise ValueError('ONLY_ORIGINAL_CREATE_TABLE_DDL_ALLOWED')
                    c.execute(sql)
                    if on_step:on_step(table)
                c.set_authorizer(None);after=schema(c);values=data_fingerprint(c)
                if not set(REQUIRED_TABLES)<=set(after) or any(after[t]!=expected[t] for t in missing):raise ValueError('NEW_SCHEMA_OR_CONSTRAINT_MISMATCH')
                if any(after[t]!=v for t,v in old_schema.items()) or any(values[t]!=v for t,v in old_data.items()) or other_objects(c)!=objects:raise ValueError('OLD_SCHEMA_OR_DATA_CHANGED')
                if any(values[t]['rows'] for t in missing):raise ValueError('NEW_TABLE_NOT_EMPTY')
                self._check_database(c);self._approval(plan,approval);phase('before_memory_commit');c.commit();serialized=c.serialize();phase('after_memory_commit')
            except BaseException:c.set_authorizer(None);c.rollback();raise
        # COPY-ON-WRITE STAGING ONLY: no overwrite, rename, replace or production
        # commit. An incomplete generation is an orphan; input and backup survive.
        output=None
        try:
            pin.verify();self._approval(plan,approval)
            if pin.read()!=image:raise ValueError('COPY_CHANGED_BEFORE_WRITE')
            from core.sqlite_file_identity import PinnedFile
            if cap['output_path'].resolve() in self.protected:raise PermissionError('OUTPUT_PRODUCTION_ROLE_FORBIDDEN')
            output=PinnedFile(cap['output_path'],create=True);phase('generation_created')
            output.write(serialized);output.seal();phase('generation_flushed')
            readback=output.read()
            with closing(memory_database(readback)) as verified:self._check_database(verified)
            if readback!=serialized or pin.read()!=image:raise ValueError('GENERATION_OR_INPUT_CHANGED')
            self._approval(plan,approval);phase('before_receipt')
            # Revalidate after hooks and immediately before granting capability.
            if output.read()!=serialized or pin.read()!=image:raise ValueError('GENERATION_OR_INPUT_CHANGED')
            self._approval(plan,approval)
            receipt={'status':'APPLIED_PRIVATE_COPY','version':VERSION,'plan_hash':plan.plan_hash,'target_path':str(cap['path']),
                'created_tables':list(missing),'after_file_sha256':hashlib.sha256(readback).hexdigest(),'old_data_preserved':True,
                'writes':True,'production_authorized':False,'actor':approval['actor'],'identity':pin.identity,'sqlite_file_connections':0,
                'output_path':str(cap['output_path']),'output_identity':output.identity,'input_sha256':plan.file_sha256,
                'input_unchanged':True,'architecture':'COPY_ON_WRITE_NO_REPLACEMENT','production_committed':False,
                'restart_recovery':'MANUAL_RECONCILIATION_ONLY','power_loss_durability':'NOT_VERIFIED'}
            self._outputs[plan.copy_id]=output;self._completed[plan.copy_id]=receipt
            phase('after_receipt');return receipt
        except BaseException:
            self._completed.pop(plan.copy_id,None);self._outputs.pop(plan.copy_id,None)
            if output:output.close()
            cap['valid']=False;pin.close();raise # orphan preserved, never adopted/replayed

    @exclusive_operation
    def read_output(self,plan):
        """Read only a live, verified generation; never trust a path/JSON receipt."""
        cap=self._cap(plan.copy_id)
        receipt=self._completed.get(plan.copy_id)
        if not receipt or receipt['plan_hash']!=plan.plan_hash:raise PermissionError('NO_VERIFIED_GENERATION_CAPABILITY')
        image=self._outputs[plan.copy_id].read()
        if hashlib.sha256(image).hexdigest()!=receipt['after_file_sha256'] or hashlib.sha256(cap['pin'].read()).hexdigest()!=plan.file_sha256:raise ValueError('COMPLETED_COPY_CHANGED')
        return image

    @exclusive_operation
    def close(self):
        for pin in getattr(self,'_outputs',{}).values():pin.close()
        for cap in getattr(self,'_copies',{}).values():cap['pin'].close();cap['valid']=False
    def __del__(self):
        try:self.close()
        except PermissionError:pass


