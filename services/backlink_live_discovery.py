"""Approved discovery runs, normalized candidate history, and separate source verification."""
from dataclasses import asdict
from datetime import UTC, datetime
from hashlib import sha256
from functools import lru_cache
import json
from pathlib import Path
import re
from time import sleep

from connectors.backlink_http import FetchError, Response, _retry_after, SafeHTTPFetcher
from connectors.backlink_live_provider import provider_ready, provider_request, resolve_provider
from connectors.backlink_sources import ATTRIBUTION, Record, evidence_text, import_snapshot, safe_source_url
from core.backlink_discovery_scope import DiscoveryPlan, PACE, fingerprint, stable_json
from core.backlink_pilot import PilotError, PilotLedger
from core.backlink_pilot_scope import PilotLimits, PilotPlan, pilot_url
from core.backlink_storage import LocalBacklinkDatabase
from core.normalization import remove_vietnamese_accents
from scripts.offline_guard import network_isolated
from services.backlink_evidence import ANDROID, automotive_signal, extract_external_links, hostname, htd_target, is_htd_host, safe_csv
from services.backlink_intelligence import assess_opportunity
from services.backlink_multi_source import discovery_queries
from services.backlink_pilot_observations import collect_page

DDL = (
    """CREATE TABLE IF NOT EXISTS backlink_discovery_batches (
        id TEXT PRIMARY KEY, provider TEXT NOT NULL, campaign TEXT NOT NULL, label TEXT NOT NULL,
        started REAL NOT NULL, lease_until REAL NOT NULL, status TEXT NOT NULL, reason TEXT NOT NULL DEFAULT '',
        raw_results INTEGER NOT NULL DEFAULT 0, requests INTEGER NOT NULL DEFAULT 0,
        accounted_bytes INTEGER NOT NULL DEFAULT 0)""",
    """CREATE TABLE IF NOT EXISTS backlink_discovery_candidates (
        batch_id TEXT NOT NULL REFERENCES backlink_discovery_batches(id), candidate_key TEXT NOT NULL,
        domain TEXT NOT NULL, evidence_json TEXT NOT NULL, PRIMARY KEY(batch_id,candidate_key))""",
    """CREATE TABLE IF NOT EXISTS backlink_discovery_occurrences (
        batch_id TEXT NOT NULL, candidate_key TEXT NOT NULL, call_id TEXT NOT NULL, query TEXT NOT NULL,
        page INTEGER NOT NULL, cached_from TEXT, PRIMARY KEY(batch_id,candidate_key,call_id),
        FOREIGN KEY(batch_id,candidate_key) REFERENCES backlink_discovery_candidates(batch_id,candidate_key))""",
    """CREATE TABLE IF NOT EXISTS backlink_discovery_cache (
        call_id TEXT NOT NULL, label TEXT NOT NULL, observed REAL NOT NULL, batch_id TEXT NOT NULL,
        raw_count INTEGER NOT NULL, normalized_json TEXT NOT NULL, PRIMARY KEY(call_id,label))""",
    """CREATE TABLE IF NOT EXISTS backlink_discovery_cooldown (
        provider TEXT PRIMARY KEY, next_at REAL NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS backlink_discovery_quota (
        pilot_id TEXT NOT NULL, call_id TEXT NOT NULL, provider TEXT NOT NULL, day TEXT NOT NULL,
        credits INTEGER NOT NULL, reserved_at TEXT NOT NULL, request_id TEXT NOT NULL DEFAULT '', PRIMARY KEY(pilot_id,call_id))""",
    """CREATE TABLE IF NOT EXISTS backlink_discovery_breaker (
        provider TEXT PRIMARY KEY, state TEXT NOT NULL, until REAL NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS backlink_discovery_query_events (
        pilot_id TEXT NOT NULL, call_id TEXT NOT NULL, details_json TEXT NOT NULL,
        PRIMARY KEY(pilot_id,call_id))""",
    """CREATE TABLE IF NOT EXISTS backlink_verified_sources (
        pilot_id TEXT NOT NULL, source_url TEXT NOT NULL, target_url TEXT NOT NULL,
        evidence_json TEXT NOT NULL, PRIMARY KEY(pilot_id,source_url,target_url))""",
    """CREATE TABLE IF NOT EXISTS backlink_source_observations (
        pilot_id TEXT NOT NULL, source_url TEXT NOT NULL, target_url TEXT NOT NULL,
        checked_at TEXT NOT NULL, evidence_json TEXT NOT NULL, PRIMARY KEY(pilot_id,source_url,target_url))""",
    """CREATE INDEX IF NOT EXISTS backlink_discovery_candidate_domains
        ON backlink_discovery_candidates(batch_id,domain)""",
)


def discovery_workspace():
    return Path.home() / "AppData" / "Local" / "HTDBacklink" / "discovery"


def tavily_workspace():
    return discovery_workspace().with_name("discovery-tavily")


def expanded_queries(campaign, *, competitor="", model=""):
    result = discovery_queries(campaign)
    topic = "android box ô tô" if campaign == ANDROID else "camera hành trình ô tô"
    if competitor:
        host = hostname(competitor)
        if not is_htd_host(host):
            result.append({"intent": "COMPETITOR", "query": f'site:{host} {topic}', "language": "vi", "country": "VN"})
    if model:
        vehicle = evidence_text(model).replace('"', "")[:36]
        if vehicle and all(c.isalnum() or c in " -" for c in vehicle):
            result.append({"intent": "VEHICLE_MODEL", "query": f'{topic} "{vehicle}" hướng dẫn lắp đặt',
                           "language": "vi", "country": "VN"})
    return result


def install_discovery_schema(conn):
    for ddl in DDL:
        conn.execute(ddl)


