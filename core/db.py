"""Database connection, initialization, schema migration, and query utilities (V4)."""
from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sqlite3
import tempfile
from typing import Any, Dict, Generator, List, Optional, Tuple

from core.config import settings
from core.logging_utils import get_logger
from core.models import DDL_STATEMENTS, REQUIRED_TABLES

logger = get_logger("htd_db")


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")


class DatabaseManager:
    """Thread-safe SQLite / SQLAlchemy-compatible database manager for all 21 HTD tables."""

    def __init__(self, db_path: Optional[Path] = None):
        self.db_path = Path(db_path) if db_path else settings.sqlite_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        path_hash = hashlib.md5(str(self.db_path.resolve()).encode("utf-8")).hexdigest()[:10]
        self._temp_mirror_path = Path(tempfile.gettempdir()) / f"htd_seo_{path_hash}_{self.db_path.name}"
        self._use_temp_mirror: Optional[bool] = None

    def _resolve_active_db_path(self) -> Path:
        # A transient lock must never silently fork the database and copy it back.
        return self.db_path

    def sync_mirror_to_target(self) -> None:
        """Compatibility hook; all operations now use the original SQLite file."""

    @contextmanager
    def connect(self, write: bool = True) -> Generator[sqlite3.Connection, None, None]:
        active_path = self._resolve_active_db_path()
        conn = sqlite3.connect(str(active_path), timeout=5.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        try:
            yield conn
            if write:
                conn.commit()
        except Exception:
            if write:
                conn.rollback()
            raise
        finally:
            conn.close()
            if write:
                self.sync_mirror_to_target()

    def init_db(self) -> List[str]:
        """Initialize all 21 required tables, apply safe V4 column migrations, and seed HTD website record."""
        created_tables: List[str] = []
        with self.connect(write=True) as conn:
            for table_name in REQUIRED_TABLES:
                ddl = DDL_STATEMENTS[table_name]
                conn.execute(ddl)
                created_tables.append(table_name)

            # Safe V3/V4/V5 migrations for existing SQLite databases
            for alter_sql in [
                "ALTER TABLE article_drafts ADD COLUMN mock_post_id INTEGER;",
                "ALTER TABLE article_drafts ADD COLUMN wp_theme_renders_h1 INTEGER DEFAULT 0;",
                "ALTER TABLE article_drafts ADD COLUMN staged_update_diff TEXT DEFAULT '';",
                "ALTER TABLE wordpress_posts ADD COLUMN is_mock INTEGER DEFAULT 0;",
                "ALTER TABLE crawled_pages ADD COLUMN body_text TEXT DEFAULT '';",
                "ALTER TABLE workflow_jobs ADD COLUMN started_at TEXT;",
                "ALTER TABLE workflow_jobs ADD COLUMN finished_at TEXT;",
            ]:
                try:
                    conn.execute(alter_sql)
                except sqlite3.OperationalError as exc:
                    if "duplicate column name" not in str(exc).lower():
                        raise

            conn.execute(
                """
                INSERT INTO websites (id, domain, name, sitemap_url, wp_base_url, gsc_property, ga4_property_id, updated_at)
                VALUES (1, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(domain) DO UPDATE SET
                    sitemap_url = excluded.sitemap_url,
                    wp_base_url = excluded.wp_base_url,
                    updated_at = excluded.updated_at
                WHERE websites.sitemap_url IS NOT excluded.sitemap_url
                   OR websites.wp_base_url IS NOT excluded.wp_base_url
                """,
                (
                    "htd.net.vn",
                    "HTD Việt Nam",
                    settings.target_sitemap_url,
                    settings.wp_base_url,
                    settings.gsc_site_url,
                    settings.ga4_property_id,
                    utc_now_iso(),
                ),
            )

            default_services = [
                ("google_search_console", "DISCONNECTED", "SNAPSHOT"),
                ("google_analytics_4", "DISCONNECTED", "SNAPSHOT"),
                ("wordpress_rest_api", "DISCONNECTED", "DRAFT_ONLY"),
                ("gemini_llm_api", "CONNECTED" if settings.gemini_api_key else "DISCONNECTED", "RULE_ASSISTED"),
                ("pagespeed_insights", "CONNECTED" if settings.pagespeed_api_key else "DISCONNECTED", "ON_DEMAND"),
            ]
            for svc, st, mode in default_services:
                conn.execute(
                    """
                    INSERT INTO integration_settings (website_id, service_name, status, data_mode, updated_at)
                    VALUES (1, ?, ?, ?, ?)
                    ON CONFLICT(service_name) DO NOTHING
                    """,
                    (svc, st, mode, utc_now_iso()),
                )

        logger.info("Initialized %d database tables at %s", len(created_tables), self.db_path)
        return created_tables

    def list_tables(self) -> List[str]:
        with self.connect(write=False) as conn:
            rows = conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' AND name != '_io_probe' ORDER BY name"
            ).fetchall()
            return [r["name"] for r in rows]

    def fetch_all(self, query: str, params: Tuple[Any, ...] = ()) -> List[Dict[str, Any]]:
        with self.connect(write=False) as conn:
            rows = conn.execute(query, params).fetchall()
            return [dict(r) for r in rows]

    def fetch_one(self, query: str, params: Tuple[Any, ...] = ()) -> Optional[Dict[str, Any]]:
        with self.connect(write=False) as conn:
            row = conn.execute(query, params).fetchone()
            return dict(row) if row else None

    def execute(self, query: str, params: Tuple[Any, ...] = ()) -> int:
        with self.connect(write=True) as conn:
            cur = conn.execute(query, params)
            return cur.lastrowid or cur.rowcount

    def log_audit(
        self,
        actor: str,
        action_type: str,
        entity_type: str,
        entity_id: str = "",
        details: Optional[Dict[str, Any]] = None,
        status: str = "SUCCESS",
    ) -> None:
        with self.connect(write=True) as conn:
            conn.execute(
                """
                INSERT INTO audit_logs (actor, action_type, entity_type, entity_id, details_json, status, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    actor,
                    action_type,
                    entity_type,
                    str(entity_id),
                    json.dumps(details or {}, ensure_ascii=False),
                    status,
                    utc_now_iso(),
                ),
            )

    def log_sync_run(
        self,
        sync_type: str,
        source_name: str,
        status: str,
        records_processed: int = 0,
        records_inserted: int = 0,
        records_updated: int = 0,
        data_label: str = "SNAPSHOT",
        error_details: str = "",
    ) -> int:
        with self.connect(write=True) as conn:
            cur = conn.execute(
                """
                INSERT INTO sync_runs (
                    website_id, sync_type, source_name, data_label, status,
                    records_processed, records_inserted, records_updated, error_details,
                    started_at, finished_at
                )
                VALUES (1, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    sync_type,
                    source_name,
                    data_label,
                    status,
                    records_processed,
                    records_inserted,
                    records_updated,
                    error_details,
                    utc_now_iso(),
                    utc_now_iso(),
                ),
            )
            return int(cur.lastrowid)


db_manager = DatabaseManager()
