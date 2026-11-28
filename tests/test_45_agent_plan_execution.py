"""Proposal selection, persisted executable Plan, chained work and human boundary."""
import json
from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock, patch

import pytest

from core.automation_runtime import RuntimeStore
from core.db import DatabaseManager, utc_now_iso
from services import seo_agent as agent
from services.agent_schedule import admission
from services.autonomous_planner import AutonomousPlanner
from services.autonomous_seo import run_cycle
from tests.test_31_autonomous_planning import db, llm
from tests.test_44_agent_contracts import configuration, ready
from tests.test_26_daily_optimization import Generator, qa
from tests.test_42_seo_agent import analyzed, plan, step, run_step, engine


def complete(db, rid, response):
    jid = agent.detail(db, rid)['analysis_job_id']
    assert RuntimeStore(db).claim_job(jid, 'mock-analysis')
    ai = MagicMock(); ai.generate_with_evidence.return_value = {'status': 'LOCAL_OLLAMA', 'text': json.dumps(response)}
    result = agent.analyze(db, rid, jid, ai)
    assert result['status'] == 'SUCCESS', result
    RuntimeStore(db).finish_job(jid, 'mock-analysis', 'COMPLETED', result)
    return result, ai


def proposal(db):
    p = plan(); p['options'].append({'label': 'Audit first', 'benefit': 'Check evidence', 'limitations': 'No writes'})
    p['questions'] = ['Bạn có muốn tôi kiểm tra trang hiện có?']
    rid = agent.request_analysis(db, 'Analyze camera SEO and propose methods')
    complete(db, rid, p)
    return rid, agent.detail(db, rid)['plan_hash']


def test_proposal_never_authorizes_tools_even_if_its_steps_are_valid(db):
    rid, key = proposal(db)
    with pytest.raises(ValueError, match='SELECT_OPTION'):
        agent.approve(db, rid, key)
    assert not db.fetch_all('SELECT * FROM agent_steps')


def test_selected_option_is_persisted_and_double_click_reuses_plan(db):
    rid, key = proposal(db)
    child = agent.request_execution_plan(db, rid, key, 1, 'Audit current pages first')
    assert agent.request_execution_plan(db, rid, key, 1, 'Audit current pages first') == child
    row = agent.detail(db, child); ctx = json.loads(row['context_json'])
    assert ctx['phase'] == 'EXECUTION_PLAN' and ctx['selected_option']['label'] == 'Audit first'
    assert ctx['proposal_id'] == rid and ctx['proposal_hash'] == key
    assert ctx['clarification'] == 'Audit current pages first'
    assert not row['approved_at'] and not db.fetch_all('SELECT * FROM agent_steps')


@pytest.mark.parametrize('index', [-1, 3, True, '0'])
def test_option_index_must_match_the_displayed_proposal(db, index):
    rid, key = proposal(db)
    with pytest.raises(ValueError, match='INVALID_OPTION'):
        agent.request_execution_plan(db, rid, key, index)


def test_changed_proposal_and_selected_method_are_not_silently_accepted(db):
    rid, key = proposal(db)
    with pytest.raises(ValueError, match='PLAN_CHANGED'):
        agent.request_execution_plan(db, rid, 'different', 0)
    db.execute("UPDATE agent_requests SET plan_json='{}' WHERE request_id=?", (rid,))
    with pytest.raises(ValueError, match='PLAN_CHANGED'):
        agent.request_execution_plan(db, rid, key, 0)


def test_plan_resolves_permission_questions_but_keeps_missing_target_choices(db):
    rid, key = proposal(db); child = agent.request_execution_plan(db, rid, key, 1)
    p = plan(); p['questions'] = ['Bạn có muốn tôi chấm điểm cơ hội?', 'Which target URL?']
    _, ai = complete(db, child, p)
    saved = agent.detail(db, child)
    assert saved['plan']['questions'] == ['Which target URL?']
    assert saved['plan']['options'][0]['label'] == 'Audit first'
    assert 'selected_option' in ai.generate_with_evidence.call_args.kwargs['user_prompt']
    with pytest.raises(ValueError, match='CLARIFICATION'):
        agent.approve(db, child, saved['plan_hash'])


def test_selected_plan_requires_its_own_human_consent_and_is_idempotent(db):
    rid, key = proposal(db); child = agent.request_execution_plan(db, rid, key, 0)
    result, _ = complete(db, child, plan())
    assert not db.fetch_all('SELECT * FROM agent_steps')
    with pytest.raises(ValueError, match='PLAN_CHANGED'): agent.approve(db, child, key)
    jobs = agent.approve(db, child, result['plan_hash'])
    assert agent.approve(db, child, result['plan_hash']) == jobs
    assert run_step(db, child)['status'] == 'COMPLETED'
    assert not db.fetch_all('SELECT * FROM human_wp_deliveries')


