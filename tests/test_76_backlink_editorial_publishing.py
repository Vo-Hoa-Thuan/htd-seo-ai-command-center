"""Offline Phase 04 acceptance across the real isolated service boundaries."""
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import Mock

import pytest
from cryptography.fernet import Fernet
from streamlit.testing.v1 import AppTest

from connectors.backlink_providers import ManualSearch
from connectors.backlink_publish_mock import (
    MOCK_ACCOUNTS,
    BloggerMockOAuth,
    MockOAuthConfig,
    MockPublishingHTTP,
    request_for,
)
from core.backlink_storage import LocalBacklinkDatabase
from services.backlink_discovery import BacklinkDiscovery
from services.backlink_editorial import EditorialStudio, format_proposal
from services.backlink_evidence import CAMERA
from services.backlink_outreach import OutreachManager
from services.backlink_publication import Operator, PublicationQueue

REVIEWER = Operator("example-reviewer", "REVIEWER")
EDITOR = Operator("example-editor", "EDITOR")
KEY = "camera hành trình ô tô"
WP = MOCK_ACCOUNTS["WORDPRESS", "wp-demo"]


@pytest.fixture
def local():
    clock = [datetime(2026, 11, 29, tzinfo=UTC)]
    engine = BacklinkDiscovery(now=lambda: clock[0])
    try:
        yield engine, clock
    finally:
        engine.close()


def _prepared(studio, platform="WORDPRESS", kind="EDITORIAL", **kwargs):
    return studio.prepare(platform, kind, KEY, CAMERA, **kwargs)


def _approve(queue, draft, *, action="DRAFT", post="", lifetime=900, platform="WORDPRESS"):
    account = "wp-demo" if platform == "WORDPRESS" else "blogger-demo"
    expected = queue.db.fetch_one("SELECT fingerprint,revision FROM backlink_editorial_drafts WHERE id=?", (draft,))
    return queue.approve(draft, REVIEWER, account, MOCK_ACCOUNTS[platform, account],
                         action=action, post_id=post, confirmed=True, lifetime=lifetime,
                         expected_hash=expected["fingerprint"], expected_revision=expected["revision"])


@pytest.mark.parametrize(("platform", "kind", "field"), [
    ("OTOSAIGON", "INSTALLATION", "category"), ("TINHTE", "TECHNOLOGY", "question"),
    ("BLOGGER", "GUEST_POST", "labels"), ("WORDPRESS", "EDITORIAL", "metadata_suggestion"),
    ("EMAIL", "PARTNERSHIP", "follow_up"), ("EMAIL", "RECOVERY", "follow_up"), ("EMAIL", "OUTREACH", "sender"),
])
def test_fixture_adapters_and_required_evidence_fields(local, platform, kind, field):
    engine, _ = local
    studio = EditorialStudio(engine)
    payload = _prepared(studio, platform, kind)
    identity = studio.save(payload)
    assert studio.save(payload) == identity
    assert field in format_proposal(payload)
    assert payload["audience"] and payload["intent"] and payload["images"] and payload["estimated_tokens"] > 0
    assert CAMERA in json.dumps(format_proposal(payload), ensure_ascii=False)
    assert studio.drafts()[0]["qa"]["warnings"] == ["MISSING_VERIFIED_PRODUCT_EVIDENCE"]


def test_qa_duplicates_unsupported_claim_and_safe_html(local):
    engine, _ = local
    studio = EditorialStudio(engine)
    payload = _prepared(studio)
    studio.save(payload)
    duplicate = dict(payload, title=payload["title"] + " khác")
    studio.save(duplicate)
    assert any("EXACT_DUPLICATE" in row["qa"]["blockers"] for row in studio.drafts())
    near = dict(payload, title="Nội dung kiểm tra", body=payload["body"] + " Mẫu này hữu ích.")
    studio.save(near)
    assert any("NEAR_DUPLICATE" in row["qa"]["blockers"] for row in studio.drafts())
    unsafe = dict(payload, title="Đã lắp đặt 300 FPS", body="<script>alert(1)</script>\n\n" + payload["body"])
    key = studio.save(unsafe)
    target = next(row for row in studio.drafts() if row["id"] == key)
    assert {"UNSUPPORTED_EXPERIENCE_OR_PROMISE", "UNSUPPORTED_SPEC"} <= set(target["qa"]["blockers"])
    assert "<script>" not in format_proposal(unsafe)["content"]
    with pytest.raises(PermissionError, match="CONTENT_QA_BLOCKED"):
        studio.export_preview(key)
    with pytest.raises(ValueError, match="UNSAFE_TEXT"):
        studio.save(dict(payload, body="https://public.example/path?access_token=synthetic"))
    spam = dict(payload, body=("mua backlink " + KEY + " ") * 20)
    key = studio.save(spam)
    report = next(row["qa"] for row in studio.drafts() if row["id"] == key)
    assert {"SPAM_RISK", "KEYWORD_STUFFING"} <= set(report["blockers"])


