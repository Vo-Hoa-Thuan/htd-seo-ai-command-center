"""Release checks with synthetic configuration, transport and SQLite stores."""
import os
import subprocess
import sys
from datetime import timedelta
from pathlib import Path

import pytest

from connectors.backlink_publish_mock import MockPublishingHTTP
from core.backlink_storage import LocalBacklinkDatabase
from services.backlink_campaign import CampaignWorkflow
from services.backlink_discovery import BacklinkDiscovery
from services.backlink_evidence import CAMERA
from services.backlink_growth import CampaignAnalytics
from services.backlink_publication import PublicationQueue
from tests.test_77_backlink_campaign_automation import (
    ACTOR,
    NOW,
    _approve,
    _ga4,
    _gsc,
    _status,
)

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize("ambient_marker", ["", "1"])
def test_config_import_before_collection_clears_ambient_live_settings(tmp_path, ambient_marker):
    # This fallback forbids touching the real paths even if the test's bootstrap regresses.
    code = r"""
import os, sys
from pathlib import Path
root = Path.cwd()
protected = {root / '.env', root / 'data' / 'htd_seo.db'}
def barrier(event, args):
    if event == "open" and isinstance(args[0], (str, bytes)):
        path = Path(os.fsdecode(args[0])).resolve()
        if path in protected or root / "secrets" in path.parents:
            raise AssertionError("attempt to read protected configuration")
sys.addaudithook(barrier)
import pytest
from core.config import settings, reload_gemini_settings, reload_writer_settings
assert not settings.gemini_api_key and not settings.wp_app_password
assert settings.wp_read_only_mode and not settings.allow_autopublish
assert settings.sqlite_path.parent == settings.logs_dir.parent == settings.secrets_dir.parent
assert settings.sqlite_path != root / "data" / "htd_seo.db"
assert settings.sqlite_path.parent != Path(sys.argv[1])
assert all(Path(os.environ[name]).parent == settings.sqlite_path.parent for name in
           ("GOOGLE_OAUTH_CLIENT_SECRETS_FILE", "GOOGLE_OAUTH_TOKEN_FILE", "GOOGLE_APPLICATION_CREDENTIALS"))
assert reload_gemini_settings() is False and reload_writer_settings() is False
with pytest.raises(RuntimeError, match="OFFLINE_TEST"):
    sys.audit("socket.getaddrinfo", "fixture.invalid", 0, 0, 0, 0)
with pytest.raises(PermissionError, match="OFFLINE_TEST"):
    sys.audit("sqlite3.connect", str(root / "data" / "htd_seo.db"))
print("BOOTSTRAP_ISOLATED")
"""
    env = dict(os.environ, HTD_TEST_ISOLATION=ambient_marker, HTD_TEST_WORKSPACE=str(tmp_path),
               GEMINI_API_KEY="synthetic-key", WP_APP_PASSWORD="synthetic-password", WP_READ_ONLY_MODE="false",
               ALLOW_AUTOPUBLISH="true", SQLITE_PATH=str(ROOT / "data" / "htd_seo.db"),
               GOOGLE_APPLICATION_CREDENTIALS=str(tmp_path / "synthetic-google.json"))
    env.pop("HTD_OFFLINE_TESTING", None)
    result = subprocess.run([sys.executable, "-B", "-c", code, str(tmp_path)], env=env, cwd=ROOT,
                            check=True, capture_output=True, text=True, timeout=30)
    assert result.stdout.strip() == "BOOTSTRAP_ISOLATED"


def test_offline_protected_paths_and_socket_boundary_with_synthetic_canaries(tmp_path):
    secrets, backups = tmp_path / "secrets", tmp_path / "data" / "backups"
    secrets.mkdir()
    backups.mkdir(parents=True)
    paths = (tmp_path / ".env", secrets / "fake-token.json", backups / "fake-backup.db",
             tmp_path / "data" / "htd_seo.db-wal")
    for path in paths:
        path.write_text("synthetic canary", encoding="utf-8")
    code = r"""
import sqlite3, sys
from pathlib import Path
import pytest
from scripts.offline_guard import install
install(Path(sys.argv[1]))
files = [Path(p) for p in sys.argv[2:]]
for path in files:
    with pytest.raises(PermissionError, match="OFFLINE_TEST"):
        path.read_bytes()
with pytest.raises(PermissionError, match="OFFLINE_TEST"):
    sqlite3.connect(files[-1].with_name("htd_seo.db").as_uri() + "?mode=ro", uri=True)
for event, args in (("socket.connect", (None, ("127.0.0.1", 443))),
                    ("socket.sendto", (None, ("192.0.2.1", 53))),
                    ("socket.gethostbyname", ("fixture.invalid",))):
    with pytest.raises(RuntimeError, match="OFFLINE_TEST"):
        sys.audit(event, *args)
"""
    subprocess.run([sys.executable, "-B", "-c", code, str(tmp_path), *map(str, paths)],
                   cwd=ROOT, check=True, capture_output=True, timeout=30)
    assert all(path.read_text(encoding="utf-8") == "synthetic canary" for path in paths)


