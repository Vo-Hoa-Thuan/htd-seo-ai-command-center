"""Guarded offline acceptance of approved provider discovery and isolation."""
from dataclasses import replace
import io
import json
from time import perf_counter
from unittest.mock import Mock

import pytest

from connectors.backlink_http import FetchError, FetchResult, Response
from connectors.backlink_live_provider import provider_request, provider_ready
from core.backlink_discovery_scope import DiscoveryLimits, DiscoveryPlan, ENDPOINTS
from core.backlink_pilot import PilotError, PilotLedger
from services.backlink_evidence import ANDROID, CAMERA
from services.backlink_live_discovery import (
    DiscoveryRunner,
    campaign_worklist,
    discovery_csv,
    discovery_snapshot,
    expanded_queries,
    install_discovery_schema,
    save_candidates,
    source_matches,
    source_monitoring,
    source_observations,
    source_plan,
    verify_sources,
)
from services.backlink_publication import Operator

ENDPOINT = "http://127.0.0.1:8888/search"
QUERIES = ("camera hành trình đánh giá", "camera hành trình lắp đặt")
ACTOR = Operator("independent-local-review", "REVIEWER")


class Clock:
    def __init__(self):
        self.value = 0.0

    def wall(self):
        return 1_796_000_000 + self.value

    def __call__(self):
        return self.value

    def wait(self, seconds):
        self.value += seconds


@pytest.fixture
def environment(tmp_path):
    clock = Clock()
    return PilotLedger(tmp_path, wall=clock.wall, clock=clock), clock


def plan(clock, **options):
    opts = {"id": "discovery-test", "provider": "SEARXNG", "endpoint": ENDPOINT, "campaign": CAMERA,
            "queries": QUERIES, "expires": int(clock.wall()) + 300, "mode": "MOCK"}
    return DiscoveryPlan(**(opts | options))


def approve(ledger, scope):
    bound = scope.ledger_plan()
    return ledger.approve(bound, actor=ACTOR, expected_hash=ledger.approval_hash(bound), confirmed=True)


def payload(*pairs):
    return json.dumps({"results": [{"url": url, "title": title} for url, title in pairs]}).encode()


def test_configuration_and_exact_scope(environment):
    ledger, clock = environment
    draft = plan(clock, pages=2, engines=("bing", "duckduckgo"))
    assert len(draft.calls()) == 4
    assert draft.calls()[0].params == (("q", QUERIES[0]), ("format", "json"), ("language", "vi"),
                                       ("pageno", "1"), ("engines", "bing,duckduckgo"))
    assert DiscoveryPlan.from_manifest(json.loads(json.dumps(draft.manifest()))) == draft
    for endpoint in ("http://localhost:8888/search", "http://127.0.0.2:8888/search",
                     "https://host.example/search", ENDPOINT + "?q=unsafe", ENDPOINT + "#x"):
        with pytest.raises(ValueError):
            replace(draft, endpoint=endpoint)
    with pytest.raises(PilotError, match="DISCOVERY_RUNTIME_DISABLED"):
        provider_ready(draft)
    assert approve(ledger, draft)
    calls = Mock()
    with pytest.raises(PilotError, match="PILOT_APPROVAL_MISMATCH"):
        DiscoveryRunner(ledger, mock=calls).run(replace(draft, queries=("một query đã sửa",)))
    calls.assert_not_called()
    assert expanded_queries(CAMERA, competitor="example.org", model="Ford Ranger")[-2]["intent"] == "COMPETITOR"
    assert "Ford Ranger" in expanded_queries(ANDROID, model="Ford Ranger")[-1]["query"]


