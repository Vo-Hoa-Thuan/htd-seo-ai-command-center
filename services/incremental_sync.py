"""Daily source-scoped data with atomic coverage and contiguous watermarks.

Legacy aggregate tables are preserved. New data is stored by day so lookback
replacement never adds overlapping aggregate windows or crosses data labels.
"""
from datetime import date, timedelta
import json
import hashlib
import math

from core.db import utc_now_iso
from core.normalization import get_rolling_date_range, normalize_url

LABELS = {"LIVE", "MOCK", "DEMO", "IMPORTED"}

# Expose only our own validation codes, never arbitrary exception/HTTP text.
VALIDATION_REASONS = {
    "Source label mismatch or missing complete daily response": "INCOMPLETE_DAILY_RESPONSE",
    "Invalid reporting range": "INVALID_REPORTING_RANGE",
    "Metric date outside fetched range": "METRIC_DATE_OUTSIDE_FETCHED_RANGE",
    "Missing GSC identity": "MISSING_GSC_IDENTITY",
    "Invalid GSC source URL binding": "INVALID_GSC_SOURCE_URL_BINDING",
    "Invalid organic landing identity": "INVALID_ORGANIC_LANDING_IDENTITY",
    "Invalid metric": "INVALID_METRIC",
    "Duplicate daily identity in API response": "DUPLICATE_DAILY_IDENTITY",
}


def gsc_scope(site_url):
    return json.dumps({"property": site_url, "search_type": "web", "dimensions": ["date", "query", "page"]}, sort_keys=True)


def active_gsc_label(db):
    from connectors.gsc import GSCConnector
    scope = gsc_scope(GSCConnector(db)._resolve_active_site_url())
    row = db.fetch_one("SELECT data_label FROM sync_watermarks WHERE source='GSC' AND scope=? ORDER BY CASE data_label WHEN 'LIVE' THEN 0 WHEN 'IMPORTED' THEN 1 WHEN 'DEMO' THEN 2 ELSE 3 END LIMIT 1", (scope,))
    return row["data_label"] if row else None


def ga4_scope(property_id):
    return json.dumps({"property": str(property_id), "channel": "Organic Search", "dimensions": ["date", "landingPagePlusQueryString"]}, sort_keys=True)


def active_gsc_rows(db, label, days=28):
    if label not in LABELS:
        return None
    from connectors.gsc import GSCConnector
    return IncrementalSync(db, "GSC", gsc_scope(GSCConnector(db)._resolve_active_site_url()), label).rows(days)


def gsc_pages(rows):
    pages = {}
    for row in rows:
        page = pages.setdefault(row["page_url"], {"page_url": row["page_url"], "clicks": 0, "impressions": 0, "position_sum": 0})
        page["clicks"] += row["clicks"]
        page["impressions"] += row["impressions"]
        page["position_sum"] += row.get("average_position", 0) * row["impressions"]
    for page in pages.values():
        page["ctr"] = page["clicks"] / page["impressions"] if page["impressions"] else 0
        page["avg_pos"] = page["position_sum"] / page["impressions"] if page["impressions"] else 0
    return list(pages.values())


def gsc_summary(db, label, days=28):
    rows = active_gsc_rows(db, label, days)
    if rows is None:
        return None
    pages = gsc_pages(rows)
    clicks = sum(p["clicks"] for p in pages)
    impressions = sum(p["impressions"] for p in pages)
    return {"total_clicks": clicks, "total_impr": impressions, "weighted_ctr": clicks / impressions if impressions else 0,
            "avg_pos": sum(p["position_sum"] for p in pages) / impressions if impressions else 0, "kw_count": len({r["query"] for r in rows})}