def _candidate(record, plan, call, observed):
    if is_htd_host(record.domain) or (record.source_url and not safe_source_url(record.source_url)):
        return None
    score = assess_opportunity(
        {"source_url": record.source_url, "target_url": "", "context": record.title + " " + record.context,
         "hostname": record.domain, "anchor": "", "label": plan.mode, "provider": plan.provider, "snapshot": observed},
        {"keyword": "android box ô tô" if plan.campaign == ANDROID else "camera hành trình ô tô", "kind": "DISCOVERY"},
        None,
    )
    if score["status"] == "BLOCKED" or score["score"] < plan.limits.minimum_score:
        return None
    return {**asdict(record), "label": plan.mode, "provider": plan.provider, "source_endpoint": plan.endpoint,
            "classification": "BUSINESS_OPPORTUNITY" if plan.provider == "OSM" else "DISCOVERED",
            "campaign": plan.campaign, "observed_at": observed, "query": call.query, "page": call.page,
            "score": score["score"], "risk": score["risk"], "last_verified_date": None,
            "attribution": ATTRIBUTION if plan.provider == "OSM" else ""}


def save_candidates(conn, batch_id, rows, *, call_id, query, page, cached_from, urls, domains):
    keys = {row[0] for row in conn.execute(
        "SELECT candidate_key FROM backlink_discovery_candidates WHERE batch_id=?", (batch_id,))}
    known = {row[0] for row in conn.execute(
        "SELECT DISTINCT domain FROM backlink_discovery_candidates WHERE batch_id=? AND domain!=''", (batch_id,))}
    for row in rows:
        key = row["source_url"] or row["evidence_url"]
        domain = row["domain"]
        if not key:
            continue
        if key not in keys:
            if len(keys) >= urls or domain and domain not in known and len(known) >= domains:
                continue
            conn.execute("INSERT INTO backlink_discovery_candidates VALUES (?,?,?,?)",
                         (batch_id, key, domain, stable_json(row)))
            keys.add(key)
            if domain:
                known.add(domain)
        conn.execute("INSERT OR IGNORE INTO backlink_discovery_occurrences VALUES (?,?,?,?,?,?)",
                     (batch_id, key, call_id, query, page, cached_from))


def _normalize(plan, raw):
    try:
        data = json.loads(raw)
        values = data["web"]["results"] if plan.provider == "BRAVE" else data[
            "elements" if plan.provider == "OSM" else "results"]
        if not isinstance(values, list):
            raise ValueError("DISCOVERY_MALFORMED_JSON")
    except (ValueError, KeyError, TypeError, RecursionError) as exc:
        raise FetchError("DISCOVERY_MALFORMED_JSON") from exc
    if (plan.provider == "SEARXNG" and not values and data.get("unresponsive_engines")
            or plan.provider == "OSM" and data.get("remark")):
        raise FetchError("DISCOVERY_UPSTREAM_UNAVAILABLE")
    if plan.provider == "TAVILY" and len(values) > plan.limits.per_query:
        raise FetchError("TAVILY_PER_QUERY_RESULTS_EXCEEDED")
    if len(values) > plan.limits.raw_results:
        raise FetchError("DISCOVERY_RAW_RESULT_BUDGET")
    try:
        rows, _ = import_snapshot(plan.provider, raw)
    except ValueError as exc:
        raise FetchError("DISCOVERY_INVALID_SNAPSHOT") from exc
    return len(values), rows


def _error(exc):
    code = str(exc)
    return code if re.fullmatch(r"[A-Z][A-Z0-9_]{1,72}", code) else "DISCOVERY_OPERATION_FAILED"


_PROVIDER_QUOTAS = {"TAVILY": (5, 100), "SEARXNG": (20, 200), "OSM": (5, 60), "BRAVE": (5, 100)}
_BREAKER_SECONDS = {"CAPTCHA": 900, "UPSTREAM_UNAVAILABLE": 60, "RATE_LIMITED": 60,
                    "QUOTA_EXHAUSTED": 3600, "BLOCKED": 900}


def _initial_query(plan, call):
    return {"query": call.query, "page": call.page, "provider": plan.provider, "status": "NOT_ATTEMPTED",
            "http_status": None, "upstream_status": "", "error_code": "", "raw": None, "accepted": None,
            "rejected": None, "seconds": None, "response_bytes": None, "credits": None, "accounted_credits": 0,
            "cache": "NOT_CHECKED", "attempted_at": None}


def _prepare_query(ledger, plan, call, visit, row):
    with ledger._write() as conn:
        _, wall, _ = ledger._active(conn, visit.plan, visit.id)
        status = conn.execute("SELECT until FROM backlink_discovery_breaker WHERE provider=?",
                              (plan.provider,)).fetchone()
        if status and status[0] > wall:
            raise PilotError("DISCOVERY_PROVIDER_COOLDOWN")
        day = datetime.fromtimestamp(wall, UTC).date().isoformat()
        counts = conn.execute("""SELECT sum(CASE WHEN day=? THEN 1 ELSE 0 END),count(*)
                                 FROM backlink_discovery_quota WHERE provider=? AND substr(day,1,7)=?""",
                              (day, plan.provider, day[:7])).fetchone()
        day_limit, month_limit = _PROVIDER_QUOTAS[plan.provider]
        if (counts[0] or 0) >= day_limit or counts[1] >= month_limit:
            raise PilotError("DISCOVERY_QUOTA_EXHAUSTED")
        credits = int(plan.provider == "TAVILY")
        if credits and conn.execute("""SELECT count(*) FROM backlink_discovery_quota
                                        WHERE pilot_id=? AND provider='TAVILY'""", (plan.id,)).fetchone()[0] >= plan.credit_limit:
            raise PilotError("DISCOVERY_CREDIT_EXHAUSTED")
        reserved_at = datetime.fromtimestamp(wall, UTC).isoformat()
        conn.execute("""INSERT INTO backlink_discovery_quota(pilot_id,call_id,provider,day,credits,reserved_at)
                        VALUES (?,?,?,?,?,?)""", (plan.id, call.id, plan.provider, day, credits, reserved_at))
        row["accounted_credits"] = credits
        row["attempted_at"] = reserved_at
        row["status"] = "ATTEMPTED"


