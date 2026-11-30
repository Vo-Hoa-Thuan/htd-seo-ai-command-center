"""Bounded DNS, request deadlines and revalidation with injected transports."""
from concurrent.futures import ThreadPoolExecutor
from threading import BoundedSemaphore, Event, Lock
from unittest.mock import Mock

import pytest

from connectors import backlink_http as http

SITE = "https://garage.example"
PEER = "https://parts.example"
PUBLIC = "93.184.216.34"
IPV6 = "2606:4700:4700::1111"


def _client(resolver, transport, **limits):
    return http.SafeHTTPFetcher(
        approved_urls=[SITE, PEER], mock=True, resolver=resolver, request=transport,
        limits=http.FetchLimits(interval=0, **limits),
    )


def test_late_dns_answer_never_starts_transport(monkeypatch):
    release = Event()
    slots = BoundedSemaphore(1)
    monkeypatch.setattr(http, "_DNS_SLOTS", slots)

    def blocked(*_):
        assert release.wait(5)
        return [PUBLIC]

    transport = Mock()
    client = _client(blocked, transport, dns_timeout=.04)
    try:
        with pytest.raises(http.FetchError, match="DNS_TIMEOUT"):
            client.fetch(SITE)
        transport.assert_not_called()
        assert not slots.acquire(blocking=False)
    finally:
        release.set()
    assert slots.acquire(timeout=2)
    slots.release()
    transport.assert_not_called()


def test_concurrent_dns_exhaustion_has_no_queue_and_recovers(monkeypatch):
    slots = BoundedSemaphore(http._DNS_WORKERS)
    monkeypatch.setattr(http, "_DNS_SLOTS", slots)
    release, saturated, lock = Event(), Event(), Lock()
    active = 0

    def blocked(*_):
        nonlocal active
        with lock:
            active += 1
            if active == http._DNS_WORKERS:
                saturated.set()
        assert release.wait(5)
        return [PUBLIC]

    transport = Mock()
    client = _client(blocked, transport, dns_timeout=.25)
    with ThreadPoolExecutor(max_workers=http._DNS_WORKERS) as pool:
        pending = [pool.submit(client.fetch, SITE) for _ in range(http._DNS_WORKERS)]
        try:
            assert saturated.wait(2)
            with pytest.raises(http.FetchError, match="DNS_CAPACITY_EXHAUSTED"):
                client.fetch(PEER)
            for task in pending:
                with pytest.raises(http.FetchError, match="DNS_TIMEOUT"):
                    task.result(timeout=2)
        finally:
            release.set()
    transport.assert_not_called()
    assert active == http._DNS_WORKERS
    for _ in range(http._DNS_WORKERS):
        assert slots.acquire(timeout=2)
    for _ in range(http._DNS_WORKERS):
        slots.release()


@pytest.mark.parametrize("answer", [None, "8.8.8.8", [134744072], [], ["not-an-ip"], [PUBLIC, object()]])
def test_malformed_dns_answers_fail_closed(answer):
    transport = Mock()
    client = _client(Mock(return_value=answer), transport)
    with pytest.raises(http.FetchError, match="DNS_UNAVAILABLE"):
        client.fetch(SITE)
    transport.assert_not_called()


def test_overall_budget_includes_robots_and_redirects_and_dns():
    now = [0.0]
    calls = []

    def request(url, ip, limits):
        calls.append((url, ip, limits.overall_timeout))
        now[0] += .4
        if url.endswith("/robots.txt"):
            return http.Response(404, {})
        return http.Response(302, {"location": PEER + "/story"})

    resolver = Mock(side_effect=[[PUBLIC], [PUBLIC], [IPV6]])
    client = http.SafeHTTPFetcher(
        approved_urls=[SITE, PEER], mock=True, resolver=resolver, request=request,
        limits=http.FetchLimits(interval=0, overall_timeout=1), clock=lambda: now[0],
    )
    with pytest.raises(http.FetchError, match="FETCH_OVERALL_TIMEOUT"):
        client.fetch(SITE + "/story")
    assert [url for url, _, _ in calls] == [SITE + "/robots.txt", SITE + "/story", PEER + "/robots.txt"]
    assert [ip for _, ip, _ in calls] == [PUBLIC, PUBLIC, IPV6]
    assert [round(budget, 1) for _, _, budget in calls] == [1, .6, .2]


def test_redirect_with_credential_is_never_resolved_or_sent():
    resolver = Mock(return_value=[PUBLIC])
    transport = Mock(side_effect=[
        http.Response(404, {}),
        http.Response(302, {"location": PEER + "/story?%61ccess_token=qa22-placeholder"}),
    ])
    with pytest.raises(http.FetchError, match="INVALID_REDIRECT") as error:
        _client(resolver, transport).fetch(SITE + "/story")
    assert "qa22-placeholder" not in str(error.value)
    assert resolver.call_count == transport.call_count == 2
    assert all(call.args[0] == "garage.example" for call in resolver.call_args_list)


def test_overall_deadline_shorter_than_dns_budget_never_connects():
    release = Event()
    transport = Mock()

    def resolver(*_):
        assert release.wait(5)
        return [PUBLIC]

    try:
        client = _client(resolver, transport, dns_timeout=2, overall_timeout=.04)
        with pytest.raises(http.FetchError, match="DNS_TIMEOUT|FETCH_OVERALL_TIMEOUT"):
            client.fetch(SITE)
    finally:
        release.set()
    transport.assert_not_called()
