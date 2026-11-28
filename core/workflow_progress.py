"""Bounded progress checkpoints; only the worker holding a job lease may write."""
from contextlib import contextmanager
from contextvars import ContextVar
import json
import logging
from urllib.parse import urlsplit,urlunsplit
from core.db import utc_now_iso
from core.logging_utils import SecretRedactingFilter

_context=ContextVar('workflow_progress',default=None)


def safe_text(value,limit=1200):
    record=logging.LogRecord('progress',logging.INFO,'',0,str(value or ''),(),None)
    SecretRedactingFilter().filter(record)
    return record.getMessage()[:limit]


def safe_url(value):
    try:
        parts=urlsplit(str(value or ''))
        if parts.scheme not in ('https','http') or not parts.hostname:return ''
        return safe_text(urlunsplit((parts.scheme,parts.hostname,parts.path,'','')))
    except ValueError:return ''


@contextmanager
def progress_context(db,job_id,owner):
    token=_context.set((db,job_id,owner))
    try:yield
    finally:_context.reset(token)


def emit_progress(stage,message,*,target='',completed=None,total=None):
    context=_context.get()
    if not context:return False
    db,job_id,owner=context
    event={'stage':safe_text(stage,80),'message':safe_text(message),'target':safe_url(target),'at':utc_now_iso()}
    if type(completed) is int and type(total) is int and 0<=completed<=total and total>0:
        event.update(completed=completed,total=total)
    try:
        with db.connect() as conn:
            conn.execute('BEGIN IMMEDIATE')
            row=conn.execute("SELECT result_json FROM workflow_jobs WHERE job_id=? AND status='RUNNING' AND EXISTS (SELECT 1 FROM automation_leases WHERE resource=? AND owner=? AND expires_at>?)",(job_id,'job:'+job_id,owner,utc_now_iso())).fetchone()
            if not row:return False
            try:result=json.loads(row['result_json'] or '{}')
            except (ValueError,TypeError):result={}
            if not isinstance(result,dict):result={}
            events=result.get('progress_events',[])
            if not isinstance(events,list):events=[]
            result.update(live_progress=event,progress_events=(events+[event])[-30:])
            conn.execute('UPDATE workflow_jobs SET result_json=?,updated_at=? WHERE job_id=?',(json.dumps(result,ensure_ascii=False),utc_now_iso(),job_id))
        return True
    except Exception:
        # A progress display must not change execution, retry or QA decisions.
        return False
