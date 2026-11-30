"""Exact identities and immutable upper limits for a read-only pilot."""

import hashlib
import ipaddress
import json
import re
from dataclasses import asdict, dataclass
from urllib.parse import urlsplit

from core.backlink_urls import normalize_external_url

_PART = re.compile(r"[A-Za-z0-9._~-]+")
HOST_INTERVAL = 3


def pilot_url(value):
    if (not isinstance(value, str) or not value.isascii()
            or any(ord(char) <= 32 or ord(char) == 127 for char in value)
            or any(char in value for char in "\\%#")):
        raise ValueError("PILOT_INVALID_URL")
    normalized = normalize_external_url(value)
    raw, parts = urlsplit(value), urlsplit(normalized)
    if (parts.scheme != "https" or raw.netloc.endswith((".", ":"))
            or raw.netloc.lower() not in {parts.netloc, parts.netloc + ":443"}
            or "//" in parts.path or any(part in {".", ".."} or (part and not _PART.fullmatch(part))
                                         for part in parts.path.split("/"))):
        raise ValueError("PILOT_INVALID_URL")
    try:
        ipaddress.ip_address(parts.hostname)
    except ValueError:
        pass
    else:
        raise ValueError("PILOT_INVALID_URL")
    keys = set()
    if "?" in value:
        for field in raw.query.split("&"):
            key, sep, val = field.partition("=")
            if not sep or not _PART.fullmatch(key) or not _PART.fullmatch(val) or key.casefold() in keys:
                raise ValueError("PILOT_INVALID_QUERY")
            keys.add(key.casefold())
    return normalized


def pilot_redirect(current, location):
    if location.startswith("/") and not location.startswith("//"):
        location = "https://" + urlsplit(current).netloc + location
    return pilot_url(location)


@dataclass(frozen=True)
class PilotLimits:
    requests: int = 60
    concurrency: int = 2
    response_bytes: int = 2_000_000
    total_bytes: int = 30_000_000
    duration: int = 600

    def __post_init__(self):
        for field, ceiling in zip(asdict(self).values(), (60, 2, 2_000_000, 30_000_000, 600), strict=True):
            if type(field) is not int or not 0 < field <= ceiling:
                raise ValueError("PILOT_INVALID_LIMIT")


@dataclass(frozen=True)
class PilotPlan:
    id: str
    urls: tuple[str, ...]
    expires: int
    mode: str
    limits: PilotLimits = PilotLimits()

    def __post_init__(self):
        if (not isinstance(self.id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", self.id)
                or not isinstance(self.urls, tuple) or not 1 <= len(self.urls) <= 20
                or type(self.expires) is not int or self.expires <= 0
                or self.mode not in ("LIVE", "MOCK") or type(self.limits) is not PilotLimits):
            raise ValueError("PILOT_INVALID_PLAN")
        urls = tuple(sorted(pilot_url(url) for url in self.urls))
        if len(set(urls)) != len(urls) or any(urlsplit(url).path == "/robots.txt" for url in urls):
            raise ValueError("PILOT_INVALID_SCOPE")
        object.__setattr__(self, "urls", urls)

    @property
    def robots(self):
        return tuple(sorted({"https://" + urlsplit(url).netloc + "/robots.txt" for url in self.urls}))

    def binding(self):
        return {"version": 1, **asdict(self), "robots": self.robots,
                "dns_seconds": 3, "request_seconds": 25, "host_interval": HOST_INTERVAL, "redirects": 2}

    @property
    def approval_hash(self):
        return hashlib.sha256(self.serialized().encode()).hexdigest()

    def serialized(self):
        return json.dumps(self.binding(), sort_keys=True, separators=(",", ":"))

    def authorize(self, url, *, robots=False):
        normalized = pilot_url(url)
        if normalized not in (self.robots if robots else self.urls):
            raise PermissionError("PILOT_URL_NOT_APPROVED")
        return normalized