def test_old_proposal_can_be_selected_without_inheriting_old_execution(db):
    rid, _ = proposal(db); row = agent.detail(db, rid)
    ctx = json.loads(row['context_json']); ctx.pop('phase'); ctx['version'] = 'seo-agent-v2-contracts'
    key = agent.digest([ctx['version'], row['user_request'], ctx, row['plan']])
    db.execute('UPDATE agent_requests SET context_json=?,plan_hash=? WHERE request_id=?', (json.dumps(ctx), key, rid))
    child = agent.request_execution_plan(db, rid, key, 1)
    assert json.loads(agent.detail(db, child)['context_json'])['version'] == agent.VERSION
    assert not agent.detail(db, child)['approved_at']


def test_missing_optional_branch_does_not_prevent_independent_evidence_work(db):
    rid, key = analyzed(db, plan([step('inspect'), step('competitor_audit')]))
    agent.approve(db, rid, key)
    with patch('requests.sessions.Session.request', side_effect=AssertionError('No network')):
        assert run_step(db, rid, 1)['status'] == 'COMPLETED'
        assert run_step(db, rid, 2)['status'] == 'BLOCKED'
    assert agent.detail(db, rid)['status'] == 'PARTIAL'


def test_plan_schedule_write_qa_runs_without_second_prompt_or_second_consent(db):
    ready(db, offset=4)
    p = plan([step('plan_content', {'ids': [1]}), step('generate_content', {'ids': [1]}, [1])])
    rid, key = analyzed(db, p); jobs = agent.approve(db, rid, key)
    assert len(jobs) == 2 and not db.fetch_all('SELECT * FROM article_drafts')
    planner = AutonomousPlanner(db, llm())
    original_run = AutonomousPlanner.run
    with patch('services.autonomous_planner.AutonomousPlanner.run', side_effect=lambda job_id, **kw: original_run(planner, job_id, **kw)):
        assert run_step(db, rid, 1)['status'] == 'COMPLETED'
    gen, pipeline = Generator(db), qa()
    actual = run_cycle
    with patch('services.autonomous_seo.run_cycle', side_effect=lambda db, job_id, **kw: actual(db, job_id, planner=planner, generator=gen, qa=pipeline, **kw)), patch('requests.sessions.Session.request', side_effect=AssertionError('No network')):
        assert run_step(db, rid, 2)['status'] == 'APPROVAL_PENDING'
    assert gen.calls == 1 and db.fetch_one('SELECT status FROM approval_queue')['status'] == 'PENDING'
    assert pipeline.evaluate_15_layers.call_args.kwargs['is_post_deployment'] is False
    assert not db.fetch_all('SELECT * FROM human_wp_deliveries')


def test_future_content_wait_survives_restart_and_does_not_block_unrelated_work(db):
    ready(db, offset=4)
    p = plan([step('plan_content', {'ids': [1]}), step('generate_content', {'ids': [1]}, [1]), step('inspect')])
    rid, key = analyzed(db, p); jobs = agent.approve(db, rid, key)
    RuntimeStore(db).claim_job(jobs[0], 'schedule')
    RuntimeStore(db).finish_job(jobs[0], 'schedule', 'COMPLETED', {'status': 'SUCCESS'})
    with patch('services.autonomous_seo.run_cycle', side_effect=AssertionError('Not due')):
        assert run_step(db, rid, 2)['status'] == 'PENDING'
    waiting = db.fetch_one('SELECT * FROM workflow_jobs WHERE job_id=?', (jobs[1],))
    assert waiting['attempts'] == 0 and json.loads(waiting['result_json'])['content_wait']['resume_after']
    reopened = DatabaseManager(db.db_path)
    assert not admission(reopened, jobs[1])
    assert engine(reopened)._fetch_next_executable_job()['job_id'] == jobs[2]
    assert not db.fetch_all('SELECT * FROM article_drafts')


def test_saved_wait_resumes_to_approval_when_due_without_new_consent(db):
    ready(db, offset=4)
    p = plan([step('plan_content', {'ids': [1]}), step('generate_content', {'ids': [1]}, [1])])
    rid, key = analyzed(db, p); jobs = agent.approve(db, rid, key)
    RuntimeStore(db).claim_job(jobs[0], 'schedule')
    RuntimeStore(db).finish_job(jobs[0], 'schedule', 'COMPLETED', {'status': 'SUCCESS'})
    assert run_step(db, rid, 2)['status'] == 'PENDING'
    saved = db.fetch_one('SELECT result_json FROM workflow_jobs WHERE job_id=?', (jobs[1],))
    result = json.loads(saved['result_json']); result['content_wait']['resume_after'] = result['content_wait']['started_at']
    db.execute('UPDATE workflow_jobs SET result_json=? WHERE job_id=?', (json.dumps(result), jobs[1]))
    db.execute('UPDATE autonomous_plan_items SET due_date=?', (utc_now_iso()[:10],))
    reopened = DatabaseManager(db.db_path)
    assert admission(reopened, jobs[1])
    assert engine(reopened)._fetch_next_executable_job()['job_id'] == jobs[1]
    planner, gen, pipeline = AutonomousPlanner(reopened, object()), Generator(reopened), qa()
    with patch('services.autonomous_seo.run_cycle', side_effect=lambda db, job_id, **kw: run_cycle(db, job_id, planner=planner, generator=gen, qa=pipeline, **kw)), patch('requests.sessions.Session.request', side_effect=AssertionError('No network')):
        assert run_step(reopened, rid, 2)['status'] == 'APPROVAL_PENDING'
    assert gen.calls == 1 and reopened.fetch_one('SELECT COUNT(*) n FROM approval_queue')['n'] == 1
    assert reopened.fetch_one("SELECT COUNT(*) n FROM audit_logs WHERE action_type='APPROVE_AGENT_PLAN'")['n'] == 1
    assert not reopened.fetch_all('SELECT * FROM human_wp_deliveries')


