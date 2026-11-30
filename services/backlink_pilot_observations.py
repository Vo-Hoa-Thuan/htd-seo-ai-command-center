"""Select safe, bounded HTML evidence from an already fetched pilot response."""

import hashlib
import re
from urllib.parse import urljoin, urlsplit, urlunsplit

from bs4 import BeautifulSoup

from core.backlink_urls import normalize_external_url
from core.logging_utils import SECRET_PATTERNS
from services.backlink_evidence import is_htd_host, plain, rel_tokens

_PRIVATE_TEXT = re.compile(
    r"""(?i)(?:(?<![a-z0-9])[a-z]:[\\/]|\\\\)[^\s<>"']+|"""
    r"\b(?:access_token|refresh_token|token|secret|password|api[_-]?key|authorization|cookie)\s*[:=]\s*[^\s&<>]+"
)
MAX_PILOT_LINK_ROWS = 2000


def evidence_text(value, limit=256):
    value = _PRIVATE_TEXT.sub("[REDACTED]", str(value or ""))
    for pattern in SECRET_PATTERNS:
        value = pattern.sub("[REDACTED]", value)
    return plain(value, limit)


def evidence_url(value, *, base="", keep_query=False):
    if not isinstance(value, str) or not value.strip() or value.lstrip().startswith("#"):
        return None
    try:
        normalized = normalize_external_url(urljoin(base, value.strip()))
    except ValueError:
        return None
    if _PRIVATE_TEXT.search(normalized) or any(pattern.search(normalized) for pattern in SECRET_PATTERNS):
        return None
    parts = urlsplit(normalized)
    return urlunsplit((parts.scheme, parts.netloc, parts.path, parts.query if keep_query else "", ""))


def _links(soup, base, source):
    source_host = urlsplit(source).hostname
    rows = {}
    for tag in soup.find_all("a", href=True):
        target = evidence_url(tag["href"], base=base)
        if not target:
            continue
        host = urlsplit(target).hostname
        internal = is_htd_host(host) if is_htd_host(source_host) else host == source_host
        image = tag.find("img", alt=True)
        anchor = evidence_text(tag.get_text(" ", strip=True) or (image["alt"] if image else ""))
        rel = rel_tokens(" ".join(tag.get("rel") or []))
        key = (target, anchor, rel)
        if key not in rows:
            if len(rows) >= MAX_PILOT_LINK_ROWS:
                return list(rows.values()), True
            rows[key] = {"target": target, "direction": "INTERNAL" if internal else "OUTGOING",
                         "anchor": anchor, "rel": rel, "count": 0}
        rows[key]["count"] += 1
    return list(rows.values()), False


def collect_page(url, result):
    response = result.response
    evidence = {
        "requested_url": url, "final_url": result.final_url, "http_status": response.status,
        "redirect_chain": result.redirect_chain, "body_bytes": len(response.body), "html_status": "NOT_COLLECTED",
    }
    if response.status != 200 or not response.body:
        return evidence
    soup = BeautifulSoup(response.body, "html.parser")
    title = evidence_text(soup.title.get_text(" ", strip=True) if soup.title else "")
    if not soup.find() or re.search(r"just a moment|captcha|access denied|verify you are human", title, re.I):
        return evidence
    base_tag = soup.find("base", href=True)
    base = (evidence_url(base_tag["href"], base=result.final_url) if base_tag else None) or result.final_url
    canonical = soup.find("link", rel="canonical", href=True)
    links, truncated = _links(soup, base, result.final_url)
    evidence.update(
        html_status="COLLECTED", sha256=hashlib.sha256(response.body).hexdigest(), title=title,
        h1=[evidence_text(tag.get_text(" ", strip=True)) for tag in soup.find_all("h1", limit=20)],
        canonical=evidence_url(canonical["href"], base=base) if canonical else None,
        meta_robots=[{"name": name, "content": evidence_text(tag.get("content", ""))}
                     for tag in soup.find_all("meta")
                     if (name := str(tag.get("name", "")).casefold()) in {"robots", "googlebot", "bingbot"}][:20],
        x_robots_tag=evidence_text(response.headers.get("x-robots-tag", "")),
        links=links, links_truncated=truncated,
    )
    return evidence
