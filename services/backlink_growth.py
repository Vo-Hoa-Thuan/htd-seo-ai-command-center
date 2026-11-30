"""Scoped descriptive analytics over Backlink records and offline metric snapshots."""
import json
from collections import Counter
from datetime import date, datetime, timedelta
from urllib.parse import urlsplit

from connectors.ga4 import GA4Connector
from core.approvals import content_binding_hash
from core.backlink_urls import normalize_external_url
from services.backlink_campaign_queue import LOCAL_TZ, CampaignQueue
from services.backlink_editorial import _text
from services.backlink_evidence import hostname, htd_target, rel_tokens
from services.backlink_intelligence import anchor_type
from services.incremental_sync import gsc_pages
from services.keyword_intelligence import KeywordIntelligence

MISSING = "NOT_AVAILABLE"
LABELS = {"FIXTURE", "MOCK", "IMPORTED"}
MAX_REPORT_VALUE = (1 << 53) - 1


def _window(start, end):
    first, last = date.fromisoformat(start), date.fromisoformat(end)
    if not 0 <= (last - first).days < 180:
        raise ValueError("INVALID_REPORT_WINDOW")
    return first, last


def _days(first, last):
    return [(first + timedelta(days=i)).isoformat() for i in range((last - first).days + 1)]


def _gsc_rows(report, target, days):
    if not isinstance(report, dict) or report.get("complete") is not True or not isinstance(report.get("rows"), list):
        raise ValueError("GSC_COMPLETE_SNAPSHOT_REQUIRED")
    if len(report["rows"]) > 5000 or report.get("error"):
        raise ValueError("GSC_REPORT_LIMIT")
    rows, seen = [], set()
    for raw in report["rows"]:
        keys = raw.get("keys", []) if isinstance(raw, dict) else []
        if (not isinstance(keys, list) or len(keys) != 3 or not all(isinstance(v, str) for v in keys)
                or keys[0] not in days or not keys[1].strip() or len(keys[1]) > 160):
            raise ValueError("GSC_INVALID_DAILY_ROW")
        day, query, page = keys
        # Disallow URL or credential text in a dimension intended to be search keywords.
        if (_text(query, 160) != query or "://" in query or any(ord(c) < 32 for c in query)
                or any(char in query for char in ("@", "=", "&", "?"))):
            raise ValueError("GSC_UNSAFE_QUERY_DIMENSION")
        page = htd_target(page)
        clicks, impressions, position = (raw.get(k) for k in ("clicks", "impressions", "position"))
        if (type(clicks) is not int or type(impressions) is not int
                or not 0 <= clicks <= impressions <= MAX_REPORT_VALUE
                or type(position) not in {int, float}
                or not (1 if impressions else 0) <= position <= MAX_REPORT_VALUE):
            raise ValueError("GSC_INVALID_METRIC")
        identity = day, query, page
        if identity in seen:
            raise ValueError("GSC_DUPLICATE_DAILY_ROW")
        seen.add(identity)
        if page == target:
            rows.append({"day": day, "query": query, "page_url": page, "clicks": clicks,
                         "impressions": impressions, "average_position": position})
    return rows


def _ga4_rows(report, target, start, end):
    if (not isinstance(report, dict) or not isinstance(report.get("rows", []), list)
            or len(report.get("rows", [])) > 5000):
        raise ValueError("GA4_REPORT_LIMIT")
    for field in ("dimensionHeaders", "metricHeaders"):
        headers = report.get(field, [])
        if (not isinstance(headers, list) or any(not isinstance(h, dict) or not isinstance(h.get("name"), str)
                                                for h in headers)):
            raise ValueError("GA4_INVALID_REPORT_SHAPE")
        if len(headers) != len({header["name"] for header in headers}):
            raise ValueError("GA4_INVALID_REPORT_SHAPE")
    try:
        parsed = GA4Connector.parse_distribution_report(report, start, end)["rows"]
    except (AttributeError, KeyError, TypeError, OverflowError):
        raise ValueError("GA4_INVALID_REPORT_SHAPE") from None
    target_parts = urlsplit(target)
    rows = []
    for raw in parsed:
        if not 0 <= raw["engaged_sessions"] <= raw["sessions"] <= MAX_REPORT_VALUE:
            raise ValueError("GA4_INVALID_METRIC")
        path = raw["landing_page"]
        if path == "(not set)":
            continue
        if not path.startswith("/") or path.startswith("//"):
            raise ValueError("GA4_INVALID_LANDING")
        url = normalize_external_url(f"{target_parts.scheme}://{target_parts.netloc}{path}")
        if urlsplit(url).path != target_parts.path:
            continue
        channel = raw["channel_group"].casefold()
        if channel not in {"organic search", "referral"}:
            continue
        rows.append({"day": raw["date"], "landing_page": target, "channel": channel, "sessions": raw["sessions"]})
    return rows


