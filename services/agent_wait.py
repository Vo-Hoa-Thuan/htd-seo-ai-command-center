"""Persist bounded admission waits before Agent inference; never retry generation.

An occupied local model is a queue condition, not a credential failure. All
transitions are fenced to the exact pending/owned job and the uncancelled request.
"""
import json
from datetime import datetime

from core.automation_runtime import deadline
from core.db import utc_now_iso

WAIT_STATUS = 'WAITING_FOR_OLLAMA'
WAIT_SECONDS = 1800
CHECK_SECONDS = 5
MESSAGE = 'Ollama đang xử lý tác vụ khác. Yêu cầu được giữ trong hàng chờ và sẽ tự tiếp tục khi có lượt.'


def _failure(conn, row, job_id, code, now, owner, wait=None):
    result = {'status': 'NOT_VERIFIED', 'reason': code}
    if wait: result['ollama_wait'] = wait
    conn.execute("UPDATE agent_requests SET status='NOT_VERIFIED',error=?,updated_at=? WHERE request_id=?", (code, now, row['request_id']))
    if owner is None:
        conn.execute("UPDATE workflow_jobs SET status='NOT_VERIFIED',result_json=?,error=?,finished_at=?,updated_at=? WHERE job_id=? AND status='PENDING'", (json.dumps(result), code, now, now, job_id))
    return result


def admission(db, job_id, *, owner=None, force=False):
    """None means ready. A WAITING result means no inference was attempted."""
    now = utc_now_iso()
    with db.connect() as conn:
        conn.execute('BEGIN IMMEDIATE')
        job = conn.execute("SELECT * FROM workflow_jobs WHERE job_id=? AND job_type='agent_analyze'", (job_id,)).fetchone()
        if not job: return {'status': 'BLOCKED', 'reason': 'AGENT_JOB_NOT_OWNED'}
        if owner is None:
            if job['status'] != 'PENDING': return {'status': 'BLOCKED', 'reason': 'AGENT_JOB_NOT_PENDING'}
        elif job['status'] != 'RUNNING' or not conn.execute("SELECT 1 FROM automation_leases WHERE resource=? AND owner=? AND expires_at>?", ('job:' + job_id, owner, now)).fetchone():
            return {'status': 'BLOCKED', 'reason': 'AGENT_JOB_NOT_OWNED'}
        row = conn.execute('SELECT * FROM agent_requests WHERE analysis_job_id=?', (job_id,)).fetchone()
        if not row or row['status'] not in ('QUEUED', 'ANALYZING', WAIT_STATUS):
            return {'status': 'BLOCKED', 'reason': 'AGENT_ANALYSIS_NOT_AUTHORIZED'}
        try:
            data = json.loads(job['input_json'])
            if not isinstance(data, dict) or data.get('request_id') != row['request_id']: raise ValueError()
            result = json.loads(job['result_json'] or '{}')
            if not isinstance(result, dict): raise ValueError()
            previous = result.get('ollama_wait', {})
            if not isinstance(previous, dict): raise ValueError()
            if previous:
                dates = [datetime.strptime(previous[k], '%Y-%m-%d %H:%M:%S UTC') for k in ('started_at', 'deadline', 'next_check_at')]
                if not 0 < (dates[1] - dates[0]).total_seconds() <= WAIT_SECONDS: raise ValueError()
        except (ValueError, TypeError, KeyError):
            return _failure(conn, row, job_id, 'INVALID_AGENT_WAIT_CHECKPOINT', now, owner)
        if previous and previous['deadline'] <= now:
            return _failure(conn, row, job_id, 'OLLAMA_WAIT_TIMEOUT', now, owner, previous)
        lease = conn.execute("SELECT expires_at FROM automation_leases WHERE resource='ollama-local-inference' AND expires_at>?", (now,)).fetchone()
        cooldown = previous and previous['next_check_at'] > now
        if not force and not lease and not cooldown:
            return None
        wait = previous or {'started_at': now, 'deadline': deadline(WAIT_SECONDS), 'next_check_at': deadline(CHECK_SECONDS)}
        if cooldown and not force:
            return {'status': 'WAITING', 'reason': 'OLLAMA_BUSY', 'ollama_wait': wait}
        wait = dict(wait, next_check_at=deadline(CHECK_SECONDS), lease_expires_at=lease['expires_at'] if lease else '')
        result.update(status='WAITING', reason='OLLAMA_BUSY', message=MESSAGE, ollama_wait=wait)
        conn.execute("UPDATE agent_requests SET status=?,error='',updated_at=? WHERE request_id=?", (WAIT_STATUS, now, row['request_id']))
        conn.execute('UPDATE workflow_jobs SET result_json=?,updated_at=? WHERE job_id=?', (json.dumps(result, ensure_ascii=False), now, job_id))
        return result


def retry_busy(db, request_id):
    """Recover only a proven pre-inference BUSY failure, never an uncertain call."""
    now = utc_now_iso()
    with db.connect() as conn:
        conn.execute('BEGIN IMMEDIATE')
        row = conn.execute('SELECT * FROM agent_requests WHERE request_id=?', (request_id,)).fetchone()
        if not row: raise ValueError('AGENT_REQUEST_NOT_FOUND')
        job = conn.execute('SELECT * FROM workflow_jobs WHERE job_id=?', (row['analysis_job_id'],)).fetchone()
        if row['status'] in ('QUEUED', WAIT_STATUS) and job and job['status'] in ('PENDING', 'PAUSED'):
            return row['analysis_job_id']
        if not job or job['job_type'] != 'agent_analyze' or job['status'] != 'NOT_VERIFIED' or row['status'] != 'NOT_VERIFIED' or row['error'] != 'OLLAMA_BUSY' or row['plan_hash']:
            raise ValueError('AGENT_BUSY_RETRY_NOT_SAFE')
        if conn.execute('SELECT 1 FROM token_usage_log WHERE job_id=?', (job['job_id'],)).fetchone() or conn.execute('SELECT 1 FROM agent_steps WHERE request_id=?', (request_id,)).fetchone():
            raise ValueError('AGENT_BUSY_RETRY_NOT_SAFE')
        wait = {'started_at': now, 'deadline': deadline(WAIT_SECONDS), 'next_check_at': now}
        result = {'status': 'WAITING', 'reason': 'OLLAMA_BUSY', 'message': MESSAGE, 'ollama_wait': wait}
        conn.execute("UPDATE workflow_jobs SET status='PENDING',attempts=0,error='',result_json=?,started_at=NULL,finished_at=NULL,updated_at=? WHERE job_id=?", (json.dumps(result, ensure_ascii=False), now, job['job_id']))
        conn.execute("UPDATE agent_requests SET status=?,error='',updated_at=? WHERE request_id=?", (WAIT_STATUS, now, request_id))
        conn.execute("INSERT INTO audit_logs (actor,action_type,entity_type,entity_id,details_json,status,created_at) VALUES ('system','RECOVER_PRE_INFERENCE_BUSY','agent',?,?,'SUCCESS',?)", (request_id, json.dumps({'job_id': job['job_id'], 'generation_retried': False}), now))
        return job['job_id']
