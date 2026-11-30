"""Bounded local monitoring history driven exclusively by offline HTTP fixtures."""
import hashlib
import json
import re
from datetime import timedelta
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from connectors.backlink_http import FetchError, SafeHTTPFetcher
from connectors.backlink_providers import fixture_http
from core.backlink_urls import normalize_external_url, safe_url_record
from core.schedule_time import next_schedule_time
from services.backlink_evidence import (
    extract_external_links,
    hostname,
    htd_target,
    is_htd_host,
    plain,
)

BATCH_MAX = 20
MIN_INTERVAL = 900
MAX_INTERVAL = 604800
_LEASE = 90
_ROBOTS_TERMS = {"index", "noindex", "follow", "nofollow", "none", "all", "noarchive", "nosnippet", "noimageindex"}
_RETRYABLE_CODES = {"DNS_TIMEOUT", "DNS_UNAVAILABLE", "DNS_CAPACITY_EXHAUSTED", "FETCH_TIMEOUT",
                    "FETCH_IO_ERROR", "FETCH_DEADLINE", "FETCH_OVERALL_TIMEOUT", "RATELIMIT_COOLDOWN"}
_BLOCKED_CODES = {"EXTERNAL_CRAWL_BLOCKED", "ROBOTS_DENIED", "UNSAFE_ADDRESS", "UNSAFE_HOST", "INVALID_REDIRECT"}


def _checked_page(result, target):
    final = normalize_external_url(result.final_url)
    response = result.response
    chain = [normalize_external_url(url) for url in result.redirect_chain]
    item = {
        "label": "MOCK", "http_status": response.status, "final_url": final,
        "redirect_chain": chain, "canonical": "", "robots_directives": [],
        "robots_access": "ALLOWED_FOR_HTD_CRAWLER", "technical_indexability": "UNKNOWN",
        "links": [], "alternatives": [], "retryable": False, "result": "UNKNOWN", "reason": "",
    }
    if response.status in (404, 410):
        item.update(result="ABSENT", reason="HTTP_GONE", technical_indexability="HTTP_NOT_INDEXABLE")
    elif response.status == 200:
        soup = BeautifulSoup(response.body, "html.parser")
        links, usable = extract_external_links(response.body, final, soup=soup)
        title = plain(soup.title.get_text(" ", strip=True) if soup.title else "").casefold()
        if not usable or re.search(r"\b(404|page not found|service unavailable|temporarily unavailable)\b", title):
            item["reason"] = "UNUSABLE_HTML"
            return item
        header = response.headers.get("x-robots-tag", "")
        agent = re.match(r"^\s*([\w-]+):\s*", header)
        robots = [header if not agent else header[agent.end():] if agent[1].casefold() == "googlebot" else ""]
        robots.extend(tag.get("content", "") for tag in soup.find_all("meta")
                      if tag.get("name", "").casefold() in {"robots", "googlebot"})
        directives = sorted(set(re.findall(r"[a-z]+", " ".join(robots).casefold())) & _ROBOTS_TERMS)
        node = soup.find("link", rel="canonical", href=True)
        canonical = ""
        if node:
            try:
                canonical = normalize_external_url(urljoin(final, node["href"]))
            except ValueError:
                pass
        matches = sorted((link for link in links if link["target"] == target),
                         key=lambda link: (link["anchor"], link["rel"]))
        alternatives = sorted({link["target"] for link in links if link["target"] != target
                               and is_htd_host(hostname(link["target"]))})[:10]
        indexability = "INDEXABLE_SIGNALS"
        if {"noindex", "none"} & set(directives):
            indexability = "NOINDEX"
        elif canonical and canonical != final:
            indexability = "CANONICAL_OTHER"
        elif node and not canonical:
            indexability = "UNKNOWN"
        item.update(canonical=canonical, robots_directives=directives,
                    technical_indexability=indexability, links=matches[:30], alternatives=alternatives,
                    result="PRESENT" if matches else "ABSENT", reason="MATCH" if matches else "LINK_MISSING")
    else:
        item.update(reason="HTTP_INCONCLUSIVE", retryable=response.status in (429, 500, 502, 503, 504))
    return item


