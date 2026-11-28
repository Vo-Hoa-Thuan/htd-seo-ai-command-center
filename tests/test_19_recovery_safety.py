"""Recovery regressions: all writes use injected HTTP mocks and temporary SQLite."""
import hashlib
import json
import sqlite3
import threading
import time
from unittest.mock import MagicMock, patch

import pytest

from connectors.ga4 import GA4Connector
from connectors.gsc import GSCConnector
from connectors.wordpress import WordPressConnector, WordPressUpdateError
from core.approvals import approve_draft, require_approval
from core.db import DatabaseManager
from core.orchestrator import WorkflowOrchestrator, JobStatus
from core.scheduler import JobScheduler
from services.qa_pipeline import Advanced15LayerQAPipeline
from services.page_auditor import PageAuditorService
from core.config import settings


@pytest.fixture
def db(tmp_path):
    value = DatabaseManager(tmp_path / "test.db")
    value.init_db()
    return value


@pytest.fixture
def orch(db):
    value = object.__new__(WorkflowOrchestrator)
    value._initialized = False
    value.__init__(db)
    yield value
    value.stop_worker()


def draft(db, action="NEW", post_id=None):
    html = "<article><p>Nội dung tiếng Việt đã được kiểm tra.</p></article>"
    report = json.dumps({"overall_status": "PASS", "content_hash": hashlib.sha256(html.encode()).hexdigest(), "can_deploy_or_approve": True})
    return db.execute("INSERT INTO article_drafts (search_intent,wp_category,primary_keyword,seo_title,slug,meta_description,html_content,qa_status,qa_report_json,recommended_action,target_existing_url,wp_post_id) VALUES ('Informational','HƯỚNG DẪN','kiểm tra','Tiêu đề','kiem-tra','Mô tả',?,'PASS',?,?,?,?)",
                      (html, report, action, "https://htd.net.vn/kiem-tra/", post_id))


def approve(db, draft_id, mock=True, post_id=None):
    approve_draft(db, draft_id, actor="human-test", user_confirmed=True, mock_mode=mock, post_id=post_id)


def test_approval_required_and_rejection_blocks(db):
    d = draft(db)
    wp = WordPressConnector(db)
    with pytest.raises(PermissionError):
        wp.push_or_update_draft(d, user_confirmed=True, mock_mode=True)
    approve(db, d)
    db.execute("UPDATE approval_queue SET status = 'REJECTED' WHERE draft_id = ?", (d,))
    with pytest.raises(PermissionError):
        wp.push_or_update_draft(d, user_confirmed=True, mock_mode=True)


@pytest.mark.parametrize("column,value", [("html_content", "Changed"), ("seo_title", "New title"), ("target_existing_url", "https://htd.net.vn/other/"), ("wp_post_id", 77)])
def test_stale_approval_is_rejected(db, column, value):
    d = draft(db)
    approve(db, d, mock=False)
    db.execute(f"UPDATE article_drafts SET {column} = ? WHERE id = ?", (value, d))
    current = db.fetch_one("SELECT * FROM article_drafts WHERE id = ?", (d,))
    with pytest.raises((ValueError, PermissionError)):
        require_approval(db, current, post_id=current.get("wp_post_id"), mock_mode=False)


def test_qa_failure_blocks_approval(db):
    d = draft(db)
    db.execute("UPDATE article_drafts SET qa_status = 'BLOCK' WHERE id = ?", (d,))
    with pytest.raises(ValueError):
        approve(db, d)


def test_update_missing_post_id_never_creates_post(db):
    d = draft(db, action="UPDATE")
    http = MagicMock()
    with pytest.raises(WordPressUpdateError):
        WordPressConnector(db, http_session=http).push_or_update_draft(d, user_confirmed=True)
    http.post.assert_not_called()


def test_read_only_blocks_write_and_live_rollback(db):
    d = draft(db)
    http = MagicMock()
    wp = WordPressConnector(db, http_session=http, read_only_mode=True)
    with pytest.raises(PermissionError):
        wp.push_or_update_draft(d, user_confirmed=True)
    with pytest.raises(PermissionError):
        wp.rollback_draft(d)
    http.post.assert_not_called()


