"""Google PageSpeed Insights / CrUX Connector with Lab vs Field separation and missing-data labels."""
from typing import Any, Dict, Optional
import requests

from core.config import settings
from core.db import DatabaseManager, db_manager, utc_now_iso
from core.logging_utils import get_logger
from core.normalization import normalize_url

logger = get_logger("pagespeed_connector")


class PageSpeedConnector:
    """Connector for PageSpeed Insights API v5 (Mobile & Desktop) separating Lighthouse Lab vs CrUX Field data."""

    API_ENDPOINT = "https://www.googleapis.com/pagespeedonline/v5/runPagespeed"

    def __init__(self, db: Optional[DatabaseManager] = None, api_key: Optional[str] = None):
        self.db = db or db_manager
        self.api_key = api_key if api_key is not None else settings.pagespeed_api_key

    def analyze_url(
        self,
        url: str,
        strategy: str = "mobile",
        mock_data: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        norm_url = normalize_url(url)
        strategy = strategy.lower() if strategy.lower() in ("mobile", "desktop") else "mobile"

        if mock_data is not None:
            lab_score = int(mock_data.get("lighthouse_performance_score", 78))
            has_crux = bool(mock_data.get("has_crux_field_data", False))
            source_label = "Lighthouse Lab + CrUX Field (DEMO)" if has_crux else "Lighthouse Lab (CrUX Field: THIẾU DỮ LIỆU - DEMO)"
            return {
                "url": norm_url,
                "strategy": strategy,
                "lighthouse_lab_score": lab_score,
                "crux_field_status": "AVAILABLE" if has_crux else "MISSING_FIELD_DATA (Origin/URL chưa đủ mẫu CrUX)",
                "lcp_lab_ms": mock_data.get("lcp_lab_ms", 2450),
                "cls_lab": mock_data.get("cls_lab", 0.04),
                "inp_field_ms": mock_data.get("inp_field_ms") if has_crux else "KHÔNG CÓ DỮ LIỆU FIELD",
                "data_source": source_label,
                "analyzed_at": utc_now_iso(),
            }

        params = {"url": norm_url, "strategy": strategy, "category": "performance"}
        if self.api_key:
            params["key"] = self.api_key

        try:
            resp = requests.get(self.API_ENDPOINT, params=params, timeout=25)
            resp.raise_for_status()
            payload = resp.json()
            lh = payload.get("lighthouseResult", {})
            perf_cat = lh.get("categories", {}).get("performance", {})
            score = int(round(float(perf_cat.get("score", 0.0)) * 100))
            loading_exp = payload.get("loadingExperience", {})
            has_field = bool(loading_exp.get("metrics"))
            return {
                "url": norm_url,
                "strategy": strategy,
                "lighthouse_lab_score": score,
                "crux_field_status": "AVAILABLE (CrUX Field Data)" if has_field else "MISSING_FIELD_DATA (Chưa đủ dữ liệu CrUX thực tế)",
                "data_source": "Google PSI API Live",
                "analyzed_at": utc_now_iso(),
            }
        except Exception as exc:
            logger.warning("PageSpeed Insights API unavailable for %s: %s", norm_url, exc)
            return {
                "url": norm_url,
                "strategy": strategy,
                "lighthouse_lab_score": None,
                "crux_field_status": "API_UNAVAILABLE (Chưa cấu hình PAGESPEED_API_KEY hoặc không có kết nối mạng)",
                "data_source": "UNAVAILABLE",
                "analyzed_at": utc_now_iso(),
            }