def _state(previous, evidence):
    outcome = evidence["result"]
    if outcome == "PRESENT":
        old = previous.get("last_observation", previous["evidence"])
        fields = ("links", "final_url", "canonical", "robots_directives", "technical_indexability")
        if previous["last_seen"] and old.get("result") == "ABSENT":
            evidence["recovery"] = "LINK_RETURNED"
        if old.get("result") == "PRESENT" and any(old.get(k) != evidence.get(k) for k in fields):
            return "CHANGED"
        return "VERIFIED"
    if outcome == "ABSENT" and previous["last_seen"]:
        evidence["recovery"] = "REVIEW_CHANGED_HTD_TARGET" if evidence.get("alternatives") else "REVIEW_SOURCE"
        return "LOST"
    return "BLOCKED" if outcome == "BLOCKED" else "UNVERIFIED"


def _decode(row):
    row = dict(row)
    row["evidence"] = json.loads(row.pop("last_evidence_json"))
    row["last_check"] = row["evidence"].get("checked_at")
    return safe_url_record(row)


class BacklinkMonitor:
    def __init__(self, engine):
        self.engine = engine
        self.db = engine.db

    def register(self, source, target, interval_seconds=86400, *, guard=None):
        source = normalize_external_url(source)
        target = htd_target(target)
        if is_htd_host(hostname(source)):
            raise ValueError("EXTERNAL_SOURCE_REQUIRED")
        if type(interval_seconds) is not int or not MIN_INTERVAL <= interval_seconds <= MAX_INTERVAL:
            raise ValueError("INVALID_MONITOR_INTERVAL")
        identity = hashlib.sha256(f"{source}\n{target}".encode()).hexdigest()
        now = int(self.engine.now().timestamp())
        with self.db.connect() as conn:
            if guard:
                conn.execute("BEGIN IMMEDIATE")
                guard(conn)
            changed = conn.execute(
                """INSERT INTO backlink_monitors VALUES (?, ?, ?, ?, ?, NULL, NULL, 'UNVERIFIED', '{}', 0)
                   ON CONFLICT(source_url, target_url) DO UPDATE
                   SET interval_seconds=excluded.interval_seconds
                   WHERE backlink_monitors.interval_seconds!=excluded.interval_seconds""",
                (identity, source, target, interval_seconds, now),
            ).rowcount
            if changed:
                self.engine._audit(conn, "MONITOR_SCHEDULE", identity, {"interval_seconds": interval_seconds}, "SAVED")
        return identity

    def entries(self):
        return [_decode(row) for row in self.db.fetch_all(
            "SELECT * FROM backlink_monitors ORDER BY next_due, id LIMIT 2000"
        )]

    def history(self, identity):
        rows = self.db.fetch_all(
            """SELECT checked_at,status,evidence_json FROM backlink_monitor_checks
               WHERE monitor_id=? ORDER BY id DESC LIMIT 100""", (identity,),
        )
        for row in rows:
            row["evidence"] = json.loads(row.pop("evidence_json"))
        return safe_url_record(rows)

    def _claim(self, now, lease, monitor_ids=None, guard=None):
        with self.db.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            if guard:
                guard(conn)
            scope = "" if monitor_ids is None else f" AND id IN ({','.join('?' for _ in monitor_ids)})"
            row = conn.execute(
                "SELECT * FROM backlink_monitors WHERE next_due<=?" + scope + " ORDER BY next_due,id LIMIT 1",
                (now, *(monitor_ids or ())),
            ).fetchone()
            if row is not None:
                conn.execute("UPDATE backlink_monitors SET next_due=? WHERE id=?", (lease, row["id"]))
                claimed = _decode(row)
                if claimed["last_seen"] and claimed["evidence"].get("result") not in {"PRESENT", "ABSENT"}:
                    prior = conn.execute(
                        """SELECT evidence_json FROM backlink_monitor_checks WHERE monitor_id=?
                           AND status IN ('VERIFIED','CHANGED','LOST') ORDER BY id DESC LIMIT 1""", (row["id"],),
                    ).fetchone()
                    if prior:
                        claimed["last_observation"] = safe_url_record(json.loads(prior["evidence_json"]))
                return claimed
        return None

    @staticmethod
    def _observe(source, target, client):
        if not source or not target:
            return {"label": "BLOCKED", "result": "BLOCKED", "reason": "UNSAFE_STORED_URL", "retryable": False}
        try:
            return _checked_page(client.fetch(source), target)
        except FetchError as exc:
            code = str(exc)
            retry = code in _RETRYABLE_CODES
            blocked = code in _BLOCKED_CODES
            return {"label": "BLOCKED" if blocked else "MOCK", "result": "BLOCKED" if blocked else "UNKNOWN",
                    "reason": code if blocked or retry else "FETCH_INCONCLUSIVE", "retryable": retry,
                    "robots_access": "DENIED" if code == "ROBOTS_DENIED" else "UNKNOWN"}
        except ValueError:
            return {"label": "BLOCKED", "result": "BLOCKED", "reason": "INVALID_EVIDENCE_URL", "retryable": False}

    def _finish(self, row, lease, evidence, guard=None):
        checked = self.engine.now()
        evidence["checked_at"] = checked.isoformat()
        status = _state(row, evidence)
        failures = min(row["failures"] + 1, 5) if evidence["retryable"] else 0
        # Retry transient outcomes after a short bounded delay without allowing duplicate workers.
        delay = min(row["interval_seconds"], 60 * (2 ** failures)) if failures else row["interval_seconds"]
        next_due = int(next_schedule_time(checked, timedelta(seconds=delay)).timestamp())
        seen = evidence["checked_at"] if evidence["result"] == "PRESENT" else None
        evidence_json = json.dumps(safe_url_record(evidence), ensure_ascii=False, sort_keys=True)
        with self.db.connect() as conn:
            if guard:
                conn.execute("BEGIN IMMEDIATE")
                guard(conn)
            updated = conn.execute(
                """UPDATE backlink_monitors SET next_due=?, first_seen=COALESCE(first_seen, ?),
                   last_seen=COALESCE(?, last_seen), status=?, last_evidence_json=?, failures=?
                   WHERE id=? AND next_due=?""",
                (next_due, seen, seen, status, evidence_json, failures, row["id"], lease),
            ).rowcount
            if updated:
                conn.execute(
                    """INSERT INTO backlink_monitor_checks(monitor_id,checked_at,status,evidence_json)
                       VALUES(?,?,?,?)""", (row["id"], evidence["checked_at"], status, evidence_json),
                )
                self.engine._audit(conn, "MONITOR_CHECK", row["id"], {"reason": plain(evidence["reason"], 80)}, status)
        return bool(updated)

    def run_due(self, *, limit=BATCH_MAX, fetcher=None, monitor_ids=None, before_check=None, guard=None):
        if type(limit) is not int or not 1 <= limit <= BATCH_MAX:
            raise ValueError("INVALID_MONITOR_BATCH")
        if fetcher is not None and (not isinstance(fetcher, SafeHTTPFetcher) or not fetcher.offline_mock):
            raise PermissionError("OFFLINE_FETCHER_REQUIRED")
        if monitor_ids is not None:
            monitor_ids = tuple(monitor_ids)
            if len(monitor_ids) > BATCH_MAX:
                raise ValueError("INVALID_MONITOR_SCOPE")
            if not monitor_ids:
                return []
        completed = []
        clients = {}
        for _ in range(limit):
            if before_check:
                before_check()
            now = int(self.engine.now().timestamp())
            lease = now + _LEASE
            row = self._claim(now, lease, monitor_ids, guard)
            if row is None:
                break
            target = row["target_url"]
            if fetcher is None and target not in clients:
                clients[target] = fixture_http(target)
            client = fetcher if fetcher is not None else clients[target]
            evidence = self._observe(row["source_url"], target, client)
            try:
                recorded = self._finish(row, lease, evidence, guard)
            except PermissionError:
                self.db.execute("UPDATE backlink_monitors SET next_due=? WHERE id=? AND next_due=?",
                                (row["next_due"], row["id"], lease))
                raise
            if recorded:
                completed.append(row["id"])
        return completed
