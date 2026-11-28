"""Persistent control state and owner-fenced SQLite leases for automation."""
from datetime import datetime, timedelta, timezone
import json
import uuid

from core.db import utc_now_iso

WORKER_HEARTBEAT_SECONDS = 5
WORKER_LEASE_SECONDS = 30
EXTERNAL_WRITE_JOBS = {'agent_draft_delivery', 'wordpress_write', 'wordpress_deploy', 'wp_deploy', 'wp_publish'}

def deadline(seconds):
    return (datetime.now(timezone.utc)+timedelta(seconds=seconds)).strftime('%Y-%m-%d %H:%M:%S UTC')


class RuntimeStore:
    def __init__(self, db):
        self.db = db

    def state(self):
        return self.db.fetch_one("SELECT * FROM automation_runtime WHERE id=1")

    def set_state(self, mode, scheduler_enabled=None, *, clear_emergency=False):
        if mode not in {"RUNNING","PAUSED","STOPPED"}:
            raise ValueError("Invalid automation mode")
        with self.db.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            if mode == 'RUNNING' and conn.execute("SELECT 1 FROM automation_leases WHERE resource='emergency-stop'").fetchone():
                if not clear_emergency:raise PermissionError('EMERGENCY_STOP_REQUIRES_EXPLICIT_RESUME')
                conn.execute("DELETE FROM automation_leases WHERE resource='emergency-stop'")
            current = conn.execute("SELECT scheduler_enabled FROM automation_runtime WHERE id=1").fetchone()
            enabled = int(scheduler_enabled) if scheduler_enabled is not None else int(current[0]) if current else 0
            conn.execute("INSERT INTO automation_runtime VALUES (1,?,?,?) ON CONFLICT(id) DO UPDATE SET mode=excluded.mode,scheduler_enabled=excluded.scheduler_enabled,updated_at=excluded.updated_at", (mode,enabled,utc_now_iso()))

    def emergency_active(self):
        return bool(self.db.fetch_one("SELECT 1 FROM automation_leases WHERE resource='emergency-stop'"))

    def worker_heartbeat(self, owner):
        return self.acquire('worker:'+owner, owner, WORKER_LEASE_SECONDS)

    def worker_stopped(self, owner):
        self.db.execute("UPDATE automation_leases SET owner=?,expires_at=?,heartbeat_at=? WHERE resource=? AND owner=?",
            ('stopped:'+owner,utc_now_iso(),utc_now_iso(),'worker:'+owner,owner))

    def worker_health(self):
        """Read-only evidence; saved RUNNING intent alone is never HEALTHY."""
        try:
            state=self.state() or {}
            rows=self.db.fetch_all("SELECT * FROM automation_leases WHERE resource LIKE 'worker:%'")
        except Exception:
            return {'status':'UNKNOWN','intent':'UNKNOWN','heartbeat_at':None,'reason':'RUNTIME_EVIDENCE_UNAVAILABLE'}
        now=datetime.now(timezone.utc); stale=[]; stopped=[]
        for row in rows:
            if row['owner'].startswith('stopped:'):
                stopped.append(row);continue
            try:
                stamp=datetime.strptime(row['heartbeat_at'],'%Y-%m-%d %H:%M:%S UTC').replace(tzinfo=timezone.utc)
                age=(now-stamp).total_seconds()
                if (row['owner']==row['resource'][7:] and 0<=age<=max(2,3*WORKER_HEARTBEAT_SECONDS)
                        and row['expires_at']>utc_now_iso()):
                    return {'status':'HEALTHY','heartbeat_at':row['heartbeat_at'],'intent':state.get('mode','UNKNOWN')}
            except (ValueError,TypeError):pass
            stale.append(row)
        status='STALE' if stale else 'STOPPED' if stopped or state.get('mode')=='STOPPED' else 'UNKNOWN'
        return {'status':status,'intent':state.get('mode','UNKNOWN'),'heartbeat_at':None}

    def job_owned(self, job_id, owner):
        return bool(self.db.fetch_one("SELECT 1 FROM workflow_jobs j JOIN automation_leases l ON l.resource='job:'||j.job_id JOIN automation_runtime r ON r.id=1 WHERE j.job_id=? AND j.status='RUNNING' AND l.owner=? AND l.expires_at>? AND r.mode='RUNNING'",
            (job_id,owner,utc_now_iso())))

    def acquire(self, resource, owner, seconds=30):
        with self.db.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute("SELECT owner,expires_at FROM automation_leases WHERE resource=?", (resource,)).fetchone()
            if row and row["owner"] != owner and row["expires_at"] > utc_now_iso():
                return False
            conn.execute("INSERT INTO automation_leases VALUES (?,?,?,?) ON CONFLICT(resource) DO UPDATE SET owner=excluded.owner,expires_at=excluded.expires_at,heartbeat_at=excluded.heartbeat_at", (resource,owner,deadline(seconds),utc_now_iso()))
            return True

    def renew(self, resource, owner, seconds=30):
        return bool(self.db.execute("UPDATE automation_leases SET expires_at=?,heartbeat_at=? WHERE resource=? AND owner=? AND expires_at>?", (deadline(seconds),utc_now_iso(),resource,owner,utc_now_iso())))

    def release(self, resource, owner):
        self.db.execute("DELETE FROM automation_leases WHERE resource=? AND owner=?", (resource,owner))

    def claim_job(self, job_id, owner, seconds=120):
        resource = "job:"+job_id
        with self.db.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            control = conn.execute("SELECT mode FROM automation_runtime WHERE id=1").fetchone()
            if control and control[0] != "RUNNING":
                return None
            job = conn.execute("SELECT * FROM workflow_jobs WHERE job_id=?", (job_id,)).fetchone()
            if not job or job["status"] != "PENDING":
                return None
            if job["attempts"] >= job["max_attempts"]:
                conn.execute("UPDATE workflow_jobs SET status='FAILED',error='Retry limit reached',updated_at=? WHERE job_id=?", (utc_now_iso(),job_id))
                return None
            lease = conn.execute("SELECT expires_at FROM automation_leases WHERE resource=?", (resource,)).fetchone()
            if lease and lease[0] > utc_now_iso():
                return None
            conn.execute("INSERT INTO automation_leases VALUES (?,?,?,?) ON CONFLICT(resource) DO UPDATE SET owner=excluded.owner,expires_at=excluded.expires_at,heartbeat_at=excluded.heartbeat_at", (resource,owner,deadline(seconds),utc_now_iso()))
            conn.execute("UPDATE workflow_jobs SET status='RUNNING',attempts=attempts+1,started_at=?,updated_at=? WHERE job_id=?", (utc_now_iso(),utc_now_iso(),job_id))
            return dict(conn.execute("SELECT * FROM workflow_jobs WHERE job_id=?", (job_id,)).fetchone())

    def finish_job(self, job_id, owner, status, result=None, error="", cooperative=False):
        resource = "job:"+job_id
        with self.db.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            owned = conn.execute("SELECT 1 FROM automation_leases WHERE resource=? AND owner=? AND expires_at>?", (resource,owner,utc_now_iso())).fetchone()
            if not owned:
                return False
            changed = conn.execute("UPDATE workflow_jobs SET status=?,result_json=COALESCE(?,result_json),error=?,attempts=MAX(0,attempts-?),updated_at=?,finished_at=? WHERE job_id=? AND status='RUNNING'",
                                   (status,json.dumps(result,ensure_ascii=False) if result is not None else None,error,int(cooperative),utc_now_iso(),utc_now_iso() if status not in {'PENDING','PAUSED'} else None,job_id)).rowcount
            conn.execute("DELETE FROM automation_leases WHERE resource=? AND owner=?", (resource,owner))
            return bool(changed)

    def checkpoint_job(self, job_id, owner, result):
        return bool(self.db.execute("UPDATE workflow_jobs SET result_json=?,updated_at=? WHERE job_id=? AND status='RUNNING' AND EXISTS (SELECT 1 FROM automation_leases WHERE resource=? AND owner=? AND expires_at>?)",
                                    (json.dumps(result,ensure_ascii=False),utc_now_iso(),job_id,'job:'+job_id,owner,utc_now_iso())))

    def recover(self):
        with self.db.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            rows = conn.execute("SELECT j.* FROM workflow_jobs j LEFT JOIN automation_leases l ON l.resource='job:'||j.job_id WHERE j.status IN ('RUNNING','QUEUED','NEEDS_RECONCILIATION') AND (l.resource IS NULL OR l.expires_at<=?)", (utc_now_iso(),)).fetchall()
            changed=0
            for row in rows:
                external=self.external_outcome(conn,row)
                if row['status']=='NEEDS_RECONCILIATION' and external!='COMPLETED':continue
                status = external or ("PENDING" if row["attempts"] < row["max_attempts"] else "FAILED")
                if not external and not self.checkpoint_valid(row):status='NOT_VERIFIED'
                reason='EXTERNAL_WRITE_REQUIRES_VERIFIED_RECEIPT' if status=='NEEDS_RECONCILIATION' else 'Phục hồi sau restart: RECOVERED_FROM_CHECKPOINT' if status=='PENDING' else 'RECEIPT_CONFIRMED' if status=='COMPLETED' else 'CRASH_RETRY_LIMIT_REACHED'
                if status=='NOT_VERIFIED':reason='INVALID_RECOVERY_CHECKPOINT'
                conn.execute("UPDATE workflow_jobs SET status=?,error=?,updated_at=?,finished_at=CASE WHEN ? IN ('COMPLETED','FAILED') THEN ? ELSE finished_at END WHERE job_id=?",
                    (status,'' if status=='COMPLETED' else reason,utc_now_iso(),status,utc_now_iso(),row["job_id"]))
                conn.execute("DELETE FROM automation_leases WHERE resource=?", ('job:'+row["job_id"],))
                changed+=1
            return changed

    @staticmethod
    def checkpoint_valid(job):
        try:return isinstance(json.loads(job['input_json'] or '{}'),dict) and isinstance(json.loads(job['result_json'] or '{}'),dict)
        except (ValueError,TypeError):return False

    @staticmethod
    def external_outcome(conn, job):
        try:
            data=json.loads(job['input_json'] or '{}'); result=json.loads(job['result_json'] or '{}')
            marker=result.get('external_write') or {}
        except (ValueError,TypeError,AttributeError):
            data={};marker={}
        if job['job_type'] not in EXTERNAL_WRITE_JOBS and not data.get('external_write') and not marker:return None
        if isinstance(marker,dict) and marker.get('kind')=='WORDPRESS_DRAFT' and marker.get('delivery_key') and type(marker.get('draft_id')) is int:
            row=conn.execute("SELECT status,remote_id FROM agent_wp_deliveries WHERE delivery_key=? AND draft_id=?",
                (marker['delivery_key'],marker['draft_id'])).fetchone()
            if row and row['status']=='DELIVERED' and type(row['remote_id']) is int and row['remote_id']>0:return 'COMPLETED'
        return 'NEEDS_RECONCILIATION'

    def emergency_stop(self):
        """Fence new work immediately; in-flight network I/O cannot be undone."""
        with self.db.connect() as conn:
            conn.execute('BEGIN IMMEDIATE')
            now=utc_now_iso()
            conn.execute("INSERT INTO automation_runtime VALUES (1,'STOPPED',0,?) ON CONFLICT(id) DO UPDATE SET mode='STOPPED',scheduler_enabled=0,updated_at=excluded.updated_at",(now,))
            conn.execute("INSERT OR REPLACE INTO automation_leases VALUES ('emergency-stop','USER_CONTROL','9999-12-31 23:59:59 UTC',?)",(now,))
            rows=conn.execute("SELECT * FROM workflow_jobs WHERE status IN ('PENDING','QUEUED','PAUSED','RUNNING')").fetchall()
            for row in rows:
                state=(self.external_outcome(conn,row) or 'CANCELLED') if row['status']=='RUNNING' else 'CANCELLED'
                conn.execute("UPDATE workflow_jobs SET status=?,error='EMERGENCY_STOP',updated_at=? WHERE job_id=?",(state,now,row['job_id']))
                conn.execute("DELETE FROM automation_leases WHERE resource=?",('job:'+row['job_id'],))
            return len(rows)

    def schedules(self, defaults, *, persist=True):
        with self.db.connect() as conn:
            if persist:
                for item in defaults:
                    conn.execute("INSERT INTO automation_schedules VALUES (?,?,?,?,?,?) ON CONFLICT(name) DO NOTHING", tuple(item[k] for k in ('name','job_type','interval_hours','priority','enabled','description')))
            rows=[dict(row) for row in conn.execute("SELECT * FROM automation_schedules ORDER BY priority,name")]
            if not persist:
                names={r['name'] for r in rows};rows.extend(dict(x) for x in defaults if x['name'] not in names)
            return rows


def restore_automation(db, worker=None, scheduler=None):
    """Safe on every Streamlit rerun: no persisted intent means no startup."""
    if RuntimeStore(db).emergency_active():return False
    state = RuntimeStore(db).state()
    if not state or state["mode"] == "STOPPED":
        return False
    if worker is None:
        from core.orchestrator import orchestrator as worker
    if worker.db.db_path.resolve() != db.db_path.resolve():
        raise RuntimeError("Automation worker database mismatch")
    if state["mode"] == "PAUSED":
        worker._pause_event.clear()
    else:
        worker._pause_event.set()
    worker.start_worker(restore_only=True)
    if state["scheduler_enabled"]:
        if scheduler is None:
            from core.scheduler import scheduler
        scheduler.start_background_scheduler()
    return True
