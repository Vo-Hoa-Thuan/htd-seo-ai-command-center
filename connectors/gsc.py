"""Google Search Console (GSC) Connector (V4 Hardened):
Implements V4 Requirement 7:
- When `test_connection()` verifies a valid GSC property (`https://htd.net.vn/` or `sc-domain:htd.net.vn`) with valid `permissionLevel`,
  it updates `self.site_url` & `self.verified_site_url` AND persists the verified property in `websites` and `integration_settings`.
- All subsequent `fetch_search_analytics()` and `inspect_url_index_status()` calls automatically resolve and use
  the exact verified GSC property (`_resolve_active_site_url()`).
"""
import csv
import json
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple
from urllib.parse import quote, urlparse

import requests

from connectors.google_oauth import GoogleOAuthDesktopManager, check_oauth_readiness
from core.config import settings
from core.db import DatabaseManager, db_manager, utc_now_iso
from core.logging_utils import get_logger
from core.metric_windows import validate_window, prevent_label_collision
from core.normalization import extract_canonical_path, get_rolling_date_range, normalize_url

logger = get_logger("gsc_connector")

GSC_API_BASE = "https://www.googleapis.com/webmasters/v3"
GSC_INSPECTION_ENDPOINT = "https://searchconsole.googleapis.com/v1/urlInspection/index:inspect"
VALID_GSC_PERMISSION_LEVELS = {"siteOwner", "siteFullUser", "siteRestrictedUser"}


def classify_position_bucket(position: float) -> str:
    if position <= 0:
        return "UNKNOWN"
    if position <= 3.9:
        return "1-3"
    if position <= 10.9:
        return "4-10"
    if position <= 20.9:
        return "11-20"
    if position <= 30.9:
        return "21-30"
    return "31+"


