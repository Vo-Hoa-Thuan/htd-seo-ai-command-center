"""Real local review/export gates; AI transport fixtures are explicitly mocked."""
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from unittest.mock import MagicMock
from zipfile import ZipFile

import pytest

from core.config import settings
from connectors.wordpress import WordPressConnector
from services.agent_draft_delivery import AgentDraftPolicy, AgentDraftDelivery
from services.human_wp_delivery import HumanDraftDelivery
from services.manual_export import ManualExportService, target_kind
from services.operation_status import source_status
from services.incremental_sync import ga4_scope
from tests.test_41_groq_free_review import db
from tests.test_47_agent_auto_draft import reviewed
from tests.test_26_daily_optimization import db as daily_db


def test_local_approval_produces_verified_zip_without_any_cms_receipt(db):
    draft = reviewed(db, 'UPDATE')
    db.execute('UPDATE article_drafts SET wp_post_id=NULL WHERE id=?', (draft,))
    service = ManualExportService(db)
    with pytest.raises(PermissionError):
        service.package(draft)
    service.approve(draft, actor='HTD Editor', user_confirmed=True)
    with ZipFile(BytesIO(service.package(draft))) as archive:
        manifest = json.loads(archive.read('manifest.json'))
        for name, checksum in manifest.items():
            assert sha256(archive.read(name)).hexdigest() == checksum
        meta = json.loads(archive.read('metadata.json'))
        assert meta['cms_write_authorized'] is False
        assert meta['recommended_action'] == 'UPDATE'
        assert meta['target_existing_url'] == 'https://htd.net.vn/reviewed-test/'
        assert json.loads(archive.read('qa_summary.json'))['post_deployment_verified'] is False
    assert db.fetch_one('SELECT status FROM approval_queue ORDER BY id DESC')['status'] == 'LOCAL_APPROVED'
    assert not db.fetch_all('SELECT * FROM agent_wp_deliveries')
    assert not db.fetch_all('SELECT * FROM human_wp_deliveries')


def test_local_approval_finishes_preparation_without_claiming_public_deployment(db):
    from tests.test_47_agent_auto_draft import optimization
    draft = reviewed(db)
    optimization(db, draft)
    db.execute("INSERT INTO workflow_jobs (job_id,job_type,status) VALUES ('mock-job','content_optimization_proposals','APPROVAL_PENDING')")
    db.execute("UPDATE approval_queue SET job_id='mock-job' WHERE draft_id=?", (draft,))
    ManualExportService(db).approve(draft, actor='Editor', user_confirmed=True)
    assert db.fetch_one("SELECT status FROM workflow_jobs WHERE job_id='mock-job'")['status'] == 'COMPLETED'
    assert db.fetch_one('SELECT status FROM content_optimization_runs')['status'] == 'LOCAL_APPROVED'
    assert db.fetch_one('SELECT kanban_status FROM seo_tasks')['kanban_status'] == 'Review'
    assert not db.fetch_all('SELECT * FROM agent_wp_deliveries')


def test_local_approved_draft_still_counts_towards_daily_limit(db, monkeypatch):
    from services.agent_contracts import inventory
    from services.autonomous_seo import run_cycle
    from tests.test_47_agent_auto_draft import optimization
    draft = reviewed(db)
    optimization(db, draft)
    db.execute("UPDATE content_optimization_runs SET status='LOCAL_APPROVED'")
    monkeypatch.setattr(settings, 'autonomous_daily_article_limit', 1)
    assert inventory(db, [])[1] == 0
    planner = MagicMock()
    generator = MagicMock()
    run_cycle(db, 'capacity-test', selected_stts=[1], planner=planner, generator=generator)
    planner.due_items.assert_not_called()
    generator.generate_html_draft.assert_not_called()


