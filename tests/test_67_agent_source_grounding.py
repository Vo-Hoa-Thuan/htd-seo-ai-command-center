"""Real storage shapes from the reset/onboarding flow; no network or credentials."""
import json
from unittest.mock import MagicMock, patch

import pytest

from core.config import settings
from core.db import DatabaseManager
from core.automation_runtime import RuntimeStore
from services import seo_agent as agent
from services.agent_contracts import canonicalize
from services.operation_status import source_inventory, source_status
from services.incremental_sync import IncrementalSync, ga4_scope, gsc_scope
from tests.test_42_seo_agent import plan, step, analyzed, run_step


@pytest.fixture
def db(tmp_path, monkeypatch):
    value = DatabaseManager(tmp_path / 'grounding.db')
    value.init_db()
    RuntimeStore(value).set_state('RUNNING', False)
    monkeypatch.setattr(settings, 'writer_provider', 'ollama')
    monkeypatch.setattr(settings, 'gsc_site_url', 'https://htd.net.vn/')
    monkeypatch.setattr(settings, 'ga4_property_id', '123')
    return value


def aggregate_rows(db):
    db.execute("""INSERT INTO gsc_queries
        (query,page_url,canonical_path,date_range_start,date_range_end,data_label,impressions,clicks,average_position)
        VALUES ('camera hành trình ô tô','https://htd.net.vn/camera/','/camera/',
                '2026-10-25','2026-11-21','LIVE',987654,1234,81)""")
    db.execute("""INSERT INTO ga4_landing_metrics
        (landing_page_path,canonical_path,date_range_start,date_range_end,data_label,sessions)
        VALUES ('/camera/','/camera/','2026-10-25','2026-11-21','LIVE',765432)""")


def test_connections_aggregate_data_is_visible_without_inventing_daily_coverage(db):
    aggregate_rows(db)
    for source in ('GSC', 'GA4'):
        item = source_inventory(db, source)
        assert item['available'] and item['record_count'] == 1
        assert item['data_label'] == 'LIVE'
        assert item['range_start'] == '2026-10-25' and item['through_date'] == '2026-11-21'
        assert item['basis'] == 'PERIOD_AGGREGATE'
        assert item['property_binding'] == 'LEGACY_WEBSITE_ONLY'
        assert source_status(db, source)['label'].startswith('LIVE')
    assert not db.fetch_all('SELECT * FROM sync_watermarks')
    assert not db.fetch_all('SELECT * FROM source_daily_metrics')


def test_inventory_does_not_combine_overlapping_windows_or_demo_rows(db):
    aggregate_rows(db)
    db.execute("""INSERT INTO gsc_queries
        (query,page_url,canonical_path,date_range_start,date_range_end,data_label)
        VALUES ('old','https://htd.net.vn/old/','/old/','2026-10-18','2026-11-14','LIVE')""")
    db.execute("""INSERT INTO gsc_queries
        (query,page_url,canonical_path,date_range_start,date_range_end,data_label)
        VALUES ('demo','https://htd.net.vn/demo/','/demo/','2026-11-01','2026-11-23','DEMO')""")
    item = source_inventory(db, 'GSC')
    assert item['record_count'] == 1 and item['through_date'] == '2026-11-21'
    assert item['data_label'] == 'LIVE'


def test_exact_property_daily_evidence_takes_precedence_over_unscoped_aggregate(db):
    aggregate_rows(db)
    IncrementalSync(db, 'GA4', ga4_scope('999'), 'LIVE').commit('2026-11-21', '2026-11-21', [])
    IncrementalSync(db, 'GA4', ga4_scope('123'), 'DEMO').commit('2026-11-20', '2026-11-20', [])
    item = source_inventory(db, 'GA4')
    assert item['basis'] == 'SCOPED_DAILY' and item['data_label'] == 'DEMO'
    assert item['through_date'] == '2026-11-20'


