"""Finite, persisted waits for approved content steps; no provider calls here."""
import json
from datetime import datetime, timedelta

from core.db import utc_now_iso
from services.agent_contracts import inventory

FORMAT = '%Y-%m-%d %H:%M:%S UTC'


def admission(db, job_id):
    row = db.fetch_one('SELECT status,result_json FROM workflow_jobs WHERE job_id=?', (job_id,))
    if not row or row['status'] != 'PENDING': return False
    try:
        wait = json.loads(row['result_json'] or '{}').get('content_wait')
        if not wait: return True
        start, until, deadline = (datetime.strptime(wait[k], FORMAT) for k in ('started_at', 'resume_after', 'deadline'))
        if not start < deadline <= start + timedelta(days=60) or not start <= until <= deadline: raise ValueError()
        now = datetime.strptime(utc_now_iso(), FORMAT)
        if now >= deadline:
            code = 'AGENT_CONTENT_WAIT_EXPIRED'
        elif now < until:
            return False
        else:
            return True
    except (ValueError, TypeError, KeyError, AttributeError):
        code = 'AGENT_INVALID_CONTENT_WAIT'
    db.execute("UPDATE workflow_jobs SET status='NOT_VERIFIED',error=?,updated_at=? WHERE job_id=? AND status='PENDING'", (code, utc_now_iso(), job_id))
    return False


def wait_for_due(db, ids, context, job_id):
    rows = [db.fetch_one('SELECT stt,primary_keyword FROM content_master WHERE stt=?', (i,)) for i in ids]
    if any(r is None for r in rows): return None
    topics, capacity = inventory(db, rows)
    expected = {r['stt']: r for r in context['topics']}
    if any(any(r.get(k) != expected.get(r['stt'], {}).get(k) for k in ('primary_keyword', 'action', 'target_url')) for r in topics): return None
    if any(r['state'] not in ('READY', 'SCHEDULED_LATER', 'DAILY_LIMIT') for r in topics): return None
    if all(r['state'] == 'READY' for r in topics) and len(ids) <= capacity: return None
    now = datetime.strptime(utc_now_iso(), FORMAT)
    wake = now
    for topic in topics:
        if topic['state'] == 'SCHEDULED_LATER': wake = max(wake, datetime.strptime(topic['due_date'], '%Y-%m-%d'))
    if len(ids) > capacity or any(r['state'] == 'DAILY_LIMIT' for r in topics):
        wake = max(wake, datetime.combine(now.date() + timedelta(days=1), datetime.min.time()))
    row = db.fetch_one('SELECT result_json FROM workflow_jobs WHERE job_id=?', (job_id,)) or {}
    old = json.loads(row.get('result_json') or '{}').get('content_wait')
    wait = old or {'started_at': now.strftime(FORMAT), 'deadline': (now + timedelta(days=60)).strftime(FORMAT)}
    if wake.strftime(FORMAT) >= wait['deadline']:
        return {'status': 'NOT_VERIFIED', 'reason': 'AGENT_CONTENT_WAIT_EXPIRED'}
    wait = dict(wait, resume_after=wake.strftime(FORMAT), topics=ids)
    return {'status': 'WAITING', 'reason': 'WAITING_FOR_CONTENT_SCHEDULE_OR_DAILY_CAP',
            'message': 'Plan đã được duyệt; chờ đúng lịch/hạn mức rồi tự tiếp tục, không cần gửi lại yêu cầu.',
            'content_wait': wait}
