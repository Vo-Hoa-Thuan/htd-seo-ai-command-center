"""Read-only projection of local, explicitly managed Backlink pilot stores."""

import hashlib
import json
import math
import re
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlsplit

from core.backlink_pilot import PilotError, bound_approval_hash
from core.backlink_pilot_scope import PilotLimits, PilotPlan
from core.backlink_storage import LocalBacklinkDatabase
from core.config import _test_workspace
from services.backlink_evidence import (
    ANDROID,
    CAMERA,
    is_htd_host,
    rel_tokens,
    safe_csv,
)
from services.backlink_pilot_observations import (
    MAX_PILOT_LINK_ROWS,
    evidence_text,
    evidence_url,
)

FIRST_ID = "htd-backlink-readonly-v1-01"
RECOVERY_ID = "htd-backlink-readonly-v1-02"
_CAMPAIGNS = {CAMERA: "Camera hành trình ô tô (P1)", ANDROID: "Android Box ô tô (P2)"}
_ACTIONS = {"PILOT_START", "PILOT_APPROVED", "PILOT_HTTP_OBSERVATION", "PILOT_FINISH",
            "PILOT_STOPPED", "PILOT_ROBOTS_DECISION", "PILOT_REDIRECT"}
_STATUSES = {"AUTHORIZED", "SUCCESS", "FAILED", "STOPPED", "ALLOWED", "DENIED"}
_REASON = re.compile(r"(?:PILOT_|ROBOTS_|FETCH_|UNSAFE_|RESPONSE_|TLS_|DNS_|INVALID_|REDIRECT_|RATELIMIT_)[A-Z0-9_]{1,47}")
_FIRST_FINGERPRINT = "92b8101895459b228d85a5d561e82088f56abb8976562f300562097030aae07b"


def _profile_local():
    if _test_workspace is not None:
        return _test_workspace / "pilot-profile"
    return Path.home() / "AppData" / "Local"


def managed_pilot_workspace(pilot_id):
    if pilot_id == FIRST_ID:
        return _profile_local() / "Temp" / "htd-live-pilot-01-7fnslr86"
    if pilot_id == RECOVERY_ID:
        return _profile_local() / "HTDBacklink" / "pilots" / RECOVERY_ID
    raise PilotError("PILOT_UNKNOWN_STORE")


def available_pilots():
    return tuple(pilot_id for pilot_id in (FIRST_ID, RECOVERY_ID)
                 if (managed_pilot_workspace(pilot_id) / "data" / "backlink_local" / "backlinks.sqlite3").is_file())


def _reason(value):
    return value if isinstance(value, str) and _REASON.fullmatch(value) else None


def _timestamp(value):
    try:
        dt = datetime.fromisoformat(value) if isinstance(value, str) else datetime.fromtimestamp(value, UTC)
        return dt.astimezone(UTC).isoformat() if dt.tzinfo else None
    except (ValueError, OverflowError, TypeError, OSError):
        return None


def _seconds(value):
    if type(value) in (int, float) and 0 <= value <= 7200 and math.isfinite(value):
        return value
    return None


def _http(value):
    return value if type(value) is int and 100 <= value <= 599 else None


def _items(value, limit):
    return value[:limit] if isinstance(value, list) else []


def _audit_row(row, targets):
    action = row["action_type"]
    if action not in _ACTIONS:
        return None
    try:
        payload = json.loads(row["details_json"] or "{}")
    except (ValueError, TypeError, RecursionError):
        return None
    if not isinstance(payload, dict):
        return None
    status = row["status"] if row["status"] in _STATUSES else None
    event = {"event": action, "status": status, "timestamp": _timestamp(row["created_at"]),
             "url": payload.get("requested_url") if payload.get("requested_url") in targets else None,
             "final_url": payload.get("final_url") if payload.get("final_url") in targets else None,
             "reason": _reason(payload.get("reason")), "http_status": _http(payload.get("http_status")),
             "elapsed_seconds": _seconds(payload.get("elapsed_seconds"))}
    if action == "PILOT_HTTP_OBSERVATION":
        event["redirect_chain"] = [url for url in _items(payload.get("redirect_chain"), 3) if url in targets]
    return event, payload