def test_mock_deploy_and_rollback_never_verify_live(db, orch):
    d = draft(db)
    db.execute("INSERT INTO article_versions (draft_id,version_number,html_content,created_by) VALUES (?,1,'<p>Original</p>','test')", (d,))
    approve(db, d)
    result = orch.deploy_approved_draft(d, user_confirmed=True, mock_mode=True)
    assert result["deploy_result"]["mode"] == "LOCAL_MOCK"
    assert result["post_deployment_qa"]["status"] == "NOT_APPLICABLE"
    assert orch.rollback_deployed_draft(d, mock_mode=True)["status"] == "SUCCESS"
    assert db.fetch_one("SELECT html_content FROM article_drafts WHERE id = ?", (d,))["html_content"] == "<p>Original</p>"


@pytest.mark.parametrize("status", [429, 500])
def test_wordpress_http_errors_do_not_record_success(db, status):
    d = draft(db)
    approve(db, d, mock=False)
    http = MagicMock()
    http.post.return_value.status_code = status
    http.post.return_value.text = "mock failure"
    wp = WordPressConnector(db, username="test", app_password="mock-password", read_only_mode=False, http_session=http)
    with pytest.raises(RuntimeError):
        wp.push_or_update_draft(d, user_confirmed=True)
    assert db.fetch_one("SELECT wp_post_id FROM article_drafts WHERE id = ?", (d,))["wp_post_id"] is None


def test_start_all_twice_and_pause_preserve_jobs(orch, db):
    with patch.object(orch, "start_worker"):
        first = orch.start_all_seo_automation()
        orch.pause_all()
        second = orch.start_all_seo_automation()
    assert first["jobs_submitted"] == 6
    assert second["jobs_submitted"] == 0
    assert db.fetch_one("SELECT COUNT(*) AS n FROM workflow_jobs")["n"] == 6


def test_terminal_history_is_preserved(orch):
    first = orch.submit_job("db_backup", deduplicate_key="same")
    orch.update_job_status(first, JobStatus.COMPLETED, result={"checkpoint": 1})
    second = orch.submit_job("db_backup", deduplicate_key="same")
    assert first != second
    assert orch.submit_job("db_backup", deduplicate_key="same") == second
    assert json.loads(orch.get_job_status(first)["result_json"]) == {"checkpoint": 1}


@pytest.mark.parametrize("status,expected", [("PARTIAL", "PARTIAL"), ("UNKNOWN_JOB_TYPE", "FAILED"), ("BLOCKED_BY_CONFIGURATION", "BLOCKED"), ("APPROVAL_PENDING", "APPROVAL_PENDING")])
def test_worker_uses_real_result_status(orch, status, expected):
    job_id = orch.submit_job("custom")
    with patch.object(orch, "_dispatch_handler", return_value={"status": status}):
        orch._execute_job(orch.get_job_status(job_id))
    assert orch.get_job_status(job_id)["status"] == expected


def test_restart_recovers_only_within_retry_limit(orch, db):
    job_id = orch.submit_job("custom", max_attempts=1)
    db.execute("UPDATE workflow_jobs SET status='RUNNING', attempts=1 WHERE job_id=?", (job_id,))
    assert orch.recover_on_startup() == 1
    assert orch.get_job_status(job_id)["status"] == "FAILED"


def test_missing_credentials_are_blocked(orch):
    with patch("connectors.gsc.GSCConnector.test_connection", return_value=(False, "DEMO", "missing")), patch("connectors.ga4.GA4Connector.test_connection", return_value=(False, "DEMO", "missing")):
        result = orch._handle_gsc_sync({"days": 7})
    assert result["status"] == "BLOCKED_BY_CONFIGURATION"
    assert result["rows_synced"] == 0
    assert result["data_label"] == "NONE"


def test_google_live_handlers_use_connectors_and_surface_api_error(orch):
    with patch("connectors.gsc.GSCConnector") as gsc, patch("connectors.ga4.GA4Connector") as ga4:
        for factory in (gsc, ga4):
            factory.return_value.test_connection.return_value = (True, "LIVE", "mock transport")
        gsc.return_value.sync_incremental.return_value = {"status": "SUCCESS", "data_label": "LIVE", "rows_processed": 2}
        ga4.return_value.sync_incremental.return_value = {"status": "ERROR", "data_label": "LIVE_ERROR", "message": "HTTP 429"}
        result = orch._handle_gsc_sync({"days": 7})
        gsc.return_value.sync_incremental.assert_called_once_with(days=7, lookback=3)
        ga4.return_value.sync_incremental.assert_called_once_with(days=7, lookback=3)
    assert result["status"] == "PARTIAL"


