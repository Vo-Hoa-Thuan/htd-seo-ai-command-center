"""Priority objective, category audit, free-only evidence and consent boundaries."""
import json
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from core.config import settings
from core.db import DatabaseManager, utc_now_iso
from core.automation_runtime import RuntimeStore
from core.normalization import get_rolling_date_range, normalize_url
from services import seo_agent as agent
from services import seo_campaign as campaign
from services.incremental_sync import IncrementalSync, gsc_scope
from tests.test_42_seo_agent import plan, step, run_step

URL = 'https://htd.net.vn/danh-muc-san-pham/camera-hanh-trinh-o-to/'
KEYWORDS = ['camera hành trình', 'camera hành trình ô tô', 'camera hành trình cho ô tô']
GOAL = 'Tôi cần đẩy nhanh từ khóa camera hành trình, top 3 Google AI'


@pytest.fixture
def db(tmp_path, monkeypatch):
    value = DatabaseManager(tmp_path/'campaign.db'); value.init_db()
    RuntimeStore(value).set_state('RUNNING', False)
    monkeypatch.setattr(settings, 'writer_provider', 'ollama')
    monkeypatch.setattr(settings, 'gsc_site_url', 'https://htd.net.vn/')
    campaign.save(value, KEYWORDS, URL, 'PRODUCT_CATEGORY', actor='mock-user')
    return value


def bound(db): return campaign.for_query(db, GOAL)


def dependencies(db):
    auditor, serp, gsc = MagicMock(), MagicMock(), MagicMock()
    auditor.crawl_live_url.return_value = {'url': URL, 'final_url': normalize_url(URL), 'http_status': 200,
        'canonical_url': normalize_url(URL), 'technical_indexability': 'INDEXABLE_TECH_CHECK', 'issues': []}
    serp.test_connection.return_value = {'status': 'SUCCESS', 'quota': {'plan_name': 'Free Plan'}}
    serp.search.return_value = {'verified': True, 'provider': 'serpapi', 'data_label': 'LIVE',
        'checked_at': utc_now_iso(), 'from_cache': True,
        'results': [{'url': 'https://other.example/camera/', 'position': 1}, {'url': URL, 'position': 4}]}
    gsc.inspect_url_index_status.return_value = {'data_label': 'LIVE', 'gsc_index_status': 'PASS: Indexed (LIVE)'}
    start, end = get_rolling_date_range(28)
    IncrementalSync(db, 'GSC', gsc_scope(settings.gsc_site_url), 'LIVE').commit(start, end, [
        {'metric_date': end, 'query': KEYWORDS[0], 'page_url': URL, 'clicks': 2, 'impressions': 50, 'average_position': 8}])
    return {'auditor': auditor, 'serp': serp, 'gsc': gsc}


def test_goal_bound_to_exact_primary_without_fake_sitemap_or_post(db):
    ctx = agent.snapshot(db, GOAL)
    assert ctx['campaign']['keywords'] == KEYWORDS
    assert ctx['campaign']['primary_url'] == URL
    assert 'audit_campaign' in ctx['tools']
    assert not db.fetch_all('SELECT * FROM sitemap_urls')
    assert not db.fetch_all('SELECT * FROM wordpress_posts')
    assert not campaign.for_query(db, 'Audit Android Box')
    assert not campaign.for_query(db, 'Kiểm tra https://htd.net.vn/camera-hanh-trinh-3-mat/')


@pytest.mark.parametrize('url', ['http://htd.net.vn/x/', 'https://other.example/', 'https://htd.net.vn@evil.example/',
    'https://htd.net.vn:444/x/', 'https://htd.net.vn/x/?key=abc'])
def test_external_or_credential_target_rejected(db, url):
    with pytest.raises(ValueError, match='INVALID_SEO_CAMPAIGN'):
        campaign.save(db, KEYWORDS, url, 'PRODUCT_CATEGORY', actor='mock-user')
    assert campaign.current(db)['primary_url'] == URL