def _page_evidence(event, payload, mode):
    collected = event["status"] == "SUCCESS" and event["http_status"] == 200 and (
        payload.get("html_status") == "COLLECTED" or (
            "html_status" not in payload and isinstance(payload.get("links"), list)
            and any(key in payload for key in ("title", "h1", "canonical"))
        ))
    evidence = {
        "label": mode, "requested_url": event["url"], "final_url": event["final_url"],
        "http_status": event["http_status"], "elapsed_seconds": event["elapsed_seconds"],
        "reason": event["reason"], "html_status": "COLLECTED" if collected else "NOT_COLLECTED",
        "redirect_chain": event["redirect_chain"],
    }
    if not collected:
        return evidence, []
    evidence.update(
        title=evidence_text(payload.get("title")),
        h1=[evidence_text(x) for x in _items(payload.get("h1"), 20) if isinstance(x, str)],
        canonical=evidence_url(payload.get("canonical")),
        meta_robots=[{"name": x["name"], "content": evidence_text(x.get("content"))}
                     for x in _items(payload.get("meta_robots"), 20)
                     if isinstance(x, dict) and x.get("name") in ("robots","googlebot","bingbot")],
        x_robots_tag=evidence_text(payload.get("x_robots_tag")),
        links_truncated=payload.get("links_truncated") is True,
    )
    links = []
    source = event["final_url"] or event["url"]
    source_host = urlsplit(source).hostname
    for item in _items(payload.get("links"), MAX_PILOT_LINK_ROWS):
        if not isinstance(item, dict) or not (target := evidence_url(item.get("target"))):
            continue
        count = item.get("count")
        host = urlsplit(target).hostname
        internal = is_htd_host(host) if is_htd_host(source_host) else host == source_host
        links.append({"label": mode, "source_url": source, "target": target,
                      "direction": "INTERNAL" if internal else ("OUTBOUND_FROM_HTD" if is_htd_host(source_host) else "OUTGOING"),
                      "anchor": evidence_text(item.get("anchor")),
                      "rel": rel_tokens(" ".join(x for x in _items(item.get("rel"), 30) if isinstance(x, str))),
                      "count": count if type(count) is int and 0 < count <= 2_000_000 else None})
    return evidence, links


def _attempts(conn, plan):
    has_metrics = conn.execute("""SELECT 1 FROM sqlite_master WHERE type='table'
                                AND name='backlink_pilot_request_evidence'""").fetchone()
    columns = ("e.reserved_bytes,e.send_completed,e.wire_bytes,e.decoded_bytes" if has_metrics
               else "NULL AS reserved_bytes,NULL AS send_completed,NULL AS wire_bytes,NULL AS decoded_bytes")
    join = "LEFT JOIN backlink_pilot_request_evidence e ON r.id=e.request_id" if has_metrics else ""
    urls = {hashlib.sha256(url.encode()).hexdigest(): url for url in (*plan.urls, *plan.robots)}
    attempts = []
    for row in conn.execute(f"""SELECT r.url_hash,r.host,r.charge,r.status,r.outcome,r.sent_tick,{columns}
                              FROM backlink_pilot_requests r {join} WHERE r.pilot_id=? ORDER BY r.rowid""",
                            (plan.id,)):
        url = urls.get(row["url_hash"])
        if url is None or urlsplit(url).hostname != row["host"]:
            raise PilotError("PILOT_LEDGER_SCOPE_MISMATCH")
        dispatched = row["sent_tick"] is not None
        status = _http(row["status"])
        confirmed = row["send_completed"] == 1 or (row["send_completed"] is None and status is not None)
        outcome = row["outcome"] if row["outcome"] in {"RESERVED", "FAILED", "COMPLETE"} else None
        measured = (max(row["wire_bytes"], row["decoded_bytes"]) if row["wire_bytes"] is not None
                    and row["decoded_bytes"] is not None else row["charge"] if outcome == "COMPLETE" else None)
        attempts.append({
            "label": plan.mode, "url": url, "http_status": status, "outcome": outcome,
            "dispatch_intent": dispatched, "http_confirmed": confirmed, "accounted_bytes": row["charge"],
            "original_reservation_bytes": row["reserved_bytes"], "measured_bytes": measured,
            "retained_reservation_bytes": row["charge"] if measured is None else 0,
            "rejected_before_dispatch": outcome == "FAILED" and not dispatched,
        })
    return attempts


def _budget(plan, attempts):
    charges = sum(r["accounted_bytes"] for r in attempts)
    known_reservations = [r["original_reservation_bytes"] for r in attempts]
    return {
        "label": plan.mode, "attempts": len(attempts), "dispatch_intents": sum(r["dispatch_intent"] for r in attempts),
        "actual_http_requests": sum(r["http_confirmed"] for r in attempts),
        "unconfirmed_dispatches": sum(r["dispatch_intent"] and not r["http_confirmed"] for r in attempts),
        "rejected_attempts": sum(r["rejected_before_dispatch"] for r in attempts),
        "reserved_bytes": sum(known_reservations) if all(n is not None for n in known_reservations) else None,
        "retained_reservation_bytes": sum(r["retained_reservation_bytes"] for r in attempts),
        "measured_bytes": sum(r["measured_bytes"] or 0 for r in attempts), "accounted_bytes": charges,
        "max_requests": plan.limits.requests, "max_bytes": plan.limits.total_bytes,
        "remaining_requests": plan.limits.requests - len(attempts), "remaining_bytes": plan.limits.total_bytes - charges,
    }