def test_unapproved_expired_and_separate_source_approval(environment):
    ledger, clock = environment
    draft = plan(clock)
    mock = Mock()
    runner = DiscoveryRunner(ledger, mock=mock, wait=clock.wait)
    with pytest.raises(PilotError, match="PILOT_APPROVAL_REQUIRED"):
        runner.run(draft)
    approve(ledger, draft)
    with pytest.raises(PilotError, match="PILOT_APPROVAL_REQUIRED"):
        verify_sources(ledger, "review", [("https://publisher.example/actual", CAMERA)], draft.expires)
    clock.wait(301)
    with pytest.raises(PilotError, match="PILOT_APPROVAL_EXPIRED"):
        runner.run(draft)
    mock.assert_not_called()


def test_restart_cache_dedup_and_csv(environment):
    ledger, clock = environment
    draft = plan(clock)
    approve(ledger, draft)
    responses = Mock(return_value=Response(200, {}, payload(
        ("https://garage.example/x", "=SUM(1,1)"),
        ("https://garage.example/x", "duplicate"),
        ("https://garage.example/y", "Gara ô tô"),
        ("https://garagespam.example/link", "PBN link farm"))))
    assert DiscoveryRunner(ledger, mock=responses, wait=clock.wait).run(draft)["status"] == "COMPLETE"
    assert responses.call_count == 2 and clock.value >= 3
    snap = discovery_snapshot(ledger.db.workspace, draft.id)
    assert (snap["count"], snap["domains"], snap["history"][0]["raw_results"]) == (2, 1, 8)
    assert {row["classification"] for row in snap["rows"]} == {"DISCOVERED"}
    assert {row["label"] for row in snap["rows"]} == {"MOCK"}
    assert len(snap["rows"][0]["provenance"]) == 2
    assert b"'=SUM" in discovery_csv(snap["rows"])
    assert not snap["verified"]
    again = replace(draft, id="same-query-new-review")
    assert approve(ledger, again)
    responses.reset_mock()
    assert DiscoveryRunner(ledger, mock=responses, wait=clock.wait).run(again)["status"] == "COMPLETE"
    responses.assert_not_called()
    assert discovery_snapshot(ledger.db.workspace, again.id)["rows"][0]["provenance"][0]["cached_from"] == draft.id
    worklist = campaign_worklist(ledger.db.workspace, CAMERA, label="MOCK")
    assert len(worklist) == 2 and all(row["batch_count"] == 2 for row in worklist)
    assert not campaign_worklist(ledger.db.workspace, CAMERA)
    with pytest.raises(PilotError, match="DISCOVERY_BATCH_ALREADY_STARTED"):
        DiscoveryRunner(ledger, mock=responses, wait=clock.wait).run(again)


@pytest.mark.parametrize(("status", "body", "expected"), [
    (302, b"", "DISCOVERY_REDIRECT_BLOCKED"),
    (429, b"", "DISCOVERY_PROVIDER_RESTRICTED"),
    (200, b"{not json", "DISCOVERY_MALFORMED_JSON"),
])
def test_bad_response_stops_batch_without_retry(environment, status, body, expected):
    ledger, clock = environment
    draft = plan(clock)
    approve(ledger, draft)
    request = Mock(return_value=Response(status, {"retry-after": "30", "location": "https://remote.example/"}, body))
    result = DiscoveryRunner(ledger, mock=request, wait=clock.wait).run(draft)
    assert result["status"] == "FAIL" and result["reason"] == expected
    assert request.call_count == 1
    snap = discovery_snapshot(ledger.db.workspace, draft.id)
    assert snap["history"][0]["requests"] == 1 and not snap["rows"]
    if status == 429:
        other = replace(draft, id="provider-cooldown")
        approve(ledger, other)
        request.reset_mock()
        assert DiscoveryRunner(ledger, mock=request, wait=clock.wait).run(other)["reason"] == "DISCOVERY_PROVIDER_COOLDOWN"
        request.assert_not_called()