def test_local_only_scope_does_not_acquire_http_tool_or_send_raw_metrics(db):
    dependencies(db)
    rid = agent.request_analysis(db, GOAL, allowed_tools=['inspect'])
    ctx = json.loads(agent.detail(db, rid)['context_json'])
    assert set(ctx['tools']) == {'inspect', 'unsupported'}
    assert 'impressions' not in json.dumps(ctx) and 'average_position' not in json.dumps(ctx)
    p = plan()
    assert campaign.bind_plan(p, ctx) == p


def test_unapproved_preview_inserts_primary_check_and_remaps_valid_graph(db):
    ctx = agent.snapshot(db, GOAL)
    preview = plan([step('inspect'), step('score_opportunities', depends=[1])])
    fixed = campaign.bind_plan(preview, ctx)
    assert fixed['steps'][0]['tool'] == 'audit_campaign'
    assert fixed['steps'][2]['depends_on'] == [2]
    assert preview['steps'][1]['depends_on'] == [1]
    fixed = agent.canonicalize(fixed, ctx, agent.TOOLS)
    agent.validate(fixed, ctx)
    assert URL in fixed['steps'][0]['title']
    assert KEYWORDS[2] in fixed['analysis']
    assert not db.fetch_all('SELECT * FROM workflow_jobs')


def test_content_requires_primary_audit_ancestor_even_if_manually_edited(db):
    # Check the campaign barrier before any topic readiness can authorize work.
    ctx = agent.snapshot(db, GOAL)
    ctx['topics'] = [{'stt': 1, 'primary_keyword': KEYWORDS[0], 'state': 'READY'}]
    ctx['content_capacity'] = 3
    with pytest.raises(ValueError, match='PRIMARY_LANDING_AUDIT_REQUIRED'):
        agent.validate(plan([step('plan_content', {'ids': [1]})]), ctx)
    fake = plan([step('plan_content', {'ids': [1]}), step('audit_campaign')])
    with pytest.raises(ValueError, match='MUST_PRECEDE_CONTENT'): campaign.bind_plan(fake, ctx)


def test_campaign_audit_real_target_and_metrics_do_not_claim_ai_or_top3(db):
    fakes = dependencies(db)
    with patch('requests.sessions.Session.request', side_effect=AssertionError('No real API')):
        result = campaign.audit(db, bound(db), **fakes)
    assert result['status'] == 'SUCCESS'
    fakes['auditor'].crawl_live_url.assert_called_once_with(URL, in_sitemap=False)
    fakes['gsc'].inspect_url_index_status.assert_called_once_with(URL)
    assert fakes['serp'].search.call_count == 3
    assert result['keywords'][0]['gsc']['average_position'] == 8
    assert result['keywords'][1]['gsc']['average_position'] is None
    assert result['keywords'][0]['organic_serp']['primary_rows'] == [{'url': URL, 'position': 4}]
    assert all(k['ai_search_citation']['status'] == 'NOT_VERIFIED' for k in result['keywords'])
    assert result['cms_change_mode'] == 'LOCAL_PROPOSAL_ONLY' and result['wordpress_writes'] == 0
    assert result['ranking_guaranteed'] is False
    assert campaign.latest_audit(db)['campaign_id'] == bound(db)['campaign_id']
    assert not db.fetch_all('SELECT * FROM agent_wp_deliveries')


@pytest.mark.parametrize('kind', ['missing_serp', 'demo_serp', 'no_index', 'http_error', 'paid_plan'])
def test_partial_sources_never_claim_complete_verification(db, kind):
    fakes = dependencies(db)
    if kind == 'missing_serp': fakes['serp'].search.return_value = {'verified': False, 'reason': 'NO_CREDENTIAL'}
    if kind == 'demo_serp': fakes['serp'].search.return_value['data_label'] = 'MOCK'
    if kind == 'no_index': fakes['gsc'].inspect_url_index_status.return_value = {'data_label': 'SNAPSHOT'}
    if kind == 'http_error': fakes['auditor'].crawl_live_url.return_value = {'http_status': 503}
    if kind == 'paid_plan': fakes['serp'].test_connection.return_value = {'status': 'SUCCESS', 'quota': {'plan_name': 'Paid'}}
    result = campaign.audit(db, bound(db), **fakes)
    assert result['status'] == 'PARTIAL'
    if kind == 'paid_plan': fakes['serp'].search.assert_not_called()
    assert result['wordpress_writes'] == 0


