"""Live XML Sitemap Crawler supporting `post-sitemap.xml`, Sitemap Index, and paginated sitemaps."""
import time
from typing import Any, Dict, List, Optional
from urllib.parse import urlparse
import xml.etree.ElementTree as ET
import requests

from core.config import settings
from core.db import DatabaseManager, db_manager, utc_now_iso
from core.logging_utils import get_logger
from core.normalization import extract_canonical_path, normalize_url

logger = get_logger("sitemap_crawler")


class LiveSitemapCrawler:
    """Fetches and parses XML sitemaps (`post-sitemap.xml`, `product-sitemap.xml`, `category-sitemap.xml`)."""

    def __init__(self, db: Optional[DatabaseManager] = None):
        self.db = db or db_manager
        self.allowed_host = urlparse(settings.target_website_url).netloc.lower().replace("www.", "")

    def _is_allowed_host(self, url: str) -> bool:
        netloc = urlparse(url).netloc.lower().replace("www.", "")
        return netloc == self.allowed_host

    def parse_xml_content(self, xml_text: str, source_label: str = "post-sitemap.xml") -> Dict[str, Any]:
        """Parse XML sitemap or sitemapindex string into URL entries or child sitemaps."""
        root = ET.fromstring(xml_text.strip())
        tag_lower = root.tag.lower()
        child_sitemaps: List[str] = []
        url_entries: List[Dict[str, Any]] = []

        if tag_lower.endswith("sitemapindex"):
            for sm in root.findall(".//{*}sitemap"):
                loc_el = sm.find("{*}loc")
                if loc_el is not None and loc_el.text:
                    loc_url = loc_el.text.strip()
                    if self._is_allowed_host(loc_url):
                        child_sitemaps.append(loc_url)
        else:
            for u_el in root.findall(".//{*}url"):
                loc_el = u_el.find("{*}loc")
                lastmod_el = u_el.find("{*}lastmod")
                images = u_el.findall(".//{*}image")
                if loc_el is not None and loc_el.text:
                    loc_url = normalize_url(loc_el.text.strip())
                    if self._is_allowed_host(loc_url):
                        url_entries.append(
                            {
                                "url": loc_url,
                                "normalized_url": loc_url,
                                "canonical_path": extract_canonical_path(loc_url),
                                "lastmod": lastmod_el.text.strip() if (lastmod_el is not None and lastmod_el.text) else "",
                                "image_count": len(images),
                                "sitemap_source": source_label,
                            }
                        )
        return {"child_sitemaps": child_sitemaps, "url_entries": url_entries}

    def _fetch_xml(self, url: str) -> Optional[str]:
        """Fetch XML từ URL, trả về text hoặc None nếu lỗi."""
        try:
            headers = {"User-Agent": settings.crawler_user_agent}
            resp = requests.get(url, headers=headers, timeout=settings.crawler_timeout_seconds)
            resp.raise_for_status()
            return resp.text
        except Exception as exc:
            logger.warning("Không fetch được sitemap %s: %s", url, exc)
            return None

    def _upsert_entries(self, conn: Any, entries: List[Dict[str, Any]], now_str: str) -> int:
        """Upsert danh sách URL entries vào DB, trả về số lượng đã xử lý."""
        count = 0
        for item in entries:
            conn.execute(
                """
                INSERT INTO sitemap_urls (
                    website_id, url, normalized_url, canonical_path, sitemap_source,
                    url_type, image_count, lastmod, is_active, discovered_at, last_seen_at
                )
                VALUES (1, ?, ?, ?, ?, 'post', ?, ?, 1, ?, ?)
                ON CONFLICT(url) DO UPDATE SET
                    image_count = excluded.image_count,
                    lastmod = excluded.lastmod,
                    sitemap_source = excluded.sitemap_source,
                    last_seen_at = excluded.last_seen_at
                """,
                (
                    item["url"],
                    item["normalized_url"],
                    item["canonical_path"],
                    item["sitemap_source"],
                    item["image_count"],
                    item["lastmod"],
                    now_str,
                    now_str,
                ),
            )
            count += 1
        return count

    def sync_live_sitemap(
        self,
        sitemap_url: Optional[str] = None,
        xml_override: Optional[str] = None,
        max_depth: int = 3,
    ) -> Dict[str, Any]:
        """
        Đồng bộ sitemap với hỗ trợ đệ quy đầy đủ:
        - Nếu URL trỏ tới sitemapindex → fetch từng child sitemap
        - Nếu URL trỏ tới urlset → đọc URL trực tiếp
        - Giới hạn max_depth để tránh vòng lặp vô hạn
        """
        target_url = sitemap_url or settings.target_sitemap_url
        if not self._is_allowed_host(target_url):
            raise ValueError(f"Chỉ cho phép đồng bộ sitemap thuộc domain {self.allowed_host}.")

        all_entries: List[Dict[str, Any]] = []
        all_child_sitemaps: List[str] = []
        visited_urls: set = set()

        def _crawl_sitemap(url: str, xml_text: Optional[str], depth: int) -> None:
            if depth > max_depth or url in visited_urls:
                return
            visited_urls.add(url)

            if xml_text is None:
                xml_text_fetched = self._fetch_xml(url)
                if xml_text_fetched is None:
                    return
            else:
                xml_text_fetched = xml_text

            try:
                parsed = self.parse_xml_content(xml_text_fetched, source_label=url)
            except Exception as exc:
                logger.warning("Lỗi parse sitemap %s: %s", url, exc)
                return

            # Thu thập URL entries từ urlset
            all_entries.extend(parsed["url_entries"])

            # Đệ quy vào child sitemaps (sitemapindex)
            for child_url in parsed["child_sitemaps"]:
                if child_url not in visited_urls:
                    all_child_sitemaps.append(child_url)
                    time.sleep(settings.crawler_rate_limit_seconds * 0.5)
                    _crawl_sitemap(child_url, None, depth + 1)

        try:
            _crawl_sitemap(target_url, xml_override, depth=1)

            now_str = utc_now_iso()
            upserted = 0
            with self.db.connect() as conn:
                upserted = self._upsert_entries(conn, all_entries, now_str)

            self.db.log_sync_run(
                sync_type="SYNC_LIVE_SITEMAP",
                source_name=target_url,
                status="SUCCESS",
                records_processed=len(all_entries),
                records_inserted=upserted,
                data_label="LIVE" if xml_override is None else "SNAPSHOT",
            )
            logger.info(
                "Sitemap crawl hoàn thành: %d URLs từ %d sitemap(s)",
                upserted, len(visited_urls),
            )
            return {
                "status": "SUCCESS",
                "sitemap_url": target_url,
                "urls_synced": upserted,
                "child_sitemaps": all_child_sitemaps,
                "sitemaps_visited": len(visited_urls),
            }

        except Exception as exc:
            logger.warning("Lỗi sync sitemap %s: %s", target_url, exc)
            self.db.log_sync_run(
                sync_type="SYNC_LIVE_SITEMAP",
                source_name=target_url,
                status="FALLBACK_SNAPSHOT",
                error_details=str(exc),
                data_label="SNAPSHOT",
            )
            return {
                "status": "FALLBACK_SNAPSHOT",
                "sitemap_url": target_url,
                "message": (
                    f"Không truy cập được sitemap trực tiếp ({exc}). "
                    "Hệ thống giữ nguyên dữ liệu Sitemap Snapshot hiện có trong DB và không làm gián đoạn ứng dụng."
                ),
            }
