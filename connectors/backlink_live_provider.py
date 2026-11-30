"""Dial only approved provider requests. The crawler's loopback policy is unchanged."""
from contextlib import closing
from hashlib import sha256
from hmac import compare_digest
from http.client import HTTPConnection, HTTPException, HTTPSConnection
import ipaddress
import json
import os
import re
import socket
import ssl
from threading import Event, Timer
from time import monotonic
from urllib.parse import urlsplit

from connectors.backlink_http import (
    FetchError,
    Response,
    _bounded_body,
    _bounded_resolution,
    _public_address,
    resolve_host,
)
from core.backlink_discovery_scope import DiscoveryPlan, ProviderCall, provider_endpoint
from core.backlink_pilot import PilotError, _PilotRequest
from scripts.offline_guard import network_isolated


def tavily_key_identity(key):
    return sha256(b"htd-tavily-key-v1\0" + key.encode("ascii")).hexdigest()


def tavily_key():
    key = os.getenv("HTD_TAVILY_API_KEY", "")
    if not re.fullmatch(r"tvly-[A-Za-z0-9_-]{20,180}", key):
        raise PilotError("TAVILY_CONFIGURATION_REQUIRED")
    return key


def provider_ready(plan):
    if os.getenv("HTD_BACKLINK_DISCOVERY_ENABLED") != "1":
        raise PilotError("DISCOVERY_RUNTIME_DISABLED")
    if plan.provider == "SEARXNG" and os.getenv("HTD_SEARXNG_ENDPOINT") != plan.endpoint:
        raise PilotError("SEARXNG_CONFIGURATION_REQUIRED")
    if plan.provider == "TAVILY":
        if plan.credential_id == "PENDING":
            raise PilotError("TAVILY_CONFIGURATION_REQUIRED")
        if os.getenv("HTD_TAVILY_FREE_QUOTA_CONFIRMED") != "1" or os.getenv("HTD_TAVILY_PAYG_DISABLED") != "1":
            raise PilotError("TAVILY_FREE_QUOTA_CONFIRMATION_REQUIRED")
        if not compare_digest(plan.credential_id, tavily_key_identity(tavily_key())):
            raise PilotError("TAVILY_CREDENTIAL_MISMATCH")
    if plan.provider == "OSM" and os.getenv("HTD_OVERPASS_ENABLED") != "1":
        raise PilotError("OVERPASS_DISABLED")
    if plan.provider == "BRAVE":
        maximum = os.getenv("HTD_BRAVE_MAX_COST_MICROUSD", "")
        if (os.getenv("HTD_BRAVE_BILLING_AUTHORIZED") != "1"
                or not maximum.isascii() or not maximum.isdecimal() or len(maximum) > 6
                or int(maximum) < plan.limits.cost_microusd):
            raise PilotError("BRAVE_PAID_REQUEST_BLOCKED")
        if not os.getenv("HTD_BRAVE_SEARCH_API_KEY"):
            raise PilotError("BRAVE_CONFIGURATION_REQUIRED")


def resolve_provider(plan, seconds):
    provider_endpoint(plan.provider, plan.endpoint)
    if plan.provider == "SEARXNG":
        return "127.0.0.1"
    host = urlsplit(plan.endpoint).hostname
    answers = _bounded_resolution(resolve_host, host, 443, min(3, seconds))
    if not answers or len(answers) > 32:
        raise FetchError("DNS_UNAVAILABLE")
    return str([_public_address(address) for address in answers][0])


def _numeric_socket(peer, port, timeout):
    sock = socket.socket(socket.AF_INET6 if peer.version == 6 else socket.AF_INET, socket.SOCK_STREAM)
    try:
        sock.settimeout(timeout)
        sock.connect((str(peer), port))
        if ipaddress.ip_address(sock.getpeername()[0]) != peer:
            raise FetchError("PEER_MISMATCH")
        return sock
    except BaseException:
        sock.close()
        raise


def _searxng_probe_response(port, path):
    """Read one fixed infrastructure endpoint on the configured loopback service."""
    if path not in ("/healthz", "/config", "/search?format=json"):
        raise PilotError("SEARXNG_PROBE_PATH_DENIED")
    peer = ipaddress.ip_address("127.0.0.1")
    with closing(HTTPConnection(str(peer), port, timeout=2)) as conn:
        conn._create_connection = lambda _dst, timeout, _source: _numeric_socket(peer, port, timeout)
        conn.connect()
        sock = conn.sock
        conn.auto_open = 0

        def expire():
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass

        timer = Timer(3, expire)
        timer.daemon = True
        timer.start()
        try:
            conn.request("GET", path, headers={"Accept-Encoding": "identity", "Connection": "close",
                                               "User-Agent": "HTDBacklink/1.1 health"})
            with closing(conn.getresponse()) as response:
                headers = _response_headers(response)
                body = _bounded_body(response.read, headers, 64_000, strict=True)
                if "content-length" in headers and response.length != 0:
                    raise FetchError("TRUNCATED_RESPONSE")
                return Response(response.status, headers, body)
        finally:
            timer.cancel()