def test_result_byte_and_geographic_budgets(environment):
    ledger, clock = environment
    draft = plan(clock, limits=DiscoveryLimits(raw_results=2, body_bytes=500, total_bytes=1000))
    approve(ledger, draft)
    req = Mock(return_value=Response(200, {}, payload(*[
        ("https://review.example/a", "test"), ("https://review.example/b", "test"), ("https://review.example/c", "test")
    ])))
    assert DiscoveryRunner(ledger, mock=req, wait=clock.wait).run(draft)["reason"] == "DISCOVERY_RAW_RESULT_BUDGET"
    bbox = (10.72, 106.61, 10.87, 106.78)
    osm = plan(clock, id="osm", provider="OSM", endpoint=ENDPOINTS["OSM"], queries=(), bbox=bbox,
               limits=DiscoveryLimits(requests=1))
    assert "[timeout:15]" in dict(osm.calls()[0].params)["data"]
    assert "service:vehicle:electrical" in dict(osm.calls()[0].params)["data"]
    approve(ledger, osm)
    data = json.dumps({"elements": [{"id": 12, "type": "node", "tags": {
        "service:vehicle:electrical": "yes", "name": "Gara điện ô tô", "phone": "do-not-retain"}}]}).encode()
    assert DiscoveryRunner(ledger, mock=lambda _: Response(200, {}, data), wait=clock.wait).run(osm)["status"] == "COMPLETE"
    item, = discovery_snapshot(ledger.db.workspace, osm.id)["rows"]
    assert item["category"] == "AUTOMOTIVE_ELECTRONICS" and item["classification"] == "BUSINESS_OPPORTUNITY"
    assert "do-not-retain" not in str(item)
    with pytest.raises(ValueError):
        replace(osm, bbox=(47, 8, 47.1, 8.1))
    brave = plan(clock, id="brave", provider="BRAVE", endpoint=ENDPOINTS["BRAVE"],
                 limits=DiscoveryLimits(requests=2, cost_microusd=10000))
    assert dict(brave.calls()[0].params)["country"] == "VN"
    with pytest.raises(ValueError, match="DISCOVERY_COST_SCOPE_REQUIRED"):
        replace(brave, limits=DiscoveryLimits(requests=2))


def test_native_loopback_peer_and_timeout(monkeypatch, environment):
    ledger, clock = environment
    draft = plan(clock, queries=(QUERIES[0],))
    approve(ledger, draft)
    import connectors.backlink_live_provider as transport
    sock, http = Mock(), Mock()
    sock.getpeername.return_value = ("127.0.0.1", 8888)
    data = payload(("https://garage.example/a", "gara"))
    receipt = Mock(status=200, length=0)
    receipt.getheaders.return_value = [("Content-Type", "application/json"), ("Content-Length", str(len(data)))]
    receipt.read.side_effect = io.BytesIO(data).read
    http.getresponse.return_value = receipt
    http.connect.side_effect = lambda: setattr(http, "sock", http._create_connection(("127.0.0.1", 8888), 5, None))
    monkeypatch.setattr(transport, "HTTPConnection", Mock(return_value=http))
    monkeypatch.setattr(transport.socket, "socket", Mock(return_value=sock))
    call = draft.calls()[0]
    bound, url = draft.ledger_plan(), draft.url_key(call)
    with ledger.visit(bound, url) as (visit, _):
        with visit.reserve(url, "127.0.0.1", robots=False) as permit:
            assert provider_request(draft, call, "127.0.0.1", permit).body == data
    sock.connect.assert_called_once_with(("127.0.0.1", 8888))
    assert http.request.call_args.args[0] == "GET" and http.request.call_args.args[1].startswith("/search?q=")
    clock.wait(4)
    sock.connect.side_effect = TimeoutError
    with ledger.visit(bound, url) as (visit, _):
        with visit.reserve(url, "127.0.0.1", robots=False) as permit:
            with pytest.raises(FetchError, match="DISCOVERY_REQUEST_TIMEOUT"):
                provider_request(draft, call, "127.0.0.1", permit)


