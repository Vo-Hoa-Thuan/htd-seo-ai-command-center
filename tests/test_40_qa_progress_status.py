"""Saved drafts waiting for review are not a failed planning step."""
import json
from unittest.mock import patch

from core.automation_runtime import RuntimeStore
from core.db import utc_now_iso
from services.workflow_status import workflow_snapshot
from ui.workflow_visuals import build_workflow_board
from tests.test_36_workflow_progress import db
from tests.test_23_scheduler_restart import worker


def job_with_drafts(db):
    job=worker(db).submit_job('content_optimization_proposals')
    task=db.execute("INSERT INTO seo_tasks (phase_week,task_title,task_type,recommended_action) VALUES ('Test','Pending review','CONTENT_OPTIMIZATION','UPDATE')")
    db.execute("UPDATE workflow_jobs SET status='NOT_VERIFIED',result_json=? WHERE job_id=?",
               (json.dumps({'planning':{'status':'SUCCESS','items':25},'not_verified':2}),job))
    for i,reason in enumerate(('HTTP_413','BUDGET_EXCEEDED')):
        report={'overall_status':'PENDING','can_deploy_or_approve':False,
                'independent_review':{'status':'NOT_VERIFIED','reason':reason}}
        draft=db.execute("INSERT INTO article_drafts (primary_keyword,html_content,qa_report_json,recommended_action,seo_title,meta_description,slug,wp_category,search_intent) VALUES (?,?,?,'UPDATE','Test title','Test description','test','test','Informational')",
                         ('keyword '+str(i),'<article>Saved draft</article>',json.dumps(report)))
        db.execute("INSERT INTO content_optimization_runs (run_key,stt,target_url,input_hash,job_id,status,draft_id,task_id,created_at,updated_at) VALUES (?,1,'https://htd.net.vn/test/',?,?,'QA_PENDING',?,?,?,?)",
                   ('run-'+str(i),'hash-'+str(i),job,draft,task,utc_now_iso(),utc_now_iso()))
    return job


def test_completed_plan_with_saved_drafts_explains_actual_qa_blockers(db):
    job_with_drafts(db)
    with patch('requests.sessions.Session.request',side_effect=AssertionError('No APIs on refresh')):
        view=workflow_snapshot(db);html=build_workflow_board(view)
    assert view['qa_waiting']['drafts_saved']==2
    assert {r['reason'] for r in view['qa_waiting']['items']}=={'HTTP_413','BUDGET_EXCEEDED'}
    assert 'Đã lưu 2 bản thảo' in view['headline']
    assert 'Bản thảo đang chờ QA' in html and 'Chưa nhận được kế hoạch hợp lệ' not in html
    assert view['approval_count']==0
    assert not db.fetch_all('SELECT * FROM independent_reviews')


def test_status_read_preserves_drafts_usage_and_approval_gates(db):
    job_with_drafts(db)
    tables=('article_drafts','content_optimization_runs','approval_queue','token_usage_log','qa_evaluations')
    before={t:db.fetch_all('SELECT * FROM '+t) for t in tables}
    for _ in range(2):workflow_snapshot(db)
    assert before=={t:db.fetch_all('SELECT * FROM '+t) for t in tables}


def test_old_job_qa_failures_do_not_describe_a_new_plan_or_job(db):
    job_with_drafts(db)
    job=worker(db).submit_job('content_optimization_proposals')
    db.execute("UPDATE workflow_jobs SET status='NOT_VERIFIED',result_json=? WHERE job_id=?",(json.dumps({'reason':'AI_OUTPUT_NOT_VERIFIED'}),job))
    view=workflow_snapshot(db)
    assert not view['qa_waiting']
    assert 'Bản thảo đang chờ QA' not in build_workflow_board(view)


def test_paused_runtime_remains_paused_with_pending_review(db):
    job_with_drafts(db);RuntimeStore(db).set_state('PAUSED')
    html=build_workflow_board(workflow_snapshot(db))
    assert 'Đang tạm dừng' in html
    assert 'Bản thảo đang chờ QA' not in html


def test_real_running_or_stale_worker_is_not_masked_by_pending_first_draft(db):
    job=job_with_drafts(db)
    db.execute("UPDATE workflow_jobs SET status='RUNNING',result_json=? WHERE job_id=?",(json.dumps({'live_progress':{'stage':'CONTENT_WRITING','message':'Writing next draft'}}),job))
    RuntimeStore(db).acquire('job:'+job,'writer',120)
    html=build_workflow_board(workflow_snapshot(db))
    assert 'AI đang viết bài' in html and 'Bản thảo đang chờ QA' not in html
    db.execute("UPDATE automation_leases SET expires_at='2000-01-01 00:00:00 UTC'")
    assert 'Đang chờ xác nhận worker' in build_workflow_board(workflow_snapshot(db))