def probe_searxng(endpoint, expected_engines=("duckduckgo", "wikipedia")):
    """Verify local health and JSON format negotiation without sending a search query."""
    port = urlsplit(provider_endpoint("SEARXNG", endpoint)).port
    if network_isolated():
        raise PilotError("DISCOVERY_PROBE_REQUIRES_RUNTIME")
    health, config, no_query = (
        _searxng_probe_response(port, path) for path in ("/healthz", "/config", "/search?format=json")
    )
    if health.status != 200 or health.body.strip() != b"OK":
        raise FetchError("SEARXNG_HEALTH_FAILED")

    def json_response(response, status):
        if (response.status != status
                or response.headers.get("content-type", "").partition(";")[0].strip().lower() != "application/json"):
            raise FetchError("SEARXNG_JSON_PROBE_FAILED")
        data = json.loads(response.body)
        if not isinstance(data, dict):
            raise FetchError("SEARXNG_JSON_PROBE_FAILED")
        return data

    contract = json_response(config, 200)
    if json_response(no_query, 400) != {"error": "No query"}:
        raise FetchError("SEARXNG_QUERY_FREE_PROBE_FAILED")
    registered = contract.get("engines")
    if not isinstance(registered, list) or any(not isinstance(engine, dict) for engine in registered):
        raise FetchError("SEARXNG_CONFIG_INVALID")
    enabled = {engine.get("name") for engine in registered
               if engine.get("enabled") is True and isinstance(engine.get("name"), str)}
    if enabled != set(expected_engines) or contract.get("public_instance") is not False:
        raise FetchError("SEARXNG_ENGINE_SCOPE_MISMATCH")
    version = contract.get("version", "")
    return {"endpoint": endpoint, "health_http": health.status, "config_http": config.status,
            "json_no_query_http": no_query.status, "engines": sorted(enabled), "public_instance": False,
            "version": version if isinstance(version, str) and re.fullmatch(r"[0-9A-Za-z.+_-]{1,64}", version) else ""}


def _tavily_admission(plan, call, permit, *, claim):
    from datetime import UTC, datetime
    from pathlib import Path

    ledger = permit.visit.ledger
    if plan.mode == "LIVE":
        expected = Path.home() / "AppData/Local/HTDBacklink/discovery-tavily"
        if ledger.db.workspace != expected.resolve():
            raise PilotError("TAVILY_ISOLATED_STORE_REQUIRED")
    with ledger._write() as conn:
        _, now, _ = ledger._active(conn, permit.visit.plan, permit.visit.id)
        day = datetime.fromtimestamp(now, UTC).date().isoformat()
        if not conn.execute("SELECT 1 FROM sqlite_master WHERE name='backlink_discovery_quota'").fetchone():
            raise PilotError("TAVILY_CREDIT_ADMISSION_REQUIRED")
        if plan.mode == "LIVE" and not conn.execute(
                "SELECT 1 FROM backlink_discovery_batches WHERE id=? AND status='RUNNING' AND lease_until>?",
                (plan.id, now)).fetchone():
            raise PilotError("DISCOVERY_BATCH_NOT_RUNNING")
        state = conn.execute("SELECT until FROM backlink_discovery_breaker WHERE provider='TAVILY'").fetchone()
        if state and state[0] > now:
            raise PilotError("DISCOVERY_PROVIDER_COOLDOWN")
        args = (plan.id, call.id, day)
        if claim:
            changed = conn.execute("""UPDATE backlink_discovery_quota SET request_id=? WHERE pilot_id=? AND call_id=?
                                    AND day=? AND provider='TAVILY' AND credits=1 AND request_id=''""",
                                   (permit.id, *args)).rowcount
        else:
            changed = conn.execute("""SELECT 1 FROM backlink_discovery_quota WHERE pilot_id=? AND call_id=?
                                    AND day=? AND provider='TAVILY' AND credits=1 AND request_id=?""",
                                   (*args, permit.id)).fetchone()
        if not changed:
            raise PilotError("TAVILY_CREDIT_ADMISSION_REQUIRED")