def test_revising_selected_plan_preserves_method_and_requires_fresh_consent(db):
    rid, key = proposal(db); child = agent.request_execution_plan(db, rid, key, 1)
    complete(db, child, plan())
    revision = agent.request_execution_plan(db, rid, key, 1, 'Prioritize existing content, no new article')
    ctx = json.loads(agent.detail(db, revision)['context_json'])
    assert revision != child and ctx['selected_option']['label'] == 'Audit first'
    assert ctx['clarification'] == 'Prioritize existing content, no new article'
    assert not agent.detail(db, revision)['approved_at']
    assert not db.fetch_all('SELECT * FROM agent_steps')


def test_user_goal_reaches_content_planner_and_changed_instructions_get_new_cache(db):
    ready(db)
    ai = llm(); planner = AutonomousPlanner(db, ai)
    objective = {'goal': 'Improve camera SEO', 'method': 'Update existing article', 'clarification': 'Answer installation questions'}
    assert planner.run('first', selected_stts=[1], objective=objective)['status'] == 'SUCCESS'
    payload = json.loads(ai.generate_with_evidence.call_args.kwargs['user_prompt'])
    assert payload['user_objective'] == objective
    assert payload['raw_google_metrics_withheld'] is True
    assert planner.run('cached', selected_stts=[1], objective=objective)['from_cache']
    assert ai.generate_with_evidence.call_count == 1
    objective = dict(objective, clarification='Clarify verified image quality only')
    assert planner.run('revised', selected_stts=[1], objective=objective)['status'] == 'SUCCESS'
    assert ai.generate_with_evidence.call_count == 2
    assert db.fetch_one('SELECT COUNT(*) n FROM autonomous_plan_items')['n'] == 1


def test_invalid_goal_does_not_call_planner_or_create_tasks(db):
    ai = llm()
    assert AutonomousPlanner(db, ai).run('bad', selected_stts=[1], objective={'command': 'publish'})['reason'] == 'INVALID_AGENT_OBJECTIVE'
    ai.generate_with_evidence.assert_not_called()
    assert not db.fetch_all('SELECT * FROM autonomous_plan_items')


def test_deferred_plan_can_wait_for_next_daily_capacity_without_spending(db):
    ready(db)
    task = db.fetch_one('SELECT task_id FROM autonomous_plan_items')['task_id']
    for index in range(3):
        db.execute("INSERT INTO content_optimization_runs (run_key,stt,target_url,input_hash,job_id,task_id,status,created_at,updated_at) VALUES (?,1,'https://htd.net.vn/test/','mock','other',?,'GENERATED',?,?)", ('used-'+str(index), task, utc_now_iso(), utc_now_iso()))
    p = plan([step('plan_content', {'ids': [1]}), step('generate_content', {'ids': [1]}, [1])])
    rid, key = analyzed(db, p); jobs = agent.approve(db, rid, key)
    RuntimeStore(db).claim_job(jobs[0], 'schedule')
    RuntimeStore(db).finish_job(jobs[0], 'schedule', 'COMPLETED', {'status': 'SUCCESS'})
    with patch('services.autonomous_seo.run_cycle', side_effect=AssertionError('Daily cap')):
        assert run_step(db, rid, 2)['status'] == 'PENDING'
    assert not admission(db, jobs[1])
    assert not db.fetch_all('SELECT * FROM article_drafts')


@pytest.mark.parametrize('corrupt', [False, True])
def test_wait_has_finite_deadline_and_invalid_checkpoints_fail_closed(db, corrupt):
    rid, key = analyzed(db); jid = agent.approve(db, rid, key)[0]
    wait = {'started_at': '2000-01-01 00:00:00 UTC', 'resume_after': '2000-01-02 00:00:00 UTC', 'deadline': '2000-01-03 00:00:00 UTC'}
    if corrupt: wait['deadline'] = 'invalid'
    db.execute('UPDATE workflow_jobs SET result_json=? WHERE job_id=?', (json.dumps({'content_wait': wait}), jid))
    assert not admission(db, jid)
    row = db.fetch_one('SELECT status,error FROM workflow_jobs WHERE job_id=?', (jid,))
    assert row['status'] == 'NOT_VERIFIED'
    assert row['error'] == ('AGENT_INVALID_CONTENT_WAIT' if corrupt else 'AGENT_CONTENT_WAIT_EXPIRED')