def _describe_response(row, plan, response, permit):
    row.update(http_status=response.status, response_bytes=max(permit.receipt[1:3]) if permit.receipt else None)
    if response.status in (402, 432):
        row["upstream_status"] = "QUOTA_EXHAUSTED"
    elif response.status == 429:
        row["upstream_status"] = "RATE_LIMITED"
    elif response.status in (401, 403):
        row["upstream_status"] = "BLOCKED"
    elif response.status >= 500:
        row["upstream_status"] = "UPSTREAM_UNAVAILABLE"
    if response.status != 200:
        return
    try:
        data = json.loads(response.body)
    except (ValueError, RecursionError):
        return
    if not isinstance(data, dict):
        return
    found = data.get("elements") if plan.provider == "OSM" else (
        data["web"].get("results") if plan.provider == "BRAVE" and isinstance(data.get("web"), dict)
        else data.get("results"))
    if isinstance(found, list):
        row["raw"] = len(found)
    if plan.provider == "TAVILY":
        usage = data.get("usage")
        reported = usage.get("credits") if isinstance(usage, dict) else None
        if type(reported) is int and 0 <= reported <= 1000:
            row["credits"] = reported
        if reported is not None and (type(reported) is not int or not 0 <= reported <= 1):
            row["upstream_status"] = "BLOCKED"
            raise FetchError("TAVILY_UNEXPECTED_CREDIT_USAGE")
    errors = data.get("unresponsive_engines")
    if isinstance(errors, list) and errors:
        descriptions = [str(e[1]).upper() for e in errors if isinstance(e, (list, tuple)) and len(e) >= 2]
        has_captcha = any("CAPTCHA" in desc for desc in descriptions)
        row["upstream_status"] = "CAPTCHA" if has_captcha else "UPSTREAM_UNAVAILABLE"
    elif plan.provider == "OSM" and data.get("remark"):
        row["upstream_status"] = "UPSTREAM_UNAVAILABLE"
    else:
        row["upstream_status"] = "READY"


def _record_query(ledger, plan, call, row):
    with ledger._write() as conn:
        conn.execute("INSERT INTO backlink_discovery_query_events VALUES (?,?,?)", (plan.id, call.id, stable_json(row)))
        state = row["upstream_status"]
        if state in _BREAKER_SECONDS:
            delay = _BREAKER_SECONDS[state]
            conn.execute("""INSERT INTO backlink_discovery_breaker VALUES (?,?,?)
                         ON CONFLICT(provider) DO UPDATE SET state=excluded.state,until=max(until,excluded.until)""",
                         (plan.provider, state, ledger.wall() + delay))