def test_final_workflow_schedule_restart_and_snapshot_rollback(tmp_path):
    primary, rollback = tmp_path / "primary", tmp_path / "rollback"
    primary.mkdir()
    rollback.mkdir()
    now = [NOW]
    engine = BacklinkDiscovery(local_db=LocalBacklinkDatabase(primary), now=lambda: now[0])
    workflow = CampaignWorkflow(engine)
    camera, _ = workflow.seed_defaults()
    job_ids = workflow.enqueue(camera)
    workflow.run_ready(camera)
    assert _status(workflow, camera, "APPROVAL")["reason"] == "HUMAN_APPROVAL_REQUIRED"
    draft = _status(workflow, camera, "PROPOSAL")["result"]["draft_id"]
    publisher = PublicationQueue(engine)
    draft_job = publisher.enqueue(_approve(publisher, draft), ACTOR)
    draft_receipt = publisher.execute(draft_job, ACTOR)["receipt"]
    ambiguous = PublicationQueue(engine, transport=MockPublishingHTTP(ambiguous=True))
    approval = _approve(ambiguous, draft, "PUBLISH", draft_receipt["post_id"])
    publish_job = ambiguous.enqueue(approval, ACTOR)
    assert ambiguous.execute(publish_job, ACTOR)["state"] == "NEEDS_RECONCILIATION"
    workflow.control(camera, "ACTIVE")
    workflow.run_ready(camera)
    assert _status(workflow, camera, "PUBLISHER")["reason"] == "PUBLICATION_RECONCILIATION_REQUIRED"
    assert publisher.reconcile(publish_job, ACTOR)["state"] == "PUBLISHED"
    assert publisher.enqueue(approval, ACTOR) == publish_job

    analytics = CampaignAnalytics(engine)
    args = (camera, "2026-11-22", "2026-11-28")
    analytics.import_snapshot(args[0], "GSC", *args[1:], _gsc(args[-1], c=3, imp=20, p=4),
                              label="IMPORTED", authorized=True)
    analytics.import_snapshot(args[0], "GA4", *args[1:], _ga4(CAMERA, args[-1], "Referral", 9),
                              label="IMPORTED", authorized=True)
    workflow.control(camera, "ACTIVE")
    workflow.run_ready(camera)
    report = _status(workflow, camera, "REPORT")["result"]
    assert report["verification_label"] == "MOCK" and report["publishing"]["counts"] == {"PUBLISHED": 1}
    assert report["growth"]["windows"]["7"]["GSC"]["clicks"] == 3
    assert report["growth"]["windows"]["7"]["GA4"]["referral_sessions"] == 9
    assert report["cost"]["cents"] == 0 and report["causal_claim"] is False
    assert workflow.enqueue(camera) == job_ids and workflow.run_ready(camera) == []

    workflow.configure_schedule(camera, "DAILY_DISCOVERY", hour=8, enabled=True)
    now[0] += timedelta(days=1, minutes=1)
    workflow.emergency_stop(True, ACTOR)
    assert not workflow.tick() and not workflow.run_ready(camera)
    workflow.emergency_stop(False, ACTOR)
    scheduled = workflow.tick()
    assert len(scheduled) == 1 and not workflow.tick()
    assert workflow.run_ready(camera) == scheduled
    saved_jobs, saved_events = workflow.jobs(camera), workflow.events(camera)
    saved_at, saved_usage = now[0], workflow.usage(camera)
    with engine.db.connect(write=False) as source, LocalBacklinkDatabase(rollback).connect() as dest:
        source.backup(dest)
    now[0] += timedelta(days=1)
    assert workflow.tick() and workflow.run_ready(camera)
    engine.close()

    restart_at, now[0] = now[0], saved_at
    previous = BacklinkDiscovery(local_db=LocalBacklinkDatabase(rollback), now=lambda: now[0])
    restored = CampaignWorkflow(previous)
    assert restored.jobs(camera) == saved_jobs and restored.events(camera) == saved_events
    assert len(restored.schedules(camera)) == 1
    assert restored.usage(camera) == saved_usage and saved_usage["estimated_tokens"] > 0
    assert previous.db.fetch_one("PRAGMA integrity_check")["integrity_check"] == "ok"
    assert not previous.db.fetch_all("PRAGMA foreign_key_check")
    now[0] = restart_at
    assert len(restored.tick()) == 1 and not restored.tick()
    previous.close()
