"""Bounded HTTP reader for fixtures and explicitly approved read-only pilots."""
import ipaddress
import re
import socket
import ssl
import zlib
from concurrent.futures import Future
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from http.client import HTTPConnection, HTTPException, HTTPSConnection
from threading import BoundedSemaphore, Event, Lock, Thread, Timer
from time import monotonic, sleep
from urllib.parse import urljoin, urlsplit

from core.backlink_pilot import PilotError, PilotLedger, _PilotRequest
from core.backlink_pilot_scope import HOST_INTERVAL, PilotPlan, pilot_redirect
from core.backlink_urls import normalize_external_url
from scripts.offline_guard import network_isolated

USER_AGENT = "HTDBacklink/1.0"
REDIRECTS = {301, 302, 303, 307, 308}
RETRYABLE = {429, 500, 502, 503, 504}
HTML_TYPES = {"text/html", "application/xhtml+xml"}
_DNS_WORKERS = 4
_DNS_SLOTS = BoundedSemaphore(_DNS_WORKERS)


class FetchError(ValueError):
    """Error codes are safe to persist without URLs, headers or raw exceptions."""


@dataclass(frozen=True)
class Response:
    status: int
    headers: dict[str, str]
    body: bytes = b""


@dataclass(frozen=True)
class FetchResult:
    final_url: str
    response: Response
    redirects: int
    redirect_chain: tuple[str, ...] = ()


@dataclass(frozen=True)
class FetchLimits:
    connect_timeout: float = 4
    read_timeout: float = 5
    response_deadline: float = 12
    max_bytes: int = 1_000_000
    max_redirects: int = 4
    retries: int = 1
    interval: float = 1
    robots_ttl: float = 900
    dns_timeout: float = 3
    overall_timeout: float = 25

    def __post_init__(self):
        if not (
            0 < self.connect_timeout <= 15
            and 0 < self.read_timeout <= 15
            and 0 < self.response_deadline <= 30
            and 0 < self.max_bytes <= 4_000_000
            and 0 <= self.max_redirects <= 5
            and 0 <= self.retries <= 2
            and 0 <= self.interval <= 10
            and 0 < self.robots_ttl <= 86400
            and 0 < self.dns_timeout <= 15
            and 0 < self.overall_timeout <= 60
        ):
            raise ValueError("INVALID_FETCH_LIMITS")


def resolve_host(host: str, port: int) -> list[str]:
    return [entry[4][0] for entry in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)]


def _bounded_resolution(resolver, host, port, timeout):
    # A synchronous platform resolver cannot be interrupted portably. Keep
    # the slot until it returns, even when the caller has already timed out.
    slots = _DNS_SLOTS
    if not slots.acquire(blocking=False):
        raise FetchError("DNS_CAPACITY_EXHAUSTED")
    result = Future()

    def resolve():
        try:
            if not result.set_running_or_notify_cancel():
                return
            try:
                answer, failure = resolver(host, port), None
            except BaseException:  # noqa: BLE001 - Never surface raw resolver exceptions.
                answer, failure = None, FetchError("DNS_UNAVAILABLE")
        finally:
            slots.release()
        if failure:
            result.set_exception(failure)
        else:
            result.set_result(answer)

    try:
        Thread(target=resolve, name="htd-backlink-dns", daemon=True).start()
    except RuntimeError:
        slots.release()
        raise FetchError("DNS_UNAVAILABLE") from None
    try:
        return result.result(timeout=timeout)
    except TimeoutError:
        result.cancel()
        raise FetchError("DNS_TIMEOUT") from None


def _public_address(value: str):
    address = ipaddress.ip_address(value)
    if (
        not address.is_global or address.is_multicast or address.is_reserved
        or getattr(address, "scope_id", None) or getattr(address, "is_site_local", False)
        or getattr(address, "ipv4_mapped", None) or getattr(address, "teredo", None)
        or getattr(address, "sixtofour", None)
        or (address.version == 6 and address not in ipaddress.ip_network("2000::/3"))
        or address == ipaddress.ip_address("168.63.129.16")
    ):
        raise FetchError("UNSAFE_ADDRESS")
    return address