def test_read_only_verified_evidence_is_not_supplied_by_draft(local):
    engine, _ = local
    studio = EditorialStudio(engine)
    read = Mock(return_value={"DEMO": [
        {"attribute_name": "Tốc độ khung hình", "attribute_value": "30 FPS", "source_file": "VERIFIED_SAMPLE"},
    ]})
    from services.content_generator import ContentGeneratorService
    with pytest.MonkeyPatch.context() as monkeypatch:
        monkeypatch.setattr(ContentGeneratorService, "read_verified_product_facts", read)
        payload = _prepared(studio, product="DEMO")
        assert payload["evidence"][0]["source"] == "VERIFIED_SAMPLE"
        identity = studio.save(dict(payload, title="Tài liệu kiểm tra 60 FPS",
                                     evidence=[{"value": "60 FPS"}]))
        store = next(row for row in studio.drafts() if row["id"] == identity)
        assert "UNSUPPORTED_SPEC" in store["qa"]["blockers"]
        assert store["payload"]["evidence"] == payload["evidence"]


def test_ollama_requires_opt_in_local_budget_and_caches(local, monkeypatch):
    from connectors.ollama_llm import OllamaLLMConnector

    engine, _ = local
    studio = EditorialStudio(engine)
    monkeypatch.delenv("HTD_BACKLINK_ENABLE_OLLAMA", raising=False)
    with pytest.raises(PermissionError, match="BLOCKED_BY_CONFIGURATION"):
        _prepared(studio, mode="OLLAMA")
    mock = Mock(return_value={"status": "LOCAL_OLLAMA", "text": "Một đoạn mẫu kỹ thuật.", "cost_usd": 0})
    monkeypatch.setattr(OllamaLLMConnector, "generate_with_evidence", mock)
    monkeypatch.setenv("HTD_BACKLINK_ENABLE_OLLAMA", "1")
    assert _prepared(studio, mode="OLLAMA") == _prepared(studio, mode="OLLAMA")
    assert mock.call_count == 1 and mock.call_args.kwargs["max_output_tokens"] == 650
    engine.db.execute("INSERT INTO backlink_generation_ledger(cache_key,tokens,created_at) VALUES ('spent',12000,'2026-11-29')")
    with pytest.raises(PermissionError, match="TOKEN_BUDGET_EXCEEDED"):
        _prepared(studio, kind="TECHNOLOGY", mode="OLLAMA")
    mock.assert_called_once()


def test_ollama_failure_preserves_budget_and_allows_explicit_retry(local, monkeypatch):
    from connectors.ollama_llm import OllamaLLMConnector

    engine, clock = local
    studio = EditorialStudio(engine)
    mock = Mock(side_effect=[{"status": "NOT_VERIFIED"},
                             {"status": "LOCAL_OLLAMA", "text": "Nội dung mẫu đã xác nhận.", "cost_usd": 0}])
    monkeypatch.setenv("HTD_BACKLINK_ENABLE_OLLAMA", "1")
    monkeypatch.setattr(OllamaLLMConnector, "generate_with_evidence", mock)
    with pytest.raises(PermissionError, match="LOCAL_GENERATION_NOT_VERIFIED"):
        _prepared(studio, mode="OLLAMA")
    with pytest.raises(PermissionError, match="GENERATION_COOLDOWN"):
        _prepared(studio, mode="OLLAMA")
    clock[0] += timedelta(seconds=60)
    assert _prepared(studio, mode="OLLAMA")["body"] == "Nội dung mẫu đã xác nhận."
    assert mock.call_count == 2
    assert engine.db.fetch_one("SELECT COUNT(*) AS n FROM backlink_generation_ledger")["n"] == 2


