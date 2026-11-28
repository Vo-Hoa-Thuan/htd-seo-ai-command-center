"""Real SQLite prerequisites, mocked providers, exact Agent scope and QA boundary."""
import json
from unittest.mock import MagicMock, patch

import pytest

from core.config import settings
from core.automation_runtime import RuntimeStore
from services import seo_agent as agent
from services.agent_contracts import inventory, canonicalize
from services.autonomous_planner import AutonomousPlanner
from services.autonomous_seo import run_cycle
from tests.test_31_autonomous_planning import db, llm
from tests.test_32_autonomous_cycle import seed_page
from tests.test_26_daily_optimization import Generator, qa
from tests.test_42_seo_agent import analyzed, plan, step, run_step


def test_invalid_dependency_gets_one_graph_repair_before_consent(db, monkeypatch):
    monkeypatch.setattr(settings, 'writer_provider', 'ollama')
    rid = agent.request_analysis(db, 'Check local SEO evidence')
    jid = agent.detail(db, rid)['analysis_job_id']
    RuntimeStore(db).claim_job(jid, 'repair-owner')
    original = plan([step(), step(depends=[1]), step(depends=[0])])
    ai = MagicMock()
    ai.generate_with_evidence.side_effect = [
        {'status': 'LOCAL_OLLAMA', 'text': json.dumps(original)},
        {'status': 'LOCAL_OLLAMA', 'text': '{"3":[1,2]}'},
    ]
    result = agent.analyze(db, rid, jid, ai)
    assert result['status'] == 'SUCCESS' and result['dependency_repaired'] is True
    assert ai.generate_with_evidence.call_count == 2
    saved = agent.detail(db, rid)['plan']
    expected = json.loads(json.dumps(original))
    expected['steps'][2]['depends_on'] = [1, 2]
    assert saved == canonicalize(expected, agent.snapshot(db), agent.TOOLS)
    assert saved['steps'][1]['depends_on'] == [1]  # Valid barriers untouched.
    repair = ai.generate_with_evidence.call_args.kwargs
    assert repair['module'] == 'AGENT_DEPENDENCY_REPAIR'
    assert repair['max_output_tokens'] == 512
    assert repair['response_schema']['properties']['3']['items']['enum'] == [1, 2]
    assert not db.fetch_all('SELECT * FROM agent_steps')
    assert not db.fetch_all('SELECT * FROM article_drafts')


@pytest.mark.parametrize('answer', ['{"1":[1]}', '{"1":[0]}', '{}', '[]', '{"1":[],"2":[]}'])
def test_bad_graph_repair_is_bounded_and_never_executes(db, monkeypatch, answer):
    monkeypatch.setattr(settings, 'writer_provider', 'ollama')
    rid = agent.request_analysis(db, 'Check evidence')
    jid = agent.detail(db, rid)['analysis_job_id']
    RuntimeStore(db).claim_job(jid, 'repair-owner')
    ai = MagicMock()
    ai.generate_with_evidence.side_effect = [
        {'status': 'LOCAL_OLLAMA', 'text': json.dumps(plan([step(depends=[1])]))},
        {'status': 'LOCAL_OLLAMA', 'text': answer},
    ]
    result = agent.analyze(db, rid, jid, ai)
    assert result == {'status': 'NOT_VERIFIED', 'reason': 'INVALID_AGENT_DEPENDENCIES'}
    assert ai.generate_with_evidence.call_count == 2
    assert not agent.detail(db, rid)['plan_hash']
    assert not db.fetch_all('SELECT * FROM agent_steps')


def test_graph_repair_does_not_fix_unallowed_tool(db, monkeypatch):
    monkeypatch.setattr(settings, 'writer_provider', 'ollama')
    rid = agent.request_analysis(db, 'Check evidence')
    jid = agent.detail(db, rid)['analysis_job_id']
    RuntimeStore(db).claim_job(jid, 'repair-owner')
    ai = MagicMock()
    ai.generate_with_evidence.return_value = {'status': 'LOCAL_OLLAMA', 'text': json.dumps(plan([step('publish_wordpress')]))}
    result = agent.analyze(db, rid, jid, ai)
    assert result['reason'] == 'UNSUPPORTED_AGENT_TOOL'
    ai.generate_with_evidence.assert_called_once()