class DiscoveryRunner:
    def __init__(self, ledger, *, mock=None, wait=sleep):
        if type(ledger) is not PilotLedger or (mock is not None and not network_isolated()):
            raise PilotError("DISCOVERY_ISOLATION_REQUIRED")
        self.ledger, self.mock, self.wait = ledger, mock, wait

    @staticmethod
    def _cache_key(plan, call):
        return fingerprint((call.id, plan.credential_id)) if plan.provider == "TAVILY" else call.id

    def _cache(self, conn, plan, call):
        now = self.ledger.wall()
        return conn.execute("""SELECT observed,batch_id,raw_count,normalized_json FROM backlink_discovery_cache
            WHERE call_id=? AND label=? AND observed BETWEEN ? AND ?""",
                            (self._cache_key(plan, call), plan.mode, now - 900, now)).fetchone()

    def _get_response(self, plan, call, visit, budget, row):
        ledger = self.ledger
        deadline = ledger.clock() + min(25, budget)
        with ledger.db.connect(write=False) as conn:
            cooldown = conn.execute("SELECT next_at FROM backlink_discovery_cooldown WHERE provider=?",
                                    (plan.provider,)).fetchone()
        if cooldown:
            missing = cooldown[0] - ledger.wall()
            if missing > 0:
                if missing > PACE[plan.provider] or missing >= deadline - ledger.clock():
                    raise PilotError("DISCOVERY_PROVIDER_COOLDOWN")
                self.wait(missing)
        if deadline <= ledger.clock():
            raise FetchError("DISCOVERY_REQUEST_TIMEOUT")
        ledger_url = plan.url_key(call)
        deadline = visit.ready(ledger_url, deadline, self.wait)
        remaining = deadline - ledger.clock()
        if remaining <= 0:
            raise FetchError("DISCOVERY_REQUEST_TIMEOUT")
        _prepare_query(ledger, plan, call, visit, row)
        address = ("127.0.0.1" if plan.provider == "SEARXNG" else "8.8.8.8") if self.mock else resolve_provider(
            plan, remaining)
        retry = 0
        try:
            with visit.reserve(ledger_url, address, robots=False, deadline=deadline, wait=self.wait) as permit:
                if self.mock:
                    with permit.dispatch(ledger_url, address):
                        response = self.mock(call)
                    if type(response) is not Response:
                        raise FetchError("DISCOVERY_INVALID_FIXTURE")
                    permit.measured(response.status, len(response.body), len(response.body))
                else:
                    response = provider_request(plan, call, address, permit)
                _describe_response(row, plan, response, permit)
                if response.status in (402, 432):
                    raise FetchError("DISCOVERY_QUOTA_EXHAUSTED")
                if response.status in (429, 503):
                    retry = _retry_after(response.headers, 60)
                    permit.defer(retry)
                    raise FetchError("DISCOVERY_PROVIDER_RESTRICTED")
                if response.status in (401, 403):
                    raise FetchError("DISCOVERY_PROVIDER_RESTRICTED")
                if response.status != 200:
                    raise FetchError("DISCOVERY_REDIRECT_BLOCKED" if 300 <= response.status < 400
                                     else "DISCOVERY_HTTP_STATUS")
                return response
        finally:
            with ledger._write() as conn:
                conn.execute("""INSERT INTO backlink_discovery_cooldown VALUES (?,?)
                    ON CONFLICT(provider) DO UPDATE SET next_at=max(next_at,excluded.next_at)""",
                             (plan.provider, ledger.wall() + max(PACE[plan.provider], retry)))

    def run(self, plan):
        if type(plan) is not DiscoveryPlan or (plan.mode == "MOCK") != (self.mock is not None):
            raise PilotError("DISCOVERY_TRANSPORT_MISMATCH")
        ledger = self.ledger
        bound = plan.ledger_plan()
        calls = plan.calls()
        if plan.mode == "LIVE":
            if plan.provider == "TAVILY" and ledger.db.workspace != tavily_workspace().resolve():
                raise PilotError("TAVILY_ISOLATED_STORE_REQUIRED")
            provider_ready(plan)
        with ledger._write() as conn:
            _, now, _ = ledger._active(conn, bound)
            install_discovery_schema(conn)
            if conn.execute("SELECT 1 FROM backlink_discovery_batches WHERE id=?", (plan.id,)).fetchone():
                raise PilotError("DISCOVERY_BATCH_ALREADY_STARTED")
            if conn.execute("SELECT 1 FROM backlink_discovery_batches WHERE status='RUNNING' AND lease_until>?",
                            (now,)).fetchone():
                raise PilotError("DISCOVERY_BATCH_BUSY")
            conn.execute("""UPDATE backlink_discovery_batches SET status='INTERRUPTED',reason='DISCOVERY_LEASE_EXPIRED'
                            WHERE status='RUNNING' AND lease_until<=?""", (now,))
            conn.execute("INSERT INTO backlink_discovery_batches(id,provider,campaign,label,started,lease_until,status)"
                         " VALUES (?,?,?,?,?,?,'RUNNING')",
                         (plan.id, plan.provider, plan.campaign, plan.mode, now,
                          min(plan.expires, now + plan.limits.duration)))
            ledger._audit(conn, bound, "DISCOVERY_START", "AUTHORIZED", {"provider": plan.provider})
        raw_count, per_query = 0, {}
        status, reason = "FAIL", ""
        try:
            for call in calls:
                used = per_query.get(call.query, 0)
                if raw_count >= plan.limits.raw_results or used >= plan.limits.per_query:
                    continue
                row = _initial_query(plan, call)
                started = ledger.clock()
                try:
                    with ledger.visit(bound, plan.url_key(call)) as (visit, remaining):
                        with ledger.db.connect(write=False) as conn:
                            cached = self._cache(conn, plan, call)
                        if cached:
                            row.update(cache="HIT", credits=0, status="CACHED", attempted_at=None)
                            observed, cached_from, seen, serialized = cached
                            records = [Record(**record) for record in json.loads(serialized)]
                        else:
                            row["cache"] = "MISS"
                            seen, records = _normalize(plan, self._get_response(plan, call, visit, remaining, row).body)
                            observed, cached_from = ledger.wall(), None
                        if raw_count + seen > plan.limits.raw_results:
                            raise FetchError("DISCOVERY_RAW_RESULT_BUDGET")
                        row['raw'] = seen
                        raw_count += seen
                        selected = records[:plan.limits.per_query - used]
                        per_query[call.query] = used + len(selected)
                        rows = [candidate for record in selected if (candidate := _candidate(record, plan, call, observed))]
                        with ledger._write() as conn:
                            ledger._active(conn, bound, visit.id)
                            if not cached:
                                conn.execute("DELETE FROM backlink_discovery_cache WHERE observed<?", (observed - 900,))
                                conn.execute("""INSERT OR REPLACE INTO backlink_discovery_cache VALUES (?,?,?,?,?,?)""",
                                             (self._cache_key(plan, call), plan.mode, observed, plan.id, seen,
                                              stable_json([asdict(record) for record in records])))
                            save_candidates(conn, plan.id, rows, call_id=call.id, query=call.query, page=call.page,
                                            cached_from=cached_from, urls=plan.limits.urls, domains=plan.limits.domains)
                            kept = conn.execute("""SELECT count(*) FROM backlink_discovery_occurrences
                                                 WHERE batch_id=? AND call_id=?""", (plan.id, call.id)).fetchone()[0]
                            row.update(accepted=kept, rejected=seen-kept,
                                       status=row["status"] if cached else ("SUCCESS" if kept else "EMPTY"))
                            ledger._audit(conn, bound, "DISCOVERY_RESPONSE", "SUCCESS", {
                                "call": call.id, "raw": seen, "candidates": len(rows), "cached_from": cached_from})
                except (FetchError, PilotError) as exc:
                    row["error_code"] = _error(exc)
                    if row["status"] != "NOT_ATTEMPTED":
                        row["status"] = "FAILED"
                        if row["raw"] is not None:
                            row.update(accepted=0, rejected=row["raw"])
                    if row["error_code"] == "DISCOVERY_UPSTREAM_UNAVAILABLE" and not row["upstream_status"]:
                        row["upstream_status"] = "UPSTREAM_UNAVAILABLE"
                    elif row["error_code"] == "DISCOVERY_PROVIDER_COOLDOWN":
                        row["upstream_status"] = "COOLDOWN"
                    elif row["error_code"] in ("DISCOVERY_QUOTA_EXHAUSTED", "DISCOVERY_CREDIT_EXHAUSTED"):
                        row["upstream_status"] = "QUOTA_EXHAUSTED"
                    raise
                finally:
                    row["seconds"] = round(ledger.clock() - started, 4)
                    _record_query(ledger, plan, call, row)
            status = "COMPLETE"
        except (FetchError, PilotError) as exc:
            reason = _error(exc)
            if reason in ("DISCOVERY_PROVIDER_RESTRICTED", "DISCOVERY_REDIRECT_BLOCKED"):
                with ledger._write() as conn:
                    ledger._stop(conn, bound, "PILOT_REMOTE_RESTRICTION")
        finally:
            with ledger._write() as conn:
                totals = ledger._totals(conn, bound)
                conn.execute("""UPDATE backlink_discovery_batches SET status=?,reason=?,raw_results=?,requests=?,
                               accounted_bytes=? WHERE id=?""",
                             (status, reason, raw_count, totals["requests"], totals["bytes"], plan.id))
                ledger._audit(conn, bound, "DISCOVERY_FINISH", status, {"reason": reason, "raw": raw_count})
        return {"status": status, "reason": reason, "raw_results": raw_count}


