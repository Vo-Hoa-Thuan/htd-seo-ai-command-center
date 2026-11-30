"""Immutable provider scope, bound through the existing Backlink pilot ledger."""
from dataclasses import asdict, dataclass
import hashlib
import json
import re
from urllib.parse import urlencode, urlsplit

from connectors.backlink_sources import evidence_text, overpass_query
from core.backlink_pilot_scope import PilotLimits, PilotPlan
from services.backlink_evidence import ANDROID, CAMERA

ENDPOINTS = {
    "OSM": "https://overpass-api.de/api/interpreter",
    "BRAVE": "https://api.search.brave.com/res/v1/web/search",
    "TAVILY": "https://api.tavily.com/search",
}
PACE = {"SEARXNG": 3, "OSM": 15, "BRAVE": 3, "TAVILY": 3}
MICRODOLLARS_PER_BRAVE_REQUEST = 5000


def stable_json(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def fingerprint(value):
    return hashlib.sha256(stable_json(value).encode()).hexdigest()


def provider_endpoint(provider, endpoint):
    if provider == "SEARXNG":
        pattern = r"http://127\.0\.0\.1:([1-9][0-9]{3,4})/search"
        match = re.fullmatch(pattern, endpoint)
        if not match or not 1024 <= int(match[1]) <= 65535:
            raise ValueError("SEARXNG_LOOPBACK_ENDPOINT_REQUIRED")
    elif provider not in ENDPOINTS or endpoint != ENDPOINTS[provider]:
        raise ValueError("DISCOVERY_TRUSTED_ENDPOINT_REQUIRED")
    return endpoint


PROFILES = {
    # Query count, per-query accepted rows, total raw rows, candidate URLs/domains, pages.
    "PILOT": (5, 20, 100, 100, 100, 1),
    "EXPANDED": (10, 40, 400, 300, 200, 2),
}


@dataclass(frozen=True)
class DiscoveryLimits:
    queries: int = 5
    per_query: int = 20
    raw_results: int = 100
    urls: int = 100
    domains: int = 100
    requests: int = 5
    body_bytes: int = 1_000_000
    total_bytes: int = 5_000_000
    duration: int = 300
    minimum_score: int = 0
    cost_microusd: int = 0

    def __post_init__(self):
        ceilings = (10, 100, 500, 400, 300, 20, 1_000_000, 20_000_000, 600, 100, 100_000)
        for (key, value), cap in zip(asdict(self).items(), ceilings, strict=True):
            minimum = 0 if key in ("minimum_score", "cost_microusd") else 1
            if type(value) is not int or not minimum <= value <= cap:
                raise ValueError("INVALID_DISCOVERY_LIMIT")


@dataclass(frozen=True)
class ProviderCall:
    query: str
    page: int
    params: tuple[tuple[str, str], ...]
    endpoint: str
    payload: str = ""

    @property
    def method(self):
        return "POST" if self.payload else "GET"

    def manifest(self):
        data = {"method": self.method, "query": self.query, "page": self.page, "params": self.params,
                "endpoint": self.endpoint}
        if self.payload:
            data.update(payload=json.loads(self.payload), payload_sha256=hashlib.sha256(self.payload.encode()).hexdigest())
        return data

    @property
    def url(self):
        return self.endpoint + "?" + urlencode(self.params) if self.params else self.endpoint

    @property
    def id(self):
        return fingerprint(self.manifest())


@dataclass(frozen=True)
class DiscoveryPlan:
    id: str
    provider: str
    endpoint: str
    campaign: str
    queries: tuple[str, ...]
    expires: int
    limits: DiscoveryLimits = DiscoveryLimits()
    pages: int = 1
    engines: tuple[str, ...] = ()
    bbox: tuple[float, ...] = ()
    mode: str = "LIVE"
    credential_id: str = ""
    credit_limit: int = 0

    def __post_init__(self):
        if not isinstance(self.endpoint, str) or self.campaign not in (CAMERA, ANDROID):
            raise ValueError("DISCOVERY_CONFIGURATION_REQUIRED")
        provider_endpoint(self.provider, self.endpoint)
        if (type(self.limits) is not DiscoveryLimits or type(self.pages) is not int
                or not 1 <= self.pages <= 3 or not isinstance(self.queries, tuple)
                or not isinstance(self.engines, tuple) or not isinstance(self.bbox, tuple)):
            raise ValueError("INVALID_DISCOVERY_PLAN")
        if self.provider == "OSM":
            if len(self.bbox) != 4 or self.queries or self.engines or self.pages != 1:
                raise ValueError("INVALID_DISCOVERY_GEOGRAPHY")
            south, west, north, east = self.bbox
            overpass_query(south, west, north, east)
            if not (8 <= south < north <= 24 and 102 <= west < east <= 110) or self.limits.per_query > 100:
                raise ValueError("DISCOVERY_VIETNAM_BBOX_REQUIRED")
        else:
            if (self.bbox or not 1 <= len(self.queries) <= self.limits.queries
                    or any(not isinstance(query, str) or not 1 <= len(query) <= 160
                           or query != evidence_text(query) for query in self.queries)
                    or len(set(self.queries)) != len(self.queries)):
                raise ValueError("INVALID_DISCOVERY_QUERIES")
        if (self.provider != "SEARXNG" and self.engines
                or len(self.engines) > 5 or any(not isinstance(e, str) or not re.fullmatch(r"[a-z0-9_ -]{1,32}", e)
                                               for e in self.engines)
                or len(set(self.engines)) != len(self.engines)):
            raise ValueError("INVALID_DISCOVERY_ENGINES")
        if self.provider == "TAVILY":
            if (self.pages != 1 or self.limits.requests > 5 or self.limits.per_query > 20
                    or self.limits.raw_results > 100 or self.limits.total_bytes > 5_000_000
                    or self.limits.duration > 300 or self.limits.requests != len(self.queries)
                    or type(self.credit_limit) is not int or not 1 <= self.credit_limit <= self.limits.requests
                    or (self.credential_id != "PENDING" and not re.fullmatch(r"[0-9a-f]{64}", self.credential_id))):
                raise ValueError("TAVILY_BASIC_SCOPE_REQUIRED")
        elif self.credential_id or self.credit_limit:
            raise ValueError("INVALID_DISCOVERY_CREDENTIAL_SCOPE")
        if len(self.calls()) > self.limits.requests:
            raise ValueError("DISCOVERY_REQUEST_BUDGET_TOO_SMALL")
        cost = self.limits.requests * MICRODOLLARS_PER_BRAVE_REQUEST if self.provider == "BRAVE" else 0
        if self.limits.cost_microusd != cost:
            raise ValueError("DISCOVERY_COST_SCOPE_REQUIRED")
        self.ledger_plan()

    def calls(self):
        if self.provider == "OSM":
            data = overpass_query(*self.bbox).replace("out tags 200;", f"out tags {self.limits.per_query};")
            return (ProviderCall("OSM Việt Nam", 1, (("data", data),), self.endpoint),)
        calls = []
        for q in self.queries:
            for page in range(1, self.pages + 1):
                if self.provider == "TAVILY":
                    body = stable_json({"query": q, "search_depth": "basic", "topic": "general",
                                        "max_results": self.limits.per_query, "auto_parameters": False,
                                        "include_answer": False, "include_raw_content": False,
                                        "include_images": False, "include_usage": True, "language": "vi"})
                    calls.append(ProviderCall(q, page, (), self.endpoint, body))
                    continue
                if self.provider == "SEARXNG":
                    params = (("q", q), ("format", "json"), ("language", "vi"), ("pageno", str(page)))
                    if self.engines:
                        params += (("engines", ",".join(self.engines)),)
                else:
                    params = (("q", q), ("search_lang", "vi"), ("country", "VN"),
                              ("count", str(min(20, self.limits.per_query))), ("offset", str(page - 1)))
                calls.append(ProviderCall(q, page, params, self.endpoint))
        return tuple(calls)

    def manifest(self):
        fields = asdict(self)
        if self.provider != "TAVILY":
            fields.pop("credential_id")
            fields.pop("credit_limit")
        return {**fields, "stage": "SEARCH_DISCOVERY", "version": 1, "concurrency": 1,
                "dns_timeout": 3, "request_deadline": 25, "redirects": 0, "retries": 0,
                "host_pacing_seconds": PACE[self.provider], "cache_seconds": 900,
                "requests": [call.manifest() for call in self.calls()]}

    def url_key(self, call):
        stamp = fingerprint(self.manifest())
        return f"https://discovery.invalid/{stamp}/{call.id}"

    def ledger_plan(self):
        return PilotPlan(self.id, tuple(self.url_key(call) for call in self.calls()), self.expires, self.mode,
                         PilotLimits(self.limits.requests, 1, self.limits.body_bytes, self.limits.total_bytes,
                                     self.limits.duration))

    @classmethod
    def from_manifest(cls, data):
        try:
            fields = {key: data[key] for key in ("id", "provider", "endpoint", "campaign", "expires", "pages", "mode")}
            for key in ("queries", "engines", "bbox"):
                fields[key] = tuple(data[key])
            if data["provider"] == "TAVILY":
                fields.update(credential_id=data["credential_id"], credit_limit=data["credit_limit"])
            fields["limits"] = DiscoveryLimits(**data["limits"])
            plan = cls(**fields)
        except (TypeError, KeyError, AttributeError) as exc:
            raise ValueError("INVALID_DISCOVERY_MANIFEST") from exc
        if stable_json(plan.manifest()) != stable_json(data):
            raise ValueError("DISCOVERY_MANIFEST_CHANGED")
        return plan