def test_blog_fixture_oauth_refresh_is_encrypted_and_actions_distinct(local):
    engine, clock = local
    studio = EditorialStudio(engine)
    draft = studio.save(_prepared(studio, "BLOGGER"))
    absent = PublicationQueue(engine)
    approved = _approve(absent, draft, platform="BLOGGER")
    job = absent.enqueue(approved, REVIEWER)
    with pytest.raises(PermissionError, match="BLOCKED_BY_CONFIGURATION"):
        absent.execute(job, REVIEWER)
    oauth = BloggerMockOAuth(MockOAuthConfig("blogger-demo", "fixture-client"), Fernet.generate_key().decode())
    queue = PublicationQueue(engine, blogger_oauth=oauth)
    assert oauth.blogs("blogger-demo")[0]["id"] == "10001"
    receipt = queue.execute(job, REVIEWER)["receipt"]
    assert receipt["status"] == "DRAFT" and receipt["mode"] == "MOCK"
    initial = engine.db.fetch_one("SELECT encrypted FROM backlink_mock_tokens")["encrypted"]
    assert b"mock-access" not in initial and b"mock-refresh" not in initial
    clock[0] += timedelta(hours=1)
    update = _approve(queue, draft, action="UPDATE", post=receipt["post_id"], platform="BLOGGER")
    assert queue.execute(queue.enqueue(update, REVIEWER), REVIEWER)["state"] == "DRAFT"
    prior = engine.db.fetch_one("SELECT encrypted FROM backlink_mock_tokens")["encrypted"]
    assert initial != prior
    publish = _approve(queue, draft, action="PUBLISH", post=receipt["post_id"], platform="BLOGGER")
    final = queue.enqueue(publish, REVIEWER)
    assert queue.execute(final, REVIEWER)["state"] == "PUBLISHED"
    assert queue.track_published(final, REVIEWER)


def test_approval_wrong_role_account_website_expiry_revocation_and_edit(local):
    engine, clock = local
    studio, queue = EditorialStudio(engine), PublicationQueue(engine)
    payload = _prepared(studio)
    draft = studio.save(payload)
    expected = studio.drafts()[0]["fingerprint"]
    with pytest.raises(PermissionError, match="REVIEWER_REQUIRED"):
        queue.approve(draft, EDITOR, "wp-demo", WP, action="DRAFT", confirmed=True,
                      expected_hash=expected, expected_revision=1)
    with pytest.raises(PermissionError, match="HTD_WORDPRESS_READ_ONLY"):
        queue.approve(draft, REVIEWER, "wp-demo", "https://htd.net.vn", action="DRAFT", confirmed=True,
                      expected_hash=expected, expected_revision=1)
    with pytest.raises(PermissionError, match="DESTINATION_NOT_AUTHORIZED"):
        queue.approve(draft, REVIEWER, "wrong", WP, action="DRAFT", confirmed=True,
                      expected_hash=expected, expected_revision=1)
    with pytest.raises(PermissionError, match="APPROVAL_REVIEW_STALE"):
        queue.approve(draft, REVIEWER, "wp-demo", WP, action="DRAFT", confirmed=True,
                      expected_hash="other", expected_revision=1)
    expired = _approve(queue, draft, lifetime=1)
    clock[0] += timedelta(seconds=1)
    with pytest.raises(PermissionError, match="APPROVAL_INVALID_OR_EXPIRED"):
        queue.enqueue(expired, REVIEWER)
    approved = _approve(queue, draft)
    with pytest.raises(PermissionError, match="APPROVAL_DESTINATION_MISMATCH"):
        queue.enqueue(approved, REVIEWER, account="wrong")
    queue.revoke(approved, REVIEWER)
    with pytest.raises(PermissionError, match="APPROVAL_INVALID_OR_EXPIRED"):
        queue.preview(approved, REVIEWER)
    good = _approve(queue, draft)
    job = queue.enqueue(good, REVIEWER)
    studio.save(dict(payload, title="Tiêu đề mới"), draft)
    with pytest.raises(PermissionError, match="APPROVAL_INVALID_OR_EXPIRED"):
        queue.execute(job, REVIEWER)
    assert engine.db.fetch_one("SELECT COUNT(*) AS n FROM backlink_mock_posts")["n"] == 0
    assert engine.db.fetch_one("SELECT COUNT(*) AS n FROM backlink_editorial_revisions")["n"] == 2