def _bounded_body(read, headers: dict, limit: int, *, strict=False) -> bytes:
    declared = None
    if "content-length" in headers:
        length = headers["content-length"]
        if not length.isascii() or not length.isdecimal() or len(length) > 12:
            raise FetchError("INVALID_LENGTH")
        declared = int(length)
        if declared > limit:
            raise FetchError("RESPONSE_TOO_LARGE")
    encoding = headers.get("content-encoding", "identity").strip().lower()
    if encoding not in ("identity", "gzip"):
        raise FetchError("UNSUPPORTED_ENCODING")
    decoder = zlib.decompressobj(16 + zlib.MAX_WBITS) if encoding == "gzip" else None
    body = bytearray()
    wire_bytes = 0
    try:
        while True:
            remaining = limit - wire_bytes
            if strict and not remaining:
                if declared == wire_bytes:
                    break
                raise FetchError("RESPONSE_TOO_LARGE")
            chunk = read(min(16384, remaining + (not strict)))
            if not chunk:
                break
            wire_bytes += len(chunk)
            if wire_bytes > limit:
                raise FetchError("RESPONSE_TOO_LARGE")
            body.extend(decoder.decompress(chunk, limit - len(body) + 1) if decoder else chunk)
            if len(body) > limit or (decoder and decoder.unconsumed_tail):
                raise FetchError("RESPONSE_TOO_LARGE")
            if decoder and decoder.unused_data:
                raise FetchError("INVALID_ENCODING")
    except zlib.error as exc:
        raise FetchError("INVALID_ENCODING") from exc
    if decoder and not decoder.eof:
        raise FetchError("INVALID_ENCODING")
    return bytes(body)


def _content_type(headers: dict) -> str:
    return headers.get("content-type", "").split(";", 1)[0].strip().lower()


def _check_type(url: str, response: Response) -> None:
    if response.status != 200:
        return
    types = {"text/plain"} if urlsplit(url).path == "/robots.txt" else HTML_TYPES
    if _content_type(response.headers) not in types:
        raise FetchError("UNSUPPORTED_CONTENT_TYPE")