def test_agent_context_exposes_real_sources_and_crawled_page_without_raw_google_metrics(db):
    aggregate_rows(db)
    db.execute("""INSERT INTO crawled_pages (url,normalized_url,canonical_path,http_status)
        VALUES ('https://htd.net.vn/camera/','https://htd.net.vn/camera/','/camera/',200)""")
    ctx = agent.snapshot(db, 'camera hành trình ô tô')
    assert ctx['counts']['sitemap_urls'] == 0 and ctx['counts']['crawled_pages'] == 1
    assert ctx['counts']['gsc_queries'] == 1 and ctx['counts']['ga4_landing_metrics'] == 1
    assert all(s['available'] for s in ctx['sources'])
    assert ctx['observed_pages'][0]['url'] == 'https://htd.net.vn/camera/'
    assert ctx['pages'] == []  # A crawled URL must never acquire a fake sitemap ID.
    assert ctx['google_configuration']['ga4_property_configured']
    assert ctx['configured_competitor_targets'] == 0
    body = json.dumps(ctx)
    assert all(x not in body for x in ('987654', '765432', 'impressions', 'average_position'))
    assert not db.fetch_all('SELECT * FROM workflow_jobs')


def test_repeated_google_sync_chain_collapses_and_downstream_dependency_is_remapped(db):
    proposed = plan([step(), step('score_opportunities', depends=[1])] +
                    [step('sync_google', {'days': 7}, [n]) for n in range(2, 7)] +
                    [step('inspect', depends=[7])])
    fixed = canonicalize(proposed, agent.snapshot(db), agent.TOOLS)
    assert [s['tool'] for s in fixed['steps']] == ['inspect', 'score_opportunities', 'sync_google', 'inspect']
    assert fixed['steps'][-1]['depends_on'] == [3]
    agent.validate(fixed, agent.snapshot(db))


def test_read_deduplication_preserves_a_new_intervening_dependency(db):
    p = plan([step('sync_google', {'days': 7}), step(), step('sync_google', {'days': 7}, [2])])
    assert len(canonicalize(p, agent.snapshot(db), agent.TOOLS)['steps']) == 3


def test_unavailable_content_and_competitor_methods_are_not_offered_to_local_model(db):
    aggregate_rows(db)
    rid = agent.request_analysis(db, 'Kiểm tra camera hành trình ô tô')
    jid = agent.detail(db, rid)['analysis_job_id']
    assert RuntimeStore(db).claim_job(jid, 'grounding')
    llm = MagicMock()
    llm.generate_with_evidence.return_value = {'status': 'LOCAL_OLLAMA', 'text': json.dumps(plan())}
    assert agent.analyze(db, rid, jid, llm)['status'] == 'SUCCESS'
    call = llm.generate_with_evidence.call_args.kwargs
    schema = call['response_schema']['properties']
    labels = schema['options']['items']['properties']['label']['enum']
    assert agent.TOOLS['sync_sitemap'][0] in labels
    assert agent.TOOLS['plan_content'][0] not in labels
    assert agent.TOOLS['generate_content'][0] not in labels
    assert agent.TOOLS['competitor_audit'][0] not in labels
    prompt = json.loads(call['user_prompt'])
    assert prompt['context']['sources'][0]['available']
    assert call['include_gsc_ga4'] is False


@pytest.mark.parametrize('urls,status', [(0, 'NOT_VERIFIED'), (2, 'COMPLETED')])
def test_sitemap_discovery_runs_only_after_consent_and_empty_response_is_not_success(db, urls, status):
    with patch('services.sitemap_crawler.LiveSitemapCrawler.sync_live_sitemap', return_value={'status': 'SUCCESS', 'urls_synced': urls}) as read:
        rid, key = analyzed(db, plan([step('sync_sitemap')]))
        read.assert_not_called()
        agent.approve(db, rid, key)
        assert run_step(db, rid)['status'] == status
        read.assert_called_once_with()
    assert not db.fetch_all('SELECT * FROM content_master')
    assert not db.fetch_all('SELECT * FROM article_drafts')


