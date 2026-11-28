"""Resume saved draft QA only. Never creates a new draft or writes WordPress."""
import hashlib
import json

from core.config import settings
from core.db import utc_now_iso
from services.groq_free_review import PROTOCOL,resume_enabled


def eligible(db):
    if (not settings.groq_free_review_mode or settings.qa_reviewer_provider!='groq'
            or not settings.groq_api_key or not settings.qa_independent_review_enabled):return []
    rows=db.fetch_all("SELECT r.*,d.html_content,d.primary_keyword,d.search_intent,d.recommended_action,d.wp_post_id,d.stt AS draft_stt,d.qa_report_json FROM content_optimization_runs r JOIN article_drafts d ON d.id=r.draft_id WHERE r.status='QA_PENDING' AND NOT EXISTS (SELECT 1 FROM approval_queue q WHERE q.draft_id=d.id AND q.status IN ('APPROVED','DELIVERED','LOCAL_APPROVED')) ORDER BY r.updated_at,r.run_key")
    output=[]
    blocked={'HTTP_400','HTTP_401','HTTP_403','HTTP_404','HTTP_413','HTTP_422','REVIEW_REFUSED',
             'QA14_RETRY_LIMIT','QA14_QUOTA_RETRY_LIMIT','QA14_RECOVERY_EXPIRED',
             'QA14_SINGLE_SCOPE_TOO_LARGE','QA14_TOO_MANY_PARTS','QA14_TOKENIZER_UNAVAILABLE','QA14_TOKENIZER_UNSUPPORTED_MODEL'}
    for row in rows:
        try:review=json.loads(row['qa_report_json'] or '{}').get('independent_review') or {}
        except (ValueError,TypeError,AttributeError):review={}
        if review.get('protocol')==PROTOCOL:
            if review.get('reason') in blocked or review.get('terminal') is True:
                from services.independent_reviewer import IndependentReviewer
                current_key,_=IndependentReviewer(db).prepare(row['html_content'],row['primary_keyword'],review.get('review_context'))
                if current_key==review.get('review_key'):continue
            if review.get('next_retry_at','')>utc_now_iso():continue
        output.append(row)
    return output


def due(db):
    if not resume_enabled(db) or not eligible(db):return False
    lease=db.fetch_one("SELECT expires_at FROM automation_leases WHERE resource='groq-free-review-rate'")
    return not lease or lease['expires_at']<=utc_now_iso()


def run(db,job_id,pipeline=None):
    from services.qa_pipeline import Advanced15LayerQAPipeline
    from services.content_optimization import DailyContentOptimization
    from core.approvals import validate_qa
    rows=eligible(db)
    if not rows:return {'status':'SKIPPED','reason':'NO_PENDING_REVIEW'}
    row=rows[0];draft_id=row['draft_id'];original_hash=hashlib.sha256(row['html_content'].encode()).hexdigest()
    if pipeline is None:
        from services.autonomous_seo import RepairingQA
        from services.content_generator import ContentGeneratorService
        qa=RepairingQA(db,ContentGeneratorService(db))
    else:qa=pipeline
    qa.reviewer.job_id='optimization:'+row['run_key']
    report=qa.evaluate_15_layers(html_content=row['html_content'],primary_keyword=row['primary_keyword'],
        target_url=row['target_url'],search_intent=row['search_intent'],stt=row['draft_stt'],draft_id=draft_id,
        wp_theme_renders_h1=False,is_post_deployment=False,rec_action=row['recommended_action'],live_post_id=row['wp_post_id'],force_refresh=True)
    current=db.fetch_one('SELECT * FROM article_drafts WHERE id=?',(draft_id,))
    evaluated_hash=getattr(report,'content_hash',original_hash)
    if not current or hashlib.sha256(current['html_content'].encode()).hexdigest()!=evaluated_hash:
        return {'status':'NOT_VERIFIED','reason':'DRAFT_CHANGED_DURING_REVIEW'}
    checkpoint=DailyContentOptimization(db,None,None)
    if report.can_deploy_or_approve:
        validate_qa(current,db)
        with db.connect() as conn:
            conn.execute('BEGIN IMMEDIATE')
            locked=conn.execute('SELECT html_content FROM article_drafts WHERE id=?',(draft_id,)).fetchone()
            if not locked or hashlib.sha256(locked['html_content'].encode()).hexdigest()!=evaluated_hash:
                return {'status':'NOT_VERIFIED','reason':'DRAFT_CHANGED_DURING_REVIEW'}
            if not conn.execute("SELECT 1 FROM approval_queue WHERE draft_id=? AND status IN ('PENDING','APPROVED','DELIVERED','LOCAL_APPROVED')",(draft_id,)).fetchone():
                conn.execute("INSERT INTO approval_queue (draft_id,job_id,status,requested_by,notes,created_at) VALUES (?,?,'PENDING','qa_review_recovery','All required QA passed; human approval required',?)",(draft_id,row['job_id'],utc_now_iso()))
        checkpoint._checkpoint(row,'APPROVAL_PENDING','HUMAN_APPROVAL',draft_id)
    elif report.overall_status=='PENDING':
        review=json.loads(current['qa_report_json'] or '{}').get('independent_review') or {}
        checkpoint._checkpoint(row,'QA_PENDING','NOT_VERIFIED',draft_id,review.get('reason','QA_NOT_VERIFIED'))
    else:checkpoint._checkpoint(row,'QA_FAILED','QA_REJECTED',draft_id)
    # Reconcile only the original finished parent; never overwrite an active job.
    parent=db.fetch_one('SELECT * FROM workflow_jobs WHERE job_id=?',(row['job_id'],))
    if parent and parent['status'] not in ('RUNNING','PENDING','QUEUED','PAUSED'):
        records=db.fetch_all('SELECT status FROM content_optimization_runs WHERE job_id=?',(row['job_id'],))
        approved=sum(r['status']=='APPROVAL_PENDING' for r in records)
        pending=sum(r['status']=='QA_PENDING' for r in records)
        state='PARTIAL' if approved and pending else 'APPROVAL_PENDING' if approved and all(r['status']=='APPROVAL_PENDING' for r in records) else 'NOT_VERIFIED' if pending else 'FAILED'
        data=json.loads(parent['result_json'] or '{}');data.update(proposals_created=approved,not_verified=pending,status=state,
            human_approval_gate='WAITING_HUMAN_APPROVAL' if approved else 'NO_DEPLOYMENT')
        db.execute("UPDATE workflow_jobs SET status=?,result_json=?,updated_at=? WHERE job_id=? AND status NOT IN ('RUNNING','PENDING','QUEUED','PAUSED')",(state,json.dumps(data,ensure_ascii=False),utc_now_iso(),row['job_id']))
    state='SUCCESS' if report.can_deploy_or_approve else 'NOT_VERIFIED' if report.overall_status=='PENDING' else 'FAILED'
    return {'status':state,'draft_id':draft_id,'qa_status':report.overall_status,'review_only':True,'wordpress_writes':0}