def discovery_snapshot(workspace, batch_id="", *, offset=0, limit=50):
    if type(offset) is not int or offset < 0 or type(limit) is not int or not 1 <= limit <= 200:
        raise ValueError("INVALID_DISCOVERY_PAGE")
    with LocalBacklinkDatabase.read_existing(workspace) as (conn, _):
        tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if "backlink_discovery_batches" not in tables:
            return {"history": [], "count": 0, "domains": 0, "rows": [], "verified": []}
        history = [dict(row) for row in conn.execute(
            "SELECT * FROM backlink_discovery_batches ORDER BY started DESC,id LIMIT 100")]
        for item in history:
            requests, charged = conn.execute("""SELECT COUNT(*),COALESCE(SUM(charge),0) FROM backlink_pilot_requests
                                              WHERE pilot_id=?""", (item["id"],)).fetchone()
            item.update(requests=requests, accounted_bytes=charged)
        verified = [json.loads(row[0]) for row in conn.execute(
            "SELECT evidence_json FROM backlink_verified_sources ORDER BY rowid DESC LIMIT 100")]
        verified = [row for row in verified if safe_source_url(row["source_url"])
                    and safe_source_url(row["target_url"])]
        for row in verified:
            row["anchor"] = [evidence_text(anchor) for anchor in row["anchor"]]
        total = conn.execute("""SELECT COUNT(*),COUNT(DISTINCT NULLIF(domain,'')) FROM backlink_discovery_candidates
                              WHERE batch_id=?""", (batch_id,)).fetchone()
        rows = []
        for entry in conn.execute("""SELECT candidate_key,evidence_json FROM backlink_discovery_candidates
                                    WHERE batch_id=? ORDER BY candidate_key LIMIT ? OFFSET ?""",
                                  (batch_id, limit, offset)):
            record = json.loads(entry["evidence_json"])
            record["provenance"] = [dict(row) for row in conn.execute(
                """SELECT query,page,cached_from FROM backlink_discovery_occurrences
                   WHERE batch_id=? AND candidate_key=? ORDER BY page,query""", (batch_id, entry["candidate_key"]))]
            rows.append(record)
        return {"history": history, "count": total[0], "domains": total[1], "rows": rows, "verified": verified}


def campaign_worklist(workspace, target, *, label="LIVE"):
    campaign = htd_target(target)
    if label not in {"LIVE", "MOCK"} or not (workspace / "data/backlink_local/backlinks.sqlite3").is_file():
        return []
    with LocalBacklinkDatabase.read_existing(workspace) as (conn, _):
        if not conn.execute("SELECT 1 FROM sqlite_master WHERE name='backlink_discovery_candidates'").fetchone():
            return []
        rows = conn.execute("""WITH candidates AS (
            SELECT c.candidate_key,c.evidence_json,b.id,b.provider,b.started,
                   CAST(json_extract(c.evidence_json,'$.score') AS INTEGER) AS score,
                   ROW_NUMBER() OVER (PARTITION BY c.candidate_key ORDER BY b.started DESC,b.id) AS rank_in_url,
                   COUNT(*) OVER (PARTITION BY c.candidate_key) AS batches
            FROM backlink_discovery_candidates c JOIN backlink_discovery_batches b ON b.id=c.batch_id
            WHERE b.campaign=? AND b.label=?)
            SELECT evidence_json,id,provider,batches FROM candidates WHERE rank_in_url=1
            ORDER BY score DESC,candidate_key LIMIT 200""", (campaign, label))
        worklist = []
        for row in rows:
            item = json.loads(row["evidence_json"])
            url = item.get("source_url")
            if not url or not safe_source_url(url) or is_htd_host(hostname(url)):
                continue
            worklist.append({"source_url": url, "domain": hostname(url), "score": item.get("score"),
                             "title": evidence_text(item.get("title")), "provider": row["provider"],
                             "label": label, "latest_batch": row["id"], "batch_count": row["batches"]})
        return worklist


def discovery_csv(rows):
    return safe_csv(rows, ("label", "provider", "classification", "campaign", "source_url", "domain", "title",
                           "context", "observed_at", "source_endpoint", "query", "page", "score", "risk",
                           "provenance", "evidence_url", "attribution", "target_url", "anchor", "rel", "body_sha256",
                           "last_verified_date"))


