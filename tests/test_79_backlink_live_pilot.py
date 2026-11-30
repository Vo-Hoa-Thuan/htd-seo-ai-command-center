"""Exact-scope and durable-budget tests. All DNS and HTTP events are synthetic."""

import gzip
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from io import BytesIO
from pathlib import Path
from threading import Event
from unittest.mock import Mock

import pytest

from connectors import backlink_http as http
from connectors.backlink_http import (
    FetchError,
    Response,
    SafeHTTPFetcher,
    _bounded_body,
)
from core.backlink_pilot import PilotError, PilotLedger
from core.backlink_pilot_scope import PilotLimits, PilotPlan
from services.backlink_publication import Operator

URL = "https://garage.example/story?view=summary&lang=vi"
OTHER = "https://press.example/review"
THIRD = "https://dealer.example/guide"
PAGE = Response(200, {"content-type": "text/html"}, b"fixture")
ROBOTS = Response(404, {})
REVIEWER = Operator("fixture-reviewer", "REVIEWER")
PUBLIC = "93.184.216.34"


@pytest.fixture
def rig(tmp_path):
    now = [1000.0]
    ledger = PilotLedger(tmp_path, wall=lambda: now[0], clock=lambda: now[0])
    return ledger, now


def _plan(ledger, urls=(URL,), *, mode="MOCK", identity="fixture-id", **limits):
    return PilotPlan(identity, urls, int(ledger.wall()) + 700, mode, PilotLimits(**limits))


def _approve(ledger, plan):
    return ledger.approve(plan, actor=REVIEWER, expected_hash=ledger.approval_hash(plan), confirmed=True)


def _client(ledger, now, plan, routes=None, *, resolver=None, request=None):
    routes = routes or {}
    dns = resolver or Mock(return_value=[PUBLIC])
    transport = request or Mock(side_effect=lambda url, *_: routes.get(url, ROBOTS))

    def wait(seconds):
        now[0] += seconds

    return SafeHTTPFetcher.for_pilot(ledger, plan, resolver=dns, request=transport, wait=wait), dns, transport


def test_exact_scope_binds_id_limits_and_sends_normalized_url_to_validated_peer(rig):
    ledger, now = rig
    plan = _plan(ledger, requests=4)
    assert _approve(ledger, plan) == ledger.approval_hash(plan)
    client, dns, transport = _client(ledger, now, plan, {URL: PAGE})
    assert client.fetch(URL.replace("garage.example", "GARAGE.example:443")).response == PAGE
    assert [call.args[0:2] for call in transport.call_args_list] == [
        ("https://garage.example/robots.txt", PUBLIC), (URL, PUBLIC),
    ]
    assert dns.call_count == 2
    assert ledger.status(plan)["requests"] == 2 and ledger.status(plan)["bytes"] == len(PAGE.body)
    for changed in (replace(plan, urls=(OTHER,)), replace(plan, expires=plan.expires + 1),
                    replace(plan, limits=replace(plan.limits, requests=5)), replace(plan, id="other-id")):
        different, _, sent = _client(ledger, now, changed)
        with pytest.raises(PilotError, match="PILOT_APPROVAL_"):
            different.fetch(changed.urls[0])
        sent.assert_not_called()
    with pytest.raises(PilotError, match="PILOT_ID_ALREADY_USED"):
        _approve(ledger, plan)


def test_approval_hash_cannot_replay_into_another_workspace(rig, tmp_path):
    ledger, _ = rig
    plan = _plan(ledger)
    saved = _approve(ledger, plan)
    other = tmp_path / "another-workspace"
    other.mkdir()
    copy = PilotLedger(other, wall=ledger.wall, clock=ledger.clock)
    assert copy.approval_hash(plan) != saved
    with pytest.raises(PilotError, match="PILOT_APPROVAL_MISMATCH"):
        copy.approve(plan, actor=REVIEWER, expected_hash=saved, confirmed=True)
    with ledger.db.connect(write=False) as reader, copy.db.connect() as writer:
        reader.backup(writer)
    assert copy.approval_hash(plan) != saved
    with pytest.raises(PilotError, match="PILOT_APPROVAL_MISMATCH"):
        copy.status(plan)


