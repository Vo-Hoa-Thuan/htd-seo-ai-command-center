"""Local campaign delivery, lease recovery, and measured growth evidence."""
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from connectors.backlink_publish_mock import MockPublishingHTTP
from core.backlink_storage import LocalBacklinkDatabase
from services.backlink_campaign import CampaignWorkflow
from services.backlink_campaign_queue import LEASE, LOCAL_TZ, STAGES, TIMEOUT
from services.backlink_discovery import BacklinkDiscovery
from services.backlink_editorial import EditorialStudio
from services.backlink_evidence import ANDROID, CAMERA
from services.backlink_growth import MISSING, CampaignAnalytics
from services.backlink_monitoring import BacklinkMonitor
from services.backlink_publication import Operator, PublicationQueue

ACTOR = Operator("phase05-reviewer", "REVIEWER")
NOW = datetime(2026, 11, 29, 0, 59, tzinfo=UTC)


@pytest.fixture
def local():
    now = [NOW]
    engine = BacklinkDiscovery(now=lambda: now[0])
    try:
        yield engine, now
    finally:
        engine.close()


def _approve(queue, draft, action="DRAFT", post="", life=900):
    row = queue.db.fetch_one("SELECT fingerprint,revision FROM backlink_editorial_drafts WHERE id=?", (draft,))
    return queue.approve(draft, ACTOR, "wp-demo", "https://publisher.example", action=action,
                         expected_hash=row["fingerprint"], expected_revision=row["revision"], post_id=post,
                         lifetime=life, confirmed=True)


def _status(queue, campaign, stage):
    return next(row for row in queue.jobs(campaign) if row["stage"] == stage)


def test_persistent_one_click_human_mock_reconciliation_report_and_restart(tmp_path):
    now = [NOW]
    engine = BacklinkDiscovery(local_db=LocalBacklinkDatabase(tmp_path), now=lambda: now[0])
    workflow = CampaignWorkflow(engine)
    camera, android = workflow.seed_defaults()
    assert workflow.seed_defaults() == (camera, android)
    assert [row["priority"] for row in workflow.campaigns()] == [1, 2]
    ids = workflow.enqueue(camera)
    assert ids == workflow.enqueue(camera) and len(ids) == len(STAGES)
    workflow.run_ready(camera)
    assert _status(workflow, camera, "APPROVAL")["reason"] == "HUMAN_APPROVAL_REQUIRED"
    assert _status(workflow, camera, "PUBLISHER")["state"] == "QUEUED"
    draft = _status(workflow, camera, "PROPOSAL")["result"]["draft_id"]
    publication = PublicationQueue(engine)
    approval = _approve(publication, draft, life=1)
    job = publication.enqueue(approval, ACTOR)
    now[0] += timedelta(seconds=1)
    with pytest.raises(PermissionError, match="APPROVAL_INVALID_OR_EXPIRED"):
        publication.execute(job, ACTOR)
    receipt = publication.execute(publication.enqueue(_approve(publication, draft), ACTOR), ACTOR)["receipt"]
    assert receipt["status"] == "DRAFT"
    workflow.control(camera, "ACTIVE")
    workflow.run_ready(camera)
    assert _status(workflow, camera, "PUBLISHER")["reason"] == "MOCK_PUBLISH_RECEIPT_REQUIRED"
    assert workflow.run_ready(camera) == []

    ambiguous = PublicationQueue(engine, transport=MockPublishingHTTP(ambiguous=True))
    review = _approve(ambiguous, draft, "PUBLISH", receipt["post_id"])
    job = ambiguous.enqueue(review, ACTOR)
    assert ambiguous.execute(job, ACTOR)["state"] == "NEEDS_RECONCILIATION"
    workflow.control(camera, "ACTIVE")
    workflow.run_ready(camera)
    assert _status(workflow, camera, "PUBLISHER")["reason"] == "PUBLICATION_RECONCILIATION_REQUIRED"
    assert ambiguous.execute(job, ACTOR)["state"] == "NEEDS_RECONCILIATION"
    assert publication.reconcile(job, ACTOR)["receipt"]["mode"] == "MOCK"

    resumed = BacklinkDiscovery(local_db=LocalBacklinkDatabase(tmp_path), now=lambda: now[0])
    restarted = CampaignWorkflow(resumed)
    assert _status(restarted, camera, "PUBLISHER")["state"] == "WAITING"
    restarted.control(camera, "ACTIVE")
    restarted.run_ready(camera)
    assert all(row["state"] == "SUCCEEDED" for row in restarted.jobs(camera))
    assert restarted.enqueue(camera) == ids and restarted.run_ready(camera) == []
    result = _status(restarted, camera, "REPORT")["result"]
    assert result["publishing"]["success_rate"] == 1 and result["publishing"]["label"] == "MOCK"
    assert result["observed_by_label"] == {"FIXTURE": 2} and result["verified_backlinks"] == 3
    assert result["verification_label"] == "MOCK" and result["growth"]["windows"]["7"]["GSC"] == MISSING
    assert result["cost"]["cents"] == 0 and result["causal_claim"] is False
    assert len(restarted.events(camera)) >= len(STAGES) * 3
    assert not restarted.jobs(android)


