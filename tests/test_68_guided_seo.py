"""Guided journey: explicit start, real local evidence, bounded read tools."""
import json
import uuid
from unittest.mock import MagicMock, patch

import pytest

from core.config import settings
from core.db import utc_now_iso
from core.automation_runtime import RuntimeStore
from core.normalization import get_rolling_date_range
from services import seo_agent as agent
from services import guided_seo as guided
from services.incremental_sync import IncrementalSync, gsc_scope
from tests.test_67_agent_source_grounding import db
from tests.test_42_seo_agent import plan, step, engine

URL = 'https://htd.net.vn/danh-muc-san-pham/camera-hanh-trinh-o-to/'


@pytest.fixture
def parent(db, monkeypatch):
    monkeypatch.setattr(settings, 'manual_review_only', True)
    start, end = get_rolling_date_range(28)
    IncrementalSync(db, 'GSC', gsc_scope(settings.gsc_site_url), 'LIVE').commit(start, end, [
        {'metric_date': end, 'query': 'camera hành trình ô tô', 'page_url': URL,
         'clicks': 2, 'impressions': 50, 'ctr': .04, 'average_position': 18}])
    ctx = agent.snapshot(db, 'camera hành trình ô tô')
    value = plan([step('sync_google', {'days': 28})])
    ctx.update(phase='EXECUTION_PLAN', selected_option=value['options'][0])
    rid, jid, analysis_id = (uuid.uuid4().hex for _ in range(3))
    key = agent.digest([agent.VERSION, 'camera hành trình ô tô', ctx, value])
    now = utc_now_iso()
    db.execute("INSERT INTO workflow_jobs (job_id,job_type,status) VALUES (?,'agent_analysis','COMPLETED')", (analysis_id,))
    db.execute("INSERT INTO agent_requests (request_id,user_request,status,context_json,plan_json,plan_hash,analysis_job_id,approved_at,created_at,updated_at) VALUES (?,'camera hành trình ô tô','APPROVED',?,?,?,?,?,?,?)",
               (rid, json.dumps(ctx), json.dumps(value), key, analysis_id, now, now, now))
    db.execute("INSERT INTO workflow_jobs (job_id,job_type,status,result_json) VALUES (?,'agent_step','COMPLETED',?)", (jid, json.dumps({'status': 'SUCCESS'})))
    db.execute('INSERT INTO agent_steps VALUES (?,1,?)', (rid, jid))
    return rid


def tools(db, *, sitemap_count=2):
    def read_sitemap(**kwargs):
        if sitemap_count:
            db.execute("INSERT OR IGNORE INTO sitemap_urls (url,normalized_url,canonical_path) VALUES ('https://htd.net.vn/camera-hanh-trinh-3-mat/','https://htd.net.vn/camera-hanh-trinh-3-mat/','/camera-hanh-trinh-3-mat/')")
        return {'status': 'SUCCESS', 'urls_synced': sitemap_count}

    def read_landing(url, **kwargs):
        from services.page_auditor import PageAuditorService
        return PageAuditorService(db).audit_html_payload(url, 200,
            '<html><head><title>Camera hành trình ô tô HTD</title><link rel="canonical" href="' + URL + '"></head>'
            '<body><main><h1>Camera hành trình ô tô</h1><p>Thông tin camera HTD.</p></main></body></html>', in_sitemap=False)
    return patch('services.sitemap_crawler.LiveSitemapCrawler.sync_live_sitemap', side_effect=read_sitemap), patch('services.page_auditor.PageAuditorService.crawl_live_url', side_effect=read_landing)


def execute(db, job_id):
    runner = engine(db)
    runner._execute_job(db.fetch_one('SELECT * FROM workflow_jobs WHERE job_id=?', (job_id,)))
    return db.fetch_one('SELECT * FROM workflow_jobs WHERE job_id=?', (job_id,))


def test_request_is_idempotent_and_never_runs_reads_before_explicit_start(db, parent):
    first, second = tools(db)
    with first as sitemap, second as landing:
        jid = guided.request_audit(db, parent)
        assert guided.request_audit(db, parent) == jid
        sitemap.assert_not_called(); landing.assert_not_called()
    assert guided.latest(db, parent)['status'] == 'PENDING'
    assert not db.fetch_all('SELECT * FROM keyword_editorial_roadmaps')