def test_manifest_binding_and_hardlink_rejected(environment, monkeypatch):
    import os
    from scripts.backlink_discovery_pilot import approval_status, load_manifest, require_manifest_binding

    ledger, clock = environment
    scope = plan(clock, mode="LIVE")
    bound = scope.ledger_plan()
    stat = ledger.db.db_path.stat()
    entry = {"plan": scope.manifest(), "sqlite": str(ledger.db.db_path), "approval_hash": ledger.approval_hash(bound),
             "database_identity": {"dev": stat.st_dev, "ino": stat.st_ino}}
    path = ledger.db.workspace
    draft = path / f"{scope.id}.json"
    draft.write_text(json.dumps(entry), encoding="utf-8")
    loaded, reopened, _ = load_manifest(path, scope.id)
    assert require_manifest_binding(loaded, reopened, ledger) == entry["approval_hash"]
    monkeypatch.setattr("scripts.backlink_discovery_pilot.time", clock.wall)
    assert approval_status(path, loaded, reopened) == "PILOT_APPROVAL_REQUIRED"
    approve(ledger, scope)
    assert approval_status(path, loaded, reopened) == "APPROVED"
    loaded["database_identity"]["ino"] += 1
    with pytest.raises(PilotError, match="PILOT_APPROVAL_MISMATCH"):
        require_manifest_binding(loaded, reopened, ledger)
    os.link(draft, path / "synthetic-alias.json")
    with pytest.raises(PermissionError, match="BACKLINK_UNSAFE_LOCAL_PATH"):
        load_manifest(path, scope.id)


def test_exact_html_anchor_observation():
    source = "https://editorial.example/article"
    page = f'<html><a href="{CAMERA}" rel="nofollow">HTD Camera</a><p>{ANDROID}</p></html>'.encode()
    pairs = [(source, CAMERA), (source, ANDROID)]
    evidence = source_matches(page, source, pairs)
    assert evidence == [(CAMERA, [{"target": CAMERA, "anchor": "HTD Camera", "rel": ["nofollow"], "count": 1}])]
    assert not source_matches(page, "https://editorial.example/redirected", pairs)
    marker = "ghp_" + "a" * 36
    secret_page = f'<a href="{CAMERA}">HTD {marker}</a>'.encode()
    assert marker not in str(source_matches(secret_page, source, pairs))
    with pytest.raises(ValueError, match="UNSAFE_VERIFICATION_URL"):
        source_plan("draft", [(source, "https://htd.net.vn/" + marker)], 1_796_000_300)
    first, _ = source_plan("draft", [(source, CAMERA)], 1_796_000_300)
    changed, _ = source_plan("draft", [(source, ANDROID)], 1_796_000_300)
    assert first.id != changed.id


def test_capacity_10000_candidates_synthetic(environment):
    ledger, clock = environment
    target = CAMERA
    rows = [{"source_url": f"https://cap{i % 100}.example/{i:05}", "domain": f"cap{i % 100}.example",
             "evidence_url": "", "label": "MOCK", "classification": "DISCOVERED"} for i in range(10_000)]
    t = perf_counter()
    with ledger._write() as conn:
        install_discovery_schema(conn)
        conn.execute("""INSERT INTO backlink_discovery_batches(id,provider,campaign,label,started,lease_until,status)
            VALUES ('capacity','SYNTHETIC',?,'MOCK',0,0,'COMPLETE')""", (target,))
        for key in ("synthetic", "dedup-check"):
            save_candidates(conn, "capacity", rows, call_id=key, query="fixture", page=1,
                            cached_from=None, urls=10_000, domains=100)
    insert_ms = (perf_counter() - t) * 1000
    t = perf_counter()
    sample = discovery_snapshot(ledger.db.workspace, "capacity", offset=9950)
    read_ms = (perf_counter() - t) * 1000
    assert (sample["count"], sample["domains"], len(sample["rows"])) == (10_000, 100, 50)
    assert all(len(row["provenance"]) == 2 and row["label"] == "MOCK" for row in sample["rows"])
    print(f"SYNTHETIC_CAPACITY candidates=10000 domains=100 occurrences=20000 insert_dedup_ms={insert_ms:.2f} page_ms={read_ms:.2f}")