_LEGACY_STAGE_A_ID = "htd-searxng-discovery-01"
_LEGACY_RECEIPT_SHA = "6dd7dc08052bf3aef5fb18a7e74827d9c90b9c675075762a3c75ba052e030a33"
_QUERY_COLUMNS = ("query", "page", "provider", "status", "http_status", "upstream_status", "error_code", "raw",
                  "accepted", "rejected", "seconds", "response_bytes", "credits", "accounted_credits", "cache",
                  "attempted_at")


def _legacy_receipt(workspace, scope):
    if scope.id != _LEGACY_STAGE_A_ID:
        return {}
    path = workspace / "operator-evidence" / scope.id / "live-receipt.json"
    if not path.is_file():
        return {}
    from contextlib import ExitStack
    from core.backlink_win32 import pin

    try:
        with ExitStack() as pins:
            for folder in reversed(path.parents):
                pins.enter_context(pin(folder, directory=True))
            _, identity = pins.enter_context(pin(path, deny_write=True))
            meta = path.stat()
            if (meta.st_dev, meta.st_ino) != identity or meta.st_size > 512_000:
                return {}
            data = path.read_bytes()
    except OSError:
        return {}
    if sha256(data).hexdigest() != _LEGACY_RECEIPT_SHA:
        return {}
    return json.loads(data)


def discovery_query_history(workspace, scope):
    """Read query events from the isolated database and the attested legacy receipt."""
    calls = scope.calls()
    legacy = _legacy_receipt(workspace, scope)
    with LocalBacklinkDatabase.read_existing(workspace) as (conn, _):
        tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        events = dict(conn.execute(
            "SELECT call_id,details_json FROM backlink_discovery_query_events WHERE pilot_id=?", (scope.id,)
        )) if "backlink_discovery_query_events" in tables else {}
        quota = {row["call_id"]: dict(row) for row in conn.execute(
            "SELECT call_id,credits,reserved_at FROM backlink_discovery_quota WHERE pilot_id=?", (scope.id,)
        )} if "backlink_discovery_quota" in tables else {}
        attempts = {row["url_hash"]: dict(row) for row in conn.execute(
            "SELECT url_hash,status,charge,sent_tick FROM backlink_pilot_requests WHERE pilot_id=?", (scope.id,))}
        approved = conn.execute("SELECT approval_hash FROM backlink_pilots WHERE id=?", (scope.id,)).fetchone()
        started = conn.execute("""SELECT created_at FROM audit_logs WHERE entity_id=? AND action_type='DISCOVERY_START'
                                  ORDER BY id LIMIT 1""", (scope.id,)).fetchone()
    rows = []
    for call in calls:
        row = _initial_query(scope, call)
        attempt = attempts.get(sha256(scope.url_key(call).encode()).hexdigest())
        if call.id in events:
            row.update(json.loads(events[call.id]))
        elif attempt:
            row.update(status="ATTEMPTED", http_status=attempt["status"], response_bytes=attempt["charge"], cache="MISS")
            item = legacy.get("observations", {}).get(call.id, {})
            if (approved and legacy.get("approval_hash") == approved[0] and item.get("http") == attempt["status"]
                    and item.get("wire_bytes") == attempt["charge"] and attempt["sent_tick"] is not None):
                issue = next((error["reason"] for error in item.get("upstream_errors", [])
                              if error.get("reason") in ("CAPTCHA", "RATE_LIMIT", "TIMEOUT")), "")
                row.update(status="FAILED", upstream_status=issue or "UPSTREAM_UNAVAILABLE",
                           error_code=item.get("normalization_error") or legacy["result"]["reason"],
                           raw=item["raw"], accepted=0, rejected=item["raw"], seconds=item["transport_seconds"],
                           attempted_at=started[0] if started else None)
        if reservation := quota.get(call.id):
            row["accounted_credits"] = reservation["credits"]
            if row["attempted_at"] is None:
                row["attempted_at"] = reservation["reserved_at"]
        rows.append({key: row[key] for key in _QUERY_COLUMNS})
    return rows


def discovery_provider_state(workspace, provider):
    if not (workspace / "data/backlink_local/backlinks.sqlite3").is_file():
        return None
    with LocalBacklinkDatabase.read_existing(workspace) as (conn, _):
        tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        now = datetime.now(UTC)
        if "backlink_discovery_breaker" in tables:
            row = conn.execute("SELECT state,until FROM backlink_discovery_breaker WHERE provider=?", (provider,)).fetchone()
            if row and row["until"] > now.timestamp():
                return row["state"]
        if "backlink_discovery_cooldown" in tables:
            row = conn.execute("SELECT next_at FROM backlink_discovery_cooldown WHERE provider=?", (provider,)).fetchone()
            if row and row[0] > now.timestamp():
                return "COOLDOWN"
        if "backlink_discovery_quota" in tables:
            day = now.date().isoformat()
            counts = conn.execute("""SELECT sum(CASE WHEN day=? THEN 1 ELSE 0 END),count(*)
                                     FROM backlink_discovery_quota WHERE provider=? AND substr(day,1,7)=?""",
                                  (day, provider, day[:7])).fetchone()
            daily, monthly = _PROVIDER_QUOTAS[provider]
            if (counts[0] or 0) >= daily or counts[1] >= monthly:
                return "QUOTA_EXHAUSTED"
    return None


@lru_cache(maxsize=1)
def _psl():
    import ctypes
    import os

    library = Path(r"C:\Program Files\Git\mingw64\bin\libpsl-5.dll")
    if os.name != "nt" or not library.is_file():
        return None
    try:
        with os.add_dll_directory(str(library.parent)):
            lib = ctypes.CDLL(str(library))
    except OSError:
        return None
    lib.psl_builtin.restype = ctypes.c_void_p
    lib.psl_registrable_domain.argtypes = [ctypes.c_void_p, ctypes.c_char_p]
    lib.psl_registrable_domain.restype = ctypes.c_char_p
    return lib