def test_one_job_reads_site_builds_report_and_plan_without_scheduling_or_writing(db, parent):
    first, second = tools(db)
    with first as sitemap, second as landing:
        jid = guided.request_audit(db, parent)
        result = execute(db, jid)
        assert result['status'] == 'COMPLETED'
        sitemap.assert_called_once_with(sitemap_url=settings.target_sitemap_url, max_depth=2)
        landing.assert_called_once_with(URL, in_sitemap=False)
    body = json.loads(result['result_json'])
    assert len(body['stages']) == 4 and all(s['status'] == 'DONE' for s in body['stages'])
    assert body['missing_inputs'][0]['code'] == 'PRODUCT_FACTS'
    assert body['cms_writes'] == 0 and body['content_generated'] is False
    assert len(db.fetch_all('SELECT * FROM keyword_editorial_roadmaps')) == 1
    assert guided.request_audit(db, parent) == jid
    for table in ('seo_tasks', 'article_drafts', 'category_proposals', 'token_usage_log', 'human_wp_deliveries'):
        assert not db.fetch_all('SELECT * FROM ' + table)


def test_empty_sitemap_is_partial_and_does_not_block_other_evidence(db, parent):
    first, second = tools(db, sitemap_count=0)
    with first, second:
        result = execute(db, guided.request_audit(db, parent))
    assert result['status'] == 'PARTIAL'
    body = json.loads(result['result_json'])
    assert body['landing']['http_status'] == 200 and body['report_id'] and body['roadmap_id']
    assert 'SITEMAP' in [m['code'] for m in body['missing_inputs']]


def test_changed_parent_binding_never_calls_read_tools(db, parent):
    jid = guided.request_audit(db, parent)
    db.execute("UPDATE agent_requests SET plan_hash='changed' WHERE request_id=?", (parent,))
    first, second = tools(db)
    with first as sitemap, second as landing:
        assert execute(db, jid)['status'] == 'BLOCKED'
        sitemap.assert_not_called(); landing.assert_not_called()


def test_stop_between_stages_does_not_continue_to_landing(db, parent):
    def stop(**kwargs):
        RuntimeStore(db).set_state('STOPPED', False)
        return {'status': 'SUCCESS', 'urls_synced': 2}
    with patch('services.sitemap_crawler.LiveSitemapCrawler.sync_live_sitemap', side_effect=stop), patch('services.page_auditor.PageAuditorService.crawl_live_url') as landing:
        assert execute(db, guided.request_audit(db, parent))['status'] == 'PENDING'
        landing.assert_not_called()
    assert RuntimeStore(db).state()['mode'] == 'STOPPED'


def test_guided_ui_stays_on_agent_and_shows_only_required_input_after_work(db, parent, monkeypatch):
    from streamlit.testing.v1 import AppTest
    import core.db
    monkeypatch.setattr(core.db, 'db_manager', db)
    worker = MagicMock()
    row = agent.detail(db, parent); ctx = json.loads(row['context_json'])

    def view(row, ctx, worker):
        from core.db import db_manager
        from ui.guided_seo import render_guided_seo
        render_guided_seo(db_manager, row, ctx, worker)

    app = AppTest.from_function(view, args=(row, ctx, worker)).run(timeout=10)
    assert not app.exception and len(app.button) == 1
    assert guided.latest(db, parent) is None
    next(b for b in app.button if b.key.startswith('guided_start_')).click().run(timeout=10)
    assert not app.exception
    worker.start_worker.assert_called_once_with(restore_only=True)
    first, second = tools(db)
    with first, second:
        execute(db, guided.latest(db, parent)['job_id'])
    app.run(timeout=10)
    assert not app.exception
    assert app.get('file_uploader')
    assert any('Cần bạn bổ sung một đầu vào' in w.value for w in app.warning)
    assert not any('Chọn phương án' in b.label or 'Growth Center' in b.label for b in app.button)