def test_existing_dashboard_has_live_configuration_and_no_fake_rows():
    from pathlib import Path
    from streamlit.testing.v1 import AppTest

    page = Path(__file__).resolve().parents[1] / "pages" / "14_Backlink_Discovery.py"
    dashboard = AppTest.from_file(str(page), default_timeout=30).run()
    assert not dashboard.exception
    assert any(button.disabled for button in dashboard.button if "Chạy Discovery" in button.label)
    assert any("Chưa có lịch sử provider" in item.value for item in dashboard.caption)
    assert not dashboard.dataframe

def test_searxng_readiness_never_submits_a_query(monkeypatch):
    from connectors import backlink_live_provider as transport

    monkeypatch.setattr(transport, "network_isolated", lambda: False)
    approved_config = {"public_instance": False, "version": "2026.11.29",
                       "engines": [{"name": name, "enabled": True} for name in ("duckduckgo", "wikipedia")]}
    headers = {"content-type": "application/json"}
    requests = Mock(side_effect=[
        Response(200, {}, b"OK"), Response(200, headers, json.dumps(approved_config).encode()),
        Response(400, headers, b'{"error":"No query"}'),
    ])
    with pytest.raises(PilotError, match="SEARXNG_PROBE_PATH_DENIED"):
        transport._searxng_probe_response(8888, "/search?q=caller-text")
    monkeypatch.setattr(transport, "_searxng_probe_response", requests)
    assert transport.probe_searxng(ENDPOINT)["engines"] == ["duckduckgo", "wikipedia"]
    assert [call.args for call in requests.call_args_list] == [
        (8888, "/healthz"), (8888, "/config"), (8888, "/search?format=json")]
    with pytest.raises(ValueError, match="SEARXNG_LOOPBACK_ENDPOINT_REQUIRED"):
        transport.probe_searxng("http://not-approved.example:8888/search")
    assert requests.call_count == 3


def test_dashboard_docker_readiness_requires_loopback_binding(monkeypatch):
    from services import searxng_deployment

    monkeypatch.setattr(searxng_deployment, "network_isolated", lambda: False)
    data = {"image": "ghcr.io/searxng/searxng@sha256:" + "f" * 64, "status": "running",
            "health": "healthy", "memory": 1073741824, "cpus": 1500000000, "pids": 128,
            "ports": {"8080/tcp": [{"HostIp": "0.0.0.0", "HostPort": "8888"}]}}
    docker = Mock(side_effect=["29.4.3", json.dumps(data)])
    probe = Mock()
    monkeypatch.setattr(searxng_deployment, "_docker", docker)
    monkeypatch.setattr(searxng_deployment, "probe_searxng", probe)
    assert searxng_deployment.deployment_readiness(ENDPOINT)["container"] == "BLOCKED"
    probe.assert_not_called()


def _tavily_plan(clock, **kwargs):
    from connectors.backlink_live_provider import tavily_key_identity
    key = "tvly-" + "x" * 32
    opts = dict(provider="TAVILY", endpoint=ENDPOINTS["TAVILY"], credit_limit=2,
                credential_id=tavily_key_identity(key), limits=DiscoveryLimits(requests=2))
    return plan(clock, **(opts | kwargs)), key


