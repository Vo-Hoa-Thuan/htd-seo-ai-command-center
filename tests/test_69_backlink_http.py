"""Exercise the public crawler gate without DNS queries or network connections."""
import gzip
import ssl
from dataclasses import replace
from io import BytesIO
from unittest.mock import Mock

import pytest

from connectors import backlink_http as http
from core.backlink_urls import normalize_external_url

BASE = "https://garage.example"
OTHER = "https://press.example"
PUBLIC = "93.184.216.34"
HTML = http.Response(200, {"content-type": "text/html; charset=utf-8"}, b"<html>entry</html>")


def client(routes, *, urls=(BASE,), answers=None, **options):
    resolver = Mock(return_value=[PUBLIC]) if answers is None else Mock(side_effect=answers)
    transport = Mock(side_effect=lambda url, *_: routes.get(url, http.Response(404, {})))
    limits = replace(http.FetchLimits(), interval=0, **options)
    fetcher = http.SafeHTTPFetcher(approved_urls=urls, mock=True, resolver=resolver,
                                   request=transport, limits=limits, wait=Mock())
    return fetcher, resolver, transport


def test_closed_gate_does_not_resolve_or_dial():
    resolver, transport = Mock(), Mock()
    fetcher = http.SafeHTTPFetcher(approved_urls=[BASE], resolver=resolver, request=transport)
    with pytest.raises(http.FetchError, match="EXTERNAL_CRAWL_BLOCKED"):
        fetcher.fetch(BASE)
    resolver.assert_not_called()
    transport.assert_not_called()


def test_mock_requires_both_offline_resolver_and_transport():
    with pytest.raises(ValueError, match="MOCK_REQUIRES_OFFLINE_TRANSPORT"):
        http.SafeHTTPFetcher(approved_urls=[BASE], mock=True)


@pytest.mark.parametrize("address", ["127.0.0.1", "10.0.0.1", "169.254.169.254", "100.100.100.200",
                                     "192.0.2.1", "224.0.0.1", "240.0.0.1", "::1", "fc00::1",
                                     "fe80::1", "::ffff:127.0.0.1", "2001:db8::1", "168.63.129.16"])
def test_every_resolution_answer_must_be_public(address):
    fetcher, _, transport = client({}, answers=[[PUBLIC, address]])
    with pytest.raises(http.FetchError, match="UNSAFE_ADDRESS"):
        fetcher.fetch(BASE)
    transport.assert_not_called()


def test_robots_success_does_not_authorize_a_changed_dns_answer():
    fetcher, resolver, transport = client({BASE + "/": HTML}, answers=[[PUBLIC], ["192.0.2.1"]])
    with pytest.raises(http.FetchError, match="UNSAFE_ADDRESS"):
        fetcher.fetch(BASE)
    assert resolver.call_count == 2
    assert [call.args[:2] for call in transport.call_args_list] == [(BASE + "/robots.txt", PUBLIC)]


def test_redirect_rechecks_approval_dns_and_robots():
    redirect = {BASE + "/": http.Response(302, {"location": OTHER + "/story"}), OTHER + "/story": HTML}
    fetcher, _, transport = client(redirect)
    with pytest.raises(http.FetchError, match="EXTERNAL_CRAWL_BLOCKED"):
        fetcher.fetch(BASE)
    assert transport.call_count == 2
    fetcher, resolver, transport = client(redirect, urls=(BASE, OTHER))
    assert fetcher.fetch(BASE).final_url == OTHER + "/story"
    assert resolver.call_args.args == ("press.example", 443)
    assert transport.call_args_list[2].args[0] == OTHER + "/robots.txt"
    fetcher, _, transport = client(redirect, urls=(BASE, OTHER), answers=[[PUBLIC], [PUBLIC], ["fc00::1"]])
    with pytest.raises(http.FetchError, match="UNSAFE_ADDRESS"):
        fetcher.fetch(BASE)
    assert transport.call_count == 2


@pytest.mark.parametrize("location,reason", [("/", "REDIRECT_LIMIT"), ("http://garage.example/", "TLS_DOWNGRADE"),
                                             ("file:///data", "INVALID_REDIRECT")])
def test_redirect_limit_and_scheme(location, reason):
    fetcher, _, _ = client({BASE + "/": http.Response(302, {"location": location})}, max_redirects=1)
    with pytest.raises(http.FetchError, match=reason):
        fetcher.fetch(BASE)