def discovery_domains(rows):
    lib = _psl()
    groups = {}
    for row in rows:
        host = row.get("domain")
        if not host:
            continue
        suffix = lib.psl_registrable_domain(lib.psl_builtin(), host.encode("ascii")) if lib else None
        domain = suffix.decode("ascii") if suffix else ""
        key = domain or host
        item = groups.setdefault(key, {"domain": domain, "hostnames": set(), "candidate_urls": 0,
                                       "analysis": "PUBLIC_SUFFIX_LIST" if domain else "HOSTNAME_ONLY"})
        item["hostnames"].add(host)
        item["candidate_urls"] += 1
    return [{**groups[key], "hostnames": sorted(groups[key]["hostnames"])} for key in sorted(groups)]


def discovery_exports(snapshot, scope, queries):
    batch = [row for row in snapshot["history"] if row["id"] == scope.id]
    errors = [row for row in queries if row["error_code"] or row["upstream_status"] in _BREAKER_SECONDS]
    domains = discovery_domains(snapshot["rows"])
    budget = [{"pilot_id": scope.id, "requests": batch[0]["requests"] if batch else 0,
               "max_requests": scope.limits.requests, "accounted_bytes": batch[0]["accounted_bytes"] if batch else 0,
               "max_bytes": scope.limits.total_bytes, "accounted_credits": sum(row["accounted_credits"] for row in queries),
               "reported_credits": sum(row["credits"] for row in queries if row["credits"] is not None),
               "credit_reports": sum(row["credits"] is not None and row["cache"] != "HIT" for row in queries),
               "max_credits": scope.credit_limit}]
    return {"summary": safe_csv(batch, ("id", "label", "provider", "status", "reason", "raw_results",
                                        "requests", "accounted_bytes")),
            "queries": safe_csv(queries, _QUERY_COLUMNS),
            "candidates": discovery_csv(snapshot["rows"]),
            "domains": safe_csv(domains, ("domain", "hostnames", "candidate_urls", "analysis")),
            "errors": safe_csv(errors, ("query", "provider", "http_status", "upstream_status", "error_code", "attempted_at")),
            "budget": safe_csv(budget, tuple(budget[0]))}


def source_plan(name, pairs, expires, mode="LIVE"):
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,26}", name) or not 1 <= len(pairs) <= 10:
        raise ValueError("INVALID_VERIFICATION_BATCH")
    normalized = tuple(sorted({(pilot_url(source), htd_target(target)) for source, target in pairs}))
    if (any(is_htd_host(hostname(source)) for source, _ in normalized) or len(normalized) != len(pairs)):
        raise ValueError("VERIFICATION_REQUIRES_EXTERNAL_SOURCE")
    if any(not safe_source_url(url) for pair in normalized for url in pair):
        raise ValueError("UNSAFE_VERIFICATION_URL")
    scope = {"pairs": normalized, "expires": expires, "mode": mode, "stage": "BACKLINK_VERIFICATION"}
    plan = PilotPlan(f"verify-{name}-{fingerprint(scope)[:24]}", tuple(sorted({src for src, _ in normalized})),
                     expires, mode, PilotLimits(30, 1, 1_000_000, 10_000_000, 300))
    return plan, normalized


def source_matches(body, final_url, pairs):
    if is_htd_host(hostname(final_url)):
        return []
    links, usable = extract_external_links(body, final_url)
    if not usable:
        return []
    matches = []
    for source, target in pairs:
        if source != final_url:
            continue
        retained = [{**link, "anchor": evidence_text(link["anchor"])} for link in links if link["target"] == target]
        if retained:
            matches.append((target, retained))
    return matches


SOURCE_COLUMNS = ("label", "pilot_id", "classification", "source_url", "target_url", "http_status",
                  "final_url", "title", "h1", "canonical", "meta_robots", "x_robots_tag", "automotive_relevance",
                  "links", "risk_signals", "reason", "checked_at", "sha256")


def source_observations(workspace, *, pilot_id="", target=""):
    if not (workspace / "data/backlink_local/backlinks.sqlite3").is_file():
        return []
    with LocalBacklinkDatabase.read_existing(workspace) as (conn, _):
        if not conn.execute("SELECT 1 FROM sqlite_master WHERE name='backlink_source_observations'").fetchone():
            return []
        normalized = htd_target(target) if target else ""
        rows = conn.execute("""SELECT evidence_json FROM backlink_source_observations
            WHERE (?='' OR pilot_id=?) AND (?='' OR target_url=?)
            ORDER BY checked_at DESC,pilot_id,source_url LIMIT 200""", (pilot_id, pilot_id, normalized, normalized))
        return [json.loads(row[0]) for row in rows]


def source_monitoring(workspace, target):
    rows = source_observations(workspace, target=target)
    seen = set()
    for row in reversed(rows):
        key = (row["source_url"], row["target_url"])
        if row["classification"] == "VERIFIED_BACKLINK":
            status = "VERIFIED" if key in seen else "NEW"
            seen.add(key)
        elif (key in seen and row["reason"] == "EXACT_TARGET_LINK_NOT_OBSERVED"
              and "LINK_LIST_TRUNCATED" not in row.get("risk_signals", ())):
            status = "LOST"
        else:
            status = "BLOCKED" if row["classification"] == "BLOCKED" else "UNVERIFIED"
        row.update(monitoring_status=status, next_check="APPROVAL_REQUIRED")
    return rows