def test_local_only_scope_cannot_acquire_sitemap_discovery(db):
    rid = agent.request_analysis(db, 'Chỉ đọc dữ liệu tại máy', allowed_tools=['inspect'])
    ctx = json.loads(agent.detail(db, rid)['context_json'])
    with pytest.raises(ValueError, match='UNSUPPORTED_AGENT_TOOL'):
        agent.validate(plan([step('sync_sitemap')]), ctx)


def test_real_model_misdescription_cannot_hide_saved_live_data_or_promise_scheduling(db):
    aggregate_rows(db)
    ctx = agent.snapshot(db, 'camera hành trình ô tô')
    value = plan([step('sync_google', {'days': 7})] * 5)
    for n, item in enumerate(value['steps']):
        item['depends_on'] = [n] if n else []
    value['analysis'] = 'Không có dữ liệu LIVE, cần cấu hình Google và dữ liệu của đối thủ.'
    value['options'] = [
        {'label': agent.TOOLS['sync_google'][0], 'benefit': 'Đọc dữ liệu của đối thủ', 'limitations': 'Không có dữ liệu LIVE'},
        {'label': agent.TOOLS['analyze_keywords'][0], 'benefit': 'Lập lịch nội dung', 'limitations': 'Chưa có Content Master'},
        {'label': agent.TOOLS['analyze_keywords'][0], 'benefit': 'Viết bài', 'limitations': 'Không có sản phẩm'},
    ]
    value['questions'] = ['Bạn có muốn tôi đồng bộ trước không?']
    fixed = canonicalize(value, ctx, agent.TOOLS)
    assert 'GSC (LIVE): 1 dòng' in fixed['analysis'] and 'GA4 (LIVE): 1 dòng' in fixed['analysis']
    assert len(fixed['options']) == 2
    assert fixed['options'][1]['benefit'].startswith('Trả bảng từ khóa')
    assert 'Không lập lịch hoặc viết bài' in fixed['options'][1]['limitations']
    assert [s['tool'] for s in fixed['steps']] == ['sync_google', 'analyze_keywords']
    assert fixed['steps'][0]['args'] == {'days': 28}
    assert fixed['steps'][1]['depends_on'] == [1]
    assert fixed['questions'] == []
    agent.validate(fixed, ctx)


def test_selected_local_read_contract_never_inherits_an_unrelated_api_step(db):
    ctx = agent.snapshot(db, 'camera hành trình ô tô')
    ctx.update(phase='EXECUTION_PLAN', selected_option={
        'label': agent.TOOLS['inspect'][0], 'benefit': 'Read', 'limitations': 'Local only'})
    value = plan([step('sync_google', {'days': 28})])
    value['options'] = [ctx['selected_option']]
    fixed = canonicalize(value, ctx, agent.TOOLS)
    assert [s['tool'] for s in fixed['steps']] == ['inspect']


def test_keyword_report_uses_scoped_data_without_ai_api_or_content_master(db):
    from core.normalization import get_rolling_date_range
    start, end = get_rolling_date_range(28)
    IncrementalSync(db, 'GSC', gsc_scope(settings.gsc_site_url), 'LIVE').commit(start, end, [
        {'metric_date': end, 'query': 'camera hành trình ô tô',
         'page_url': 'https://htd.net.vn/danh-muc-san-pham/camera-hanh-trinh-o-to/',
         'clicks': 2, 'impressions': 50, 'ctr': .04, 'average_position': 18}])
    rid = agent.request_analysis(db, 'Phân tích camera hành trình ô tô')
    ctx = json.loads(agent.detail(db, rid)['context_json'])
    value = plan([step('analyze_keywords')])
    ctx.update(phase='EXECUTION_PLAN', selected_option=value['options'][0])
    db.execute('UPDATE agent_requests SET context_json=? WHERE request_id=?', (json.dumps(ctx), rid))
    jid = agent.detail(db, rid)['analysis_job_id']
    assert RuntimeStore(db).claim_job(jid, 'keywords')
    llm = MagicMock(); llm.generate_with_evidence.return_value = {'status': 'LOCAL_OLLAMA', 'text': json.dumps(value)}
    result = agent.analyze(db, rid, jid, llm)
    assert result['status'] == 'SUCCESS'
    RuntimeStore(db).finish_job(jid, 'keywords', 'COMPLETED', result)
    agent.approve(db, rid, result['plan_hash'])
    with patch('requests.sessions.Session.request', side_effect=AssertionError('Local report must not call an API')):
        executed = run_step(db, rid)
    assert executed['status'] == 'COMPLETED'
    report = json.loads(executed['result_json'])
    row = next(r for r in report['results'] if r['keyword'] == 'camera hành trình ô tô')
    assert row['clicks'] == 2 and row['impressions'] == 50 and row['GSC average position'] == 18
    assert report['wordpress_writes'] == 0
    assert not db.fetch_all('SELECT * FROM article_drafts')