def test_tavily_post_body_and_credential_binding(monkeypatch, environment):
    ledger, clock = environment
    scope, key = _tavily_plan(clock)
    call = scope.calls()[0]
    spec = json.loads(call.payload)
    assert spec == {"query": QUERIES[0], "search_depth": "basic", "topic": "general", "max_results": 20,
                    "auto_parameters": False, "include_answer": False, "include_raw_content": False,
                    "include_images": False, "include_usage": True, "language": "vi"}
    assert call.method == "POST" and call.url == "https://api.tavily.com/search" and key not in scope.ledger_plan().serialized()
    for field, value in (("search_depth", "advanced"), ("include_raw_content", True)):
        unauthorized = scope.manifest()
        unauthorized["requests"][0]["payload"][field] = value
        with pytest.raises(ValueError, match="DISCOVERY_MANIFEST_CHANGED"):
            DiscoveryPlan.from_manifest(unauthorized)
    with pytest.raises(ValueError):
        replace(scope, endpoint="https://api.tavily.com/extract")
    import connectors.backlink_live_provider as transport
    sock, http = Mock(), Mock()
    sock.getpeername.return_value = ("8.8.8.8", 443)
    data = b'{"results":[],"usage":{"credits":1}}'
    reply = Mock(status=200, length=0)
    reply.getheaders.return_value = [("Content-Type", "application/json"), ("Content-Length", str(len(data)))]
    reply.read.side_effect = io.BytesIO(data).read
    http.getresponse.return_value = reply
    http.connect.side_effect = lambda: setattr(http, "sock", http._create_connection(("api.tavily.com", 443),5,None))
    factory = Mock(return_value=http)
    monkeypatch.setattr(transport, "HTTPSConnection", factory)
    monkeypatch.setattr(transport.socket, "socket", Mock(return_value=sock))
    bound, url = scope.ledger_plan(), scope.url_key(call)
    with pytest.raises(PilotError, match="PILOT_APPROVAL_REQUIRED"), ledger.visit(bound, url):
        pass
    approve(ledger, scope)
    with ledger.visit(bound, url) as (visit, _):
        with visit.reserve(url, "8.8.8.8", robots=False) as permit:
            with pytest.raises(PilotError, match="TAVILY_CREDENTIAL_MISMATCH"):
                provider_request(scope, call, "8.8.8.8", permit, key="tvly-" + "y"*32)
            with pytest.raises(PilotError, match="TAVILY_CREDIT_ADMISSION_REQUIRED"):
                provider_request(scope, call, "8.8.8.8", permit, key=key)
            assert not factory.called
            from services.backlink_live_discovery import _prepare_query, _initial_query
            with ledger._write() as conn:
                install_discovery_schema(conn)
            _prepare_query(ledger, scope, call, visit, _initial_query(scope, call))
            assert provider_request(scope, call, "8.8.8.8", permit, key=key).body == data
            with pytest.raises(PilotError):
                provider_request(scope, call, "8.8.8.8", permit, key=key)
    assert factory.call_args.args[:2] == ("api.tavily.com", 443)
    assert factory.call_args.kwargs["context"].check_hostname is True
    assert http.request.call_args.args == ("POST", "/search")
    assert http.request.call_args.kwargs["body"] == call.payload.encode()
    assert http.request.call_args.kwargs["headers"]["Authorization"] == "Bearer " + key