def pinned_request(url: str, address: str, limits: FetchLimits, *, permit=None) -> Response:
    """Connect directly to an approved numeric address, retaining hostname for Host and TLS."""
    if permit is None:
        # Preserve the low-level transport tests only under verified socket isolation.
        if not network_isolated():
            raise PilotError("PILOT_REQUEST_REQUIRED")
    elif type(permit) is not _PilotRequest or permit.visit.plan.mode != "LIVE" or network_isolated():
        raise PilotError("PILOT_TRANSPORT_MISMATCH")
    url = normalize_external_url(url)
    if permit:
        limits = replace(limits, max_bytes=min(limits.max_bytes, permit.cap),
                         overall_timeout=min(limits.overall_timeout, 25, permit.remaining(url, address)))
    deadline = monotonic() + limits.overall_timeout

    def remaining():
        budget = deadline - monotonic()
        if budget <= 0:
            raise FetchError("FETCH_OVERALL_TIMEOUT")
        return budget

    parts = urlsplit(url)
    host = parts.hostname
    ip = _public_address(address)
    secure = parts.scheme == "https"
    port = 443 if secure else 80
    if secure:
        conn = HTTPSConnection(host, port=port, timeout=limits.connect_timeout, context=ssl.create_default_context())
    else:
        conn = HTTPConnection(host, port=port, timeout=limits.connect_timeout)

    def dial(_host_and_port, timeout, _source_address):
        budget = min(remaining(), permit.remaining(url, address)) if permit else remaining()
        sock = socket.socket(socket.AF_INET6 if ip.version == 6 else socket.AF_INET, socket.SOCK_STREAM)
        try:
            sock.settimeout(min(timeout, budget))
            sock.connect((str(ip), port))
            if ipaddress.ip_address(sock.getpeername()[0]) != ip:
                raise FetchError("PEER_MISMATCH")
            # HTTPSConnection wraps this socket after dial returns.
            sock.settimeout(min(timeout, remaining()))
            return sock
        except BaseException:
            sock.close()
            raise

    conn._create_connection = dial
    response = None
    timer = None
    expired = Event()
    try:
        conn.connect()
        sock = conn.sock
        sock.settimeout(min(limits.read_timeout, remaining()))

        def end_response():
            expired.set()
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass

        timer = Timer(min(limits.response_deadline, remaining()), end_response)
        timer.daemon = True
        timer.start()
        path = parts.path + ("?" + parts.query if parts.query else "")
        request_headers = {
            "User-Agent": USER_AGENT, "Accept": "text/html, application/xhtml+xml, text/plain",
            "Accept-Encoding": "identity", "Connection": "close",
        }
        if permit:
            conn.auto_open = 0
            with permit.dispatch(url, address) as budget:
                sock.settimeout(min(limits.read_timeout, remaining(), budget))
                conn.request("GET", path, headers=request_headers)
        else:
            conn.request("GET", path, headers=request_headers)
        response = conn.getresponse()
        headers = {}
        for key, value in response.getheaders():
            key = key.lower()
            if key in {"content-length", "content-encoding", "content-type", "location", "transfer-encoding"} and key in headers:
                raise FetchError("AMBIGUOUS_HEADERS")
            if key not in {"set-cookie", "authorization", "proxy-authenticate"}:
                headers[key] = value
        if "transfer-encoding" in headers and (
            headers["transfer-encoding"].strip().lower() != "chunked" or "content-length" in headers
        ):
            raise FetchError("AMBIGUOUS_HEADERS")
        result = Response(response.status, headers)
        if response.status != 200:
            if permit:
                permit.measured(response.status, 0, 0)
            return result
        if _content_type(headers) not in HTML_TYPES | {"text/plain"}:
            raise FetchError("UNSUPPORTED_CONTENT_TYPE")
        wire_bytes = 0

        def read(size):
            nonlocal wire_bytes
            chunk = response.read(size)
            wire_bytes += len(chunk)
            return chunk

        body = _bounded_body(read, headers, limits.max_bytes, strict=bool(permit))
        if "content-length" in headers and response.length != 0:
            raise FetchError("TRUNCATED_RESPONSE")
        remaining()
        if permit:
            permit.measured(response.status, wire_bytes, len(body))
        return Response(response.status, headers, body)
    finally:
        if timer is not None:
            timer.cancel()
        if response is not None:
            response.close()
        conn.close()
        if expired.is_set():
            raise FetchError("FETCH_DEADLINE")


def _robots_allows(body: bytes, url: str) -> bool:
    """Match the most specific rule in the named crawler groups or wildcard groups."""
    groups = []
    agents: list[str] = []
    rules: list[tuple[bool, str]] = []
    for line in body.decode("utf-8-sig").splitlines():
        field, _, value = line.split("#", 1)[0].partition(":")
        key, value = field.strip().lower(), value.strip()
        if key == "user-agent":
            if rules:
                groups.append((agents, rules))
                agents, rules = [], []
            agents.append(value.lower())
        elif key in ("allow", "disallow") and agents:
            rules.append((key == "allow", value))
    if agents:
        groups.append((agents, rules))
    token = USER_AGENT.split("/", 1)[0].lower()
    named = [rules for agents, rules in groups if token in agents]
    selected = named or [rules for agents, rules in groups if "*" in agents]
    parts = urlsplit(url)

    def canonical_octets(value):
        # RFC robots comparison folds unreserved encodings but keeps reserved octets escaped.
        def percent(match):
            char = chr(int(match[0][1:], 16))
            return char if re.fullmatch(r"[A-Za-z0-9._~-]", char) else match[0].upper()

        encoded = "".join(char if char.isascii() else "".join(f"%{b:02X}" for b in char.encode()) for char in value)
        return re.sub(r"%[a-fA-F0-9]{2}", percent, encoded)

    path = canonical_octets(parts.path + ("?" + parts.query if parts.query else ""))
    best = (-1, True)
    applicable = [rule for rules in selected for rule in rules if rule[1]]
    if len(applicable) > 5000:
        raise FetchError("ROBOTS_TOO_MANY_RULES")
    for allow, value in applicable:
        terminal = value.endswith("$")
        pattern = canonical_octets(value.removesuffix("$"))
        # Match ordered literal pieces without regex backtracking on untrusted rules.
        pieces = pattern.split("*")
        if not path.startswith(pieces[0]):
            continue
        position = len(pieces[0])
        suffix = pieces.pop() if terminal and len(pieces) > 1 else ""
        end = len(path) - len(suffix)
        if terminal and (not path.endswith(suffix) or (len(pieces) == 1 and "*" not in pattern and path != pattern)):
            continue
        for piece in pieces[1:]:
            index = path.find(piece, position, end)
            if index < 0:
                break
            position = index + len(piece)
        else:
            if position <= end:
                specificity = len(re.sub(r"%[0-9A-F]{2}", "x", pattern.replace("*", "")))
                best = max(best, (specificity, allow))
    return best[1]