def test_graph_repair_cannot_bypass_required_content_planning_barrier(db):
    ready(db, offset=4)
    rid = agent.request_analysis(db, 'Plan and write the selected topic')
    jid = agent.detail(db, rid)['analysis_job_id']
    RuntimeStore(db).claim_job(jid, 'repair-owner')
    proposed = plan([step('plan_content', {'ids': [1]}),
                     step('generate_content', {'ids': [1]}, [0])])
    ai = MagicMock()
    ai.generate_with_evidence.side_effect = [
        {'status': 'LOCAL_OLLAMA', 'text': json.dumps(proposed)},
        {'status': 'LOCAL_OLLAMA', 'text': '{"2":[]}'},
    ]
    result = agent.analyze(db, rid, jid, ai)
    assert result['reason'] == 'AGENT_TOPIC_NOT_READY'
    assert ai.generate_with_evidence.call_count == 2
    assert not db.fetch_all('SELECT * FROM agent_steps')
    assert not db.fetch_all('SELECT * FROM article_drafts')


@pytest.fixture(autouse=True)
def configuration(monkeypatch):
    monkeypatch.setattr(settings, 'writer_provider', 'ollama')
    monkeypatch.setattr(settings, 'qa_reviewer_provider', 'groq')
    monkeypatch.setattr(settings, 'groq_free_review_mode', True)
    monkeypatch.setattr(settings, 'groq_api_key', 'mock-only')
    monkeypatch.setattr(settings, 'autonomous_daily_article_limit', 3)


def facts(db):
    db.execute("INSERT INTO products (product_code,product_name,product_group,source_file,source_sheet) VALUES ('TEST','Test','Test','mock','sheet')")
    db.execute("INSERT INTO product_facts (product_code,fact_category,attribute_name,attribute_value,source_file,sheet_name,cell_or_range) VALUES ('TEST','Test','x','y','mock','sheet','A1')")


def ready(db, offset=0):
    facts(db); seed_page(db)
    assert AutonomousPlanner(db, llm(offset=offset)).run('seed')['status'] == 'SUCCESS'


def context(db):
    return agent.snapshot(db, 'test')


@pytest.mark.parametrize('action', ['HOLD', 'MERGE_REVIEW'])
def test_hold_merge_never_write_or_schedule(db, action):
    facts(db)
    db.execute('UPDATE keyword_url_matches SET recommended_action=?', (action,))
    ctx = context(db)
    assert ctx['topics'][0]['state'] == action
    for tool in ('generate_content', 'plan_content'):
        with pytest.raises(ValueError, match='TOPIC_NOT_'):
            agent.validate(plan([step(tool, {'ids': [1]})]), ctx)
    assert not db.fetch_all('SELECT * FROM article_drafts')


def test_future_date_visible_and_writer_requires_explicit_scheduling_dependency(db):
    ready(db, offset=4)
    ctx = context(db)
    assert ctx['topics'][0]['state'] == 'SCHEDULED_LATER'
    assert ctx['topics'][0]['due_date']
    assert ctx['topics'][0]['planning_eligible']
    assert any('Chưa đến lịch' in s for s in agent.requirements(db, 'generate_content', {'ids': [1]}))
    rid = agent.request_analysis(db, 'test')
    jid = agent.detail(db, rid)['analysis_job_id']; RuntimeStore(db).claim_job(jid, 'a')
    ai = MagicMock(); ai.generate_with_evidence.return_value = {'status': 'LOCAL_OLLAMA', 'text': json.dumps(plan())}
    assert agent.analyze(db, rid, jid, ai)['status'] == 'SUCCESS'
    branches = ai.generate_with_evidence.call_args.kwargs['response_schema']['properties']['steps']['items']['oneOf']
    assert 'generate_content' in [b['properties']['tool']['enum'][0] for b in branches]
    assert 'plan_content' in [b['properties']['tool']['enum'][0] for b in branches]
    with pytest.raises(ValueError, match='TOPIC_NOT_READY'):
        agent.validate(plan([step('generate_content', {'ids': [1]})]), ctx)
    agent.validate(plan([step('plan_content', {'ids': [1]}), step('generate_content', {'ids': [1]}, [1])]), ctx)


def test_titles_bound_to_actual_tool_and_target_not_ai_claim(db):
    db.execute("INSERT INTO sitemap_urls (url,normalized_url,canonical_path) VALUES ('https://htd.net.vn/test/','https://htd.net.vn/test/','/test/')")
    wrong = step('audit_pages', {'ids': [1]}); wrong['title'] = 'Write Mazda CX5 article'
    rid, _ = analyzed(db, plan([wrong]))
    saved = agent.detail(db, rid)['plan']['steps'][0]
    assert saved['title'] == agent.TOOLS['audit_pages'][0] + ': https://htd.net.vn/test/'
    assert saved['reason'] == agent.TOOLS['audit_pages'][1]
    assert not db.fetch_all('SELECT * FROM article_drafts')