def test_same_inputs_never_reprocess_a_locally_approved_draft(daily_db):
    from services.content_optimization import DailyContentOptimization
    from tests.test_26_daily_optimization import fresh, Generator, qa
    fresh(daily_db)
    generator = Generator(daily_db)
    pipeline = qa()
    service = DailyContentOptimization(daily_db, generator, pipeline)
    service.run('first')
    assert generator.calls == 1
    daily_db.execute("UPDATE content_optimization_runs SET status='LOCAL_APPROVED'")
    pipeline.reset_mock()
    assert service.run('after-local-approval')['status'] == 'SKIPPED'
    assert generator.calls == 1
    pipeline.evaluate_15_layers.assert_not_called()


@pytest.mark.parametrize('field,value', [('seo_title', 'changed'), ('html_content', '<p>changed</p>'),
    ('target_existing_url', 'https://htd.net.vn/another-target/'), ('qa_report_json', '{}')])
def test_changed_content_destination_or_qa_invalidates_local_export(db, field, value):
    draft = reviewed(db)
    service = ManualExportService(db)
    service.approve(draft, actor='Editor', user_confirmed=True)
    db.execute(f'UPDATE article_drafts SET {field}=? WHERE id=?', (value, draft))
    with pytest.raises((ValueError, PermissionError)):
        service.package(draft)


@pytest.mark.parametrize('actor,confirmed', [('', True), ('Editor', False)])
def test_local_approval_needs_named_editor_and_confirmation(db, actor, confirmed):
    draft = reviewed(db)
    with pytest.raises(PermissionError):
        ManualExportService(db).approve(draft, actor=actor, user_confirmed=confirmed)


@pytest.mark.parametrize('fault', ['partial_qa', 'expired_proof', 'qa15_pass', 'disabled_reviewer', 'hold', 'merge'])
def test_local_export_cannot_bypass_real_qa_contract(db, monkeypatch, fault):
    draft = reviewed(db)
    if fault == 'partial_qa':
        db.execute('DELETE FROM qa_layer_results WHERE layer_num=7')
    elif fault == 'expired_proof':
        db.execute("UPDATE independent_reviews SET expires_at='2000-01-01 00:00:00 UTC'")
        db.execute("UPDATE qa_review_parts SET expires_at='2000-01-01 00:00:00 UTC'")
    elif fault == 'qa15_pass':
        db.execute("UPDATE qa_layer_results SET status='PASS' WHERE layer_num=15")
    elif fault == 'disabled_reviewer':
        monkeypatch.setattr(settings, 'qa_independent_review_required', False)
    else:
        db.execute('UPDATE article_drafts SET recommended_action=? WHERE id=?', ('HOLD' if fault == 'hold' else 'MERGE_REVIEW', draft))
    with pytest.raises(ValueError):
        ManualExportService(db).approve(draft, actor='Editor', user_confirmed=True)


def test_manual_profile_blocks_both_delivery_policies_and_legacy_transport(db, monkeypatch):
    monkeypatch.setattr(settings, 'manual_review_only', True)
    monkeypatch.setattr(settings, 'allow_human_approved_wp_drafts', True)
    db.execute("INSERT INTO integration_settings (service_name,config_json) VALUES ('agent_draft_policy',?)", (json.dumps({'enabled': True, 'mode': 'DRAFT_ONLY'}),))
    policy = AgentDraftPolicy(db)
    assert not policy.enabled()
    with pytest.raises(PermissionError):
        policy.configure(True, actor='Editor', user_confirmed=True)
    http = MagicMock()
    with pytest.raises(PermissionError, match='MANUAL_REVIEW'):
        HumanDraftDelivery(db, http).approve_and_send(1, user_confirmed=True)
    with pytest.raises(PermissionError):
        AgentDraftDelivery(db, http).send(1)
    connector = WordPressConnector(db, http_session=http, read_only_mode=False)
    assert connector.read_only_mode is True
    http.post.assert_not_called()


def test_ga4_cached_status_is_bound_to_active_property(db, monkeypatch):
    monkeypatch.setattr(settings, 'ga4_property_id', '123')
    for prop, label in [('999', 'LIVE'), ('123', 'DEMO')]:
        db.execute('INSERT INTO sync_watermarks VALUES (?,?,?,?,?,?)', ('GA4', ga4_scope(prop), label, '2026-10-01', '2026-10-31', '2026-11-01 00:00:00 UTC'))
    result = source_status(db, 'GA4')
    assert result['label'].startswith('DEMO') and result['stale']
    assert result['through_date'] == '2026-10-31'