class IncrementalSync:
    def __init__(self, db, source, scope, data_label="LIVE"):
        if source not in {"GSC", "GA4"} or data_label not in LABELS or not scope:
            raise ValueError("Invalid sync source, scope or data label")
        self.db, self.source, self.scope, self.label = db, source, scope, data_label

    @property
    def key(self):
        return self.source, self.scope, self.label

    def watermark(self):
        return self.db.fetch_one("SELECT * FROM sync_watermarks WHERE source=? AND scope=? AND data_label=?", self.key)

    def plan(self, days=28, lookback=3, end_date=None):
        if not 1 <= days <= 366 or not 0 <= lookback <= 90:
            raise ValueError("Invalid sync horizon/lookback")
        end = date.fromisoformat(end_date or get_rolling_date_range(days=days)[1])
        watermark = self.watermark()
        if watermark:
            through = date.fromisoformat(watermark["through_date"])
            start = max(date.fromisoformat(watermark["range_start"]), through - timedelta(days=max(0, lookback-1))) if lookback else through + timedelta(days=1)
        else:
            start = end - timedelta(days=days-1)
        if start > end:
            return None
        return start.isoformat(), end.isoformat()

    def sync(self, fetch, days=28, lookback=3, end_date=None):
        plan = self.plan(days, lookback, end_date)
        if plan is None:
            return {"status": "SKIPPED", "reason": "NO_DAYS_DUE", "data_label": self.label, "rows_processed": 0}
        try:
            result = fetch(*plan)
            if result.get("status") != "SUCCESS":
                return {"status": "ERROR", "reason": result.get("message") or result.get("status"), "data_label": self.label, "rows_processed": 0}
            if result.get("data_label") != self.label or "rows" not in result:
                raise ValueError("Source label mismatch or missing complete daily response")
            return self.commit(*plan, result["rows"])
        except Exception as exc:
            reason = VALIDATION_REASONS.get(str(exc), type(exc).__name__) if isinstance(exc, ValueError) else type(exc).__name__
            return {"status": "ERROR", "reason": reason, "data_label": self.label, "rows_processed": 0}

    def commit(self, start, end, rows):
        first, last = date.fromisoformat(start), date.fromisoformat(end)
        if first > last or (last-first).days > 3660:
            raise ValueError("Invalid reporting range")
        prepared, seen = [], set()
        for value in rows:
            row = dict(value)
            day = date.fromisoformat(row["metric_date"])
            if not first <= day <= last:
                raise ValueError("Metric date outside fetched range")
            if self.source == "GSC":
                if not row.get("query") or not row.get("page_url"):
                    raise ValueError("Missing GSC identity")
                # Query/page rows are unique at the API's raw URL, not at our
                # local canonical URL. Tracking, scheme and www variants may
                # legitimately collapse to one page for downstream reporting.
                source_page_url = row.get("source_page_url", row["page_url"])
                if not isinstance(source_page_url, str) or not source_page_url or normalize_url(source_page_url) != normalize_url(row["page_url"]):
                    raise ValueError("Invalid GSC source URL binding")
                row["source_page_url"] = source_page_url
                row["page_url"] = normalize_url(row["page_url"])
                entity = [row["query"], source_page_url]
                metrics = ("clicks", "impressions", "ctr", "average_position")
            else:
                if not row.get("landing_page_path") or row.get("channel_group", "Organic Search") != "Organic Search":
                    raise ValueError("Invalid organic landing identity")
                entity = [row["landing_page_path"], row.get("channel_group", "Organic Search")]
                metrics = ("sessions", "engaged_sessions", "engagement_rate", "key_events")
            if any(not math.isfinite(float(row.get(k, 0))) or float(row.get(k, 0)) < 0 for k in metrics):
                raise ValueError("Invalid metric")
            for metric in metrics:
                row[metric] = float(row.get(metric, 0)) if metric in {"ctr", "average_position", "engagement_rate"} else int(row.get(metric, 0))
            entity_key = hashlib.sha256(json.dumps(entity).encode()).hexdigest()
            if (day.isoformat(), entity_key) in seen:
                raise ValueError("Duplicate daily identity in API response")
            seen.add((day.isoformat(), entity_key))
            prepared.append((day.isoformat(), entity_key, json.dumps(row, ensure_ascii=False)))
        now = utc_now_iso()
        with self.db.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            # Replace exactly the fetched daily range, including late zero corrections.
            conn.execute("DELETE FROM source_daily_metrics WHERE source=? AND scope=? AND data_label=? AND metric_date BETWEEN ? AND ?", (*self.key, start, end))
            for day, key, raw in prepared:
                conn.execute("INSERT INTO source_daily_metrics VALUES (?,?,?,?,?,?,?) ON CONFLICT(source,scope,data_label,metric_date,entity_key) DO UPDATE SET row_json=excluded.row_json,imported_at=excluded.imported_at", (*self.key, day, key, raw, now))
            day = first
            while day <= last:
                conn.execute("INSERT INTO sync_day_coverage VALUES (?,?,?,?,?) ON CONFLICT(source,scope,data_label,metric_date) DO UPDATE SET completed_at=excluded.completed_at", (*self.key, day.isoformat(), now))
                day += timedelta(days=1)
            existing = conn.execute("SELECT range_start,through_date FROM sync_watermarks WHERE source=? AND scope=? AND data_label=?", self.key).fetchone()
            anchor = min(first, date.fromisoformat(existing["range_start"])) if existing else first
            coverage = {r[0] for r in conn.execute("SELECT metric_date FROM sync_day_coverage WHERE source=? AND scope=? AND data_label=? AND metric_date>=?", (*self.key, anchor.isoformat()))}
            through = anchor - timedelta(days=1)
            while (through + timedelta(days=1)).isoformat() in coverage:
                through += timedelta(days=1)
            conn.execute("INSERT INTO sync_watermarks VALUES (?,?,?,?,?,?) ON CONFLICT(source,scope,data_label) DO UPDATE SET range_start=excluded.range_start,through_date=excluded.through_date,last_success_at=excluded.last_success_at", (*self.key, anchor.isoformat(), through.isoformat(), now))
        return {"status": "SUCCESS", "data_label": self.label, "source": self.source, "scope": self.scope,
                "start_date": start, "end_date": end, "through_date": through.isoformat(), "rows_processed": len(prepared), "days_synced": (last-first).days+1}

    def rows(self, days=28):
        watermark = self.watermark()
        if not watermark:
            return None
        end = date.fromisoformat(watermark["through_date"])
        start = max(date.fromisoformat(watermark["range_start"]), end-timedelta(days=days-1))
        return self.rows_for_window(start.isoformat(), end.isoformat())

    def rows_for_window(self, start, end):
        expected = (date.fromisoformat(end)-date.fromisoformat(start)).days+1
        covered = self.db.fetch_one("SELECT COUNT(*) AS n FROM sync_day_coverage WHERE source=? AND scope=? AND data_label=? AND metric_date BETWEEN ? AND ?", (*self.key,start,end))["n"]
        if covered != expected:
            return None
        return [json.loads(r["row_json"]) for r in self.db.fetch_all("SELECT row_json FROM source_daily_metrics WHERE source=? AND scope=? AND data_label=? AND metric_date BETWEEN ? AND ? ORDER BY metric_date,entity_key", (*self.key,start,end))]