def test_query_catalog_drops_incidental_word_matches_and_does_not_invent_hold_url(db):
    db.execute("UPDATE content_master SET primary_keyword='camera hành trình cho ô tô' WHERE stt=1")
    db.execute("INSERT INTO content_master (stt,wp_category,seo_cluster,primary_keyword,normalized_keyword,search_intent,priority,source_file,source_sheet,source_row) VALUES (2,'test','test','android box có mất bảo hành xe không','android','Definition','P1','mock','mock',2)")
    ctx = agent.snapshot(db, 'tôi cần camera hành trình cho ô tô')
    assert [r['stt'] for r in ctx['topics']] == [1]
    db.execute('DELETE FROM keyword_url_matches')
    assert context(db)['topics'][0]['target_url'] == ''


def test_duplicate_writes_collapse_and_remap_dependencies(db):
    ready(db)
    p = plan([step('generate_content', {'ids': [1]}), step('generate_content', {'ids': [1]}, [1]), step('inspect', depends=[2])])
    fixed = canonicalize(p, context(db), agent.TOOLS)
    assert len(fixed['steps']) == 2 and fixed['steps'][1]['depends_on'] == [1]
    agent.validate(fixed, context(db))


def test_identical_read_steps_collapse_but_new_barriers_are_preserved(db):
    db.execute("INSERT INTO sitemap_urls (url,normalized_url,canonical_path) VALUES ('https://htd.net.vn/test/','https://htd.net.vn/test/','/test/')")
    ctx = context(db)
    p = plan([step('audit_pages', {'ids':[1]}), step('audit_pages', {'ids':[1]}, [1]), step('audit_pages', {'ids':[1]}, [1])])
    fixed = canonicalize(p, ctx, agent.TOOLS)
    assert len(fixed['steps']) == 1
    p = plan([step('audit_pages', {'ids':[1]}), step('score_opportunities'), step('audit_pages', {'ids':[1]}, [2])])
    fixed = canonicalize(p, ctx, agent.TOOLS)
    assert len(fixed['steps']) == 3
    assert fixed['steps'][2]['depends_on'] == [2]
    agent.validate(fixed, ctx)


def test_duplicate_cannot_remove_later_dependency_barrier(db):
    ready(db)
    p = plan([step('generate_content', {'ids': [1]}), step('inspect'), step('generate_content', {'ids': [1]}, [2])])
    with pytest.raises(ValueError, match='DUPLICATE'):
        canonicalize(p, context(db), agent.TOOLS)


def test_changed_due_date_rejected_before_consent(db):
    ready(db); rid, key = analyzed(db, plan([step('generate_content', {'ids': [1]})]))
    db.execute("UPDATE autonomous_plan_items SET due_date='2099-01-01'")
    with pytest.raises(ValueError, match='PRECONDITIONS_CHANGED'):
        agent.approve(db, rid, key)
    assert not db.fetch_all('SELECT * FROM agent_steps')


def test_changed_target_url_never_reuses_approved_target(db):
    ready(db); ctx = context(db)
    db.execute("UPDATE keyword_url_matches SET primary_matched_url='https://htd.net.vn/another/'")
    reasons = agent.requirements(db, 'plan_content', {'ids': [1]}, ctx)
    assert any('URL đã thay đổi' in r for r in reasons)


def test_capacity_is_checked_for_entire_plan(db):
    ready(db); ctx = context(db); ctx['content_capacity'] = 0
    with pytest.raises(ValueError, match='DAILY_CAPACITY'):
        agent.validate(plan([step('generate_content', {'ids': [1]})]), ctx)


def test_partial_scoped_ai_plan_is_not_committed_as_success(db):
    facts(db)
    db.execute("INSERT INTO content_master (stt,wp_category,seo_cluster,primary_keyword,normalized_keyword,search_intent,priority,source_file,source_sheet,source_row) VALUES (2,'test','test','camera','camera','Definition','P1','mock','mock',2)")
    db.execute("INSERT INTO keyword_url_matches (master_id,stt,primary_keyword,recommended_action,evidence_reason) VALUES (2,2,'camera','NEW','mock')")
    db.execute("INSERT INTO opportunities (master_id,stt,target_keyword,recommended_action,priority_tier,opportunity_score) VALUES (2,2,'camera','NEW','P1',1)")
    result = AutonomousPlanner(db, llm()).run('partial', selected_stts=[1, 2])
    assert result['reason'] == 'SELECTED_PLAN_INCOMPLETE'
    assert not db.fetch_all('SELECT * FROM autonomous_plan_items')
    assert not db.fetch_all('SELECT * FROM seo_tasks')


def test_changed_action_after_consent_blocks_provider_dispatch(db):
    ready(db); rid, key = analyzed(db, plan([step('generate_content', {'ids': [1]})])); agent.approve(db, rid, key)
    db.execute("UPDATE keyword_url_matches SET recommended_action='HOLD'")
    with patch('services.autonomous_seo.run_cycle', side_effect=AssertionError('Must not write')):
        assert run_step(db, rid)['status'] == 'BLOCKED'
    assert not db.fetch_all('SELECT * FROM human_wp_deliveries')