def test_overlapping_metrics_are_not_added_or_mixed(db):
    gsc, ga4 = GSCConnector(db), GA4Connector(db)
    rows = [{"query": "test", "page_url": "https://htd.net.vn/test/", "clicks": 10, "impressions": 100}]
    for start, end in (("2026-10-01", "2026-10-28"), ("2026-10-02", "2026-10-29")):
        gsc._ingest_gsc_query_rows(rows, start, end, "LIVE")
        ga4.ingest_landing_rows([{"landing_page_path": "/test/", "sessions": 20}], start, end, "LIVE")
    gsc._ingest_gsc_query_rows(rows, "2026-10-02", "2026-10-29", "LIVE")
    joined = ga4.get_joined_gsc_ga4_by_url()
    assert joined[0]["gsc_clicks"] == 10
    assert joined[0]["ga4_organic_sessions"] == 20
    with pytest.raises(ValueError, match="label collision"):
        gsc._ingest_gsc_query_rows(rows, "2026-10-02", "2026-10-29", "DEMO")


def test_sqlite_temporary_lock_does_not_fork_database(db):
    connection = sqlite3.connect(db.db_path, check_same_thread=False)
    connection.execute("BEGIN EXCLUSIVE")
    release = threading.Timer(.1, connection.commit)
    release.start()
    try:
        db.execute("INSERT INTO audit_logs (actor,action_type,entity_type) VALUES ('test','lock-test','test')")
    finally:
        release.join(timeout=1)
        connection.close()
    assert db._use_temp_mirror is not True
    assert db.fetch_one("SELECT COUNT(*) AS n FROM audit_logs WHERE action_type='lock-test'")["n"] == 1


def test_paused_full_audit_returns_immediately(orch, db):
    db.execute("INSERT INTO sitemap_urls (url,normalized_url,canonical_path) VALUES ('https://htd.net.vn/test/','https://htd.net.vn/test','/test/')")
    orch.pause_all()
    started = time.monotonic()
    with patch("services.page_auditor.PageAuditorService.crawl_live_url") as crawl:
        result = orch._handle_technical_audit({"scope": "full"})
    assert result["status"] == "PAUSED"
    assert time.monotonic() - started < 1
    crawl.assert_not_called()


def test_full_audit_does_not_report_success_for_errors(orch, db):
    for i in range(51):
        db.execute("INSERT INTO sitemap_urls (url,normalized_url,canonical_path) VALUES (?,?,?)", (f"https://htd.net.vn/{i}/", f"https://htd.net.vn/{i}", f"/{i}/"))
    with patch("services.page_auditor.PageAuditorService.crawl_live_url", return_value={"http_status": 500}) as crawl:
        result = orch._handle_technical_audit({"scope": "full", "rate_limit_seconds": 0})
    assert crawl.call_count == 51
    assert result["status"] == "PARTIAL"
    assert result["errors"] == 51


def test_qa15_predeployment_and_fact_remediation_are_honest(db):
    qa = Advanced15LayerQAPipeline(db)
    assert qa.run_layer_15_post_deployment("<p>Content</p>", is_post_deployment=False).status == "NOT_APPLICABLE"
    for code in ("FAQ", "EXAGGERATED_WARRANTY", "IMAGE_PLACEHOLDER"):
        html, changed = qa.apply_targeted_remediation("<p>Original</p>", code)
        assert html == "<p>Original</p>" and not changed
    review = qa.run_layer_14_independent_review({}, [])
    assert review.layer_type == "RULE_BASED"
    assert review.details["llm_reviewed"] is False


def test_scheduler_due_dedup_and_shutdown(db, orch):
    from core.automation_runtime import RuntimeStore
    RuntimeStore(db).set_state('RUNNING',True)  # Explicit saved intent; viewing UI is not authorization.
    sched = object.__new__(JobScheduler)
    sched._initialized = False
    sched.__init__()
    sched.db = db
    with patch("core.scheduler.orchestrator", orch), patch.object(orch, "start_worker"):
        assert len(sched.check_and_trigger()) == 8
        assert sched.check_and_trigger() == []
    with patch.object(sched, "check_and_trigger", return_value=[]):
        sched.start_background_scheduler()
        first = sched._scheduler_thread
        sched.start_background_scheduler()
        assert sched._scheduler_thread is first
        sched.stop_background_scheduler()
        assert not first.is_alive()