def test_dashboard_uses_scoped_daily_data_and_weighted_keyword_positions(db):
    from connectors.gsc import GSCConnector
    from services.incremental_sync import IncrementalSync, gsc_scope
    from services.operation_status import daily_chart_rows, top10_keyword_count
    scope = gsc_scope(GSCConnector(db)._resolve_active_site_url())
    def metric(day, query, impressions, position, clicks):
        return {'metric_date': day, 'query': query, 'page_url': 'https://htd.net.vn/test/', 'clicks': clicks, 'impressions': impressions, 'ctr': clicks/impressions, 'average_position': position}
    rows = [metric('2026-11-01', 'one', 10, 3, 1), metric('2026-11-01', 'two', 20, 5, 2), metric('2026-11-02', 'one', 100, 20, 1)]
    IncrementalSync(db, 'GSC', scope, 'LIVE').commit('2026-11-01', '2026-11-02', rows)
    IncrementalSync(db, 'GSC', scope, 'DEMO').commit('2026-11-01', '2026-11-02', [metric('2026-11-01', 'demo', 999, 1, 99)])
    chart = daily_chart_rows(db, 'LIVE', 7)
    assert len(chart) == 2 and chart[0]['clicks'] == 3 and chart[0]['impressions'] == 30
    assert chart[0]['average_position'] == pytest.approx(130/30)
    assert top10_keyword_count(db, 'LIVE', 7) == 1


@pytest.mark.parametrize('url,kind', [('https://htd.net.vn/danh-muc-san-pham/camera-hanh-trinh-o-to/', 'PRODUCT_CATEGORY'),
    ('https://htd.net.vn/san-pham/camera-c20/', 'PRODUCT'), ('https://htd.net.vn/huong-dan-camera/', 'ARTICLE')])
def test_htd_content_destinations_are_distinct(url, kind):
    assert target_kind(url) == kind


def test_category_handoff_does_not_direct_editor_to_create_a_blog_post(db):
    draft = reviewed(db, 'UPDATE')
    db.execute("UPDATE article_drafts SET target_existing_url='https://htd.net.vn/danh-muc-san-pham/camera-hanh-trinh-o-to/' WHERE id=?", (draft,))
    # The native-QA fixture must describe the same destination being handed off.
    db.execute("UPDATE qa_evaluations SET target_url='https://htd.net.vn/danh-muc-san-pham/camera-hanh-trinh-o-to/' WHERE draft_id=?", (draft,))
    service = ManualExportService(db)
    service.approve(draft, actor='Editor', user_confirmed=True)
    with ZipFile(BytesIO(service.package(draft))) as archive:
        assert json.loads(archive.read('metadata.json'))['target_kind'] == 'PRODUCT_CATEGORY'
        assert 'Sản phẩm → Danh mục' in archive.read('HUONG_DAN_DANG_BAI.md').decode('utf-8')


def test_old_qa_destination_cannot_authorize_a_new_target_even_after_human_confirmation(db):
    draft = reviewed(db, 'UPDATE')
    db.execute("UPDATE article_drafts SET target_existing_url='https://htd.net.vn/another-page/' WHERE id=?", (draft,))
    with pytest.raises(ValueError, match='URL'):
        ManualExportService(db).approve(draft, actor='Editor', user_confirmed=True)


