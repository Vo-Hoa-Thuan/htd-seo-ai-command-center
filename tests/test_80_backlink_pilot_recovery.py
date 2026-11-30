"""Offline timing, historical ledger projection and Streamlit recovery."""

import csv
import hashlib
import json
import os
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from io import StringIO
from threading import Event
from unittest.mock import Mock

import pytest
from streamlit.testing.v1 import AppTest

from connectors import backlink_http as http
from connectors.backlink_http import Response, SafeHTTPFetcher
from core.backlink_pilot import PilotError, PilotLedger
from core.backlink_pilot_scope import PilotLimits, PilotPlan
from core.backlink_storage import LocalBacklinkDatabase
from services import backlink_pilot_dashboard as dashboard
from services.backlink_evidence import ANDROID, CAMERA
from services.backlink_publication import Operator

ACTOR = Operator("recovery-reviewer", "REVIEWER")
OTHER = "https://fixture.example/guide"
ROBOTS = "https://htd.net.vn/robots.txt"
IP = "93.184.216.34"
HTML = Response(200, {"content-type": "text/html", "x-robots-tag": "index"}, br"""
<html><head><title>Camera demo</title><link rel="canonical" href="/camera">
<meta name="robots" content="index, follow"></head>
<body><h1>H1 demo</h1><a href="/demo">Internal</a>
<a rel="nofollow sponsored" href="https://garage.example/article?ref=demo">=SUM(A1)</a>
<a href="https://garage.example/omit?access_token=synthetic-token">C:\private\credential.json</a>
</body></html>""")


def approve(ledger, plan):
    digest = ledger.approval_hash(plan)
    assert ledger.approve(plan, actor=ACTOR, expected_hash=digest, confirmed=True) == digest
    return digest


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setattr(dashboard, "_profile_local", lambda: tmp_path)
    workspace = dashboard.managed_pilot_workspace(dashboard.RECOVERY_ID)
    workspace.mkdir(parents=True)
    now = [10_000.0]
    ledger = PilotLedger(workspace, wall=lambda: now[0], clock=lambda: now[0])
    return workspace, now, ledger


def plan_for(now, *, targets=(CAMERA, ANDROID), expiry=600, mode="MOCK", **limits):
    return PilotPlan(dashboard.RECOVERY_ID, targets, int(now[0]) + expiry, mode, PilotLimits(**limits))


def client(ledger, plan, now, *, routes=None, wait=None, resolve=None, send=None):
    robots = Response(200, {"content-type": "text/plain"}, b"User-agent: *\nAllow: /\n")
    routes = {ROBOTS: robots, CAMERA: HTML, ANDROID: HTML, **(routes or {})}

    def pause(seconds):
        now[0] += seconds

    return SafeHTTPFetcher.for_pilot(
        ledger, plan, resolver=resolve or (lambda *_: [IP]),
        request=send or (lambda url, *_: routes[url]), wait=wait or pause,
    )