def test_completed_sync_has_explicit_local_analysis_and_viewing_does_not_run_it(db, monkeypatch):
    import core.db
    import streamlit as st
    from streamlit.testing.v1 import AppTest
    from core.normalization import get_rolling_date_range
    from services.keyword_intelligence import KeywordIntelligence
    monkeypatch.setattr(core.db, 'db_manager', db)
    monkeypatch.setattr(st, 'page_link', MagicMock())
    start, end = get_rolling_date_range(28)
    IncrementalSync(db, 'GSC', gsc_scope(settings.gsc_site_url), 'LIVE').commit(start, end, [
        {'metric_date': end, 'query': 'camera hành trình ô tô',
         'page_url': 'https://htd.net.vn/danh-muc-san-pham/camera-hanh-trinh-o-to/',
         'clicks': 2, 'impressions': 50, 'ctr': .04, 'average_position': 18}])
    row = {'request_id': 'completed-sync', 'status': 'COMPLETED', 'plan': {'steps': [step('sync_google', {'days': 28})]}}
    context = agent.snapshot(db, 'camera hành trình ô tô')

    def view(row, context):
        from core.db import db_manager
        from ui.agent_next_steps import render_after_google_sync
        render_after_google_sync(db_manager, row, context)

    original = KeywordIntelligence.build
    with patch.object(KeywordIntelligence, 'build', autospec=True, side_effect=original) as build:
        app = AppTest.from_function(view, args=(row, context)).run(timeout=10)
        assert not app.exception
        assert not db.fetch_all('SELECT * FROM keyword_intelligence_runs')
        build.assert_not_called()
        next(b for b in app.button if b.key == 'continue_keyword_report_completed-sync').click().run(timeout=10)
        assert not app.exception
        build.assert_called_once()
        assert any('Đã phân tích xong:' in item.value for item in app.success)
        assert len(db.fetch_all('SELECT * FROM keyword_intelligence_runs')) == 1
        values = app.dataframe[0].value
        main = values[values['Từ khóa'] == 'camera hành trình ô tô'].iloc[0]
        assert main['Click'] == 2 and main['Hiển thị'] == 50
        app.run(timeout=10)
        assert not app.exception and build.call_count == 1
        next(b for b in app.button if b.key == 'open_keyword_details_completed-sync').click().run(timeout=10)
        assert not app.exception and build.call_count == 1
        assert any(item.value == 'Chi tiết từ khóa và việc cần làm' for item in app.subheader)
        assert any('50 lượt hiển thị' in item.value for item in app.markdown)
        app.run(timeout=10)
        assert not app.exception and build.call_count == 1
        assert any(item.value == 'Chi tiết từ khóa và việc cần làm' for item in app.subheader)
        next(b for b in app.button if b.key == 'continue_keyword_report_completed-sync').click().run(timeout=10)
        assert not app.exception and build.call_count == 2
        assert any('Dữ liệu không đổi nên dùng lại báo cáo đã lưu.' in item.value for item in app.success)
        assert len(db.fetch_all('SELECT * FROM keyword_intelligence_runs')) == 1
    assert not db.fetch_all('SELECT * FROM workflow_jobs')
    assert not db.fetch_all('SELECT * FROM article_drafts')
    assert not db.fetch_all('SELECT * FROM human_wp_deliveries')