@pytest.mark.parametrize("url", [
    "https://garage.example/another",
    "https://garage.example/story?view=full&lang=vi",
    "https://garage.example/story?lang=vi&view=summary",
    "https://sub.garage.example/story?view=summary&lang=vi",
    "https://garage.example/%73tory?view=summary&lang=vi",
    "https://garage.example/notes/../story?view=summary&lang=vi",
    "https://garage.example/story?view=summary&view=full",
    "https://garage.example/story?view=summary%26lang=vi",
    "https://guest:fixture@garage.example/story",
    "https://garage.example/story?access_token=fixture",
    "http://garage.example/story",
    "https://garage.example/story#section",
])
def test_unapproved_or_ambiguous_input_never_uses_dns_or_http(rig, url):
    ledger, now = rig
    plan = _plan(ledger)
    _approve(ledger, plan)
    client, dns, sent = _client(ledger, now, plan)
    with pytest.raises((ValueError, PermissionError)):
        client.fetch(url)
    dns.assert_not_called()
    sent.assert_not_called()
    assert ledger.status(plan)["requests"] == 0


def test_redirects_and_robots_each_use_exact_scope_and_global_budget(rig):
    ledger, now = rig
    plan = _plan(ledger, (URL, OTHER), requests=4)
    _approve(ledger, plan)
    client, _, sent = _client(ledger, now, plan, {URL: Response(302, {"location": OTHER}), OTHER: PAGE})
    assert client.fetch(URL).final_url == OTHER
    assert [call.args[0] for call in sent.call_args_list] == [
        "https://garage.example/robots.txt", URL, "https://press.example/robots.txt", OTHER,
    ]
    assert ledger.status(plan)["requests"] == 4
    with pytest.raises(PilotError, match="PILOT_BUDGET_EXHAUSTED"):
        client.fetch(OTHER)


@pytest.mark.parametrize(("location", "error"), [
    ("/another", "PILOT_URL_NOT_APPROVED"),
    ("/notes/../story?view=summary&lang=vi", "INVALID_REDIRECT"),
    ("/story?view=full&lang=vi", "PILOT_URL_NOT_APPROVED"),
])
def test_denied_redirect_never_sends_the_destination(rig, location, error):
    ledger, now = rig
    plan = _plan(ledger)
    _approve(ledger, plan)
    client, dns, sent = _client(ledger, now, plan, {URL: Response(302, {"location": location})})
    with pytest.raises((FetchError, PilotError, PermissionError), match=error):
        client.fetch(URL)
    assert dns.call_count == sent.call_count == 2


def test_robots_redirect_cannot_use_an_approved_page_or_path(rig):
    ledger, now = rig
    plan = _plan(ledger)
    _approve(ledger, plan)
    routes = {plan.robots[0]: Response(302, {"location": URL})}
    client, dns, transport = _client(ledger, now, plan, routes)
    with pytest.raises(FetchError, match="PILOT_ROBOTS_REDIRECT_BLOCKED"):
        client.fetch(URL)
    assert dns.call_count == transport.call_count == 1


def test_retry_and_failed_attempts_exhaust_budget_across_restart(rig, tmp_path):
    ledger, now = rig
    plan = _plan(ledger, requests=2, response_bytes=32, total_bytes=64)
    _approve(ledger, plan)
    sent = Mock(side_effect=[ROBOTS, OSError("fixture IO")])
    client, _, _ = _client(ledger, now, plan, request=sent)
    with pytest.raises(PilotError, match="PILOT_BUDGET_EXHAUSTED"):
        client.fetch(URL)
    assert sent.call_count == 2
    second = PilotLedger(tmp_path, wall=ledger.wall, clock=ledger.clock)
    assert second.status(plan)["requests"] == 2 and second.status(plan)["bytes"] == 32
    restarted, dns, transport = _client(second, now, plan)
    with pytest.raises(PilotError, match="PILOT_BUDGET_EXHAUSTED"):
        restarted.fetch(URL)
    dns.assert_not_called()
    transport.assert_not_called()


def test_remote_access_restriction_stops_without_retry(rig):
    ledger, now = rig
    plan = _plan(ledger)
    _approve(ledger, plan)
    client, dns, sent = _client(ledger, now, plan, {plan.robots[0]: Response(429, {"retry-after": "1"})})
    for _ in range(2):
        with pytest.raises(PilotError, match="PILOT_REMOTE_RESTRICTION"):
            client.fetch(URL)
    assert dns.call_count == sent.call_count == ledger.status(plan)["requests"] == 1