class GSCConnector:
    """Connector for Google Search Console Search Analytics & URL Inspection API (Read-only)."""

    def __init__(
        self,
        db: Optional[DatabaseManager] = None,
        site_url: Optional[str] = None,
        oauth_manager: Optional[GoogleOAuthDesktopManager] = None,
        http_session: Optional[requests.Session] = None,
    ):
        self.db = db or db_manager
        self.site_url = (site_url or settings.gsc_site_url).strip()
        self.verified_site_url: Optional[str] = None
        self.oauth = oauth_manager or GoogleOAuthDesktopManager()
        self.http = http_session or requests

    def _auth_headers(self) -> Dict[str, str]:
        token = self.oauth.get_valid_access_token(http_session=self.http)
        return {
            "Authorization": f"Bearer {token}",
            "Accept": "application/json",
            "Content-Type": "application/json",
        }

    def _canonical_property_candidates(self) -> Set[str]:
        """Return exact allowed GSC property identifiers for `self.site_url` (no loose substring match)."""
        raw = self.site_url.strip().lower()
        if raw.startswith("sc-domain:"):
            domain = raw.split("sc-domain:", 1)[1].strip("/")
            return {f"sc-domain:{domain}", f"https://{domain}", f"https://{domain}/"}
        parsed = urlparse(raw if "://" in raw else f"https://{raw}")
        host = (parsed.netloc or parsed.path).lower()
        host_no_www = host[4:] if host.startswith("www.") else host
        prefix = f"{parsed.scheme or 'https'}://{host}{(parsed.path or '/').rstrip('/')}"
        return {prefix, f"{prefix}/", f"sc-domain:{host_no_www}"}

    def _resolve_active_site_url(self) -> str:
        """Return the exact verified GSC property URL (from `test_connection` or DB persistence) for subsequent fetches."""
        if self.verified_site_url:
            return self.verified_site_url
        setting_row = self.db.fetch_one(
            "SELECT config_json FROM integration_settings WHERE service_name = 'google_search_console'"
        )
        if setting_row and setting_row.get("config_json"):
            try:
                cfg = json.loads(setting_row["config_json"])
                if cfg.get("verified_site_url"):
                    self.verified_site_url = str(cfg["verified_site_url"]).strip()
                    self.site_url = self.verified_site_url
                    return self.verified_site_url
            except Exception:
                pass
        return self.site_url

    def test_connection(self) -> Tuple[bool, str, str]:
        """Actively verify GSC property existence AND valid read permissionLevel via `GET /webmasters/v3/sites`,
        and persist the matched `siteUrl` so subsequent API calls use the exact verified property.
        """
        ready, msg = check_oauth_readiness()
        if not ready:
            return (
                False,
                "DEMO",
                f"Chưa thể gọi GSC API thật ({msg}). Hệ thống đang dùng dữ liệu mẫu gắn nhãn DEMO.",
            )
        try:
            headers = self._auth_headers()
            resp = self.http.get(f"{GSC_API_BASE}/sites", headers=headers, timeout=15)
            if resp.status_code != 200:
                return (
                    False,
                    "ERROR",
                    f"GSC API từ chối kết nối (HTTP {resp.status_code}): {resp.text[:200]}",
                )
            data = resp.json()
            site_entries = data.get("siteEntry") or []
            if not site_entries:
                return (
                    False,
                    "PERMISSION_DENIED",
                    f"Tài khoản OAuth không có quyền truy cập bất kỳ property nào trong Google Search Console (Cần quyền cho `{self.site_url}`).",
                )

            allowed_candidates = self._canonical_property_candidates()
            matched_entry = None
            for entry in site_entries:
                entry_url = str(entry.get("siteUrl") or "").strip().lower()
                if entry_url in allowed_candidates or entry_url.rstrip("/") in allowed_candidates:
                    matched_entry = entry
                    break

            if not matched_entry:
                available_sites = [str(s.get("siteUrl", "")) for s in site_entries]
                return (
                    False,
                    "PROPERTY_NOT_FOUND",
                    f"Không tìm thấy property `{self.site_url}` trong tài khoản GSC. Các property hiện có: {available_sites}",
                )

            perm_level = str(matched_entry.get("permissionLevel") or "").strip()
            if perm_level not in VALID_GSC_PERMISSION_LEVELS:
                return (
                    False,
                    "INSUFFICIENT_PERMISSION",
                    f"Tài khoản chưa được xác minh quyền đọc trên `{matched_entry.get('siteUrl')}` (permissionLevel='{perm_level}').",
                )

            # V4 Requirement 7: Lock and persist the exact verified GSC property for all subsequent fetches!
            exact_verified_prop = str(matched_entry.get("siteUrl")).strip()
            self.verified_site_url = exact_verified_prop
            self.site_url = exact_verified_prop
            now_str = utc_now_iso()
            with self.db.connect() as conn:
                conn.execute(
                    "UPDATE websites SET gsc_property = ?, updated_at = ? WHERE id = 1",
                    (exact_verified_prop, now_str),
                )
                conn.execute(
                    """
                    UPDATE integration_settings
                    SET status = 'CONNECTED', data_mode = 'LIVE', config_json = ?, last_tested_at = ?, updated_at = ?
                    WHERE service_name = 'google_search_console'
                    """,
                    (
                        json.dumps({"verified_site_url": exact_verified_prop, "permission_level": perm_level}, ensure_ascii=False),
                        now_str,
                        now_str,
                    ),
                )

            return (
                True,
                "LIVE",
                f"Đã xác thực GSC API thật! Đã khóa property `{exact_verified_prop}` với quyền `{perm_level}` cho các lần đồng bộ tiếp theo.",
            )
        except Exception as exc:
            return False, "ERROR", f"Lỗi gọi GSC API thật: {exc}"

    def fetch_search_analytics(
        self,
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
        days: int = 28,
        dimensions: Optional[List[str]] = None,
        row_limit: int = 10000,
        page_size: int = 2500,
        search_type: str = "web",
        mock_rows: Optional[List[Dict[str, Any]]] = None,
        persist: bool = True,
    ) -> Dict[str, Any]:
        """Fetch Search Analytics rows using the verified GSC property and rolling `days` (7/28/90)."""
        if bool(start_date) != bool(end_date):
            raise ValueError("Provide both reporting dates or neither")
        if not start_date or not end_date:
            start_date, end_date = get_rolling_date_range(days=days)

        dimensions = dimensions or ["query", "page"]
        validate_window(start_date, end_date)
        if row_limit < 1 or page_size < 1:
            raise ValueError("Pagination limits must be positive")
        if mock_rows is not None:
            result = self._ingest_gsc_query_rows(mock_rows, start_date, end_date, data_label="DEMO")
            result["mode"] = "MOCK"
            return result

        try:
            headers = self._auth_headers()
        except Exception as exc:
            logger.warning("GSC OAuth not ready (%s).", exc)
            return {
                "status": "AUTH_REQUIRED",
                "data_label": "DEMO",
                "date_range": f"{start_date} -> {end_date}",
                "message": str(exc),
                "rows_processed": 0,
                "pages_fetched": 0,
            }

        active_property = self._resolve_active_site_url()
        encoded_site = quote(active_property, safe="")
        endpoint = f"{GSC_API_BASE}/sites/{encoded_site}/searchAnalytics/query"

        all_api_rows: List[Dict[str, Any]] = []
        start_row = 0
        pages_fetched = 0
        complete = False

        try:
            while len(all_api_rows) < row_limit:
                batch_limit = min(page_size, row_limit - len(all_api_rows))
                payload = {
                    "startDate": start_date,
                    "endDate": end_date,
                    "dimensions": dimensions,
                    "type": search_type,
                    "rowLimit": batch_limit,
                    "startRow": start_row,
                }
                resp = self.http.post(endpoint, headers=headers, json=payload, timeout=25)
                if resp.status_code != 200:
                    return {
                        "status": "ERROR",
                        "data_label": "LIVE_ERROR",
                        "property_used": active_property,
                        "http_status": resp.status_code,
                        "date_range": f"{start_date} -> {end_date}",
                        "message": f"GSC Search Analytics API trả lỗi HTTP {resp.status_code}: {resp.text[:250]}",
                        "rows_processed": 0,
                    }

                body = resp.json()
                batch_rows = body.get("rows", [])
                pages_fetched += 1
                if not batch_rows:
                    complete = True
                    break

                all_api_rows.extend(batch_rows)
                if len(batch_rows) < batch_limit:
                    complete = True
                    break
                start_row += len(batch_rows)

            parsed_query_rows: List[Dict[str, Any]] = []
            parsed_daily_rows: List[Dict[str, Any]] = []

            for item in all_api_rows:
                keys = item.get("keys", [])
                dim_map = {dimensions[i]: keys[i] for i in range(min(len(dimensions), len(keys)))}
                clicks = int(item.get("clicks", 0))
                impressions = int(item.get("impressions", 0))
                ctr = float(item.get("ctr", 0.0))
                pos = float(item.get("position", 0.0))

                if "query" in dim_map and "page" in dim_map:
                    parsed_query_rows.append({"query": dim_map["query"], "page_url": dim_map["page"],
                                              "clicks": clicks, "impressions": impressions, "ctr": ctr,
                                              "average_position": pos, **({"metric_date": dim_map["date"]} if "date" in dim_map else {})})
                elif "date" in dim_map and "page" in dim_map:
                    parsed_daily_rows.append(
                        {
                            "metric_date": dim_map["date"],
                            "page_url": dim_map["page"],
                            "device": dim_map.get("device", "ALL"),
                            "country": dim_map.get("country", "VNM"),
                            "search_type": search_type,
                            "clicks": clicks,
                            "impressions": impressions,
                            "ctr": ctr,
                            "average_position": pos,
                        }
                    )
                elif "query" in dim_map and "page" in dim_map:
                    parsed_query_rows.append(
                        {
                            "query": dim_map["query"],
                            "page_url": dim_map["page"],
                            "clicks": clicks,
                            "impressions": impressions,
                            "ctr": ctr,
                            "average_position": pos,
                        }
                    )

            inserted = 0
            if not complete:
                return {"status": "TRUNCATED", "data_label": "LIVE", "rows_processed": 0, "message": "Pagination cap reached; watermark unchanged"}
            if not persist:
                return {"status": "SUCCESS", "data_label": "LIVE", "rows": parsed_query_rows,
                        "rows_processed": len(parsed_query_rows), "pages_fetched": pages_fetched}
            if parsed_query_rows:
                res_q = self._ingest_gsc_query_rows(parsed_query_rows, start_date, end_date, data_label="LIVE")
                inserted += res_q["rows_processed"]
            if parsed_daily_rows:
                inserted += self._ingest_gsc_daily_rows(parsed_daily_rows, data_label="LIVE")

            return {
                "status": "SUCCESS",
                "data_label": "LIVE",
                "property_used": active_property,
                "date_range": f"{start_date} -> {end_date}",
                "rows_processed": inserted,
                "pages_fetched": pages_fetched,
                "note": f"Đã đồng bộ trực tiếp từ GSC property `{active_property}` ({start_date} đến {end_date}).",
            }
        except Exception as exc:
            logger.error("GSC live fetch failed: %s", exc)
            return {
                "status": "ERROR",
                "data_label": "LIVE_ERROR",
                "property_used": active_property,
                "date_range": f"{start_date} -> {end_date}",
                "message": f"Lỗi gọi GSC Search Analytics API: {exc}",
                "rows_processed": 0,
            }

    def sync_incremental(self, days=28, lookback=3, end_date=None, data_label="LIVE", mock_rows=None):
        from services.incremental_sync import IncrementalSync, gsc_scope
        sync = IncrementalSync(self.db, "GSC", gsc_scope(self._resolve_active_site_url()), data_label)
        if data_label != "LIVE":
            if mock_rows is None:
                return {"status": "ERROR", "data_label": data_label, "rows_processed": 0, "reason": "Explicit daily rows required"}
            fetch = lambda start, end: {"status": "SUCCESS", "data_label": data_label, "rows": mock_rows}
        else:
            if mock_rows is not None:
                raise ValueError("Mock/import rows cannot advance a LIVE watermark")
            fetch = lambda start, end: self.fetch_search_analytics(start, end, dimensions=["date", "query", "page"], persist=False)
        return sync.sync(fetch, days, lookback, end_date)

    def _ingest_gsc_daily_rows(self, rows: List[Dict[str, Any]], data_label: str = "LIVE") -> int:
        inserted = 0
        now_str = utc_now_iso()
        with self.db.connect() as conn:
            for r in rows:
                page_url = normalize_url(str(r.get("page_url", "")))
                metric_date = str(r.get("metric_date", "")).strip()
                if not page_url or not metric_date:
                    continue
                canonical_path = extract_canonical_path(page_url)
                conn.execute(
                    """
                    INSERT INTO gsc_daily_metrics (
                        website_id, metric_date, page_url, canonical_path, device, country,
                        search_type, clicks, impressions, ctr, average_position, data_label, imported_at
                    )
                    VALUES (1, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(metric_date, page_url, device, search_type) DO UPDATE SET
                        clicks = excluded.clicks,
                        impressions = excluded.impressions,
                        ctr = excluded.ctr,
                        average_position = excluded.average_position,
                        data_label = excluded.data_label,
                        imported_at = excluded.imported_at
                    """,
                    (
                        metric_date,
                        page_url,
                        canonical_path,
                        r.get("device", "ALL"),
                        r.get("country", "VNM"),
                        r.get("search_type", "web"),
                        int(r.get("clicks", 0)),
                        int(r.get("impressions", 0)),
                        float(r.get("ctr", 0.0)),
                        float(r.get("average_position", 0.0)),
                        data_label,
                        now_str,
                    ),
                )
                inserted += 1
        return inserted

    def _ingest_gsc_query_rows(
        self,
        rows: List[Dict[str, Any]],
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
        data_label: str = "DEMO",
        days: int = 28,
    ) -> Dict[str, Any]:
        if bool(start_date) != bool(end_date):
            raise ValueError("Provide both reporting dates or neither")
        if not start_date or not end_date:
            start_date, end_date = get_rolling_date_range(days=days)
        validate_window(start_date, end_date)
        inserted = 0
        with self.db.connect() as conn:
            prevent_label_collision(conn, "gsc_queries", data_label, start_date, end_date)
            for r in rows:
                query_text = str(r.get("query", "")).strip()
                page_url = normalize_url(str(r.get("page_url") or r.get("page") or ""))
                if not query_text or not page_url:
                    continue
                clicks = int(float(r.get("clicks", 0)))
                impressions = int(float(r.get("impressions", 0)))
                ctr = float(r.get("ctr", round(clicks / impressions, 4) if impressions > 0 else 0.0))
                pos = float(r.get("average_position") or r.get("position") or 0.0)
                bucket = classify_position_bucket(pos)
                canonical_path = extract_canonical_path(page_url)

                conn.execute(
                    """
                    INSERT INTO gsc_queries (
                        website_id, date_range_start, date_range_end, query, page_url,
                        canonical_path, clicks, impressions, ctr, average_position,
                        position_bucket, data_label, imported_at
                    )
                    VALUES (1, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(date_range_start, date_range_end, query, page_url) DO UPDATE SET
                        clicks = excluded.clicks,
                        impressions = excluded.impressions,
                        ctr = excluded.ctr,
                        average_position = excluded.average_position,
                        position_bucket = excluded.position_bucket,
                        data_label = excluded.data_label,
                        imported_at = excluded.imported_at
                    """,
                    (
                        start_date,
                        end_date,
                        query_text,
                        page_url,
                        canonical_path,
                        clicks,
                        impressions,
                        ctr,
                        pos,
                        bucket,
                        data_label,
                        utc_now_iso(),
                    ),
                )
                inserted += 1

        self.db.log_sync_run(
            sync_type="GSC_QUERIES",
            source_name=f"GSC ({data_label})",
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
            "note": "Lưu ý: Average Position là vị trí trung bình trong kỳ, KHÔNG phải thứ hạng thời gian thực.",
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
        return self._ingest_gsc_query_rows(rows, start_d, end_d, data_label=data_label)

    def inspect_url_index_status(self, page_url: str, mock_response: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """Quota-aware URL Inspection API wrapper using `_resolve_active_site_url()`."""
        norm_url = normalize_url(page_url)
        if mock_response is not None:
            verdict = mock_response.get("verdict", "PASS")
            coverage = mock_response.get("coverageState", "Submitted and indexed")
            status_str = f"{verdict}: {coverage} (DEMO)"
            self.db.execute(
                "UPDATE crawled_pages SET gsc_index_status = ?, gsc_last_inspected_at = ? WHERE normalized_url = ?",
                (status_str, utc_now_iso(), norm_url),
            )
            return {
                "url": norm_url,
                "gsc_index_status": status_str,
                "data_label": "DEMO",
                "disclaimer": (
                    "API URL Inspection chỉ trả về trạng thái URL trong chỉ mục Google đã lưu. "
                    "API chính thức KHÔNG hỗ trợ nút 'Request Indexing' tự động."
                ),
            }

        active_property = self._resolve_active_site_url()
        try:
            headers = self._auth_headers()
            payload = {
                "inspectionUrl": norm_url,
                "siteUrl": active_property,
                "languageCode": "vi-VN",
            }
            resp = self.http.post(GSC_INSPECTION_ENDPOINT, headers=headers, json=payload, timeout=20)
            if resp.status_code != 200:
                return {
                    "url": norm_url,
                    "property_used": active_property,
                    "gsc_index_status": f"API_ERROR_HTTP_{resp.status_code}",
                    "data_label": "LIVE_ERROR",
                    "disclaimer": resp.text[:200],
                }
            idx_res = resp.json().get("inspectionResult", {}).get("indexStatusResult", {})
            verdict = idx_res.get("verdict", "UNKNOWN")
            coverage = idx_res.get("coverageState", "Unknown coverage")
            status_str = f"{verdict}: {coverage} (LIVE)"
            self.db.execute(
                "UPDATE crawled_pages SET gsc_index_status = ?, gsc_last_inspected_at = ? WHERE normalized_url = ?",
                (status_str, utc_now_iso(), norm_url),
            )
            return {
                "url": norm_url,
                "property_used": active_property,
                "gsc_index_status": status_str,
                "last_crawl_time": idx_res.get("lastCrawlTime"),
                "data_label": "LIVE",
                "disclaimer": "Trạng thái thực tế từ Google Search Console URL Inspection API.",
            }
        except Exception as exc:
            return {
                "url": norm_url,
                "property_used": active_property,
                "gsc_index_status": f"NOT_INSPECTED ({exc})",
                "data_label": "SNAPSHOT",
                "disclaimer": "Chưa kết nối OAuth LIVE để gọi URL Inspection API.",
            }