def test_latency_anchors_at_send_end_then_dashboard_csv_and_restart(env):
    workspace, now, ledger = env
    plan = plan_for(now, requests=20, concurrency=1)
    approve(ledger, plan)
    times, waits = [], []

    def dns(*_):
        now[0] += .8
        return [IP]

    def send(url, *_):
        times.append((url, now[0]))
        now[0] += .25
        return Response(200, {"content-type": "text/plain"}, b"User-agent: *\n") if url == ROBOTS else HTML

    def wait(seconds):
        waits.append(seconds)
        now[0] += seconds
        # A separate writer may take SQLite during the wait.
        with ledger.db.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")

    fetcher = client(ledger, plan, now, resolve=dns, send=send, wait=wait)
    assert fetcher.fetch(CAMERA).response == HTML
    now[0] += 1.25
    assert fetcher.fetch(ANDROID).response == HTML
    assert [url for url, _ in times] == [ROBOTS, CAMERA, ANDROID]
    assert waits == pytest.approx([3, 1.75])
    assert all(b[1] >= a[1] + 3.25 for a, b in zip(times, times[1:], strict=False))
    ledger.stop(plan, actor=ACTOR, confirmed=True, revoke=True)
    del fetcher
    reopened = PilotLedger(workspace, wall=ledger.wall, clock=ledger.clock)
    model = dashboard.read_pilot(plan.id)
    assert model["summary"]["label"] == "MOCK" and model["summary"]["execution"] == "HTTP_COMPLETED"
    assert model["summary"]["started_at"] and model["summary"]["stopped_at"]
    assert model["budget"]["attempts"] == model["budget"]["actual_http_requests"] == 3
    assert model["budget"]["accounted_bytes"] == reopened.status(plan)["bytes"] == model["budget"]["measured_bytes"]
    assert model["budget"]["reserved_bytes"] == 3 * plan.limits.response_bytes
    assert all(row["robots_decision"] == "ALLOWED" and row["html_status"] == "COLLECTED" for row in model["targets"])
    assert model["pages"][0]["title"] == "Camera demo" and model["pages"][0]["h1"] == ["H1 demo"]
    assert model["pages"][0]["canonical"] == "https://htd.net.vn/camera"
    assert model["pages"][0]["meta_robots"] == [{"name": "robots", "content": "index, follow"}]
    exports = {key: dashboard.pilot_csv(model, key).decode("utf-8-sig")
               for key in ("summary", "attempts", "audit", "budget", "links")}
    assert all("MOCK" in content for content in exports.values())
    outgoing = [r for r in csv.DictReader(StringIO(exports["links"])) if r["direction"] == "OUTBOUND_FROM_HTD"]
    assert len(outgoing) == 2 and outgoing[0]["anchor"] == "'=SUM(A1)"
    assert outgoing[0]["target"] == "https://garage.example/article"
    assert json.loads(outgoing[0]["rel"]) == ["nofollow", "sponsored"]
    assert not any("synthetic-token" in content or "credential.json" in content for content in exports.values())
    ui = AppTest.from_string("from ui.backlink_pilot import render_backlink_pilot\nrender_backlink_pilot()").run()
    assert not ui.exception and any("MOCK" in node.value for node in ui.caption)
    assert len(ui.get("download_button")) == 6


def test_redirect_retry_pacing_persists_across_worker_restart(env):
    workspace, now, original = env
    plan = plan_for(now)
    approve(original, plan)
    times = []

    def send(url, *_):
        times.append((url, now[0]))
        if url == ROBOTS:
            return Response(404, {})
        if len(times) == 2:
            return Response(503, {"retry-after": "5"})
        if len(times) == 3:
            return Response(302, {"location": ANDROID})
        return HTML

    first = client(original, plan, now, send=send)
    assert first.fetch(CAMERA).final_url == ANDROID
    assert [url for url, _ in times] == [ROBOTS, CAMERA, CAMERA, ANDROID]
    assert [b[1] - a[1] for a, b in zip(times, times[1:], strict=False)] == [3, 5, 3]
    reopened = PilotLedger(workspace, wall=original.wall, clock=original.clock)
    second = client(reopened, plan, now, send=send)
    assert second.fetch(ANDROID).response == HTML
    assert times[4][0] == ROBOTS and times[4][1] - times[3][1] == 3
    assert reopened.status(plan)["requests"] == 6
    model = dashboard.read_pilot(plan.id)
    assert any(row["event"] == "PILOT_REDIRECT" and row["final_url"] == ANDROID for row in model["audit"])


def test_mocked_native_dns_and_tls_do_not_shorten_dispatch_interval(env, monkeypatch):
    _, now, ledger = env
    plan = plan_for(now, mode="LIVE", concurrency=1)
    approve(ledger, plan)
    # The Python network audit hook remains active, including during mocked TLS.
    monkeypatch.setattr(http, "network_isolated", lambda: False)
    monkeypatch.setattr(PilotLedger, "_runtime", staticmethod(lambda _: None))
    writes, waits = [], []

    def resolve(*_):
        now[0] += .6 if not writes else .05
        return [IP]

    def make_session(host, **options):
        assert host == "htd.net.vn" and options["context"].check_hostname
        session = Mock()
        peer = Mock()
        peer.getpeername.return_value = (IP, 443)

        def connect():
            now[0] += .7 if not writes else .05
            session.sock = session._create_connection((host, 443), 4, None)

        def write(method, path, **_):
            assert method == "GET"
            writes.append((path, now[0]))
            now[0] += .15
            robots = path == "/robots.txt"
            body = b"User-agent: *\n" if robots else HTML.body
            kind = "text/plain" if robots else "text/html"
            response = Mock(status=200, length=0)
            response.getheaders.return_value = [("content-type", kind), ("content-length", str(len(body)))]
            response.read.side_effect = [body, b""]
            session.getresponse.return_value = response

        monkeypatch.setattr(http.socket, "socket", Mock(return_value=peer))
        session.connect.side_effect = connect
        session.request.side_effect = write
        return session

    def wait(seconds):
        waits.append(seconds)
        now[0] += seconds

    monkeypatch.setattr(http, "resolve_host", resolve)
    monkeypatch.setattr(http, "HTTPSConnection", make_session)
    fetcher = SafeHTTPFetcher.for_pilot(ledger, plan)
    fetcher.wait = wait
    assert fetcher.fetch(CAMERA).response.body == HTML.body
    assert fetcher.fetch(ANDROID).response.body == HTML.body
    assert [path for path, _ in writes] == [
        "/robots.txt", "/danh-muc-san-pham/camera-hanh-trinh-o-to/", "/danh-muc-san-pham/android-box-o-to/",
    ]
    assert waits == pytest.approx([3, 3])
    assert [b[1] - a[1] for a, b in zip(writes, writes[1:], strict=False)] == pytest.approx([3.25, 3.25])