def test_changed_campaign_and_stop_or_cancel_do_not_continue_calls(db):
    fakes = dependencies(db); expected = bound(db)
    campaign.save(db, KEYWORDS, 'https://htd.net.vn/changed/', 'PRODUCT_CATEGORY', actor='mock-user')
    assert campaign.audit(db, expected, **fakes)['status'] == 'BLOCKED'
    fakes['auditor'].crawl_live_url.assert_not_called()
    campaign.save(db, KEYWORDS, URL, 'PRODUCT_CATEGORY', actor='mock-user')
    RuntimeStore(db).set_state('PAUSED', False)
    assert campaign.audit(db, bound(db), **fakes)['status'] == 'STOPPED'
    RuntimeStore(db).set_state('RUNNING', False)
    assert campaign.audit(db, bound(db), continue_check=lambda: False, **fakes)['status'] == 'STOPPED'
    fakes['serp'].search.assert_not_called()


def test_failed_primary_check_blocks_dependent_work_not_independent_branch(db):
    rid = agent.request_analysis(db, GOAL)
    ctx = json.loads(agent.detail(db, rid)['context_json'])
    ctx.update(phase='EXECUTION_PLAN', selected_option=plan()['options'][0])
    db.execute('UPDATE agent_requests SET context_json=? WHERE request_id=?', (json.dumps(ctx), rid))
    jid = agent.detail(db, rid)['analysis_job_id']; RuntimeStore(db).claim_job(jid, 'owner')
    llm = MagicMock(); llm.generate_with_evidence.return_value = {'status': 'LOCAL_OLLAMA', 'text': json.dumps(
        plan([step('audit_campaign'), step('inspect', depends=[1]), step('inspect')]))}
    result = agent.analyze(db, rid, jid, llm)
    assert result['status'] == 'SUCCESS'
    assert not db.fetch_all('SELECT * FROM agent_steps')
    jobs = agent.approve(db, rid, result['plan_hash'])
    with patch('services.seo_campaign.audit', return_value={'status': 'NOT_VERIFIED', 'wordpress_writes': 0}):
        assert run_step(db, rid, 1)['status'] == 'NOT_VERIFIED'
    assert run_step(db, rid, 2)['status'] == 'BLOCKED'
    assert run_step(db, rid, 3)['status'] == 'COMPLETED'
    assert agent.detail(db, rid)['status'] == 'PARTIAL'
    assert not db.fetch_all('SELECT * FROM article_drafts')


def test_campaign_changed_after_analysis_blocks_old_target(db):
    rid = agent.request_analysis(db, GOAL)
    ctx = json.loads(agent.detail(db, rid)['context_json'])
    campaign.save(db, KEYWORDS, 'https://htd.net.vn/changed/', 'PRODUCT_CATEGORY', actor='mock-user')
    assert agent.requirements(db, 'audit_campaign', {}, ctx)


def test_priority_button_creates_only_analysis_request_in_ui(monkeypatch):
    from core.db import db_manager
    from streamlit.testing.v1 import AppTest
    db_manager.init_db(); RuntimeStore(db_manager).set_state('RUNNING', False)
    monkeypatch.setattr(settings, 'writer_provider', 'ollama')
    campaign.save(db_manager, KEYWORDS, URL, 'PRODUCT_CATEGORY', actor='mock-user')
    with patch('core.orchestrator.WorkflowOrchestrator.start_worker'), patch('core.scheduler.JobScheduler.start_background_scheduler'):
        app = AppTest.from_file(str(Path(__file__).resolve().parents[1]/'pages/01_SEO_Agent.py')).run(timeout=10)
        next(b for b in app.button if b.label == 'Phân tích mục tiêu ưu tiên').click().run(timeout=10)
    assert not app.exception
    row = db_manager.fetch_one('SELECT * FROM agent_requests ORDER BY rowid DESC LIMIT 1')
    assert URL in row['user_request']
    assert all(k in row['user_request'] for k in KEYWORDS)
    assert json.loads(row['context_json'])['campaign']['primary_url'] == URL
    assert not db_manager.fetch_all('SELECT * FROM agent_steps')
    assert not db_manager.fetch_all('SELECT * FROM agent_wp_deliveries')


