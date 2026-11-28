"""Google Analytics 4 (GA4) Connector (V3 Hardened):
Implements real GA4 Data API `properties/{property_id}:runReport` calls for Organic Search landing pages
and key events with dynamic rolling 7/28/90-day windows, real API `test_connection()`, and canonical path joining.
"""
import csv
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import requests

from connectors.google_oauth import GoogleOAuthDesktopManager, check_oauth_readiness
from core.config import settings
from core.db import DatabaseManager, db_manager, utc_now_iso
from core.logging_utils import get_logger
from core.metric_windows import validate_window, prevent_label_collision
from core.normalization import extract_canonical_path, get_rolling_date_range

logger = get_logger("ga4_connector")

GA4_API_BASE = "https://analyticsdata.googleapis.com/v1beta"


class GA4Connector:
    """Connector for GA4 Data API (properties.runReport) read-only organic landing metrics."""

    def __init__(
        self,
        db: Optional[DatabaseManager] = None,
        property_id: Optional[str] = None,
        oauth_manager: Optional[GoogleOAuthDesktopManager] = None,
        http_session: Optional[requests.Session] = None,
    ):
        self.db = db or db_manager
        self.property_id = (property_id if property_id is not None else settings.ga4_property_id).strip()
        self.oauth = oauth_manager or GoogleOAuthDesktopManager()
        self.http = http_session or requests

    def _auth_headers(self) -> Dict[str, str]:
        token = self.oauth.get_valid_access_token(http_session=self.http)
        return {
            "Authorization": f"Bearer {token}",
            "Accept": "application/json",
            "Content-Type": "application/json",
        }

    def test_connection(self) -> Tuple[bool, str, str]:
        """Actively test GA4 Data API by executing a 1-row `runReport` probe against `properties/{property_id}`."""
        if not self.property_id:
            return (
                False,
                "DEMO",
                "Chưa cấu hình `GA4_PROPERTY_ID` trong `.env`. Đang sử dụng dữ liệu mẫu gắn nhãn DEMO.",
            )
        ready, msg = check_oauth_readiness()
        if not ready:
            return (
                False,
                "DEMO",
                f"Đã có Property ID `{self.property_id}` nhưng chưa hoàn tất OAuth ({msg}).",
            )
        try:
            headers = self._auth_headers()
            endpoint = f"{GA4_API_BASE}/properties/{self.property_id}:runReport"
            start_d, end_d = get_rolling_date_range(days=7)
            probe_payload = {
                "dateRanges": [{"startDate": start_d, "endDate": end_d}],
                "dimensions": [{"name": "sessionDefaultChannelGroup"}],
                "metrics": [{"name": "sessions"}],
                "limit": 1,
            }
            resp = self.http.post(endpoint, headers=headers, json=probe_payload, timeout=15)
            if resp.status_code != 200:
                return (
                    False,
                    "ERROR",
                    f"GA4 Data API từ chối kết nối cho Property `{self.property_id}` (HTTP {resp.status_code}): {resp.text[:200]}",
                )
            return (
                True,
                "LIVE",
                f"Đã gọi GA4 Data API (`runReport`) thật thành công cho Property `{self.property_id}`!",
            )
        except Exception as exc:
            return False, "ERROR", f"Lỗi gọi GA4 Data API thật: {exc}"

    def fetch_organic_landing_report(
        self,
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
        days: int = 28,
        row_limit: int = 10000,
        page_size: int = 2500,
        daily: bool = False,
        persist: bool = True,
    ) -> Dict[str, Any]:
        """Call GA4 Data API `properties/{property_id}:runReport` with rolling 7/28/90 days and pagination."""
        if bool(start_date) != bool(end_date):
            raise ValueError("Provide both reporting dates or neither")
        if not start_date or not end_date:
            start_date, end_date = get_rolling_date_range(days=days)

        validate_window(start_date, end_date)
        if row_limit < 1 or page_size < 1:
            raise ValueError("Pagination limits must be positive")

        if not self.property_id:
            return {
                "status": "CONFIG_REQUIRED",
                "data_label": "DEMO",
                "date_range": f"{start_date} -> {end_date}",
                "message": "Chưa cấu hình `GA4_PROPERTY_ID` trong `.env`.",
                "rows_processed": 0,
            }

        try:
            headers = self._auth_headers()
        except Exception as exc:
            return {
                "status": "AUTH_REQUIRED",
                "data_label": "DEMO",
                "date_range": f"{start_date} -> {end_date}",
                "message": str(exc),
                "rows_processed": 0,
            }

        endpoint = f"{GA4_API_BASE}/properties/{self.property_id}:runReport"
        offset = 0
        parsed_rows: List[Dict[str, Any]] = []
        complete = False

        try:
            while len(parsed_rows) < row_limit:
                batch_limit = min(page_size, row_limit - len(parsed_rows))
                payload = {
                    "dateRanges": [{"startDate": start_date, "endDate": end_date}],
                    "dimensions": [
                        {"name": "landingPagePlusQueryString"},
                        {"name": "sessionDefaultChannelGroup"},
                    ],
                    "metrics": [
                        {"name": "sessions"},
                        {"name": "engagedSessions"},
                        {"name": "engagementRate"},
                        {"name": "keyEvents"},
                    ],
                    "dimensionFilter": {
                        "filter": {
                            "fieldName": "sessionDefaultChannelGroup",
                            "stringFilter": {"matchType": "EXACT", "value": "Organic Search"},
                        }
                    },
                    "limit": batch_limit,
                    "offset": offset,
                }
                if daily:
                    payload["dimensions"].append({"name": "date"})
                resp = self.http.post(endpoint, headers=headers, json=payload, timeout=25)
                if resp.status_code != 200:
                    return {
                        "status": "ERROR",
                        "data_label": "LIVE_ERROR",
                        "http_status": resp.status_code,
                        "date_range": f"{start_date} -> {end_date}",
                        "message": f"GA4 runReport trả lỗi HTTP {resp.status_code}: {resp.text[:250]}",
                        "rows_processed": 0,
                    }

                body = resp.json()
                api_rows = body.get("rows", [])
                if not api_rows:
                    complete = True
                    break

                for r in api_rows:
                    dim_vals = [d.get("value", "") for d in r.get("dimensionValues", [])]
                    met_vals = [m.get("value", "0") for m in r.get("metricValues", [])]
                    landing_path = dim_vals[0] if len(dim_vals) > 0 else "/"
                    channel_grp = dim_vals[1] if len(dim_vals) > 1 else "Organic Search"
                    parsed_rows.append(
                        {
                            "landing_page_path": landing_path,
                            "channel_group": channel_grp,
                            "sessions": int(float(met_vals[0])) if len(met_vals) > 0 else 0,
                            "engaged_sessions": int(float(met_vals[1])) if len(met_vals) > 1 else 0,
                            "engagement_rate": float(met_vals[2]) if len(met_vals) > 2 else 0.0,
                            "key_events": int(float(met_vals[3])) if len(met_vals) > 3 else 0,
                            **({"metric_date": f"{dim_vals[2][:4]}-{dim_vals[2][4:6]}-{dim_vals[2][6:8]}"} if daily and len(dim_vals) > 2 else {}),
                        }
                    )

                if len(api_rows) < batch_limit:
                    complete = True
                    break
                offset += len(api_rows)

            if not complete:
                return {"status": "TRUNCATED", "data_label": "LIVE", "rows_processed": 0, "message": "Pagination cap reached; watermark unchanged"}
            if not persist:
                return {"status": "SUCCESS", "data_label": "LIVE", "rows_processed": len(parsed_rows), "rows": parsed_rows}
            return self.ingest_landing_rows(parsed_rows, start_date=start_date, end_date=end_date, data_label="LIVE")
        except Exception as exc:
            logger.error("GA4 live runReport failed: %s", exc)
            return {
                "status": "ERROR",
                "data_label": "LIVE_ERROR",
                "date_range": f"{start_date} -> {end_date}",
                "message": f"Lỗi gọi GA4 Data API: {exc}",
                "rows_processed": 0,
            }

    def sync_incremental(self, days=28, lookback=3, end_date=None, data_label="LIVE", mock_rows=None):
        from services.incremental_sync import IncrementalSync, ga4_scope
        sync = IncrementalSync(self.db, "GA4", ga4_scope(self.property_id), data_label)
        if data_label != "LIVE":
            if mock_rows is None:
                return {"status": "ERROR", "data_label": data_label, "rows_processed": 0, "reason": "Explicit daily rows required"}
            fetch = lambda start, end: {"status": "SUCCESS", "data_label": data_label, "rows": mock_rows}
        else:
            if mock_rows is not None:
                raise ValueError("Mock/import rows cannot advance a LIVE watermark")
            fetch = lambda start, end: self.fetch_organic_landing_report(start, end, daily=True, persist=False)
        return sync.sync(fetch, days, lookback, end_date)

    def ingest_landing_rows(
        self,
        rows: List[Dict[str, Any]],
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
        data_label: str = "DEMO",
        days: int = 28,
    ) -> Dict[str, Any]:
        """Ingest GA4 organic landing page rows using dynamic rolling date range when dates are omitted."""
        if bool(start_date) != bool(end_date):
            raise ValueError("Provide both reporting dates or neither")
        if not start_date or not end_date:
            start_date, end_date = get_rolling_date_range(days=days)
        validate_window(start_date, end_date)
        inserted = 0
        with self.db.connect() as conn:
            prevent_label_collision(conn, "ga4_landing_metrics", data_label, start_date, end_date)
            for r in rows:
                raw_path = str(r.get("landing_page_path") or r.get("landingPagePlusQueryString") or "").strip()
                if not raw_path:
                    continue
                canonical_path = extract_canonical_path(raw_path)
                channel = str(r.get("channel_group") or "Organic Search")
                sessions = int(float(r.get("sessions", 0)))
                engaged = int(float(r.get("engaged_sessions", 0)))
                eng_rate = float(
                    r.get("engagement_rate", round(engaged / sessions, 4) if sessions > 0 else 0.0)
                )
                key_events = int(float(r.get("key_events", 0)))

                conn.execute(
                    """
                    INSERT INTO ga4_landing_metrics (
                        website_id, date_range_start, date_range_end, landing_page_path,
                        canonical_path, channel_group, sessions, engaged_sessions,
                        engagement_rate, key_events, data_label, imported_at
                    )
                    VALUES (1, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(date_range_start, date_range_end, landing_page_path, channel_group) DO UPDATE SET
                        canonical_path = excluded.canonical_path,
                        sessions = excluded.sessions,
                        engaged_sessions = excluded.engaged_sessions,
                        engagement_rate = excluded.engagement_rate,
                        key_events = excluded.key_events,
                        data_label = excluded.data_label,
                        imported_at = excluded.imported_at
                    """,
                    (
                        start_date,
                        end_date,
                        raw_path,
                        canonical_path,
                        channel,
                        sessions,
                        engaged,
                        eng_rate,
                        key_events,
                        data_label,
                        utc_now_iso(),
                    ),
                )
                inserted += 1

        self.db.log_sync_run(
            sync_type="GA4_LANDING_METRICS",
            source_name=f"GA4 ({data_label})",
            status="SUCCESS",
            records_processed=len(rows),
            records_inserted=inserted,
            data_label=data_label,
        )
        return {
            "status": "SUCCESS",
            "data_label": data_label,
            "date_range": f"{start_date} -> {end_date}",
            "rows_processed": inserted,
            "note": "Lưu ý: GSC Clicks và GA4 Sessions là 2 chỉ số khác hệ quy chiếu; tuyệt đối không cộng gộp trực tiếp.",
        }

    def import_from_csv(self, csv_path: Path, data_label: str = "DEMO", days: int = 28) -> Dict[str, Any]:
        if not csv_path.exists():
            return {"status": "ERROR", "message": f"Không tìm thấy file {csv_path}"}
        rows: List[Dict[str, Any]] = []
        with open(csv_path, "r", encoding="utf-8-sig") as f:
            reader = csv.DictReader(f)
            for row in reader:
                rows.append(row)
        default_start, default_end = get_rolling_date_range(days=days)
        start_d = (rows[0].get("date_range_start") if rows else None) or default_start
        end_d = (rows[0].get("date_range_end") if rows else None) or default_end
        return self.ingest_landing_rows(rows, start_d, end_d, data_label=data_label)

    @staticmethod
    def parse_distribution_report(body,start_date,end_date,*,key_events_configured=False):
        """Parse cached official runReport schema; no network or guessed sources."""
        import math
        from datetime import date,datetime
        validate_window(start_date,end_date)
        dims=['date','sessionSource','sessionMedium','sessionCampaignName','sessionManualAdContent','landingPagePlusQueryString','sessionDefaultChannelGroup']
        if not isinstance(body,dict) or body.get('error'):raise ValueError('GA4_ATTRIBUTION_API_ERROR')
        dh=[h.get('name') for h in body.get('dimensionHeaders',[])];mh=[h.get('name') for h in body.get('metricHeaders',[])]
        required=['sessions','engagedSessions']+(['keyEvents'] if key_events_configured else [])
        if not set(dims)<=set(dh) or not set(required)<=set(mh):raise ValueError('GA4_ATTRIBUTION_DIMENSIONS_OR_METRICS_MISSING')
        metadata=body.get('metadata') or {}
        if metadata.get('dataLossFromOtherRow') or metadata.get('samplingMetadatas') or metadata.get('subjectToThresholding'):raise ValueError('GA4_ATTRIBUTION_INCOMPLETE_OR_SAMPLED')
        raw=body.get('rows',[])
        if not isinstance(raw,list) or type(body.get('rowCount')) is not int or body['rowCount']!=len(raw):raise ValueError('GA4_ATTRIBUTION_TRUNCATED_REPORT')
        rows=[];seen=set()
        for r in raw:
            if len(r.get('dimensionValues',[]))!=len(dh) or len(r.get('metricValues',[]))!=len(mh):raise ValueError('GA4_ATTRIBUTION_ROW_SHAPE')
            values={n:v.get('value') for n,v in zip(dh,r['dimensionValues'])}
            if any(not isinstance(values.get(n),str) for n in dims):raise ValueError('GA4_ATTRIBUTION_INVALID_DIMENSION')
            try:day=datetime.strptime(values['date'],'%Y%m%d').date().isoformat()
            except (ValueError,TypeError):raise ValueError('GA4_ATTRIBUTION_INVALID_DATE') from None
            if not start_date<=day<=end_date:raise ValueError('GA4_ATTRIBUTION_DATE_OUTSIDE_WINDOW')
            try:metrics={n:float(v.get('value')) for n,v in zip(mh,r['metricValues'])}
            except (ValueError,TypeError):raise ValueError('GA4_ATTRIBUTION_INVALID_METRIC') from None
            if any(not math.isfinite(metrics[n]) or metrics[n]<0 for n in required) or any(metrics[n]!=int(metrics[n]) for n in ('sessions','engagedSessions')):raise ValueError('GA4_ATTRIBUTION_INVALID_METRIC')
            if metrics['engagedSessions']>metrics['sessions']:raise ValueError('GA4_ATTRIBUTION_INVALID_ENGAGEMENT')
            identity=tuple(values[n] for n in dims)
            if identity in seen:raise ValueError('GA4_ATTRIBUTION_DUPLICATE_DAILY_IDENTITY')
            seen.add(identity)
            rows.append({'date':day,'source':values['sessionSource'],'medium':values['sessionMedium'],
                'campaign':values['sessionCampaignName'],'content':values['sessionManualAdContent'],
                'landing_page':values['landingPagePlusQueryString'],'channel_group':values['sessionDefaultChannelGroup'],
                'sessions':int(metrics['sessions']),'engaged_sessions':int(metrics['engagedSessions']),
                'key_events':metrics['keyEvents'] if key_events_configured else None})
        return {'rows':rows,'start_date':start_date,'end_date':end_date,'complete':True,
            'key_events_status':'CONFIGURED' if key_events_configured else 'UNKNOWN_NOT_CONFIGURED',
            'source':'GA4_CACHED_RUN_REPORT','attribution_scope':'SESSION_NOT_CAUSAL_LIFT'}

    def get_joined_gsc_ga4_by_url(self) -> List[Dict[str, Any]]:
        """Join GSC Page Metrics (full URL) with GA4 Organic Landing Metrics via canonical_path."""
        from services.incremental_sync import IncrementalSync, active_gsc_rows, ga4_scope, gsc_pages, gsc_scope
        from connectors.gsc import GSCConnector
        from datetime import date, timedelta
        for label in ("LIVE", "IMPORTED", "DEMO", "MOCK"):
            canonical = active_gsc_rows(self.db, label)
            if canonical is None:
                continue
            wm = IncrementalSync(self.db, "GSC", gsc_scope(GSCConnector(self.db)._resolve_active_site_url()), label).watermark()
            end = date.fromisoformat(wm["through_date"])
            start = max(date.fromisoformat(wm["range_start"]), end-timedelta(days=27))
            landing = IncrementalSync(self.db, "GA4", ga4_scope(self.property_id), label).rows_for_window(start.isoformat(), end.isoformat()) or []
            by_path = {}
            for row in landing:
                path = extract_canonical_path(row["landing_page_path"])
                item = by_path.setdefault(path, {"sessions": 0, "engaged_sessions": 0, "key_events": 0})
                for key in item:
                    item[key] += row.get(key, 0)
            result = []
            for page in gsc_pages(canonical):
                path = extract_canonical_path(page["page_url"])
                values = by_path.get(path, {"sessions": 0, "engaged_sessions": 0, "key_events": 0})
                result.append({"page_url": page["page_url"], "canonical_path": path, "gsc_clicks": page["clicks"],
                               "gsc_impressions": page["impressions"], "gsc_avg_ctr": page["ctr"], "gsc_avg_position": page["avg_pos"], "gsc_label": label,
                               "ga4_organic_sessions": values["sessions"], "ga4_engaged_sessions": values["engaged_sessions"],
                               "ga4_engagement_rate": values["engaged_sessions"] / values["sessions"] if values["sessions"] else 0,
                               "ga4_key_events": values["key_events"], "ga4_label": label if path in by_path else "NONE"})
            return result
        query = """
            WITH selected_window AS (
                SELECT date_range_start, date_range_end, data_label FROM gsc_queries
                ORDER BY CASE data_label WHEN 'LIVE' THEN 0 WHEN 'SNAPSHOT' THEN 1 ELSE 2 END,
                         date_range_end DESC, imported_at DESC, id DESC LIMIT 1
            )
            SELECT
                g.page_url,
                g.canonical_path,
                SUM(g.clicks) AS gsc_clicks,
                SUM(g.impressions) AS gsc_impressions,
                CASE WHEN SUM(g.impressions) > 0 THEN CAST(SUM(g.clicks) AS REAL) / SUM(g.impressions) ELSE 0 END AS gsc_avg_ctr,
                CASE WHEN SUM(g.impressions) > 0 THEN SUM(g.average_position * g.impressions) / SUM(g.impressions) ELSE 0 END AS gsc_avg_position,
                g.data_label AS gsc_label,
                COALESCE(a.sessions, 0) AS ga4_organic_sessions,
                COALESCE(a.engaged_sessions, 0) AS ga4_engaged_sessions,
                COALESCE(a.engagement_rate, 0.0) AS ga4_engagement_rate,
                COALESCE(a.key_events, 0) AS ga4_key_events,
                COALESCE(a.data_label, 'NONE') AS ga4_label
            FROM gsc_queries g
            JOIN selected_window w ON g.date_range_start = w.date_range_start
                AND g.date_range_end = w.date_range_end AND g.data_label = w.data_label
            LEFT JOIN (
                SELECT
                    canonical_path,
                    SUM(sessions) AS sessions,
                    SUM(engaged_sessions) AS engaged_sessions,
                    ROUND(AVG(engagement_rate), 4) AS engagement_rate,
                    SUM(key_events) AS key_events,
                    MAX(data_label) AS data_label
                FROM ga4_landing_metrics
                WHERE (date_range_start, date_range_end, data_label) IN
                    (SELECT date_range_start, date_range_end, data_label FROM selected_window)
                GROUP BY canonical_path
            ) a ON g.canonical_path = a.canonical_path
            GROUP BY g.page_url, g.canonical_path
            ORDER BY gsc_impressions DESC
        """
        return self.db.fetch_all(query)
