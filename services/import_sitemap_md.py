"""Sitemap Markdown Snapshot Importer (`Markdown đã dán (1).md` - 182 URLs).
Strips Markdown table divider rows, deduplicates URLs, parses image counts & lastmod timestamps,
and seeds initial `sitemap_urls` and `crawled_pages` snapshot records.
"""
from pathlib import Path
import re
from typing import Any, Dict, List, Optional, Set

from core.db import DatabaseManager, db_manager, utc_now_iso
from core.logging_utils import get_logger
from core.normalization import extract_canonical_path, normalize_url

logger = get_logger("import_sitemap_md")

URL_PATTERN = re.compile(r"https?://htd\.net\.vn/[^\s\)\|\]]+", re.IGNORECASE)


def slug_to_readable_title(url: str) -> str:
    path = extract_canonical_path(url).strip("/")
    if not path:
        return "Trang chủ HTD Việt Nam"
    words = path.replace("-", " ").split()
    return " ".join(w.capitalize() if len(w) > 2 else w.upper() for w in words)


class SitemapMarkdownImporter:
    """Service to parse and import the scanned Markdown table snapshot of HTD blog URLs."""

    def __init__(self, db: Optional[DatabaseManager] = None):
        self.db = db or db_manager

    def import_markdown_snapshot(self, md_path: Path) -> Dict[str, Any]:
        md_path = Path(md_path)
        if not md_path.exists():
            raise FileNotFoundError(f"Không tìm thấy file Sitemap Markdown: {md_path}")

        lines = md_path.read_text(encoding="utf-8").splitlines()
        seen_urls: Set[str] = set()
        parsed_entries: List[Dict[str, Any]] = []
        skipped_divider_or_empty = 0
        duplicate_count = 0

        for line in lines:
            stripped = line.strip()
            if not stripped or re.match(r"^\|\s*-+\s*\|", stripped):
                skipped_divider_or_empty += 1
                continue

            match = URL_PATTERN.search(stripped)
            if not match:
                skipped_divider_or_empty += 1
                continue

            raw_url = match.group(0)
            norm_url = normalize_url(raw_url)
            if norm_url in seen_urls:
                duplicate_count += 1
                continue
            seen_urls.add(norm_url)

            cols = [c.strip() for c in stripped.strip("|").split("|")]
            img_count = 0
            lastmod = ""
            if len(cols) >= 2 and cols[1].isdigit():
                img_count = int(cols[1])
            if len(cols) >= 3:
                lastmod = cols[2]

            canonical_path = extract_canonical_path(norm_url)
            parsed_entries.append(
                {
                    "url": raw_url,
                    "normalized_url": norm_url,
                    "canonical_path": canonical_path,
                    "image_count": img_count,
                    "lastmod": lastmod,
                }
            )

        now_str = utc_now_iso()
        inserted = 0
        with self.db.connect() as conn:
            for item in parsed_entries:
                conn.execute(
                    """
                    INSERT INTO sitemap_urls (
                        website_id, url, normalized_url, canonical_path, sitemap_source,
                        url_type, image_count, lastmod, is_active, discovered_at, last_seen_at
                    )
                    VALUES (1, ?, ?, ?, ?, 'post', ?, ?, 1, ?, ?)
                    ON CONFLICT(url) DO UPDATE SET
                        normalized_url = excluded.normalized_url,
                        canonical_path = excluded.canonical_path,
                        image_count = excluded.image_count,
                        lastmod = excluded.lastmod,
                        last_seen_at = excluded.last_seen_at
                    """,
                    (
                        item["normalized_url"],
                        item["normalized_url"],
                        item["canonical_path"],
                        md_path.name,
                        item["image_count"],
                        item["lastmod"],
                        now_str,
                        now_str,
                    ),
                )

                # Also seed baseline snapshot into crawled_pages if not yet crawled live
                inferred_title = slug_to_readable_title(item["normalized_url"])
                conn.execute(
                    """
                    INSERT INTO crawled_pages (
                        website_id, url, normalized_url, canonical_path, http_status,
                        final_url, canonical_url, in_sitemap, title, h1, image_count,
                        technical_indexability, gsc_index_status, crawled_at
                    )
                    VALUES (1, ?, ?, ?, 200, ?, ?, 1, ?, ?, ?, 'SNAPSHOT_IN_SITEMAP', 'NOT_INSPECTED', ?)
                    ON CONFLICT(url) DO UPDATE SET
                        in_sitemap = 1,
                        image_count = excluded.image_count
                    """,
                    (
                        item["normalized_url"],
                        item["normalized_url"],
                        item["canonical_path"],
                        item["normalized_url"],
                        item["normalized_url"],
                        inferred_title,
                        inferred_title,
                        item["image_count"],
                        now_str,
                    ),
                )
                inserted += 1

        self.db.log_sync_run(
            sync_type="IMPORT_SITEMAP_MARKDOWN",
            source_name=md_path.name,
            status="SUCCESS",
            records_processed=len(lines),
            records_inserted=inserted,
            data_label="SNAPSHOT",
        )
        return {
            "status": "SUCCESS",
            "source_file": md_path.name,
            "total_lines": len(lines),
            "unique_urls_imported": len(parsed_entries),
            "duplicates_removed": duplicate_count,
            "skipped_headers_or_dividers": skipped_divider_or_empty,
            "snapshot_note": (
                "182 URL là snapshot tại thời điểm quét; hệ thống tự động cập nhật thêm khi đồng bộ live post-sitemap.xml."
            ),
        }