def test_offline_guard_denies_production_db_and_credentials_without_touching_them(tmp_path, monkeypatch):
    import scripts.offline_guard as guard
    captured = []
    monkeypatch.setattr(guard.sys, 'addaudithook', captured.append)
    guard.install(tmp_path)
    hook = captured[0]
    for event, args in [('sqlite3.connect', (str(tmp_path/'data/htd_seo.db'),)),
                        ('open', (str(tmp_path/'.env'), 'r', 0)),
                        ('open', (str(tmp_path/'secrets/google_client_secret.json'), 'r', 0)),
                        ('sqlite3.connect', ((tmp_path/'data/htd_seo.db').as_uri()+'?mode=ro',))]:
        with pytest.raises(PermissionError, match='OFFLINE_TEST'):
            hook(event, args)
    hook('sqlite3.connect', (str(tmp_path/'isolated.db'),))


def test_planner_rerun_never_duplicates_hold_collection_or_changes_completed_schedule(db):
    from datetime import datetime
    from services.task_planner import TaskPlannerService
    db.execute("INSERT INTO opportunities (target_keyword,target_url,recommended_action) VALUES ('case missing','https://htd.net.vn/case/','HOLD')")
    planner = TaskPlannerService(db)
    planner.generate_60_day_plan(start_date=datetime(2026, 11, 1))
    first = db.fetch_one("SELECT * FROM seo_tasks WHERE recommended_action='HOLD'")
    db.execute("UPDATE seo_tasks SET kanban_status='Done',owner='HTD Editor' WHERE id=?", (first['id'],))
    planner.generate_60_day_plan(start_date=datetime(2026, 12, 1), reschedule_backlog=True)
    rows = db.fetch_all("SELECT * FROM seo_tasks WHERE recommended_action='HOLD'")
    assert len(rows) == 1
    assert rows[0]['due_date'] == first['due_date'] and rows[0]['owner'] == 'HTD Editor'


def test_manual_agent_session_does_not_start_scheduler_or_create_broad_jobs(db, monkeypatch):
    from streamlit.testing.v1 import AppTest
    import core.db
    import ui.sidebar
    from core.automation_runtime import RuntimeStore
    monkeypatch.setattr(settings, 'manual_review_only', True)
    monkeypatch.setattr(settings, 'writer_provider', 'ollama')
    monkeypatch.setattr(core.db, 'db_manager', db)
    monkeypatch.setattr(ui.sidebar, 'db_manager', db)
    RuntimeStore(db).set_state('STOPPED', False)
    app = AppTest.from_file(str(Path(__file__).resolve().parents[1] / 'pages/01_SEO_Agent.py')).run(timeout=10)
    assert not app.exception
    next(b for b in app.button if b.key == 'start_manual_agent').click().run(timeout=10)
    assert not app.exception
    assert RuntimeStore(db).state()['mode'] == 'RUNNING'
    assert RuntimeStore(db).state()['scheduler_enabled'] == 0
    assert not db.fetch_all('SELECT * FROM workflow_jobs')


def test_manual_review_ui_exposes_download_and_hides_remote_delivery_controls(db, monkeypatch):
    from streamlit.testing.v1 import AppTest
    import core.db
    import ui.sidebar
    monkeypatch.setattr(settings, 'manual_review_only', True)
    monkeypatch.setattr(core.db, 'db_manager', db)
    monkeypatch.setattr(ui.sidebar, 'db_manager', db)
    draft = reviewed(db)
    ManualExportService(db).approve(draft, actor='Editor', user_confirmed=True)
    app = AppTest.from_file(str(Path(__file__).resolve().parents[1] / 'pages/08_WordPress_Drafts.py')).run(timeout=10)
    assert not app.exception
    assert app.get('download_button')
    assert not any('WordPress Thật' in b.label or 'Ghi đè' in b.label for b in app.button)


def test_saved_draft_review_request_is_scoped_and_deduplicated(db):
    from unittest.mock import patch
    from services.draft_review import request_review
    from tests.test_23_scheduler_restart import worker
    draft = reviewed(db)
    engine = worker(db)
    with patch.object(engine, 'start_worker') as start:
        first = request_review(db, draft, engine)
        assert request_review(db, draft, engine) == first
    assert start.call_count == 2
    jobs = db.fetch_all('SELECT * FROM workflow_jobs')
    assert len(jobs) == 1 and jobs[0]['job_type'] == 'manual_draft_review'
    assert json.loads(jobs[0]['input_json'])['draft_id'] == draft