def test_robots_disallow_prevents_page_fetch(db):
    http = MagicMock(status_code=200, text="User-agent: *\nDisallow: /private/")
    auditor = PageAuditorService(db, rate_limit_seconds=0)
    with patch("services.page_auditor.requests.get", return_value=http) as request:
        result = auditor.crawl_live_url("https://htd.net.vn/private/post/")
    assert result["error"] == "ROBOTS_DISALLOWED_OR_UNAVAILABLE"
    assert request.call_count == 1
    assert request.call_args[0][0].endswith("/robots.txt")


def test_offsite_redirect_is_never_fetched(db):
    auditor = PageAuditorService(db, rate_limit_seconds=0)
    response = MagicMock(status_code=302, headers={"Location": "https://outside.invalid/"})
    with patch("services.page_auditor.requests.get", return_value=response) as request:
        with pytest.raises(ValueError, match="allowed crawl host"):
            auditor._get_allowed("https://htd.net.vn/test/", {})
    assert request.call_count == 1


def test_crawler_respects_timeout_and_finite_retry(db):
    import requests
    auditor = PageAuditorService(db, rate_limit_seconds=0)
    auditor._robots_allowed = lambda url: True
    with patch("services.page_auditor.requests.get", side_effect=requests.Timeout), patch("services.page_auditor.time.sleep"):
        result = auditor.crawl_live_url("https://htd.net.vn/test/")
    assert result["http_status"] == 0
    assert result["technical_indexability"] == "CRAWL_TIMEOUT_OR_OFFLINE"


def test_worker_errors_are_bounded_and_cancel_is_final(orch):
    job_id = orch.submit_job("failure", max_attempts=2)
    with patch.object(orch, "_dispatch_handler", side_effect=RuntimeError("mock error")):
        for _ in range(2):
            orch._execute_job(orch.get_job_status(job_id))
    assert orch.get_job_status(job_id)["status"] == "FAILED"
    assert orch.get_job_status(job_id)["attempts"] == 2
    second = orch.submit_job("cancel-me")
    def cancelled(*args):
        orch.cancel_job(second)
        raise RuntimeError("Cancelled while handler was running")
    with patch.object(orch, "_dispatch_handler", side_effect=cancelled):
        orch._execute_job(orch.get_job_status(second))
    assert orch.get_job_status(second)["status"] == "CANCELLED"


def test_missing_dependency_blocks_job(orch):
    job_id = orch.submit_job("custom", dependencies=["missing"])
    assert orch._fetch_next_executable_job() is None
    assert orch.get_job_status(job_id)["status"] == "BLOCKED"


def test_qa_cache_has_ttl_and_context(db):
    qa = Advanced15LayerQAPipeline(db)
    kwargs = dict(html_content="<p>Minimal</p>", primary_keyword="test", draft_id=None, target_url="https://htd.net.vn/test/")
    # A real draft ID is required by the persistence foreign key.
    d = draft(db)
    kwargs["draft_id"] = d
    first = qa.evaluate_15_layers(**kwargs)
    assert not first.from_cache
    assert qa.evaluate_15_layers(**kwargs).from_cache
    assert not qa.evaluate_15_layers(**kwargs, is_post_deployment=True).from_cache
    db.execute("UPDATE qa_evaluations SET evaluated_at = '2000-01-01 00:00:00 UTC'")
    assert not qa.evaluate_15_layers(**kwargs).from_cache


def test_sqlite_backup_is_consistent(db, orch):
    result = orch._handle_db_backup({})
    assert result["status"] == "SUCCESS"
    with sqlite3.connect(result["backup_path"]) as backup:
        assert backup.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert backup.execute("SELECT COUNT(*) FROM websites").fetchone()[0] == 1