def provider_request(plan, call, address, permit, *, key=None):
    if (type(plan) is not DiscoveryPlan or type(call) is not ProviderCall or type(permit) is not _PilotRequest
            or permit.visit.plan != plan.ledger_plan() or call not in plan.calls()
            or (plan.mode == "MOCK") != network_isolated()):
        raise PilotError("DISCOVERY_TRANSPORT_MISMATCH")
    if plan.mode == "LIVE":
        provider_ready(plan)
    if call.endpoint != provider_endpoint(plan.provider, plan.endpoint):
        raise PilotError("DISCOVERY_TRANSPORT_MISMATCH")
    if plan.provider == "SEARXNG":
        if address != "127.0.0.1":
            raise PilotError("DISCOVERY_LOOPBACK_REQUIRED")
        peer = ipaddress.ip_address(address)
    else:
        peer = _public_address(address)
    if plan.provider == "BRAVE" and plan.mode == "LIVE":
        key = os.getenv("HTD_BRAVE_SEARCH_API_KEY")
    if plan.provider == "BRAVE" and (not isinstance(key, str) or not 1 <= len(key) <= 256
                                    or not key.isascii() or any(not 33 <= ord(c) <= 126 for c in key)):
        raise PilotError("BRAVE_CONFIGURATION_REQUIRED")
    ledger_url = plan.url_key(call)
    deadline = monotonic() + min(25, permit.remaining(ledger_url, address))
    split = urlsplit(call.url)
    port = split.port or 443
    headers = {"Accept": "application/json", "Accept-Encoding": "identity",
               "User-Agent": "HTDBacklink/1.1", "Connection": "close"}
    if plan.provider == "BRAVE":
        headers["X-Subscription-Token"] = key
    if plan.provider == "TAVILY":
        if plan.mode == "LIVE":
            key = tavily_key()
        if (not isinstance(key, str) or not re.fullmatch(r"tvly-[A-Za-z0-9_-]{20,180}", key)
                or not compare_digest(plan.credential_id, tavily_key_identity(key))):
            raise PilotError("TAVILY_CREDENTIAL_MISMATCH")
        _tavily_admission(plan, call, permit, claim=True)
        headers.update({"Authorization": "Bearer " + key, "Content-Type": "application/json"})

    def left():
        seconds = deadline - monotonic()
        if seconds <= 0:
            raise FetchError("DISCOVERY_REQUEST_TIMEOUT")
        return seconds

    if split.scheme == "https":
        conn = HTTPSConnection(split.hostname, port, timeout=min(5, left()), context=ssl.create_default_context())
    else:
        conn = HTTPConnection(split.hostname, port, timeout=min(5, left()))

    def dial(_peer, _timeout, _source):
        sock = _numeric_socket(peer, port, min(5, left(), permit.remaining(ledger_url, address)))
        try:
            sock.settimeout(min(5, left()))
            return sock
        except BaseException:
            sock.close()
            raise

    conn._create_connection = dial
    expired, timer = Event(), None
    with closing(conn):
        try:
            conn.connect()
            sock = conn.sock
            def expire():
                expired.set()
                try:
                    sock.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass
            sock.settimeout(min(5, left()))
            timer = Timer(left(), expire)
            timer.daemon = True
            timer.start()
            conn.auto_open = 0
            if plan.provider == "TAVILY":
                if plan.mode == "LIVE":
                    provider_ready(plan)
                _tavily_admission(plan, call, permit, claim=False)
            with permit.dispatch(ledger_url, address) as remaining:
                sock.settimeout(min(5, left(), remaining))
                target = split.path + ("?" + split.query if split.query else "")
                if call.method == "POST":
                    conn.request("POST", target, body=call.payload.encode("utf-8"), headers=headers)
                else:
                    conn.request("GET", target, headers=headers)
            with closing(conn.getresponse()) as response:
                meta = _response_headers(response)
                if response.status != 200:
                    permit.measured(response.status, 0, 0)
                    return Response(response.status, meta)
                if meta.get("content-type", "").split(";", 1)[0].lower().strip() != "application/json":
                    raise FetchError("DISCOVERY_JSON_REQUIRED")
                wire = 0
                def read(size):
                    nonlocal wire
                    left()
                    chunk = response.read(size)
                    wire += len(chunk)
                    return chunk
                body = _bounded_body(read, meta, permit.cap, strict=True)
                if "content-length" in meta and response.length != 0:
                    raise FetchError("TRUNCATED_RESPONSE")
                left()
                permit.measured(response.status, wire, len(body))
                return Response(response.status, meta, body)
        except (OSError, HTTPException) as exc:
            raise FetchError("DISCOVERY_REQUEST_TIMEOUT" if expired.is_set() or isinstance(exc, TimeoutError)
                             else "DISCOVERY_CONNECTION_FAILED") from None
        finally:
            if timer is not None:
                timer.cancel()
            if expired.is_set():
                raise FetchError("DISCOVERY_REQUEST_TIMEOUT")


def _response_headers(response):
    allowed = {"content-length", "content-encoding", "content-type", "location", "transfer-encoding", "retry-after"}
    headers = {}
    for key, value in response.getheaders():
        key = key.lower()
        if key in headers:
            raise FetchError("AMBIGUOUS_HEADERS")
        if key in allowed:
            headers[key] = value
    if "transfer-encoding" in headers and (headers["transfer-encoding"].strip().lower() != "chunked"
                                           or "content-length" in headers):
        raise FetchError("AMBIGUOUS_HEADERS")
    return headers