def _source_observation(pilot_id, source, target, checked, *, result=None, error=""):
    row = {"label": "LIVE", "pilot_id": pilot_id, "source_url": source, "target_url": target,
           "checked_at": checked, "classification": "UNVERIFIED", "reason": error, "links": []}
    if not result:
        if error in {"ROBOTS_DENIED", "UNSAFE_ADDRESS", "UNSAFE_HOST", "INVALID_REDIRECT",
                     "PILOT_URL_NOT_APPROVED", "PILOT_REMOTE_RESTRICTION"}:
            row["classification"] = "BLOCKED"
        return row, []
    page = collect_page(source, result)
    row.update({key: page[key] for key in ("http_status", "final_url", "title", "h1", "canonical",
                                          "meta_robots", "x_robots_tag", "sha256") if key in page})
    for key in ("title", "x_robots_tag"):
        if key in row:
            row[key] = evidence_text(row[key])
    if "h1" in row:
        row["h1"] = [evidence_text(heading) for heading in row["h1"]]
        row["meta_robots"] = [dict(item, content=evidence_text(item["content"])) for item in row["meta_robots"]]
    if row.get("canonical") and not safe_source_url(row["canonical"]):
        row["canonical"] = None
    if result.final_url != source or page["html_status"] != "COLLECTED":
        row["reason"] = "SOURCE_REDIRECTED" if result.final_url != source else "HTML_NOT_COLLECTED"
        if result.response.status in {401, 403, 429}:
            row["classification"] = "BLOCKED"
        return row, []

    matches = [link for _, links in source_matches(result.response.body, result.final_url, ((source, target),))
               for link in links]
    if re.search(r"\b(?:404|page not found|service unavailable|temporarily unavailable|khong tim thay trang)\b",
                 remove_vietnamese_accents(row["title"].casefold())):
        row["reason"] = "UNUSABLE_HTML"
        return row, []
    row["links"] = [dict(link, anchor=evidence_text(link["anchor"])) for link in page["links"]
                    if safe_source_url(link["target"]) and is_htd_host(hostname(link["target"]))][:50]
    headings = " ".join([page["title"], *page["h1"]])
    relevance = automotive_signal(hostname(source), headings)
    row["automotive_relevance"] = relevance
    signals = []
    if page["canonical"] and page["canonical"] != source:
        signals.append("CANONICAL_OTHER")
    directives = " ".join([page["x_robots_tag"], *(item["content"] for item in page["meta_robots"])])
    if re.search(r"\b(?:noindex|none)\b", directives.casefold()):
        signals.append("NOINDEX_SIGNAL")
    if page["links_truncated"]:
        signals.append("LINK_LIST_TRUNCATED")
    row["risk_signals"] = signals
    row["reason"] = "EXACT_TARGET_LINK_OBSERVED" if matches else "EXACT_TARGET_LINK_NOT_OBSERVED"
    if matches:
        row["classification"] = "VERIFIED_BACKLINK"
    elif relevance:
        distinct = remove_vietnamese_accents(headings.casefold())
        partnership = re.search(r"\b(?:hop tac|doi tac|partnership|cong tac vien)\b", distinct)
        row["classification"] = "BUSINESS_OPPORTUNITY" if partnership else "POTENTIAL_LINK_SOURCE"
    return row, matches


def verify_sources(ledger, name, pairs, expires):
    plan, pairs = source_plan(name, pairs, expires)
    with ledger._write() as conn:
        ledger._active(conn, plan)
        install_discovery_schema(conn)
    fetcher = SafeHTTPFetcher.for_pilot(ledger, plan)
    outcomes = []
    for source in plan.urls:
        requested = [target for src, target in pairs if src == source]
        with ledger.db.connect(write=False) as conn:
            ledger._active(conn, plan)
            existing = {r[0] for r in conn.execute(
                "SELECT target_url FROM backlink_source_observations WHERE pilot_id=? AND source_url=?",
                (plan.id, source))}
        if all(target in existing for target in requested):
            continue
        failure = ""
        terminal = False
        try:
            result = fetcher.fetch(source)
        except FetchError as exc:
            result, failure = None, _error(exc)
        except PermissionError as exc:
            failure = _error(exc)
            if failure not in {"PILOT_REMOTE_RESTRICTION", "PILOT_URL_NOT_APPROVED"}:
                raise
            result, terminal = None, True

        checked = datetime.fromtimestamp(ledger.wall(), UTC).isoformat()
        observations = [(target, _source_observation(plan.id, source, target, checked, result=result, error=failure))
                        for target in requested]
        with ledger._write() as conn:
            if terminal:
                # Persist the terminal refusal under the original grant, including a grant
                # stopped by the fetcher. This branch cannot dispatch or resume the pilot.
                ledger._binding(conn, plan)
            else:
                ledger._active(conn, plan)
            for target, (row, matches) in observations:
                conn.execute("INSERT OR IGNORE INTO backlink_source_observations VALUES (?,?,?,?,?)",
                             (plan.id, source, target, checked, stable_json(row)))
                ledger._audit(conn, plan, "SOURCE_OBSERVATION", row["classification"],
                              {"source_url": source, "target_url": target, "reason": row["reason"]})
                if matches:
                    evidence = {
                        "label": "LIVE", "provider": "SOURCE_HTTP", "classification": "VERIFIED_BACKLINK",
                        "source_url": source, "final_url": result.final_url, "target_url": target,
                        "http_status": 200, "anchor": [link["anchor"] for link in matches],
                        "rel": [link["rel"] for link in matches], "body_sha256": row["sha256"],
                        "last_verified_date": ledger.wall(),
                    }
                    conn.execute("INSERT OR IGNORE INTO backlink_verified_sources VALUES (?,?,?,?)",
                                 (plan.id, source, target, stable_json(evidence)))
                    ledger._audit(conn, plan, "VERIFICATION_MATCH", "SUCCESS", {"source_url": source, "target": target})
                    outcomes.append(evidence)
        if terminal:
            break
    return outcomes