def test_concurrent_visits_share_atomic_request_and_byte_reservations(rig, tmp_path):
    ledger, now = rig
    plan = _plan(ledger, (URL, OTHER, THIRD), requests=2, response_bytes=8, total_bytes=16)
    _approve(ledger, plan)
    one, two, release = Event(), Event(), Event()

    def hold(event):
        def send(*_):
            event.set()
            assert release.wait(10)
            return ROBOTS
        return Mock(side_effect=send)

    first, _, sent1 = _client(ledger, now, plan, request=hold(one))
    reopened = PilotLedger(tmp_path, wall=ledger.wall, clock=ledger.clock)
    second, _, sent2 = _client(reopened, now, plan, request=hold(two))
    with ThreadPoolExecutor(max_workers=2) as workers:
        a = workers.submit(first.fetch, URL)
        b = workers.submit(second.fetch, OTHER)
        try:
            assert one.wait(5) and two.wait(5)
            assert reopened.status(plan)["requests"] == 2 and reopened.status(plan)["bytes"] == 16
            third, dns, transport = _client(reopened, now, plan)
            with pytest.raises(PilotError, match="PILOT_BUDGET_EXHAUSTED"):
                third.fetch(THIRD)
            dns.assert_not_called()
            transport.assert_not_called()
        finally:
            release.set()
        for pending in (a, b):
            with pytest.raises(PilotError, match="PILOT_BUDGET_EXHAUSTED"):
                pending.result(timeout=10)
    assert sent1.call_count == sent2.call_count == 1


def test_concurrency_stop_and_expiry_are_enforced_before_dns(rig):
    ledger, now = rig
    plan = _plan(ledger, (URL, OTHER), concurrency=1)
    _approve(ledger, plan)
    client, dns, transport = _client(ledger, now, plan)
    with ledger.visit(plan, URL):
        with pytest.raises(PilotError, match="PILOT_CONCURRENCY_EXHAUSTED"):
            client.fetch(OTHER)
    ledger.stop(plan, actor=REVIEWER, confirmed=True)
    with pytest.raises(PilotError, match="PILOT_EMERGENCY_STOP"):
        client.fetch(URL)
    expired = replace(plan, id="expires", expires=int(now[0]) + 5)
    _approve(ledger, expired)
    latest, _, _ = _client(ledger, now, expired, resolver=dns, request=transport)
    now[0] += 5
    with pytest.raises(PilotError, match="PILOT_APPROVAL_EXPIRED"):
        latest.fetch(URL)
    dns.assert_not_called()
    transport.assert_not_called()


def test_emergency_stop_after_resolution_fences_send_and_revocation_is_terminal(rig):
    ledger, now = rig
    plan = _plan(ledger)
    _approve(ledger, plan)

    def stop(*_):
        ledger.stop(plan, actor=REVIEWER, confirmed=True)
        return [PUBLIC]

    client, _, transport = _client(ledger, now, plan, resolver=Mock(side_effect=stop))
    with pytest.raises(PilotError, match="PILOT_EMERGENCY_STOP"):
        client.fetch(URL)
    transport.assert_not_called()
    ledger.stop(plan, actor=REVIEWER, confirmed=True, revoke=True)
    ledger.stop(plan, actor=REVIEWER, confirmed=True)
    with pytest.raises(PilotError, match="PILOT_APPROVAL_REVOKED"):
        client.fetch(URL)


def test_global_deadline_and_clock_rollback_survive_a_new_ledger(rig, tmp_path):
    ledger, now = rig
    plan = _plan(ledger, duration=5)
    _approve(ledger, plan)
    client, _, _ = _client(ledger, now, plan, {URL: PAGE})
    assert client.fetch(URL).response == PAGE
    restarted = PilotLedger(tmp_path, wall=ledger.wall, clock=ledger.clock)
    other, dns, sent = _client(restarted, now, plan)
    original = now[0]
    now[0] = 1000.5
    with pytest.raises(PilotError, match="PILOT_CLOCK_ROLLBACK"):
        other.fetch(URL)
    now[0] = original + 3
    with pytest.raises(PilotError, match="PILOT_DEADLINE"):
        other.fetch(URL)
    dns.assert_not_called()
    sent.assert_not_called()