def test_tavily_credit_exhaustion_and_empty_export_contract(environment):
    from services.backlink_live_discovery import discovery_exports, discovery_query_history

    ledger, clock = environment
    scope, secret = _tavily_plan(clock, credit_limit=1)
    approve(ledger, scope)
    sample = json.dumps({"results": [
        {"url": "https://garage.example/abc", "title": "Gara actual fixture", "content": secret},
        {"url": "https://htd.net.vn/camera", "title": "HTD source"}],
        "usage": {"credits": 1}}).encode()
    req = Mock(return_value=Response(200, {}, sample))
    result = DiscoveryRunner(ledger, mock=req, wait=clock.wait).run(scope)
    assert result["reason"] == "DISCOVERY_CREDIT_EXHAUSTED" and req.call_count == 1
    scope_rows = discovery_query_history(ledger.db.workspace, scope)
    assert [(r["status"], r["accounted_credits"]) for r in scope_rows] == [("SUCCESS", 1), ("NOT_ATTEMPTED", 0)]
    snapshot = discovery_snapshot(ledger.db.workspace, scope.id)
    assert snapshot["count"] == 1 and snapshot["rows"][0]["provider"] == "TAVILY"
    assert snapshot["rows"][0]["label"] == "MOCK" and "[REDACTED]" in snapshot["rows"][0]["context"]
    assert not snapshot["verified"]
    files = discovery_exports(snapshot, scope, scope_rows)
    assert set(files) == {"summary", "queries", "candidates", "domains", "errors", "budget"}
    assert all(secret.encode() not in content for content in files.values())
    failed = discovery_exports({**snapshot, "rows": []}, scope, scope_rows)
    assert len(failed["candidates"].decode("utf-8-sig").splitlines()) == 1
    assert b"http_status" in failed["queries"] and b"DISCOVERY_CREDIT_EXHAUSTED" in failed["errors"]


def test_captcha_circuit_persists_without_provider_fallback(environment):
    from services.backlink_live_discovery import discovery_query_history

    ledger, clock = environment
    scope = plan(clock)
    approve(ledger, scope)
    unavailable = Response(200, {}, b'{"results":[],"unresponsive_engines":[["duckduckgo","CAPTCHA"]]}')
    req = Mock(return_value=unavailable)
    assert DiscoveryRunner(ledger, mock=req, wait=clock.wait).run(scope)["reason"] == "DISCOVERY_UPSTREAM_UNAVAILABLE"
    newer = replace(scope, id="new-searxng-approval", queries=("distinct search",))
    approve(ledger, newer)
    clock.wait(10)
    assert DiscoveryRunner(ledger, mock=req, wait=clock.wait).run(newer)["reason"] == "DISCOVERY_PROVIDER_COOLDOWN"
    assert req.call_count == 1
    assert [r["status"] for r in discovery_query_history(ledger.db.workspace, scope)] == ["FAILED","NOT_ATTEMPTED"]
    assert discovery_query_history(ledger.db.workspace, scope)[0]["upstream_status"] == "CAPTCHA"
    alternative, _ = _tavily_plan(clock, id="unapproved-alternative")
    with pytest.raises(PilotError, match="PILOT_APPROVAL_REQUIRED"):
        DiscoveryRunner(ledger, mock=req, wait=clock.wait).run(alternative)
    assert req.call_count == 1



def test_interrupted_batch_displays_authoritative_budget(environment):
    from services.backlink_live_discovery import _prepare_query, _initial_query, discovery_query_history, discovery_exports

    ledger, clock = environment
    scope, _ = _tavily_plan(clock)
    approve(ledger, scope)
    call = scope.calls()[0]
    bound = scope.ledger_plan()
    with ledger._write() as conn:
        install_discovery_schema(conn)
        conn.execute("""INSERT INTO backlink_discovery_batches(id,provider,campaign,label,started,lease_until,status)
                        VALUES (?,?,?,'MOCK',?,?,'RUNNING')""", (scope.id,scope.provider,scope.campaign,clock.wall(),scope.expires))
    key = scope.url_key(call)
    with ledger.visit(bound, key) as (visit, _):
        _prepare_query(ledger, scope, call, visit, _initial_query(scope, call))
        with visit.reserve(key, "8.8.8.8", robots=False) as permit:
            with permit.dispatch(key, "8.8.8.8"):
                pass
            permit.measured(200,19,19)
    snapshot = discovery_snapshot(ledger.db.workspace,scope.id)
    assert (snapshot["history"][0]["requests"],snapshot["history"][0]["accounted_bytes"]) == (1,19)
    rows = discovery_query_history(ledger.db.workspace,scope)
    assert rows[0]["accounted_credits"] == 1 and rows[0]["credits"] is None
    assert rows[1]["status"] == "NOT_ATTEMPTED"
    assert b",1,2,19," in discovery_exports(snapshot,scope,rows)["budget"]