def test_robots_rules_and_cache_and_failure():
    robots = http.Response(200, {"content-type": "text/plain"},
                           b"User-agent: *\nDisallow: /stories/*\nAllow: /stories/public$\n")
    fetcher, _, transport = client({BASE + "/robots.txt": robots, BASE + "/stories/public": HTML})
    assert fetcher.fetch(BASE + "/stories/public").response == HTML
    with pytest.raises(http.FetchError, match="ROBOTS_DENIED"):
        fetcher.fetch(BASE + "/stories/private")
    assert transport.call_count == 2
    fetcher, _, _ = client({BASE + "/robots.txt": http.Response(403, {})})
    with pytest.raises(http.FetchError, match="ROBOTS_UNAVAILABLE"):
        fetcher.fetch(BASE)


def test_http_limits_content_type_retries_and_retry_after():
    fetcher, _, _ = client({BASE + "/": http.Response(200, {"content-type": "image/png"}, b"image")})
    with pytest.raises(http.FetchError, match="UNSUPPORTED_CONTENT_TYPE"):
        fetcher.fetch(BASE)
    fetcher, _, transport = client({})
    transport.side_effect = [http.Response(404, {}), TimeoutError(), TimeoutError()]
    with pytest.raises(http.FetchError, match="FETCH_TIMEOUT"):
        fetcher.fetch(BASE)
    assert transport.call_count == 3
    fetcher, _, transport = client({BASE + "/": http.Response(429, {"retry-after": "300"})})
    assert fetcher.fetch(BASE).response.status == 429
    assert transport.call_count == 2
    with pytest.raises(http.FetchError, match="RATELIMIT_COOLDOWN"):
        fetcher.fetch(BASE)


def test_rate_limit_is_per_hostname():
    now = [10.]
    wait = Mock(side_effect=lambda duration: now.__setitem__(0, now[0] + duration))
    fetcher = http.SafeHTTPFetcher(approved_urls=[BASE, OTHER], mock=True,
        resolver=Mock(return_value=[PUBLIC]), clock=lambda: now[0], wait=wait,
        request=Mock(side_effect=lambda url, *_: http.Response(404, {}) if url.endswith("/robots.txt") else HTML))
    fetcher.fetch(BASE)
    fetcher.fetch(OTHER)
    assert [call.args[0] for call in wait.call_args_list] == [1, 1]


@pytest.mark.parametrize("body,headers,limit", [
    (b"a" * 32, {}, 16),
    (gzip.compress(b"a" * 1000), {"content-encoding": "gzip"}, 64),
    (b"", {"content-length": "65"}, 64),
])
def test_size_caps_wire_and_decompressed_payload(body, headers, limit):
    with pytest.raises(http.FetchError, match="RESPONSE_TOO_LARGE"):
        http._bounded_body(BytesIO(body).read, headers, limit)


def test_bounded_reader_decodes_valid_gzip():
    assert http._bounded_body(BytesIO(gzip.compress(b"html")).read, {"content-encoding": "gzip"}, 64) == b"html"


def test_real_transport_path_uses_numeric_peer_and_verified_hostname(monkeypatch):
    peer = Mock()
    peer.getpeername.return_value = (PUBLIC, 443)
    response = Mock(status=200, length=0)
    response.getheaders.return_value = [("Content-Type", "text/html"), ("Set-Cookie", "fixture")]
    response.read = BytesIO(b"<p>ok</p>").read
    session = Mock()
    session.sock = peer
    session.getresponse.return_value = response
    session.connect.side_effect = lambda: session._create_connection(("garage.example", 443), 4, None)
    https = Mock(return_value=session)
    monkeypatch.setattr(http.socket, "socket", Mock(return_value=peer))
    monkeypatch.setattr(http, "HTTPSConnection", https)
    result = http.pinned_request(BASE + "/", PUBLIC, http.FetchLimits())
    peer.connect.assert_called_once_with((PUBLIC, 443))
    peer.settimeout.assert_any_call(4)
    peer.settimeout.assert_any_call(5)
    options = https.call_args.kwargs
    assert https.call_args.args == ("garage.example",)
    assert options["context"].verify_mode == ssl.CERT_REQUIRED and options["context"].check_hostname
    assert set(session.request.call_args.kwargs["headers"]).isdisjoint({"Cookie", "Authorization"})
    assert result.headers == {"content-type": "text/html"}
    peer.getpeername.return_value = ("192.0.2.1", 443)
    with pytest.raises(http.FetchError, match="PEER_MISMATCH"):
        http.pinned_request(BASE + "/", PUBLIC, http.FetchLimits())


@pytest.mark.parametrize("url", ["file:///test", "https://localhost/", "https://a:b@garage.example/",
                                  "https://garage.example:444/", "https://garage.example/a\nb"])
def test_url_rejects_unsupported_authorities(url):
    with pytest.raises(ValueError):
        normalize_external_url(url)