def test_wordpress_ambiguous_no_retry_idempotency_and_emergency_stop(local):
    engine, _ = local
    studio = EditorialStudio(engine)
    draft = studio.save(_prepared(studio))
    with pytest.raises(PermissionError, match="MOCK_TRANSPORT_REQUIRED"):
        PublicationQueue(engine, transport=Mock())
    queue = PublicationQueue(engine, transport=MockPublishingHTTP(ambiguous=True))
    approved = _approve(queue, draft)
    assert queue.preview(approved, REVIEWER)["preview"]["slug"]
    job = queue.enqueue(approved, REVIEWER)
    assert job == queue.enqueue(_approve(queue, draft), REVIEWER)
    queue.emergency_stop(True, REVIEWER)
    with pytest.raises(PermissionError, match="EMERGENCY_STOP_ACTIVE"):
        queue.execute(job, REVIEWER)
    queue.emergency_stop(False, REVIEWER)
    with pytest.raises(PermissionError, match="LIVE_PUBLISHING_NOT_APPROVED"):
        queue.execute(job, REVIEWER, mode="LIVE")
    assert queue.execute(job, REVIEWER)["state"] == "NEEDS_RECONCILIATION"
    assert queue.execute(job, REVIEWER)["state"] == "NEEDS_RECONCILIATION"
    normal = PublicationQueue(engine)
    receipt = normal.reconcile(job, REVIEWER)["receipt"]
    assert receipt["status"] == "DRAFT" and receipt["url"].startswith(WP)
    assert engine.db.fetch_one("SELECT COUNT(*) AS n FROM backlink_mock_posts")["n"] == 1
    request = request_for("WORDPRESS", WP, "DRAFT", "", queue.preview(approved, REVIEWER)["preview"])
    assert request["url"] == WP + "/wp-json/wp/v2/posts" and request["payload"]["status"] == "draft"


def test_wordpress_revisions_a_b_a_have_distinct_update_jobs(local):
    engine, _ = local
    studio, queue = EditorialStudio(engine), PublicationQueue(engine)
    payload = _prepared(studio)
    draft = studio.save(payload)
    created = queue.execute(queue.enqueue(_approve(queue, draft), REVIEWER), REVIEWER)
    post = created["receipt"]["post_id"]
    jobs = []
    for title in ("Bản A", "Bản B", "Bản A"):
        studio.save(dict(payload, title=title), draft)
        job = queue.enqueue(_approve(queue, draft, action="UPDATE", post=post), REVIEWER)
        assert queue.execute(job, REVIEWER)["state"] == "DRAFT"
        jobs.append(job)
    assert len(set(jobs)) == 3
    assert engine.db.fetch_one("SELECT fingerprint FROM backlink_mock_posts WHERE id=?", (post,)) == {
        "fingerprint": studio.drafts()[0]["fingerprint"]
    }


def test_outreach_public_role_mailbox_manual_receipt_and_optout(local):
    engine, clock = local
    manager = OutreachManager(engine)
    url = "https://garage.example/contact"
    with pytest.raises(ValueError, match="PUBLIC_ROLE_MAILBOX_REQUIRED"):
        manager.contact("private@garage.example", url)
    partner = manager.contact("sales@garage.example", url)
    assert manager.contact("SALES@garage.example", url) == partner
    manager.change_status(partner, "REVIEWED", REVIEWER)
    run = engine.discover(KEY, CAMERA, ManualSearch(["garage.example"]))
    details = {"context": "Gara đang có mục hỏi đáp về lắp đặt.", "opportunity": run["id"]}
    draft = manager.draft(partner, "OUTREACH", KEY, CAMERA, **details)
    assert manager.draft(partner, "OUTREACH", KEY, CAMERA, **details) == draft
    with pytest.raises(PermissionError, match="LOST_EVIDENCE_REQUIRED"):
        manager.draft(partner, "RECOVERY", KEY, CAMERA, **details)
    linked = manager.drafts(partner)[0]["draft_id"]
    with pytest.raises(PermissionError, match="USE_OUTREACH_APPROVAL"):
        EditorialStudio(engine).export_preview(linked)
    current = EditorialStudio(engine).drafts()[0]["payload"]
    with pytest.raises(PermissionError, match="OUTREACH_LINKED_DRAFT_IMMUTABLE"):
        EditorialStudio(engine).save(dict(current, title="Bản sửa"), linked)
    assert manager.preview(draft, REVIEWER)["recipient"] == "sales@garage.example"
    with pytest.raises(PermissionError, match="OUTREACH_REVIEW_REQUIRED"):
        manager.preview(draft, REVIEWER, export=True)
    with pytest.raises(PermissionError):
        manager.record_manual_receipt(draft, "receipt-1", REVIEWER)
    preview = manager.preview(draft, REVIEWER)
    manager.approve(draft, REVIEWER, confirmed=True, expected_hash=preview["fingerprint"])
    assert manager.preview(draft, REVIEWER, export=True)["sender"] == "Đại diện HTD"
    manager.record_manual_receipt(draft, "receipt-1", REVIEWER)
    manager.schedule_follow_up(partner, (clock[0] + timedelta(days=3)).date().isoformat(), REVIEWER)
    manager.change_status(partner, "RESPONDED", REVIEWER)
    manager.change_status(partner, "PARTNERSHIP", REVIEWER)
    manager.opt_out(partner, REVIEWER)
    assert manager.partners()[0]["suppressed"] and manager.partners()[0]["follow_up"] is None
    with pytest.raises(PermissionError, match="CONTACT_BLOCKED_OR_SUPPRESSED"):
        manager.draft(partner, "OUTREACH", KEY, CAMERA, **details)
    assert {r["event"] for r in manager.history(partner)} >= {"CONTACTED", "OPT_OUT", "PARTNERSHIP"}