def _retry_after(headers: dict, default: float) -> float:
    value = headers.get("retry-after", "")
    if value.isascii() and value.isdecimal():
        return float(int(value)) if len(value) <= 6 else float("inf")
    try:
        when = parsedate_to_datetime(value)
        if when.tzinfo is None:
            when = when.replace(tzinfo=UTC)
        return max(0.0, (when - datetime.now(UTC)).total_seconds())
    except (TypeError, ValueError, OverflowError):
        return default


class SafeHTTPFetcher:
    def __init__(self, *, approved_urls=(), allow_external_crawl=False, resolver=resolve_host,
                 request=pinned_request, limits=None, clock=monotonic, wait=sleep, mock=False):
        if mock and (resolver is resolve_host or request is pinned_request):
            raise ValueError("MOCK_REQUIRES_OFFLINE_TRANSPORT")
        if mock and not network_isolated():
            raise PilotError("MOCK_REQUIRES_OFFLINE_GUARD")
        self.origins = frozenset(self._origin(normalize_external_url(url)) for url in approved_urls)
        self._enabled = mock and allow_external_crawl is not True
        self.offline_mock = self._enabled
        self._pilot = None
        self.resolver = resolver
        self.request = request
        self.limits = limits if limits is not None else FetchLimits()
        self.clock, self.wait = clock, wait
        self._next_request = {}
        self._robots = {}
        self._lock = Lock()

    @classmethod
    def from_fixtures(cls, routes, *, limits=None):
        responses = dict(routes)
        client = cls(approved_urls=responses, resolver=lambda *_: ["93.184.216.34"],
                     request=lambda url, *_: responses.get(url, Response(404, {})), limits=limits)
        client._enabled = client.offline_mock = True
        return client

    @classmethod
    def for_pilot(cls, ledger, plan, *, resolver=None, request=None, wait=sleep):
        if type(ledger) is not PilotLedger or type(plan) is not PilotPlan:
            raise PilotError("PILOT_APPROVAL_REQUIRED")
        if plan.mode == "MOCK":
            if resolver is None or request is None:
                raise PilotError("PILOT_MOCK_REQUIRES_OFFLINE_TRANSPORT")
        elif resolver is not None or request is not None or wait is not sleep:
            raise PilotError("PILOT_TRANSPORT_MISMATCH")
        limits = FetchLimits(max_bytes=plan.limits.response_bytes, max_redirects=2, interval=HOST_INTERVAL)
        client = cls(approved_urls=plan.urls, mock=plan.mode == "MOCK", resolver=resolver or resolve_host,
                     request=request or pinned_request, clock=ledger.clock, wait=wait, limits=limits)
        client._enabled = True
        client.offline_mock = False
        client._pilot = ledger, plan
        return client

    @staticmethod
    def _origin(url):
        parts = urlsplit(url)
        return f"{parts.scheme}://{parts.netloc}"

    def _remaining(self, deadline):
        budget = deadline - self.clock()
        if budget <= 0:
            raise FetchError("FETCH_OVERALL_TIMEOUT")
        return budget

    def _address(self, url, deadline, *, visit=None):
        if self._pilot is not None and visit is None:
            raise PilotError("PILOT_APPROVAL_REQUIRED")
        if not self._enabled or self._origin(url) not in self.origins:
            raise FetchError("EXTERNAL_CRAWL_BLOCKED")
        parts = urlsplit(url)
        host = parts.hostname
        if host.endswith((".localhost", ".local", ".internal", ".home.arpa", ".onion")):
            raise FetchError("UNSAFE_HOST")
        try:
            literal = ipaddress.ip_address(host)
        except ValueError:
            literal = None
        if literal is not None:
            return str(_public_address(host))
        try:
            resolver = resolve_host if visit and visit.plan.mode == "LIVE" else self.resolver
            timeout = min(self.limits.dns_timeout, 3) if visit else self.limits.dns_timeout
            addresses = _bounded_resolution(
                resolver, host, 443 if parts.scheme == "https" else 80,
                min(timeout, self._remaining(deadline)),
            )
            if (not isinstance(addresses, (list, tuple)) or not 0 < len(addresses) <= 64
                    or not all(isinstance(address, str) for address in addresses)):
                raise FetchError("DNS_UNAVAILABLE")
            addresses = [_public_address(a) for a in addresses]
        except (OSError, ValueError) as exc:
            if isinstance(exc, FetchError):
                raise
            raise FetchError("DNS_UNAVAILABLE") from None
        return str(addresses[0])

    def _pace(self, host, deadline):
        with self._lock:
            now = self.clock()
            delay = max(0.0, self._next_request.get(host, now) - now)
            if delay > 10:
                raise FetchError("RATELIMIT_COOLDOWN")
            if delay >= self._remaining(deadline):
                raise FetchError("FETCH_OVERALL_TIMEOUT")
            self._next_request[host] = now + delay + self.limits.interval
        if delay:
            self.wait(delay)

    def _request(self, url, deadline, *, visit=None, robots=False):
        host = urlsplit(url).hostname
        for attempt in range(self.limits.retries + 1):
            self._remaining(deadline)
            if visit:
                visit.authorize(url, robots=robots)
                deadline = visit.ready(url, deadline, self.wait)
            else:
                self._pace(host, deadline)
            address = self._address(url, deadline, visit=visit)
            budget = self._remaining(deadline)
            try:
                limits = replace(self.limits, overall_timeout=budget)
                if visit:
                    result = self._pilot_request(visit, url, address, limits, robots, deadline)
                else:
                    result = self.request(url, address, limits)
            except PilotError:
                raise
            except ssl.SSLError:
                raise FetchError("TLS_ERROR") from None
            except (TimeoutError, OSError, HTTPException) as exc:
                if attempt == self.limits.retries:
                    raise FetchError("FETCH_TIMEOUT" if isinstance(exc, TimeoutError) else "FETCH_IO_ERROR") from None
                continue
            self._remaining(deadline)
            if visit and result.status in {403, 429}:
                visit.restricted()
                raise PilotError("PILOT_REMOTE_RESTRICTION")
            if result.status in RETRYABLE:
                delay = _retry_after(result.headers, max(1, self.limits.interval))
                if not visit:
                    with self._lock:
                        self._next_request[host] = max(self._next_request[host], self.clock() + delay)
                if delay <= 10 and attempt < self.limits.retries:
                    continue
            if len(result.body) > self.limits.max_bytes:
                raise FetchError("RESPONSE_TOO_LARGE")
            return result
        raise AssertionError("unreachable")

    def _pilot_request(self, visit, url, address, limits, robots, deadline):
        with visit.reserve(url, address, robots=robots, deadline=deadline, wait=self.wait) as permit:
            limits = replace(limits, max_bytes=permit.cap,
                             overall_timeout=min(limits.overall_timeout, permit.remaining(url, address)))
            if visit.plan.mode == "LIVE":
                result = pinned_request(url, address, limits, permit=permit)
            else:
                with permit.dispatch(url, address):
                    result = self.request(url, address, limits)
                permit.measured(result.status, len(result.body), len(result.body))
            if result.status in RETRYABLE:
                permit.defer(_retry_after(result.headers, HOST_INTERVAL))
            return result

    def _walk(self, url, deadline, *, robots=False, visit=None):
        chain = []
        for hops in range(self.limits.max_redirects + 1):
            if not robots and urlsplit(url).path == "/robots.txt":
                raise FetchError("INVALID_PAGE_URL")
            if not self._enabled or self._origin(url) not in self.origins:
                raise FetchError("EXTERNAL_CRAWL_BLOCKED")
            if visit:
                visit.authorize(url, robots=robots)
            if not robots:
                self._check_robots(url, deadline, visit=visit)
            response = self._request(url, deadline, visit=visit, robots=robots)
            chain.append(url)
            if response.status not in REDIRECTS:
                return FetchResult(url, response, hops, tuple(chain) if hops else ())
            location = response.headers.get("location", "")
            if hops == self.limits.max_redirects or not location:
                raise FetchError("REDIRECT_LIMIT_OR_MISSING_LOCATION")
            if re.search(r"[\\\x00-\x20\x7f]", location):
                raise FetchError("INVALID_REDIRECT")
            try:
                destination = pilot_redirect(url, location) if visit else normalize_external_url(urljoin(url, location))
            except ValueError:
                raise FetchError("INVALID_REDIRECT") from None
            if url.startswith("https:") and destination.startswith("http:"):
                raise FetchError("TLS_DOWNGRADE")
            if robots and self._origin(destination) != self._origin(url):
                raise FetchError("ROBOTS_CROSS_ORIGIN")
            if robots and visit:
                raise FetchError("PILOT_ROBOTS_REDIRECT_BLOCKED")
            if visit:
                visit.authorize(destination)
                visit.audit("PILOT_REDIRECT", "ALLOWED",
                            {"requested_url": url, "final_url": destination, "http_status": response.status})
            url = destination
        raise AssertionError("unreachable")

    def _check_robots(self, url, deadline, *, visit=None):
        origin = self._origin(url)
        now = self.clock()
        cached = self._robots.get(origin)
        if cached is None or cached[0] <= now:
            robots = self._walk(origin + "/robots.txt", deadline, robots=True, visit=visit).response
            if robots.status == 200 and _content_type(robots.headers) == "text/plain":
                body = robots.body
            elif robots.status in (404, 410):
                body = b""
            else:
                raise FetchError("ROBOTS_UNAVAILABLE")
            cached = self._robots[origin] = (now + self.limits.robots_ttl, body)
        try:
            allowed = _robots_allows(cached[1], url)
        except UnicodeError:
            raise FetchError("ROBOTS_PARSE_ERROR") from None
        if visit:
            visit.audit("PILOT_ROBOTS_DECISION", "ALLOWED" if allowed else "DENIED", {"requested_url": url})
        if not allowed:
            raise FetchError("ROBOTS_DENIED")

    def fetch(self, url: str) -> FetchResult:
        deadline = self.clock() + self.limits.overall_timeout
        if self._pilot is None:
            return self._fetch(normalize_external_url(url), deadline)
        ledger, plan = self._pilot
        url = plan.authorize(url)
        with ledger.visit(plan, url) as (visit, remaining):
            started = self.clock()
            try:
                result = self._fetch(url, min(deadline, started + min(25, remaining)), visit=visit)
            except (ValueError, PermissionError) as exc:
                reason = str(exc)
                visit.audit("PILOT_HTTP_OBSERVATION", "FAILED", {
                    "requested_url": url, "elapsed_seconds": round(max(0, self.clock() - started), 4),
                    "reason": reason if re.fullmatch(r"[A-Z0-9_]{3,64}", reason) else "PILOT_FETCH_ERROR",
                })
                raise
            from services.backlink_pilot_observations import collect_page

            evidence = collect_page(url, result)
            evidence["elapsed_seconds"] = round(max(0, self.clock() - started), 4)
            visit.audit("PILOT_HTTP_OBSERVATION", "SUCCESS" if result.response.status == 200 else "FAILED", evidence)
            return result

    def _fetch(self, url, deadline, *, visit=None):
        result = self._walk(url, deadline, visit=visit)
        _check_type(result.final_url, result.response)
        self._remaining(deadline)
        return result