def test_wire_decompression_and_lower_remaining_aggregate_cap(rig):
    ledger, now = rig
    plan = _plan(ledger, response_bytes=10, total_bytes=12)
    _approve(ledger, plan)
    robots = Response(200, {"content-type": "text/plain"}, b"abcdef")
    client, _, sent = _client(ledger, now, plan, {plan.robots[0]: robots, URL: PAGE})
    with pytest.raises(PilotError, match="PILOT_RESPONSE_TOO_LARGE"):
        client.fetch(URL)
    assert sent.call_args.args[2].max_bytes == 6
    assert ledger.status(plan)["bytes"] == 12
    assert _bounded_body(BytesIO(b"abc").read, {"content-length": "3"}, 3, strict=True) == b"abc"
    wire = BytesIO(b"123456")
    with pytest.raises(FetchError, match="RESPONSE_TOO_LARGE"):
        _bounded_body(wire.read, {}, 5, strict=True)
    assert wire.tell() == 5
    packed = gzip.compress(b"x" * 2048)
    wire = BytesIO(packed)
    with pytest.raises(FetchError, match="RESPONSE_TOO_LARGE"):
        _bounded_body(wire.read, {"content-encoding": "gzip"}, 128, strict=True)
    assert wire.tell() <= 128


def test_mismatched_permit_url_and_address_never_dispatch(rig):
    ledger, _ = rig
    plan = _plan(ledger, (URL, OTHER))
    _approve(ledger, plan)
    with ledger.visit(plan, URL) as (visit, _), visit.reserve(URL, PUBLIC, robots=False) as permit:
        for url, address in ((OTHER, PUBLIC), (URL, "1.1.1.1")):
            with pytest.raises(PilotError, match="PILOT_TRANSPORT_MISMATCH"):
                permit.remaining(url, address)
        with permit.dispatch(URL, PUBLIC):
            pass
        with pytest.raises(PilotError, match="PILOT_REQUEST_NOT_RESERVED"):
            permit.remaining(URL, PUBLIC)


def test_native_path_checks_permit_exact_get_peer_and_cap_with_mock_socket(rig, monkeypatch):
    ledger, _ = rig
    plan = _plan(ledger, mode="LIVE", response_bytes=8)
    _approve(ledger, plan)
    # Permit-path coverage only. The process-wide audit denial remains installed.
    monkeypatch.setattr(http, "network_isolated", lambda: False)
    monkeypatch.setattr(PilotLedger, "_runtime", staticmethod(lambda _: None))
    peer = Mock()
    peer.getpeername.return_value = (PUBLIC, 443)
    response = Mock(status=200)
    response.getheaders.return_value = [("Content-Type", "text/html"), ("Content-Length", "9")]
    conn = Mock()
    conn.connect.side_effect = lambda: setattr(conn, "sock", conn._create_connection(("garage.example", 443), 4, None))
    conn.getresponse.return_value = response
    session = Mock(return_value=conn)
    monkeypatch.setattr(http, "HTTPSConnection", session)
    monkeypatch.setattr(http.socket, "socket", Mock(return_value=peer))
    with ledger.visit(plan, URL) as (visit, _), visit.reserve(URL, PUBLIC, robots=False) as permit:
        with pytest.raises(FetchError, match="RESPONSE_TOO_LARGE"):
            http.pinned_request(URL, PUBLIC, http.FetchLimits(), permit=permit)
        with pytest.raises(PilotError, match="PILOT_REQUEST_NOT_RESERVED"):
            http.pinned_request(URL, PUBLIC, http.FetchLimits(), permit=permit)
    peer.connect.assert_called_once_with((PUBLIC, 443))
    assert session.call_args.args[0] == "garage.example"
    assert session.call_args.kwargs["context"].check_hostname
    assert conn.request.call_args.args == ("GET", "/story?view=summary&lang=vi")
    conn.request.assert_called_once()
    response.read.assert_not_called()
    assert ledger.status(plan)["bytes"] == 8 and ledger.status(plan)["requests"] == 1