@pytest.mark.parametrize(("case", "reason"), [
    ("expired", "PILOT_APPROVAL_EXPIRED"), ("deadline", "PILOT_DEADLINE"),
    ("stop", "PILOT_EMERGENCY_STOP"), ("revoked", "PILOT_APPROVAL_REVOKED"),
    ("rollback", "PILOT_CLOCK_ROLLBACK"), ("requests", "PILOT_BUDGET_EXHAUSTED"),
    ("bytes", "PILOT_BUDGET_EXHAUSTED"),
])
def test_revalidate_after_pacing_sleep_without_dispatch(env, case, reason):
    _, now, ledger = env
    limits = {"duration": 2} if case == "deadline" else {}
    if case in ("requests", "bytes"):
        limits = {"requests": 2} if case == "requests" else {"total_bytes": 128, "response_bytes": 128}
    plan = plan_for(now, targets=(CAMERA, OTHER), expiry=2 if case == "expired" else 600, **limits)
    approve(ledger, plan)
    calls = []

    def send(url, *_):
        calls.append(url)
        return Response(404, {})

    def wait(seconds):
        now[0] += seconds
        if case in ("stop", "revoked"):
            ledger.stop(plan, actor=ACTOR, confirmed=True, revoke=case == "revoked")
        if case == "rollback":
            now[0] -= 5
        if case in ("requests", "bytes"):
            with ledger.visit(plan, OTHER) as (visit, _), visit.reserve(OTHER, IP, robots=False):
                pass

    fetcher = client(ledger, plan, now, send=send, wait=wait)
    with pytest.raises(PilotError, match=reason):
        fetcher.fetch(CAMERA)
    assert calls == [ROBOTS]
    budget = dashboard.read_pilot(plan.id)["budget"]
    assert budget["actual_http_requests"] == 1 and budget["dispatch_intents"] == 1


def test_same_host_concurrent_intent_is_exclusive_and_send_releases_sqlite(env):
    _, now, ledger = env
    plan = plan_for(now)
    approve(ledger, plan)
    entered, release = Event(), Event()
    calls = []

    def send(url, *_):
        calls.append(url)
        entered.set()
        assert release.wait(10)
        return Response(404, {})

    with ThreadPoolExecutor(max_workers=1) as pool:
        pending = pool.submit(client(ledger, plan, now, send=send).fetch, CAMERA)
        try:
            assert entered.wait(5)
            with pytest.raises(PilotError, match="PILOT_HOST_BUSY"):
                client(ledger, plan, now, send=send).fetch(ANDROID)
            ledger.stop(plan, actor=ACTOR, confirmed=True)
        finally:
            release.set()
        with pytest.raises(PilotError, match="PILOT_EMERGENCY_STOP"):
            pending.result(timeout=10)
    assert calls == [ROBOTS]
    assert ledger.status(plan)["requests"] == 1


def test_unrecorded_send_end_keeps_host_reservation_across_restart(env, monkeypatch):
    workspace, now, ledger = env
    plan = plan_for(now)
    approve(ledger, plan)
    with (pytest.raises(sqlite3.OperationalError, match="canary"),
          ledger.visit(plan, CAMERA) as (visit, _), visit.reserve(CAMERA, IP, robots=False) as permit):
        monkeypatch.setattr(permit, "_end_send", Mock(side_effect=sqlite3.OperationalError("canary")))
        with permit.dispatch(CAMERA, IP):
            pass
    now[0] += 10
    reopened = PilotLedger(workspace, wall=ledger.wall, clock=ledger.clock)
    with pytest.raises(PilotError, match="PILOT_HOST_BUSY"):
        client(reopened, plan, now).fetch(ANDROID)
    budget = dashboard.read_pilot(plan.id)["budget"]
    assert budget["attempts"] == budget["dispatch_intents"] == budget["unconfirmed_dispatches"] == 1
    assert budget["actual_http_requests"] == 0 and budget["accounted_bytes"] == 2_000_000