def test_scheduler_calendar_coalesces_missed_slots_and_deduplicates(local):
    engine, now = local
    queue = CampaignWorkflow(engine)
    camera, android = queue.seed_defaults()
    for campaign in (camera, android):
        queue.configure_schedule(campaign, "DAILY_DISCOVERY", hour=8, enabled=True)
    assert queue.local_now().tzinfo == LOCAL_TZ and queue.local_now().hour == 7
    assert queue.tick() == []
    now[0] += timedelta(minutes=1)
    jobs = queue.tick()
    assert len(jobs) == 2 and queue.enqueue(camera, "DISCOVERY") == [jobs[0]]
    assert not queue.tick()
    first = queue.claim()
    assert first["campaign_id"] == camera
    assert queue.claim() is None
    queue.finish(first, "SUCCEEDED", {"observed": True})
    now[0] += timedelta(days=3)
    assert len(queue.tick()) == 2
    assert len(queue.jobs(camera)) == len(queue.jobs(android)) == 2


def test_leases_heartbeat_crash_timeout_concurrency_and_attempt_limit(local):
    engine, now = local
    queue = CampaignWorkflow(engine)
    camera, android = queue.seed_defaults()
    queue.enqueue(camera, "DISCOVERY")
    queue.enqueue(android, "DISCOVERY")
    with ThreadPoolExecutor(max_workers=2) as pool:
        claims = list(pool.map(lambda _: CampaignWorkflow(engine).claim(), range(2)))
    active = next(job for job in claims if job)
    assert sum(job is not None for job in claims) == 1 and active["campaign_id"] == camera
    now[0] += timedelta(seconds=LEASE - 1)
    queue.heartbeat(active)
    now[0] += timedelta(seconds=LEASE)
    assert queue.claim(camera) is None
    assert not queue.finish(active, "SUCCEEDED", {"status": "stale"})
    assert _status(queue, camera, "DISCOVERY")["reason"] == "LEASE_EXPIRED"
    now[0] += timedelta(seconds=10)
    second = queue.claim(camera)
    assert second["attempts"] == 2 and second["owner"] != active["owner"]
    now[0] += timedelta(seconds=TIMEOUT)
    assert not queue.claim(camera)
    assert _status(queue, camera, "DISCOVERY")["reason"] == "STAGE_TIMEOUT"
    now[0] += timedelta(seconds=20)
    assert queue.claim(camera)["attempts"] == 3
    now[0] += timedelta(seconds=TIMEOUT)
    assert queue.claim(camera) is None
    assert _status(queue, camera, "DISCOVERY")["state"] == "FAILED"
    with pytest.raises(PermissionError, match="RETRY_NOT_AVAILABLE"):
        queue.retry(_status(queue, camera, "DISCOVERY")["id"])


def test_pause_cancel_emergency_and_missing_configuration(local):
    engine, _ = local
    queue = CampaignWorkflow(engine)
    camera = queue.create("Camera CSV", "camera test", CAMERA, sources=("LOCAL_CSV",))
    android = queue.create("Android fixture", "android box fixture", ANDROID)
    queue.enqueue(camera)
    queue.control(camera, "PAUSED")
    assert queue.run_ready(camera) == []
    queue.control(camera, "ACTIVE")
    queue.run_ready(camera)
    assert _status(queue, camera, "DISCOVERY")["reason"] == "AUTHORIZED_LOCAL_DATA_REQUIRED"
    queue.emergency_stop(True, ACTOR)
    assert queue.stopped() and queue.tick() == [] and queue.run_ready() == []
    with pytest.raises(PermissionError, match="EMERGENCY_STOP_ACTIVE"):
        queue.enqueue(android)
    queue.emergency_stop(False, ACTOR)
    assert engine.db.fetch_one("SELECT stopped FROM backlink_publish_control WHERE id=1")["stopped"] == 1
    queue.control(camera, "CANCELLED")
    assert all(row["state"] == "CANCELLED" for row in queue.jobs(camera))