def test_unclean_process_exit_does_not_refund_reservations(tmp_path):
    from time import time

    ledger = PilotLedger(tmp_path)
    plan = PilotPlan("process-fixture", (URL,), int(time()) + 60, "MOCK",
                     PilotLimits(requests=1, response_bytes=19))
    _approve(ledger, plan)
    code = r"""
import os, sys
from pathlib import Path
from scripts.offline_guard import install
install(Path.cwd())
from core.backlink_pilot import PilotLedger
from core.backlink_pilot_scope import PilotLimits,PilotPlan
ledger = PilotLedger(sys.argv[1])
plan = PilotPlan("process-fixture",(sys.argv[2],),int(sys.argv[3]),"MOCK",
                 PilotLimits(requests=1,response_bytes=19))
with ledger.visit(plan,plan.urls[0]) as (visit,_), visit.reserve(plan.urls[0],"93.184.216.34",robots=False):
    os._exit(0)
"""
    subprocess.run([sys.executable, "-B", "-c", code, str(tmp_path), URL, str(plan.expires)],
                   cwd=Path(__file__).resolve().parents[1], check=True, capture_output=True, timeout=30)
    reopened = PilotLedger(tmp_path)
    status = reopened.status(plan)
    assert (status["requests"], status["bytes"], status["active_visits"]) == (1, 19, 1)
    with pytest.raises(PilotError, match="PILOT_BUDGET_EXHAUSTED"), reopened.visit(plan, URL):
        pytest.fail("a restart reopened an exhausted pilot")


def test_ordinary_fetch_and_live_mode_have_no_preapproval_egress(rig, monkeypatch):
    ledger, now = rig
    resolver, request = Mock(), Mock()
    ordinary = SafeHTTPFetcher(approved_urls=[URL], allow_external_crawl=True, resolver=resolver, request=request)
    with pytest.raises(FetchError, match="EXTERNAL_CRAWL_BLOCKED"):
        ordinary.fetch(URL)
    resolver.assert_not_called()
    request.assert_not_called()
    plan = _plan(ledger, mode="LIVE")
    _approve(ledger, plan)
    with pytest.raises(PilotError, match="PILOT_TRANSPORT_MISMATCH"):
        _client(ledger, now, plan)
    monkeypatch.setenv("ALLOW_EXTERNAL_CRAWL", "true")
    with pytest.raises(PilotError, match="PILOT_LIVE_NOT_ENABLED"):
        SafeHTTPFetcher.for_pilot(ledger, plan).fetch(URL)
    assert ledger.status(plan)["requests"] == 0


def test_runtime_import_and_isolated_bootstrap_do_not_read_project_env_or_send(tmp_path):
    code = r"""
from pathlib import Path
import os, sys
root = Path.cwd()
def barrier(event, args):
    if event == "open" and isinstance(args[0], (str, bytes)):
        path = Path(os.fsdecode(args[0])).resolve()
        if path == root / ".env" or path == root / "data" / "htd_seo.db" or root / "secrets" in path.parents:
            raise AssertionError("protected path open")
    if event.startswith("socket.") and event != "socket.__new__":
        raise AssertionError("unexpected socket event")
sys.addaudithook(barrier)
from connectors.backlink_http import FetchLimits, pinned_request
from core.backlink_pilot import PilotError, PilotLedger
assert "core.config" not in sys.modules
try:
    pinned_request("https://garage.example/story", "93.184.216.34", FetchLimits())
except PilotError as exc:
    assert str(exc) == "PILOT_REQUEST_REQUIRED"
else:
    raise AssertionError("unapproved native transport")
try:
    PilotLedger(sys.argv[1])
except PilotError as exc:
    assert str(exc) == "PILOT_ISOLATION_REQUIRED"
else:
    raise AssertionError("workspace should need explicit isolation")
os.environ["HTD_BACKLINK_PILOT_ISOLATED"] = "1"
app_db = Path(sys.argv[1]) / "canary-app.sqlite3"
os.environ["SQLITE_PATH"] = str(app_db)
os.environ["DATABASE_URL"] = "sqlite:///" + app_db.as_posix()
PilotLedger(sys.argv[1])
assert "core.config" in sys.modules
"""
    env = {k: v for k, v in os.environ.items() if k not in {
        "HTD_BACKLINK_PILOT_ISOLATED", "HTD_OFFLINE_TESTING", "HTD_TEST_ISOLATION",
    }}
    subprocess.run([sys.executable, "-B", "-c", code, str(tmp_path)], cwd=Path(__file__).resolve().parents[1],
                   env=env, check=True, capture_output=True, timeout=35)