def test_historical_projection_and_immutable_read(env, monkeypatch):
    _, now, _ = env
    workspace = dashboard.managed_pilot_workspace(dashboard.FIRST_ID)
    workspace.mkdir(parents=True)
    ledger = PilotLedger(workspace, wall=lambda: now[0], clock=lambda: now[0])
    plan = PilotPlan(dashboard.FIRST_ID, (CAMERA, ANDROID), 11_000, "LIVE",
                     PilotLimits(requests=20, concurrency=1, total_bytes=10_000_000, duration=300))
    monkeypatch.setattr(dashboard, "_FIRST_FINGERPRINT", approve(ledger, plan))
    with ledger.db.connect() as conn:
        conn.execute("DROP TABLE backlink_pilot_request_evidence")
        conn.execute("UPDATE backlink_pilots SET started_wall=?,stopped='PILOT_EMERGENCY_STOP' WHERE id=?",
                     (now[0], plan.id))
        for url, sent, status, charge, outcome in (
                (ROBOTS, now[0], 200, 114, "COMPLETE"), (CAMERA, None, None, 2_000_000, "FAILED")):
            conn.execute("INSERT INTO backlink_pilot_requests VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                         (url, plan.id, "fixture", hashlib.sha256(url.encode()).hexdigest(), "htd.net.vn", IP,
                          charge, now[0], sent, outcome, status))
        ledger._audit(conn, plan, "PILOT_HTTP_OBSERVATION", "FAILED",
                      {"requested_url": CAMERA, "reason": "PILOT_HOST_PACING", "secret": r"C:\private\token.json"})
        ledger._audit(conn, plan, "PILOT_FINISH", "FAILED", {"result": "FAIL", "elapsed_seconds": 3.5431})

    path = ledger.db.db_path
    before = hashlib.sha256(path.read_bytes()).hexdigest(), path.stat().st_mtime_ns
    with LocalBacklinkDatabase.read_existing(workspace) as (reader, _):
        assert reader.execute("PRAGMA query_only").fetchone()[0]
        with pytest.raises(sqlite3.OperationalError, match="readonly"):
            reader.execute("DELETE FROM backlink_pilots")
        if os.name == "nt":
            with pytest.raises(sqlite3.OperationalError):
                with sqlite3.connect(path) as writer:
                    writer.execute("DELETE FROM backlink_pilots")
    model = dashboard.read_pilot(plan.id)
    assert model["summary"]["execution"] == "FAIL" and model["summary"]["elapsed_seconds"] == 3.5431
    assert model["attempts"][0]["http_status"] == 200
    assert (model["budget"]["attempts"], model["budget"]["actual_http_requests"],
            model["budget"]["measured_bytes"], model["budget"]["accounted_bytes"]) == (2, 1, 114, 2_000_114)
    assert model["budget"]["reserved_bytes"] is None and model["budget"]["retained_reservation_bytes"] == 2_000_000
    target = {r["url"]: r for r in model["targets"]}
    assert target[CAMERA]["reason"] == "PILOT_HOST_PACING" and target[ANDROID]["status"] == "NOT_ATTEMPTED"
    assert all(r["html_status"] == "NOT_COLLECTED" and r["robots_decision"] == "NOT_RECORDED" for r in model["targets"])
    assert "token.json" not in dashboard.pilot_csv(model, "audit").decode("utf-8-sig")
    assert before == (hashlib.sha256(path.read_bytes()).hexdigest(), path.stat().st_mtime_ns)
    assert not any(path.with_name(path.name + x).exists() for x in ("-shm", "-wal", "-journal"))


def test_read_only_blocks_unknown_store_and_application_db_alias(env, monkeypatch):
    _, _, ledger = env
    with pytest.raises(PilotError, match="PILOT_UNKNOWN_STORE"):
        dashboard.read_pilot(str(ledger.db.db_path))
    monkeypatch.setenv("SQLITE_PATH", str(ledger.db.db_path))
    with pytest.raises(PermissionError, match="BACKLINK_DB_PATH_COLLISION"):
        dashboard.read_pilot(dashboard.RECOVERY_ID)