def test_cancel_running_stage_fences_owner_and_dependents(local):
    engine, _ = local
    queue = CampaignWorkflow(engine)
    camera, other = queue.seed_defaults()
    ids = queue.enqueue(camera)
    queue.enqueue(other, "DISCOVERY")
    running = queue.claim(camera)
    queue.cancel_job(camera, ids[0])
    assert queue.claim() is None
    with pytest.raises(PermissionError, match="JOB_OWNERSHIP_LOST"):
        queue.heartbeat(running)
    assert queue.finish(running, "SUCCEEDED", {"should_not_be_used": True})
    jobs = queue.jobs(camera)
    assert all(row["state"] == "CANCELLED" for row in jobs)
    assert all(not row["result"] for row in jobs)
    assert queue.claim()["campaign_id"] == other


def test_weekly_schedule_recovers_first_missed_slot(local):
    engine, now = local
    queue = CampaignWorkflow(engine)
    camera, _ = queue.seed_defaults()
    queue.configure_schedule(camera, "WEEKLY_GROWTH", hour=8, weekday=0, enabled=True)
    assert queue.tick() == []
    now[0] += timedelta(days=8, minutes=1)
    assert len(queue.tick()) == 1 and not queue.tick()
    assert _status(queue, camera, "REPORT")["slot"] == queue.local_now().date().isoformat()


def test_weekly_content_on_fresh_campaign_reaches_human_gate(local):
    engine, now = local
    queue = CampaignWorkflow(engine)
    camera, _ = queue.seed_defaults()
    for kind in ("DAILY_DISCOVERY", "WEEKLY_COMPETITOR", "WEEKLY_CONTENT"):
        queue.configure_schedule(camera, kind, hour=8, weekday=6, enabled=True)
    now[0] += timedelta(minutes=1)
    assert len(queue.tick()) == 8
    assert queue.tick() == []
    queue.run_ready()
    jobs = {row["stage"]: row for row in queue.jobs(camera)}
    assert set(jobs) == set(STAGES[:8])
    assert all(jobs[step]["state"] == "SUCCEEDED" for step in STAGES[:7])
    assert jobs["APPROVAL"]["state"] == "WAITING"


def test_emergency_stop_fences_draft_and_budget_in_write_transaction(local, monkeypatch):
    engine, _ = local
    queue = CampaignWorkflow(engine)
    camera, _ = queue.seed_defaults()
    queue.enqueue(camera)
    original = EditorialStudio.save

    def intercept(studio, payload, draft_id=None, **options):
        queue.emergency_stop(True, ACTOR)
        return original(studio, payload, draft_id, **options)

    monkeypatch.setattr(EditorialStudio, "save", intercept)
    queue.run_ready(camera)
    assert _status(queue, camera, "PROPOSAL")["reason"] == "CAMPAIGN_SUSPENDED"
    assert not engine.db.fetch_one("SELECT 1 FROM backlink_editorial_drafts")
    assert queue.usage(camera)["estimated_tokens"] == 0


def test_emergency_stop_discards_inflight_mock_monitor_result(local, monkeypatch):
    engine, _ = local
    queue = CampaignWorkflow(engine)
    camera, _ = queue.seed_defaults()
    queue.enqueue(camera, "DISCOVERY")
    assert queue.run_ready(camera)
    queue.enqueue(camera, "MONITORING")
    original = BacklinkMonitor._observe

    def intercept(source, target, client):
        result = original(source, target, client)
        queue.emergency_stop(True, ACTOR)
        return result

    monkeypatch.setattr(BacklinkMonitor, "_observe", staticmethod(intercept))
    queue.run_ready(camera)
    assert _status(queue, camera, "MONITORING")["reason"] == "CAMPAIGN_SUSPENDED"
    assert not engine.db.fetch_one("SELECT 1 FROM backlink_monitor_checks")
    assert all(item["next_due"] <= queue._now() for item in BacklinkMonitor(engine).entries())