def test_stage_b_persists_matches_opportunities_and_errors_without_refetch(environment, monkeypatch):
    ledger, clock = environment
    source = "https://editorial.example/article"
    opportunity = "https://garage.example/camera"
    blocked = "https://restricted.example/camera"
    pairs = [(source, CAMERA), (opportunity, CAMERA), (blocked, CAMERA)]
    expiry = int(clock.wall()) + 300
    scope, _ = source_plan("stage-b-check", pairs, expiry)
    ledger.approve(scope, actor=ACTOR, expected_hash=ledger.approval_hash(scope), confirmed=True)

    def response(url):
        if url == blocked:
            raise FetchError("ROBOTS_DENIED")
        html = '<title>Camera hành trình ô tô</title><h1>Hướng dẫn camera hành trình</h1>'
        if url == source:
            html += f'<a href="{CAMERA}" rel="nofollow">Danh mục HTD</a>'
        return FetchResult(url, Response(200, {"x-robots-tag": "noindex"}, html.encode()), 0)

    fetcher = Mock(side_effect=response)
    # Only the transport lifecycle is simulated. The isolated ledger still checks grant and binding.
    monkeypatch.setattr(ledger, "_runtime", lambda _: None)
    monkeypatch.setattr("services.backlink_live_discovery.SafeHTTPFetcher.for_pilot", lambda *_: Mock(fetch=fetcher))
    verified = verify_sources(ledger, "stage-b-check", pairs, expiry)
    assert len(verified) == 1 and verified[0]["anchor"] == ["Danh mục HTD"]
    rows = {row["source_url"]: row for row in source_observations(ledger.db.workspace, pilot_id=scope.id)}
    assert rows[source]["classification"] == "VERIFIED_BACKLINK"
    assert rows[source]["h1"] == ["Hướng dẫn camera hành trình"]
    assert rows[source]["risk_signals"] == ["NOINDEX_SIGNAL"]
    assert rows[opportunity]["classification"] == "POTENTIAL_LINK_SOURCE"
    assert rows[blocked]["classification"] == "BLOCKED"
    assert rows[opportunity]["links"] == []
    assert verify_sources(ledger, "stage-b-check", pairs, expiry) == []
    assert fetcher.call_count == 3
    assert {row["monitoring_status"] for row in source_monitoring(ledger.db.workspace, CAMERA)} == {
        "NEW", "UNVERIFIED", "BLOCKED"}


    follow = [(source, CAMERA), ("https://terminal.example/camera", CAMERA),
              ("https://unattempted.example/camera", CAMERA)]
    later, _ = source_plan("stage-b-terminal", follow, expiry)
    ledger.approve(later, actor=ACTOR, expected_hash=ledger.approval_hash(later), confirmed=True)

    def terminal_response(url):
        if url == follow[1][0]:
            with ledger._write() as conn:
                ledger._stop(conn, later, "PILOT_REMOTE_RESTRICTION")
            raise PilotError("PILOT_REMOTE_RESTRICTION")
        assert url == source
        return FetchResult(url, Response(200, {}, b"<title>404 - Page not found</title>"), 0)

    fetcher.side_effect = terminal_response
    clock.wait(1)
    assert verify_sources(ledger, "stage-b-terminal", follow, expiry) == []
    assert fetcher.call_count == 5
    terminal_rows = source_observations(ledger.db.workspace, pilot_id=later.id)
    assert {r["reason"] for r in terminal_rows} == {"UNUSABLE_HTML", "PILOT_REMOTE_RESTRICTION"}
    assert {r["classification"] for r in terminal_rows} == {"UNVERIFIED", "BLOCKED"}
    assert not any(r["monitoring_status"] == "LOST" for r in source_monitoring(ledger.db.workspace, CAMERA))