def test_full_qa_job_accepts_only_current_reviewed_draft_and_never_delivers(db):
    from datetime import datetime, timedelta, timezone
    from types import SimpleNamespace
    from services.draft_review import run_review, input_hash
    draft = reviewed(db)
    row = db.fetch_one('SELECT * FROM article_drafts WHERE id=?', (draft,))
    inputs = {'draft_id': draft, 'input_hash': input_hash(row), 'deadline_at': (datetime.now(timezone.utc)+timedelta(hours=1)).strftime('%Y-%m-%d %H:%M:%S UTC')}
    pipeline = MagicMock()
    pipeline.evaluate_15_layers.return_value = SimpleNamespace(can_deploy_or_approve=True, overall_status='READY_FOR_APPROVAL')
    result = run_review(db, inputs, 'manual-qa-test', pipeline)
    assert result['status'] == 'SUCCESS' and result['wordpress_writes'] == 0
    assert db.fetch_one('SELECT COUNT(*) n FROM approval_queue')['n'] == 1
    assert not db.fetch_all('SELECT * FROM agent_wp_deliveries')
    assert not db.fetch_all('SELECT * FROM human_wp_deliveries')
    db.execute("UPDATE article_drafts SET html_content='<p>edited</p>' WHERE id=?", (draft,))
    pipeline.reset_mock()
    assert run_review(db, inputs, 'manual-qa-test', pipeline)['status'] == 'BLOCKED'
    pipeline.evaluate_15_layers.assert_not_called()


def test_free_qa_wait_is_bounded_and_does_not_rewrite_article(db):
    from datetime import datetime, timedelta, timezone
    from types import SimpleNamespace
    from services.draft_review import run_review, input_hash
    draft = reviewed(db)
    db.execute("UPDATE article_drafts SET qa_report_json=?,qa_status='PENDING' WHERE id=?", (json.dumps({'independent_review': {'retryable': True, 'reason': 'QA14_PARTS_PENDING'}}), draft))
    row = db.fetch_one('SELECT * FROM article_drafts WHERE id=?', (draft,))
    inputs = {'draft_id': draft, 'input_hash': input_hash(row), 'deadline_at': (datetime.now(timezone.utc)+timedelta(hours=1)).strftime('%Y-%m-%d %H:%M:%S UTC')}
    pipeline = MagicMock()
    pipeline.evaluate_15_layers.return_value = SimpleNamespace(can_deploy_or_approve=False, overall_status='PENDING')
    result = run_review(db, inputs, 'manual-qa-test', pipeline)
    assert result['status'] == 'WAITING' and result['retry_at'] > datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S UTC')
    assert db.fetch_one('SELECT html_content FROM article_drafts WHERE id=?', (draft,))['html_content'] == row['html_content']
    inputs['deadline_at'] = '2000-01-01 00:00:00 UTC'
    pipeline.reset_mock()
    assert run_review(db, inputs, 'manual-qa-test', pipeline)['reason'] == 'MANUAL_QA_DEADLINE_EXPIRED'
    pipeline.evaluate_15_layers.assert_not_called()


def test_viewing_qa_center_with_a_saved_draft_never_runs_reviewer(db, monkeypatch):
    from unittest.mock import patch
    from streamlit.testing.v1 import AppTest
    import core.db
    import ui.sidebar
    from services.qa_pipeline import qa_pipeline
    monkeypatch.setattr(qa_pipeline, 'db', db)
    monkeypatch.setattr(settings, 'manual_review_only', True)
    monkeypatch.setattr(core.db, 'db_manager', db)
    monkeypatch.setattr(ui.sidebar, 'db_manager', db)
    reviewed(db)
    with patch.object(qa_pipeline, 'evaluate_15_layers') as evaluate:
        app = AppTest.from_file(str(Path(__file__).resolve().parents[1] / 'pages/12_QA_Center.py')).run(timeout=10)
    assert not app.exception
    evaluate.assert_not_called()