def test_outreach_decline_hides_approved_manual_export(local):
    engine, _ = local
    manager = OutreachManager(engine)
    partner = manager.contact("info@shop.example", "https://shop.example/contact")
    manager.change_status(partner, "REVIEWED", REVIEWER)
    draft = manager.draft(partner, "OUTREACH", KEY, CAMERA, context="Cùng chuẩn bị bài giải đáp cho khách hàng.")
    preview = manager.preview(draft, REVIEWER)
    manager.approve(draft, REVIEWER, confirmed=True, expected_hash=preview["fingerprint"])
    manager.change_status(partner, "DECLINED", REVIEWER)
    with pytest.raises(PermissionError, match="OUTREACH_REVIEW_REQUIRED"):
        manager.preview(draft, REVIEWER, export=True)


def test_persistent_phase03_schema_adds_editorial_without_changing_version(tmp_path):
    engine = BacklinkDiscovery(local_db=LocalBacklinkDatabase(tmp_path))
    run = engine.discover(KEY, CAMERA, ManualSearch(["garage.example"]))
    with engine.db.connect() as conn:
        conn.execute("DROP TABLE backlink_editorial_revisions")
    reopened = BacklinkDiscovery(local_db=LocalBacklinkDatabase(tmp_path))
    assert reopened.db.fetch_one("PRAGMA user_version")["user_version"] == 2
    assert reopened.run(run["id"])
    studio = EditorialStudio(reopened)
    assert studio.save(_prepared(studio)) and len(studio.drafts()) == 1


def test_streamlit_studio_save_preview_and_manual_mock_queue(monkeypatch):
    import streamlit as st
    monkeypatch.setenv("HTD_BACKLINK_MOCK_REVIEWER", "1")
    get_option = st.get_option
    monkeypatch.setattr(st, "get_option", lambda name: "127.0.0.1" if name == "server.address" else get_option(name))
    path = Path(__file__).resolve().parents[1] / "pages/14_Backlink_Discovery.py"
    app = AppTest.from_file(str(path)).run(timeout=20)
    assert not app.exception
    next(w for w in app.selectbox if w.label == "Nền tảng bản nháp").select("WORDPRESS")
    next(w for w in app.button if w.label == "Tạo bản nháp Backlink").click().run(timeout=20)
    next(w for w in app.checkbox if w.label == "Tôi đã đọc đúng phiên bản và xác nhận thao tác MOCK").check()
    next(w for w in app.button if w.label == "Duyệt thao tác MOCK").click().run(timeout=20)
    next(w for w in app.button if w.label == "Đưa vào hàng đợi MOCK").click().run(timeout=20)
    next(w for w in app.button if w.label == "Chạy mục đã duyệt (MOCK)").click().run(timeout=20)
    assert not app.exception
    assert any('"status": "DRAFT"' in item.value for item in app.json)


def test_human_publication_receipt_requires_review_and_stays_unverified(local):
    engine, _ = local
    studio = EditorialStudio(engine)
    args = (KEY,CAMERA,"https://review.example/post","article-1","OTHER")
    with pytest.raises(PermissionError):
        studio.record_publication_receipt(*args, EDITOR, confirmed=True)
    with pytest.raises(PermissionError):
        studio.record_publication_receipt(*args, REVIEWER)
    assert studio.record_publication_receipt(*args, REVIEWER, confirmed=True)
    assert not studio.record_publication_receipt(*args, REVIEWER, confirmed=True)
    receipt, = EditorialStudio(engine).publication_receipts(KEY, CAMERA)
    assert receipt["label"] == "IMPORTED" and receipt["review"] == "HUMAN_REVIEWED"
    assert receipt["verification"] == "UNVERIFIED"