def read_pilot(pilot_id):
    workspace = managed_pilot_workspace(pilot_id)
    with LocalBacklinkDatabase.read_existing(workspace) as (conn, identity):
        record = conn.execute("SELECT * FROM backlink_pilots WHERE id=?", (pilot_id,)).fetchone()
        if record is None:
            return {"summary": {"pilot_id": pilot_id, "approval": "PILOT_APPROVAL_REQUIRED"}}
        binding = json.loads(record["binding"])
        if not isinstance(binding, dict):
            raise PilotError("PILOT_APPROVAL_MISMATCH")
        plan = PilotPlan(binding["id"], tuple(binding["urls"]), binding["expires"],
                         binding["mode"], PilotLimits(**binding["limits"]))
        nonce = conn.execute("SELECT nonce FROM backlink_pilot_store WHERE id=1").fetchone()
        digest = bound_approval_hash(plan, workspace.resolve(), identity, nonce["nonce"]) if nonce else None
        if (plan.id != pilot_id or record["binding"] != plan.serialized() or digest != record["approval_hash"]
                or (pilot_id == FIRST_ID and digest != _FIRST_FINGERPRINT)):
            raise PilotError("PILOT_APPROVAL_MISMATCH")
        attempts = _attempts(conn, plan)
        trace = list(conn.execute("""SELECT action_type,status,created_at,
             CASE WHEN length(details_json)<=10000000 THEN details_json END AS details_json
             FROM audit_logs WHERE entity_type='BACKLINK_PILOT' AND entity_id=? ORDER BY id LIMIT 300""", (pilot_id,)))

    audit, pages, links_by_url, latest, robot_decisions = [], {}, {}, {}, {}
    elapsed, stopped, result = None, None, None
    for row in trace:
        if not (projected := _audit_row(row, plan.urls)):
            continue
        event, payload = projected
        audit.append({"label": plan.mode, **event})
        if event["event"] == "PILOT_HTTP_OBSERVATION" and event["url"]:
            latest[event["url"]] = event
            pages[event["url"]], links_by_url[event["url"]] = _page_evidence(event, payload, plan.mode)
        elif event["event"] == "PILOT_ROBOTS_DECISION" and event["url"]:
            robot_decisions[event["url"]] = event["status"]
        elif event["event"] in {"PILOT_FINISH", "PILOT_STOPPED"} and event["timestamp"]:
            stopped = event["timestamp"]
            if event["event"] == "PILOT_FINISH":
                elapsed = event["elapsed_seconds"]
                result = payload.get("result") if payload.get("result") in ("PASS", "FAIL", "BLOCKED") else None
    if result is None:
        if any(event["status"] == "FAILED" for event in latest.values()):
            result = "FAIL"
        elif all(url in latest for url in plan.urls):
            result = "HTTP_COMPLETED"
        else:
            result = "STOPPED" if record["stopped"] else ("INCOMPLETE" if record["started_wall"] else "NOT_STARTED")
    targets = []
    for url in plan.urls:
        observed = latest.get(url, {})
        tried = any(attempt["url"] == url for attempt in attempts)
        targets.append({"label": plan.mode, "url": url, "campaign": _CAMPAIGNS.get(url),
                        "status": observed.get("status") or ("ATTEMPTED" if tried else "NOT_ATTEMPTED"),
                        "http_status": observed.get("http_status"), "reason": observed.get("reason"),
                        "robots_decision": robot_decisions.get(url) or "NOT_RECORDED",
                        "html_status": pages.get(url, {}).get("html_status", "NOT_COLLECTED")})
    summary = {"pilot_id": pilot_id, "label": plan.mode, "approval_hash": digest,
               "approval": _reason(record["stopped"]) or ("EXPIRED" if datetime.now(UTC).timestamp() >= plan.expires
                                                      else "APPROVED"),
               "expires_at": _timestamp(plan.expires), "started_at": _timestamp(record["started_wall"]),
               "stopped_at": stopped, "execution": result, "elapsed_seconds": elapsed,
               "target_urls": list(plan.urls), "robots_urls": list(plan.robots)}
    return {"summary": summary, "targets": targets, "attempts": attempts, "audit": audit,
            "pages": list(pages.values()), "links": [link for rows in links_by_url.values() for link in rows],
            "budget": _budget(plan, attempts)}


def pilot_csv(snapshot, section):
    if section in {"summary", "budget"}:
        rows = [snapshot[section]]
    elif section in {"targets", "attempts", "audit", "pages", "links"}:
        rows = snapshot[section]
    else:
        raise ValueError("PILOT_UNKNOWN_EXPORT")
    fields = tuple(dict.fromkeys(key for row in rows for key in row))
    return safe_csv(rows, fields)