def test_old_contract_cannot_inherit_consent(db):
    rid, key = analyzed(db)
    row = agent.detail(db, rid); ctx = json.loads(row['context_json']); ctx['version'] = 'seo-agent-v1'
    db.execute('UPDATE agent_requests SET context_json=? WHERE request_id=?', (json.dumps(ctx), rid))
    assert not agent.detail(db, rid)['contract_current']
    with pytest.raises(ValueError, match='REANALYSIS_REQUIRED'):
        agent.approve(db, rid, key)
    assert not db.fetch_all('SELECT * FROM agent_steps')


def test_selected_planning_calls_only_bound_ids(db):
    facts(db); rid, key = analyzed(db, plan([step('plan_content', {'ids': [1]})])); agent.approve(db, rid, key)
    with patch('services.autonomous_planner.AutonomousPlanner.run', return_value={'status': 'SUCCESS', 'items': 1}) as call:
        assert run_step(db, rid)['status'] == 'COMPLETED'
        assert call.call_args.kwargs['selected_stts'] == [1]
        assert call.call_args.kwargs['objective']['goal'] == 'Analyze the SEO problem'
    assert not db.fetch_all('SELECT * FROM article_drafts')


def test_selected_candidate_is_not_lost_after_global_size_limit(db, monkeypatch):
    facts(db)
    db.execute("INSERT INTO content_master (stt,wp_category,seo_cluster,primary_keyword,normalized_keyword,search_intent,priority,source_file,source_sheet,source_row) VALUES (2,'test','test','camera','camera','Definition','P1','mock','mock',2)")
    db.execute("INSERT INTO keyword_url_matches (master_id,stt,primary_keyword,recommended_action,primary_matched_url,evidence_reason) VALUES (2,2,'camera','NEW',NULL,'mock')")
    db.execute("INSERT INTO opportunities (master_id,stt,target_keyword,recommended_action,priority_tier,opportunity_score) VALUES (2,2,'camera','NEW','P1',1)")
    monkeypatch.setattr(settings, 'autonomous_plan_size', 1)
    planner = AutonomousPlanner(db, llm())
    assert planner.candidates()[0]['stt'] == 1
    assert planner.run('selected', selected_stts=[2])['status'] == 'SUCCESS'
    assert [r['stt'] for r in db.fetch_all('SELECT stt FROM autonomous_plan_items')] == [2]
    assert planner.run('bad', selected_stts=[999])['status'] == 'NOT_VERIFIED'


def test_due_scope_applies_before_limit(db):
    ready(db)
    db.execute("UPDATE autonomous_plan_items SET stt=2")
    # A higher-ranked unselected row must not consume the selected scope's LIMIT.
    row = db.fetch_one('SELECT * FROM autonomous_plan_items')
    row.update(item_key='other-key', stt=1)
    columns = ','.join(row); placeholders = ','.join('?' for _ in row)
    db.execute(f'INSERT INTO autonomous_plan_items ({columns}) VALUES ({placeholders})', tuple(row.values()))
    assert AutonomousPlanner(db, object()).due_items(1)[0]['stt'] == 1
    assert AutonomousPlanner(db, object()).due_items(1, selected_stts=[2])[0]['stt'] == 2


def test_mock_agent_end_to_end_stops_at_approval_not_wordpress(db):
    ready(db); rid, key = analyzed(db, plan([step('inspect'), step('generate_content', {'ids': [1]}, [1])]))
    assert not db.fetch_all('SELECT * FROM article_drafts')
    agent.approve(db, rid, key)
    assert run_step(db, rid, 1)['status'] == 'COMPLETED'
    planner = AutonomousPlanner(db, object()); gen = Generator(db); pipeline = qa()
    actual_cycle = run_cycle
    def bounded_cycle(db, job_id, **kwargs):
        return actual_cycle(db, job_id, planner=planner, generator=gen, qa=pipeline, **kwargs)
    with patch('services.autonomous_seo.run_cycle', side_effect=bounded_cycle), patch('requests.sessions.Session.request', side_effect=AssertionError('No network')):
        assert run_step(db, rid, 2)['status'] == 'APPROVAL_PENDING'
    assert gen.calls == 1
    assert db.fetch_one('SELECT status FROM approval_queue')['status'] == 'PENDING'
    assert pipeline.evaluate_15_layers.call_args.kwargs['is_post_deployment'] is False
    assert not db.fetch_all('SELECT * FROM human_wp_deliveries')
    assert settings.wp_read_only_mode and not settings.allow_autopublish
