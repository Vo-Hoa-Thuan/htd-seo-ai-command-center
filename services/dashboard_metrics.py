"""Auditable GSC dashboard queries: one provenance, one period, no rolling-period double counts.

GSC query data is PERIOD AGGREGATE (often 28 days), not daily.  A 7/90-day
view must never silently reuse its 28-day totals.  Daily metrics, when
available, support genuine rolling windows anchored at the latest available
observation (with the observation dates displayed to the operator).
"""
from datetime import date, datetime, timedelta
from typing import Any, Dict, List, Optional

from core.db import DatabaseManager

VALID_SOURCES = ("LIVE", "DEMO", "SNAPSHOT")
VALID_WINDOWS = (7, 28, 90)


def available_gsc_sources(db: DatabaseManager) -> List[str]:
    rows = db.fetch_all(
        """SELECT DISTINCT data_label AS label FROM gsc_queries
           UNION SELECT DISTINCT data_label AS label FROM gsc_daily_metrics"""
    )
    present = {r["label"] for r in rows}
    return [label for label in VALID_SOURCES if label in present]


def _empty(source: str, days: int) -> Dict[str, Any]:
    return {
        "source": source, "window_days": days, "period_start": None, "period_end": None,
        "kind": "NONE", "total_clicks": None, "total_impr": None, "avg_ctr": None,
        "avg_pos": None, "kw_count": None, "top10_count": None, "daily_rows": [],
    }


def load_gsc_dashboard_metrics(db: DatabaseManager, source: str = "LIVE", days: int = 28,
                               as_of: Optional[date] = None) -> Dict[str, Any]:
    if source not in VALID_SOURCES or days not in VALID_WINDOWS:
        raise ValueError("Invalid GSC source or reporting window")
    result = _empty(source, days)
    end_ceiling = (as_of or date.today()).isoformat()

    # Prefer true daily data if present.  Use the last *available* day, not
    # today's date, and label both bounds so stale data is never disguised.
    latest_daily = db.fetch_one(
        """SELECT MAX(metric_date) AS end_date FROM gsc_daily_metrics
           WHERE data_label = ? AND metric_date <= ?""", (source, end_ceiling)
    ) or {}
    if latest_daily.get("end_date"):
        latest_end = date.fromisoformat(latest_daily["end_date"])
        start = (latest_end - timedelta(days=days - 1)).isoformat()
        end = latest_end.isoformat()
        rows = db.fetch_all(
            """SELECT metric_date, SUM(clicks) AS clicks, SUM(impressions) AS impressions,
                      CASE WHEN SUM(impressions) > 0
                           THEN 1.0 * SUM(clicks) / SUM(impressions) ELSE 0 END AS ctr,
                      CASE WHEN SUM(impressions) > 0
                           THEN SUM(average_position * impressions) / SUM(impressions) ELSE 0 END AS average_position
                 FROM gsc_daily_metrics
                 WHERE data_label = ? AND metric_date BETWEEN ? AND ?
                 GROUP BY metric_date ORDER BY metric_date ASC""", (source, start, end)
        )
        total_clicks = sum(int(r["clicks"] or 0) for r in rows)
        total_impr = sum(int(r["impressions"] or 0) for r in rows)
        weighted_pos = sum(float(r["average_position"] or 0) * int(r["impressions"] or 0)
                           for r in rows)
        result.update({
            "kind": "DAILY", "period_start": start, "period_end": end,
            "total_clicks": total_clicks, "total_impr": total_impr,
            "avg_ctr": total_clicks / total_impr if total_impr else 0.0,
            "avg_pos": weighted_pos / total_impr if total_impr else 0.0,
            "daily_rows": rows,
        })
        # The query snapshot may or may not be for the exact same window.
        query_period = (start, end)
    else:
        # Each record is already an aggregated range. Pick exactly one
        # matching source+window range; never SUM overlapping periods.
        latest_period = db.fetch_one(
            """SELECT date_range_start AS start_date, date_range_end AS end_date
                 FROM gsc_queries
                 WHERE data_label = ? AND date_range_end <= ?
                   AND CAST(julianday(date_range_end) - julianday(date_range_start) + 1 AS INTEGER) = ?
                 GROUP BY date_range_start, date_range_end
                 ORDER BY date_range_end DESC, date_range_start DESC LIMIT 1""",
            (source, end_ceiling, days),
        )
        if not latest_period:
            return result
        query_period = (latest_period["start_date"], latest_period["end_date"])
        result.update({"kind": "PERIOD_SNAPSHOT", "period_start": query_period[0],
                       "period_end": query_period[1]})

    # Query-level metrics for exactly the chosen period, only (no overlap).
    summary = db.fetch_one(
        """SELECT COALESCE(SUM(clicks), 0) AS total_clicks,
                  COALESCE(SUM(impressions), 0) AS total_impr,
                  CASE WHEN SUM(impressions) > 0
                       THEN 1.0 * SUM(clicks) / SUM(impressions) ELSE 0 END AS avg_ctr,
                  CASE WHEN SUM(impressions) > 0
                       THEN SUM(average_position * impressions) / SUM(impressions) ELSE 0 END AS avg_pos,
                  COUNT(DISTINCT query) AS kw_count,
                  COUNT(DISTINCT CASE WHEN position_bucket IN ('1-3','4-10') THEN query END) AS top10_count,
                  COUNT(*) AS row_count
           FROM gsc_queries
           WHERE data_label = ? AND date_range_start = ? AND date_range_end = ?""",
        (source, *query_period),
    ) or {}
    if summary.get("row_count", 0):
        result["kw_count"] = summary["kw_count"]
        result["top10_count"] = summary["top10_count"]
        if result["kind"] == "PERIOD_SNAPSHOT":
            for k in ("total_clicks", "total_impr", "avg_ctr", "avg_pos"):
                result[k] = summary[k]
    return result