def _aggregate(source, rows, target, keyword):
    if source == "GSC":
        pages = gsc_pages(rows)
        page = pages[0] if pages else {"clicks": 0, "impressions": 0}
        count = page["impressions"]
        keywords = list(KeywordIntelligence._aggregate(rows).values())
        ranked = sorted(keywords, key=lambda r: (-r["impressions"], r["keyword"]))
        from services.content_matcher import ContentMatcherService
        key = ContentMatcherService.normalize_keyword(keyword)
        return {
            "landing_page": target, "impressions": count, "clicks": page["clicks"],
            "ctr": page["ctr"] if count else MISSING, "average_position": page["avg_pos"] if count else MISSING,
            "keyword_performance": [{"keyword": r["keyword"], "clicks": r["clicks"], "impressions": r["impressions"],
                                     "ctr": r["ctr"], "average_position": r["position"]} for r in ranked[:30]],
            "campaign_keyword": next(({"keyword": r["keyword"], "clicks": r["clicks"],
                                       "impressions": r["impressions"], "ctr": r["ctr"],
                                       "average_position": r["position"]} for r in ranked
                                      if ContentMatcherService.normalize_keyword(r["keyword"]) == key), MISSING),
        }
    channels = Counter()
    for row in rows:
        channels[row["channel"]] += row["sessions"]
    return {"landing_page": target, "organic_sessions": channels["organic search"], "referral_sessions": channels["referral"]}


