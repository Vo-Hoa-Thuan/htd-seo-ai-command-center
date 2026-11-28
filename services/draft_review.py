"""Explicit full-QA jobs for a saved draft, including bounded Groq Free resume."""
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json

from core.approvals import payload_hash
from core.automation_runtime import RuntimeStore
from core.db import utc_now_iso
from services.agent_draft_delivery import validate_full_qa


def input_hash(draft):
    return sha256(json.dumps([payload_hash(draft), draft.get('target_existing_url'), bool(draft.get('wp_theme_renders_h1'))]).encode()).hexdigest()


def request_review(db, draft_id, worker):
    if RuntimeStore(db).emergency_active():
        raise PermissionError('Đang dừng khẩn cấp; cần xác nhận Tiếp tục trước khi QA.')
    draft = db.fetch_one('SELECT * FROM article_drafts WHERE id=?', (draft_id,))
    if not draft or draft['recommended_action'] not in ('NEW', 'UPDATE'):
        raise ValueError('Cần bản thảo NEW/UPDATE có đủ bằng chứng; HOLD/MERGE phải được xử lý trước.')
    if worker.db.db_path.resolve() != db.db_path.resolve():
        raise ValueError('Worker đang gắn database khác.')
    inputs = {'draft_id': draft_id, 'input_hash': input_hash(draft),
              'deadline_at': (datetime.now(timezone.utc) + timedelta(hours=24)).strftime('%Y-%m-%d %H:%M:%S UTC')}
    if (RuntimeStore(db).state() or {}).get('mode') != 'RUNNING':
        RuntimeStore(db).set_state('RUNNING', False)
    with db.connect() as conn:
        conn.execute("UPDATE approval_queue SET status='INVALIDATED' WHERE draft_id=? AND status IN ('APPROVED','LOCAL_APPROVED')", (draft_id,))
        conn.execute("UPDATE article_drafts SET approval_status='DRAFT_PENDING_REVIEW' WHERE id=?", (draft_id,))
    job = worker.submit_job('manual_draft_review', inputs, priority=4, max_attempts=1,
                            deduplicate_key='manual-qa:' + str(draft_id) + ':' + inputs['input_hash'])
    worker.start_worker(restore_only=True)
    return job


def run_review(db, inputs, job_id, pipeline=None):
    if not isinstance(inputs.get('deadline_at'), str) or inputs['deadline_at'] <= utc_now_iso():
        return {'status': 'BLOCKED', 'reason': 'MANUAL_QA_DEADLINE_EXPIRED'}
    draft = db.fetch_one('SELECT * FROM article_drafts WHERE id=?', (inputs.get('draft_id'),))
    if not draft or input_hash(draft) != inputs.get('input_hash'):
        return {'status': 'BLOCKED', 'reason': 'DRAFT_CHANGED_REQUEST_QA_AGAIN'}
    if db.fetch_one("SELECT 1 FROM approval_queue WHERE draft_id=? AND status IN ('APPROVED','DELIVERED','LOCAL_APPROVED')", (draft['id'],)):
        return {'status': 'BLOCKED', 'reason': 'DRAFT_ALREADY_APPROVED'}
    if pipeline is None:
        from services.qa_pipeline import Advanced15LayerQAPipeline
        pipeline = Advanced15LayerQAPipeline(db)
    pipeline.reviewer.job_id = job_id
    report = pipeline.evaluate_15_layers(html_content=draft['html_content'], primary_keyword=draft['primary_keyword'],
        target_url=draft.get('target_existing_url') or 'https://htd.net.vn/' + draft['slug'].strip('/') + '/',
        search_intent=draft['search_intent'], stt=draft.get('stt'), draft_id=draft['id'],
        wp_theme_renders_h1=bool(draft.get('wp_theme_renders_h1')), rec_action=draft['recommended_action'],
        live_post_id=draft.get('wp_post_id'), is_post_deployment=False, force_refresh=True)
    current = db.fetch_one('SELECT * FROM article_drafts WHERE id=?', (draft['id'],))
    if not current or input_hash(current) != inputs['input_hash']:
        return {'status': 'BLOCKED', 'reason': 'DRAFT_CHANGED_DURING_QA'}
    if report.can_deploy_or_approve:
        validate_full_qa(db, current)
        with db.connect() as conn:
            conn.execute('BEGIN IMMEDIATE')
            locked = dict(conn.execute('SELECT * FROM article_drafts WHERE id=?', (draft['id'],)).fetchone())
            if input_hash(locked) != inputs['input_hash']:
                return {'status': 'BLOCKED', 'reason': 'DRAFT_CHANGED_DURING_QA'}
            if not conn.execute("SELECT 1 FROM approval_queue WHERE draft_id=? AND status IN ('PENDING','APPROVED','DELIVERED','LOCAL_APPROVED')", (draft['id'],)).fetchone():
                conn.execute("INSERT INTO approval_queue (draft_id,job_id,status,requested_by,notes) VALUES (?,?,'PENDING','manual-full-qa','Full QA complete; human review required')", (draft['id'], job_id))
            conn.execute("UPDATE content_optimization_runs SET status='APPROVAL_PENDING',updated_at=? WHERE draft_id=? AND status='QA_PENDING'", (utc_now_iso(), draft['id']))
        return {'status': 'SUCCESS', 'draft_id': draft['id'], 'qa_status': report.overall_status, 'wordpress_writes': 0}
    review = (json.loads(current.get('qa_report_json') or '{}').get('independent_review') or {})
    if report.overall_status == 'PENDING' and review.get('retryable') is True and not review.get('terminal'):
        retry_at = max(review.get('next_retry_at') or '', (datetime.now(timezone.utc) + timedelta(seconds=65)).strftime('%Y-%m-%d %H:%M:%S UTC'))
        retry_at = min(retry_at, inputs['deadline_at'])
        return {'status': 'WAITING', 'draft_id': draft['id'], 'retry_at': retry_at,
                'reason': review.get('reason', 'QA_PENDING'), 'wordpress_writes': 0}
    return {'status': 'NOT_VERIFIED', 'draft_id': draft['id'], 'reason': review.get('reason') or report.overall_status, 'wordpress_writes': 0}