def test_new_mock_receipt_preserves_previous_monitor_evidence(local):
    engine, now = local
    queue = CampaignWorkflow(engine)
    campaign, _ = queue.seed_defaults()
    monitor = BacklinkMonitor(engine)
    earlier = None
    for number in (1, 2):
        url = f"https://publisher.example/mock/{number}"
        # Persist a synthetic completed publication checkpoint for each day.
        queue.enqueue(campaign, "PUBLISHER")
        running = queue.claim(campaign)
        assert queue.finish(running, "SUCCEEDED", {"receipt": {"url": url, "mode": "MOCK"}})
        queue.enqueue(campaign, "MONITORING")
        assert queue.run_ready(campaign)
        if earlier:
            assert len(monitor.history(earlier)) == 2
            assert all(row["status"] == "VERIFIED" for row in monitor.history(earlier))
        else:
            earlier = monitor.entries()[0]["id"]
        now[0] += timedelta(days=1)


def test_budget_blocks_before_proposal_write_and_can_resume(local):
    engine, _ = local
    queue = CampaignWorkflow(engine)
    camera = queue.create("Tìm hiểu camera", "camera hành trình ô tô", CAMERA, budget_tokens=0)
    queue.enqueue(camera)
    queue.run_ready(camera)
    assert _status(queue, camera, "PROPOSAL")["reason"] == "CAMPAIGN_BUDGET_EXCEEDED"
    assert engine.db.fetch_one("SELECT count(*) AS n FROM backlink_editorial_drafts")["n"] == 0
    queue.create("Tìm hiểu camera", "camera hành trình ô tô", CAMERA, budget_tokens=4000, existing_id=camera)
    queue.control(camera, "ACTIVE")
    queue.run_ready(camera)
    assert _status(queue, camera, "PROPOSAL")["state"] == "SUCCEEDED"
    cost = queue.usage(camera)
    assert cost["estimated_tokens"] > 0 and cost["cents"] == 0
    queue.enqueue(camera)
    assert queue.usage(camera) == cost


def _gsc(date_value, *, c, imp, p):
    return {"complete": True, "rows": [{"keys": [date_value, "camera hành trình ô tô", CAMERA],
                                       "clicks": c, "impressions": imp, "position": p}]}