class CampaignAnalytics:
    def __init__(self, engine):
        self.engine, self.db = engine, engine.db
        self.queue = CampaignQueue(engine)

    def import_snapshot(self, campaign, source, start, end, report, *, label, authorized=False):
        scope = self.queue.get(campaign)
        first, last = _window(start, end)
        start, end = first.isoformat(), last.isoformat()
        if source not in {"GSC", "GA4"} or label not in LABELS or (label == "IMPORTED" and authorized is not True):
            raise PermissionError("AUTHORIZED_LOCAL_SNAPSHOT_REQUIRED")
        if last >= self.engine.now().astimezone(LOCAL_TZ).date():
            raise ValueError("USE_COMPLETED_DAYS")
        days = _days(first, last)
        url = scope["target_url"]
        rows = _gsc_rows(report, url, days) if source == "GSC" else _ga4_rows(report, url, start, end)
        payload = {"days": days, "rows": rows}
        identity = content_binding_hash([campaign, source, label, start, end, payload])
        self.db.execute("INSERT OR IGNORE INTO backlink_campaign_growth VALUES(?,?,?,?,?,?,?)",
                        (identity, campaign, source, label, start, end, json.dumps(payload, ensure_ascii=False)))
        return identity

    def snapshots(self, campaign):
        return self.db.fetch_all("""SELECT id,source,label,start,end FROM backlink_campaign_growth
                                 WHERE campaign_id=? ORDER BY rowid DESC LIMIT 100""", (campaign,))

    def compare(self, before_id, after_id):
        before, after = (self.db.fetch_one("SELECT * FROM backlink_campaign_growth WHERE id=?", (identity,))
                         for identity in (before_id, after_id))
        if not before or not after:
            raise ValueError("UNKNOWN_GROWTH_SNAPSHOT")
        scope_keys = ("campaign_id", "source", "label")
        if any(before[k] != after[k] for k in scope_keys):
            raise ValueError("GROWTH_SCOPE_MISMATCH")
        a0, a1 = _window(before["start"], before["end"])
        b0, b1 = _window(after["start"], after["end"])
        if (a1 - a0) != (b1 - b0) or a1 >= b0:
            raise ValueError("GROWTH_PERIODS_NOT_ALIGNED")
        scope = self.queue.get(before["campaign_id"])
        target, key, source = scope["target_url"], scope["keyword"], before["source"]
        x, y = (_aggregate(source, json.loads(row["payload"])["rows"], target, key) for row in (before, after))
        return {"source": source, "label": before["label"], "before": x, "after": y, "causal_claim": False,
                "delta": {k: y[k] - v for k, v in x.items() if type(v) in {int, float} and type(y[k]) in {int, float}}}

    def trends(self, campaign, *, label="IMPORTED"):
        if label not in LABELS:
            raise ValueError("INVALID_GROWTH_LABEL")
        scope = self.queue.get(campaign)
        end = self.engine.now().astimezone(LOCAL_TZ).date() - timedelta(days=1)
        start = end - timedelta(days=89)
        # Daily replacement by the newest complete snapshot for that source and label.
        rows = self.db.fetch_all("""SELECT source,payload FROM backlink_campaign_growth
                                 WHERE campaign_id=? AND label=? AND start<=? AND end>=? ORDER BY rowid DESC LIMIT 250""",
                                 (campaign, label, end.isoformat(), start.isoformat()))
        days = {"GSC": {}, "GA4": {}}
        for row in rows:
            source, payload = row["source"], json.loads(row["payload"])
            grouped = {day: [] for day in payload["days"]}
            for item in payload["rows"]:
                grouped[item["day"]].append(item)
            for day, values in grouped.items():
                days[source].setdefault(day, values)
        return {"label": label, "causal_claim": False, "windows": {
            str(n): {source: _aggregate(source, [r for day in keys for r in data[day]], scope["target_url"], scope["keyword"])
                     if all(day in data for day in keys) else MISSING for source, data in days.items()}
            for n in (7, 28, 90) for keys in (_days(end - timedelta(days=n - 1), end),)
        }}

    def _approval_and_publisher(self, campaign):
        rows = self.db.fetch_all("""SELECT DISTINCT json_extract(result,'$.draft_id') AS id FROM backlink_campaign_jobs
                                 WHERE campaign_id=? AND stage='PROPOSAL' AND state='SUCCEEDED'""", (campaign,))
        drafts = [row["id"] for row in rows if row["id"]]
        if not drafts:
            return MISSING, MISSING
        values = ",".join("?" for _ in drafts)
        pending = self.db.fetch_one(f"""SELECT COUNT(*) AS n FROM backlink_editorial_drafts d WHERE d.id IN ({values})
             AND NOT EXISTS (SELECT 1 FROM backlink_publish_approvals a WHERE a.draft_id=d.id AND a.revoked=0
             AND a.revision=d.revision AND a.fingerprint=d.fingerprint AND a.expires>?)""",
                                    (*drafts, int(self.engine.now().timestamp())))["n"]
        outcomes = self.db.fetch_all(f"""SELECT j.state FROM backlink_publish_jobs j
                                      JOIN backlink_publish_approvals a ON a.id=j.approval_id
                                      WHERE a.action='PUBLISH' AND j.draft_id IN ({values}) AND j.state!='QUEUED'""", tuple(drafts))
        counts = Counter(row["state"] for row in outcomes)
        final = counts["PUBLISHED"] + counts["REJECTED"]
        return pending, {"label": "MOCK", "counts": dict(counts), "success_rate": counts["PUBLISHED"] / final if final else MISSING} if counts else MISSING

    def report(self, campaign):
        scope = self.queue.get(campaign)
        target, key = scope["target_url"], scope["keyword"]
        observed = self.db.fetch_all("""SELECT b.source_url,b.target_url,b.hostname,r.label,b.anchor,b.rel
           FROM backlink_claims b JOIN backlink_runs r ON r.id=b.run_id
           WHERE r.keyword=? AND r.target=? AND r.kind='IMPORT' AND r.competitor=''
           AND b.target_url=? AND b.source_url!='' ORDER BY r.snapshot,r.rowid""", (key, target, target))
        cards = self.db.fetch_all("SELECT opportunity FROM backlink_campaign_links WHERE campaign_id=?", (campaign,))
        cards = [json.loads(row["opportunity"]) for row in cards]
        monitors = self.db.fetch_all("""SELECT m.* FROM backlink_campaign_monitors c
                                     JOIN backlink_monitors m ON m.id=c.monitor_id WHERE c.campaign_id=?""", (campaign,))
        latest = [json.loads(row["last_evidence_json"]) for row in monitors]
        checks = self.db.fetch_all("""SELECT e.status,e.evidence_json,e.checked_at FROM backlink_monitor_checks e
            JOIN backlink_campaign_monitors m ON m.monitor_id=e.monitor_id WHERE m.campaign_id=? AND e.checked_at>=?""",
                                   (campaign, (self.engine.now() - timedelta(days=28)).isoformat()))
        conclusive = {"PRESENT", "ABSENT"}
        states = Counter(row["status"] for row, item in zip(monitors, latest)
                         if item.get("label") == "MOCK" and item.get("result") in conclusive)
        measured = bool(states)
        known_events = [json.loads(row["evidence_json"]) for row in checks]
        approvals, publishing = self._approval_and_publisher(campaign)
        outreach = self.db.fetch_all("""SELECT DISTINCT p.id,p.status FROM backlink_outreach_partners p
                                    JOIN backlink_outreach_drafts o ON p.id=o.partner_id
                                    JOIN backlink_editorial_drafts d ON d.id=o.draft_id
                                    WHERE json_extract(d.payload,'$.target_url')=? AND json_extract(d.payload,'$.keyword')=?""", (target, key))
        unique = {(row["source_url"], row["target_url"]) for row in observed}
        latest_pairs = {(row["source_url"], row["target_url"]): row for row in observed}
        annotated = [row for row in latest_pairs.values() if row["rel"]]
        return {
            "label": "LOCAL", "campaign_id": campaign, "landing_page": target, "keyword": key,
            "observed_backlinks": len(unique) if observed else MISSING,
            "observed_by_label": {label: len({(r["source_url"], r["target_url"]) for r in observed if r["label"] == label})
                                  for label in sorted({r["label"] for r in observed})} if observed else MISSING,
            "referring_domains": len({hostname(row["source_url"]) for row in observed}) if observed else MISSING,
            "verification_label": "MOCK" if measured else MISSING,
            "verified_backlinks": states["VERIFIED"] + states["CHANGED"] if measured else MISSING,
            "new_backlinks_28d": sum(bool(row["first_seen"] and datetime.fromisoformat(row["first_seen"])
                                        >= self.engine.now() - timedelta(days=28)) for row in monitors) if measured else MISSING,
            "lost_backlinks": states["LOST"] if measured else MISSING,
            "changed_backlinks": states["CHANGED"] if measured else MISSING,
            "recovered_events_28d": sum(item.get("recovery") == "LINK_RETURNED" for item in known_events)
                                     if any(item.get("label") == "MOCK" for item in known_events) else MISSING,
            "anchors_observed": dict(Counter(anchor_type(row["anchor"], key) for row in latest_pairs.values())) if observed else MISSING,
            "destinations_observed": dict(Counter(pair[1] for pair in unique)) if observed else MISSING,
            "rel_observed": dict(Counter(token for row in annotated for token in rel_tokens(row["rel"])
                                         if token in {"nofollow", "sponsored", "ugc"})) if annotated else MISSING,
            "opportunity_quality": round(sum(row["score"] for row in cards) / len(cards), 1) if cards else MISSING,
            "risk_distribution": dict(Counter(row["risk"] for row in cards)) if cards else MISSING,
            "pending_approvals": approvals, "publishing": publishing,
            "outreach_status": dict(Counter(row["status"] for row in outreach)) if outreach else MISSING,
            "growth": self.trends(campaign), "cost": self.queue.usage(campaign), "causal_claim": False,
        }

    def alert(self, campaign, stage):
        if stage == "FAILED_NOTIFICATION":
            n = self.db.fetch_one("SELECT COUNT(*) AS n FROM backlink_campaign_jobs WHERE campaign_id=? AND state='FAILED'",
                                  (campaign,))["n"]
        elif stage == "APPROVAL_REMINDER":
            n, _ = self._approval_and_publisher(campaign)
        else:
            n = self.report(campaign)["lost_backlinks"]
        return {"label": "LOCAL", "count": n, "notification": "IN_APP_ONLY"}
