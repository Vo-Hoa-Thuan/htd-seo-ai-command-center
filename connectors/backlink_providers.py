"""Offline provider contracts for Backlink Discovery."""
from html import escape
from typing import Protocol

from connectors.backlink_http import FetchLimits, Response, SafeHTTPFetcher
from services.backlink_evidence import Claim, hostname, read_claims


class SearchProvider(Protocol):
    name: str
    label: str

    def search(self, keyword: str) -> list[Claim]: ...


class BacklinkDataProvider(Protocol):
    name: str
    label: str

    def backlinks(self, scope: str) -> tuple[list[Claim], list[dict]]: ...


class CSVBacklinkProvider:
    label = "IMPORTED"

    def __init__(self, raw, *, gsc=False):
        self.raw = raw
        self.name = "GSC_LINKS_EXPORT" if gsc else "CSV"

    def backlinks(self, scope):
        return read_claims(self.raw)


class DisabledBacklinkAPI:
    name = "BACKLINK_API"
    label = "BLOCKED"

    def backlinks(self, scope):
        raise PermissionError("PAID_API_BLOCKED")


class ManualSearch:
    name = "MANUAL"
    label = "IMPORTED"

    def __init__(self, entries):
        self.entries = entries

    def search(self, keyword):
        claims = []
        for entry in self.entries:
            value, _, note = entry.partition("|")
            value = value.strip()
            if value:
                claims.append(Claim.create(source=value, context=note) if "://" in value
                              else Claim.create(domain=value, context=note))
        return claims


FIXTURE_SOURCES = (
    ("https://garage.example/blog", "gara ô tô, lắp đặt camera"),
    ("https://press.example/review", "báo chí ô tô và công nghệ"),
    ("https://dealer.example/guide", "đại lý phụ kiện ô tô"),
)
FIXTURE_COMPETITOR = "https://competitor.example/"


class FixtureSearch:
    name = "FIXTURE_SEARCH"
    label = "FIXTURE"

    def search(self, keyword):
        return [Claim.create(source=url, context=note) for url, note in FIXTURE_SOURCES]


class FixtureBacklinks:
    name = "FIXTURE_BACKLINKS"
    label = "FIXTURE"

    def backlinks(self, scope):
        sources = FIXTURE_SOURCES[1:] if scope == FIXTURE_COMPETITOR else FIXTURE_SOURCES[:2]
        return [Claim.create(source=url, target=scope, context=note) for url, note in sources], []


def fixture_http(target, *, mock_links=()):
    routes = {}
    for url, note in FIXTURE_SOURCES:
        article = f'<main><a href="{escape(target, quote=True)}" rel="nofollow sponsored">{escape(note)}</a></main>'
        routes[url] = Response(200, {"content-type": "text/html"}, article.encode("utf-8"))
    for url in mock_links:
        if hostname(url) not in {"publisher.example", "blogger.example"}:
            raise ValueError("NOT_A_MOCK_PUBLISHER_URL")
        article = f'<main><a href="{escape(target, quote=True)}">tài nguyên ô tô của HTD</a></main>'
        routes[url] = Response(200, {"content-type": "text/html"}, article.encode("utf-8"))

    return SafeHTTPFetcher.from_fixtures(routes, limits=FetchLimits(interval=0))