def test_category_audit_counts_main_content_instead_of_first_product_card(db):
    from services.page_auditor import PageAuditorService
    html = '<html><body class="tax-product_cat"><main><h1>Camera</h1><p>' + 'Useful content '*230 + '</p><article>Product card</article></main></body></html>'
    auditor = PageAuditorService(db, rate_limit_seconds=0)
    result = auditor.audit_html_payload(URL, 200, html, in_sitemap=False)
    assert result['word_count'] > 400
    assert 'EDITORIAL_THIN_CONTENT' not in [i['issue_code'] for i in result['issues']]
    blog = auditor.audit_html_payload('https://htd.net.vn/blog/', 200, html.replace('tax-product_cat', 'single-post'))
    assert blog['word_count'] == 2


@pytest.mark.parametrize('fault', ['', 'stale', 'canonical', 'offline'])
def test_writer_links_supporting_content_to_verified_primary_only(db, fault):
    from services.content_generator import ContentGeneratorService
    fakes = dependencies(db)
    result = campaign.audit(db, bound(db), **fakes)
    if fault == 'stale': result['checked_at'] = '2000-01-01 00:00:00 UTC'
    if fault == 'canonical': result['landing']['canonical_url'] = 'https://htd.net.vn/other/'
    if fault == 'offline': result['landing']['http_status'] = 503
    db.execute('UPDATE integration_settings SET config_json=? WHERE service_name=?', (json.dumps(result), campaign.AUDIT_SERVICE))
    writer = ContentGeneratorService(db, llm=object())
    links = writer._select_verified_internal_links('camera hành trình 3 mắt', 'Camera')
    assert any(l['url'] == URL for l in links) == (not fault)
    if not fault: assert links[0]['url'] == URL
    assert not writer._select_verified_internal_links('Android Box', 'Android')
    assert not db.fetch_all('SELECT * FROM sitemap_urls')


def seed_planning_topics(db):
    for n,keyword in [(1,'Android Box VF3'), (2,'camera hành trình 3 mắt')]:
        url = 'https://htd.net.vn/topic-'+str(n)+'/'
        mid = db.execute("INSERT INTO content_master (stt,wp_category,seo_cluster,primary_keyword,normalized_keyword,search_intent,priority,source_file,source_sheet,source_row) VALUES (?,'test','test',?,?,'Definition','P1','mock','mock',?)", (n,keyword,keyword,n))
        db.execute("INSERT INTO keyword_url_matches (master_id,stt,primary_keyword,recommended_action,primary_matched_url,evidence_reason) VALUES (?,?,?,'UPDATE',?,'mock')", (mid,n,keyword,url))
        db.execute("INSERT INTO opportunities (master_id,stt,target_keyword,target_url,recommended_action,priority_tier,opportunity_score) VALUES (?,?,?,?,'UPDATE','P1',?)", (mid,n,keyword,url,1000 if n==1 else 50))
        db.execute("INSERT INTO crawl_issues (page_url,issue_code,severity,issue_type,description,evidence,recommended_fix) VALUES (?,'TEST','High','Test','Test','Mock','Review')", (normalize_url(url),))