def test_live_mock_update_snapshot_and_rollback(db):
    d = draft(db, action="UPDATE", post_id=42)
    approve(db, d, mock=False)
    html = db.fetch_one("SELECT html_content FROM article_drafts WHERE id=?", (d,))["html_content"]
    original = "<p>Original remote content</p>"
    http = MagicMock()
    http.get.return_value.status_code = 200
    http.get.return_value.json.return_value = {"id": 42, "status": "draft", "title": {"raw": "Original title"}, "content": {"raw": original}, "excerpt": {"raw": "Original excerpt"}, "slug": "original", "meta": {"rank_math_description": "Original description"}}
    http.post.return_value.status_code = 200
    http.post.return_value.json.return_value = {"id": 42, "status": "draft", "link": "https://htd.net.vn/test/"}
    wp = WordPressConnector(db, username="mock", app_password="mock-password", read_only_mode=False, http_session=http)
    result = wp.push_or_update_draft(d, user_confirmed=True)
    assert result["previous_backup_saved"]
    assert db.fetch_one("SELECT html_content FROM article_versions WHERE draft_id=? AND created_by='WP_BACKUP'", (d,))["html_content"] == original
    assert http.post.call_args.kwargs["json"]["content"] == html
    with pytest.raises(PermissionError, match="human confirmation"):
        wp.rollback_draft(d)
    http.get.return_value.json.return_value = {"id": 42, "status": "draft", "content": {"raw": html}}
    rollback = wp.rollback_draft(d, user_confirmed=True)
    assert rollback["mode"] == "LIVE"
    assert http.post.call_args.kwargs["json"]["content"] == original
    restored = db.fetch_one("SELECT html_content,qa_status FROM article_drafts WHERE id=?", (d,))
    assert restored == {"html_content": original, "qa_status": "PENDING"}


def test_changed_or_published_remote_cannot_be_rolled_back(db):
    d = draft(db, post_id=42)
    approve(db, d, mock=False)
    snapshot = json.dumps({"post_id": 42, "title": "Old", "content": "Old", "excerpt": "", "slug": "old", "meta": {}})
    db.execute("INSERT INTO article_versions (draft_id,version_number,html_content,change_reason,created_by) VALUES (?,1,'Old',?,'WP_BACKUP')", (d, snapshot))
    http = MagicMock()
    http.get.return_value.status_code = 200
    http.get.return_value.json.return_value = {"id": 42, "status": "publish", "content": {"raw": "Changed"}}
    wp = WordPressConnector(db, username="mock", app_password="mock-password", read_only_mode=False, http_session=http)
    with pytest.raises(PermissionError, match="published"):
        wp.rollback_draft(d, user_confirmed=True)
    http.get.return_value.json.return_value["status"] = "draft"
    with pytest.raises(PermissionError, match="changed"):
        wp.rollback_draft(d, user_confirmed=True)
    http.post.assert_not_called()


def test_packaging_omits_private_data_and_preserves_code(tmp_path, monkeypatch):
    import zipfile
    from scripts import package_zip
    files = {"app.py": "# app", "core/token_budget.py": "# required code", ".env": "DUMMY_SECRET=private",
             "secrets/token.json": "private", "data/database.db": "private", "data/backups/source.zip": "private",
             "sample_data/MASTER_PRODUCT.xlsx": "private", "unknown-private.txt": "private", "docs/screenshots/private.png": "private"}
    for name, content in files.items():
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content)
    output = tmp_path / "source.zip"
    monkeypatch.setattr(package_zip, "ROOT_DIR", tmp_path)
    monkeypatch.setattr(package_zip, "OUTPUT_ZIP", output)
    package_zip.make_archive()
    with zipfile.ZipFile(output) as archive:
        assert set(archive.namelist()) == {"app.py", "core/token_budget.py"}
    with pytest.raises(FileExistsError):
        package_zip.make_archive()


@pytest.mark.parametrize("source_path", ["app.py", "pages/01_Dashboard.py"])
def test_dashboard_does_not_sum_overlapping_snapshots(db, source_path):
    import ast
    from pathlib import Path
    from core.normalization import get_rolling_date_range
    from datetime import date, timedelta
    start, end = get_rolling_date_range(days=28)
    rows = [{"query": "test", "page_url": "https://htd.net.vn/test/", "clicks": 10, "impressions": 100}]
    GSCConnector(db)._ingest_gsc_query_rows(rows, start, end, "LIVE")
    rows[0]["clicks"] = 7
    GSCConnector(db)._ingest_gsc_query_rows(rows, (date.fromisoformat(start) + timedelta(days=1)).isoformat(), end, "LIVE")
    path = Path(__file__).resolve().parents[1] / source_path
    function = next(node for node in ast.parse(path.read_text(encoding="utf-8")).body
                    if isinstance(node, ast.FunctionDef) and node.name == "_fetch_gsc_summary")
    scope = {"db_manager": db}
    exec(compile(ast.Module(body=[function], type_ignores=[]), str(path), "exec"), scope)
    result = scope["_fetch_gsc_summary"]("LIVE", 28)
    assert result["total_clicks"] == 7
    assert result["total_impr"] == 100
    assert result["weighted_ctr"] == .07