def _ga4(target, date_value, channel, sessions):
    dims = ("date", "sessionSource", "sessionMedium", "sessionCampaignName", "sessionManualAdContent",
            "landingPagePlusQueryString", "sessionDefaultChannelGroup")
    path = target.removeprefix("https://htd.net.vn")
    return {"rowCount": 1, "dimensionHeaders": [{"name": name} for name in dims],
            "metricHeaders": [{"name": "sessions"}, {"name": "engagedSessions"}],
            "rows": [{"dimensionValues": [{"value": x} for x in
                                           (date_value.replace("-", ""), "example", "source", "", "", path, channel)],
                      "metricValues": [{"value": str(sessions)}, {"value": str(sessions // 2)}]}]}


def test_growth_matches_windows_provenance_and_weighted_metrics(local):
    engine, _ = local
    camera, _ = CampaignWorkflow(engine).seed_defaults()
    analytics = CampaignAnalytics(engine)
    assert analytics.report(camera)["observed_backlinks"] == MISSING
    assert analytics.trends(camera)["windows"]["28"]["GA4"] == MISSING
    before = analytics.import_snapshot(camera, "GSC", "2026-11-27", "2026-11-27",
                                       _gsc("2026-11-27", c=10, imp=100, p=20), label="MOCK")
    after = analytics.import_snapshot(camera, "GSC", "2026-11-28", "2026-11-28",
                                      _gsc("2026-11-28", c=30, imp=200, p=10), label="MOCK")
    comparison = analytics.compare(before, after)
    assert comparison["delta"]["clicks"] == 20 and comparison["delta"]["average_position"] == -10
    assert comparison["after"]["ctr"] == .15 and comparison["causal_claim"] is False
    with pytest.raises(PermissionError, match="AUTHORIZED_LOCAL_SNAPSHOT_REQUIRED"):
        analytics.import_snapshot(camera, "GSC", "2026-11-22", "2026-11-28",
                                  _gsc("2026-11-28", c=5, imp=100, p=10), label="IMPORTED")
    report = _gsc("2026-11-28", c=30, imp=200, p=10)
    report["rows"].extend(_gsc("2026-11-27", c=10, imp=100, p=20)["rows"])
    analytics.import_snapshot(camera, "GSC", "2026-11-22", "2026-11-28", report, label="IMPORTED", authorized=True)
    analytics.import_snapshot(camera, "GA4", "2026-11-22", "2026-11-28",
                              _ga4(CAMERA, "2026-11-28", "Referral", 34), label="IMPORTED", authorized=True)
    trends = analytics.trends(camera)["windows"]
    assert trends["7"]["GSC"]["average_position"] == pytest.approx(40 / 3)
    assert trends["7"]["GA4"] == {"landing_page": CAMERA, "organic_sessions": 0, "referral_sessions": 34}
    assert trends["28"]["GSC"] == trends["90"]["GA4"] == MISSING
    with pytest.raises(ValueError, match="GROWTH_PERIODS_NOT_ALIGNED"):
        analytics.compare(after, before)


def test_growth_rejects_credential_labels_and_missing_coverage(local):
    engine, _ = local
    camera, _ = CampaignWorkflow(engine).seed_defaults()
    analytics = CampaignAnalytics(engine)
    raw = _gsc("2026-11-28", c=3, imp=20, p=3)
    with pytest.raises(PermissionError):
        analytics.import_snapshot(camera, "GSC", "2026-11-28", "2026-11-28", raw, label="LIVE", authorized=True)
    raw["rows"][0]["keys"][2] += "?access_token=synthetic"
    with pytest.raises(ValueError, match="URL_CREDENTIAL_NOT_ALLOWED"):
        analytics.import_snapshot(camera, "GSC", "2026-11-28", "2026-11-28", raw, label="FIXTURE")
    ga = _ga4(CAMERA, "2026-11-28", "Organic Search", 12)
    ga["rowCount"] = 2
    with pytest.raises(ValueError, match="GA4_ATTRIBUTION_TRUNCATED_REPORT"):
        analytics.import_snapshot(camera, "GA4", "2026-11-28", "2026-11-28", ga, label="MOCK")
    ga["rows"], ga["rowCount"] = [None], 1
    with pytest.raises(ValueError, match="GA4_INVALID_REPORT_SHAPE"):
        analytics.import_snapshot(camera, "GA4", "2026-11-28", "2026-11-28", ga, label="MOCK")
    assert analytics.snapshots(camera) == []


def test_growth_rejects_out_of_range_numeric_snapshots_before_storage(local):
    engine, _ = local
    camera, _ = CampaignWorkflow(engine).seed_defaults()
    analytics = CampaignAnalytics(engine)
    day = "2026-11-28"
    for impressions, position in ((10 ** 350, 3.5), (20, 10 ** 350), (20, float("nan"))):
        with pytest.raises(ValueError, match="GSC_INVALID_METRIC"):
            analytics.import_snapshot(camera, "GSC", day, day,
                                      _gsc(day, c=5, imp=impressions, p=position), label="FIXTURE")
    with pytest.raises(ValueError, match="GA4_INVALID_METRIC"):
        analytics.import_snapshot(camera, "GA4", day, day,
                                  _ga4(CAMERA, day, "Referral", 1 << 54), label="FIXTURE")
    assert analytics.snapshots(camera) == []
    assert analytics.trends(camera)["windows"]["7"] == {"GSC": MISSING, "GA4": MISSING}


def test_streamlit_campaign_controls_and_waiting_approval():
    path = Path(__file__).resolve().parents[1] / "pages/14_Backlink_Discovery.py"
    app = AppTest.from_file(str(path)).run(timeout=20)
    next(w for w in app.button if w.label == "Tạo hai chiến dịch HTD mặc định").click().run(timeout=20)
    next(w for w in app.button if w.label == "CHẠY CHIẾN DỊCH").click().run(timeout=20)
    assert not app.exception
    assert any("HUMAN_APPROVAL_REQUIRED" in d.value.get("reason", []).tolist()
               for d in app.dataframe if "reason" in d.value)
    next(w for w in app.button if w.label == "TẠM DỪNG").click().run(timeout=20)
    assert any("PAUSED" in caption.value for caption in app.caption)
    assert any(b.label == "PHÊ DUYỆT" for b in app.button)