def test_daily_priority_filters_candidates_and_due_rows_before_limit(db):
    from services.autonomous_planner import AutonomousPlanner
    seed_planning_topics(db)
    planner = AutonomousPlanner(db, llm=object())
    assert [r['stt'] for r in planner.candidates()] == [2]
    assert [r['stt'] for r in planner.candidates(selected_stts=[1])] == [1]
    db.execute("INSERT INTO autonomous_plan_runs VALUES ('mock-plan','VERIFIED','{}','','',?,?)", (utc_now_iso(),utc_now_iso()))
    for n in (1,2):
        task = db.execute("INSERT INTO seo_tasks (phase_week,task_title,task_type,recommended_action,due_date) VALUES ('Mock','Topic','CONTENT','UPDATE','2000-01-01')")
        db.execute("INSERT INTO autonomous_plan_items VALUES (?,'mock-plan',?,?,'UPDATE',?,'hash','2000-01-01','reason','instructions',?)", ('item-'+str(n),n,'https://htd.net.vn/topic-'+str(n)+'/',task,utc_now_iso()))
    assert [r['stt'] for r in planner.due_items(limit=1)] == [2]
    assert [r['stt'] for r in planner.due_items(limit=1,selected_stts=[1])] == [1]


def test_daily_planner_requires_primary_evidence_and_binds_goal_to_cache(db, monkeypatch):
    from connectors.ollama_llm import OllamaLLMConnector
    from services.autonomous_planner import AutonomousPlanner
    seed_planning_topics(db)
    ai = OllamaLLMConnector(db)
    planner = AutonomousPlanner(db, ai)
    with patch.object(ai,'generate_with_evidence') as call:
        assert planner.run('blocked')['reason'] == 'PRIORITY_LANDING_EVIDENCE_REQUIRED'
        call.assert_not_called()
    campaign.audit(db,bound(db),**dependencies(db))
    def respond(**kwargs):
        payload = json.loads(kwargs['user_prompt'])
        assert URL in payload['user_objective']['goal']
        assert all(k in payload['user_objective']['goal'] for k in KEYWORDS)
        assert [r['stt'] for r in payload['candidates']] == [2]
        candidate = payload['candidates'][0]
        return {'status':'LOCAL_OLLAMA','text':json.dumps({'items':[{'stt':2,'url':candidate['url'],'action':'UPDATE','day_offset':0,'reason':'Primary objective','instructions':'Link to verified primary category'}]})}
    with patch.object(ai,'cache_identity',return_value='mock-local-revision'), patch.object(ai,'generate_with_evidence',side_effect=respond) as call:
        assert planner.run('camera')['status'] == 'SUCCESS'
        assert planner.run('camera-again')['from_cache'] is True
        call.assert_called_once()


def test_standing_delivery_policy_blocks_other_cluster_without_human_approval(db):
    from services.agent_draft_delivery import AgentDraftPolicy
    policy = AgentDraftPolicy(db)
    policy.configure(True,actor='mock-user',user_confirmed=True)
    with pytest.raises(PermissionError,match='OUTSIDE_CURRENT_PRIORITY'):
        policy.require({'id':1,'recommended_action':'NEW','primary_keyword':'Android Box VF3'})
    assert policy.require({'id':1,'recommended_action':'NEW','primary_keyword':'camera hành trình 3 mắt'})['enabled']
    assert not db.fetch_all("SELECT * FROM approval_queue WHERE status='APPROVED'")


def test_ai_citation_is_separate_from_organic_rank_and_unknown_ai_mode(db):
    fakes=dependencies(db)
    fakes['serp'].search.return_value['ai_overview_evidence']={'status':'VERIFIED_REFERENCES',
        'references':[{'url':URL,'reference_order':2}]}
    result=campaign.audit(db,bound(db),**fakes)
    observed=result['keywords'][0]
    assert observed['ai_search_citation']['status']=='CITED'
    assert observed['ai_search_citation']['primary_references']==[{'url':URL,'reference_order':2}]
    assert observed['ai_search_citation']['reference_order_is_rank'] is False
    assert observed['organic_serp']['primary_rows'][0]['position']==4
    assert observed['ai_search_citation']['scope']=='INCLUDED_AI_OVERVIEW_ONLY_NOT_AI_MODE'
