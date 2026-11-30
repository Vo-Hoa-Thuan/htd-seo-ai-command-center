"""Additive schema for the isolated backlink database."""

from core.backlink_campaign_schema import install_campaign_schema
from core.backlink_editorial_schema import install_editorial_schema

SCHEMA_VERSION = 2
DDL = (
    """CREATE TABLE IF NOT EXISTS backlink_domains (
        hostname TEXT PRIMARY KEY
    )""",
    """CREATE TABLE IF NOT EXISTS backlink_competitors (
        keyword TEXT NOT NULL, hostname TEXT NOT NULL REFERENCES backlink_domains(hostname),
        scope_url TEXT NOT NULL, created_at TEXT NOT NULL,
        PRIMARY KEY (keyword, hostname)
    )""",
    """CREATE TABLE IF NOT EXISTS backlink_runs (
        id TEXT PRIMARY KEY,
        kind TEXT NOT NULL CHECK(kind IN ('DISCOVERY','IMPORT','VERIFY','GAP')),
        label TEXT NOT NULL CHECK(label IN ('FIXTURE','MOCK','IMPORTED','BLOCKED')),
        provider TEXT NOT NULL, keyword TEXT NOT NULL, target TEXT NOT NULL, competitor TEXT NOT NULL,
        snapshot TEXT NOT NULL, status TEXT NOT NULL, evidence_json TEXT NOT NULL, created_at TEXT NOT NULL
    )""",
    """CREATE TABLE IF NOT EXISTS backlink_claims (
        run_id TEXT NOT NULL REFERENCES backlink_runs(id) ON DELETE CASCADE,
        hostname TEXT NOT NULL REFERENCES backlink_domains(hostname),
        source_url TEXT NOT NULL, target_url TEXT NOT NULL, anchor TEXT NOT NULL,
        rel TEXT NOT NULL, context TEXT NOT NULL, category TEXT NOT NULL, variants_json TEXT NOT NULL,
        PRIMARY KEY (run_id, hostname, source_url, target_url)
    )""",
    """CREATE TABLE IF NOT EXISTS backlink_observations (
        run_id TEXT NOT NULL REFERENCES backlink_runs(id) ON DELETE CASCADE,
        source_url TEXT NOT NULL, target_url TEXT NOT NULL,
        final_url TEXT NOT NULL, status TEXT NOT NULL, reason TEXT NOT NULL, http_status INTEGER,
        evidence_json TEXT NOT NULL, checked_epoch INTEGER NOT NULL,
        PRIMARY KEY (run_id, source_url, target_url)
    )""",
    """CREATE INDEX IF NOT EXISTS backlink_runs_scope
       ON backlink_runs(kind, keyword, target, competitor, created_at)""",
    """CREATE INDEX IF NOT EXISTS backlink_observation_cache
       ON backlink_observations(source_url, target_url, checked_epoch DESC)""",
    """CREATE TABLE IF NOT EXISTS backlink_monitors (
        id TEXT PRIMARY KEY, source_url TEXT NOT NULL, target_url TEXT NOT NULL,
        interval_seconds INTEGER NOT NULL CHECK(interval_seconds BETWEEN 900 AND 604800),
        next_due INTEGER NOT NULL, first_seen TEXT, last_seen TEXT,
        status TEXT NOT NULL CHECK(status IN ('UNVERIFIED','VERIFIED','CHANGED','LOST','BLOCKED')),
        last_evidence_json TEXT NOT NULL, failures INTEGER NOT NULL DEFAULT 0,
        UNIQUE(source_url, target_url)
    )""",
    """CREATE TABLE IF NOT EXISTS backlink_monitor_checks (
        id INTEGER PRIMARY KEY, monitor_id TEXT NOT NULL REFERENCES backlink_monitors(id) ON DELETE CASCADE,
        checked_at TEXT NOT NULL, status TEXT NOT NULL, evidence_json TEXT NOT NULL
    )""",
    """CREATE INDEX IF NOT EXISTS backlink_monitor_due ON backlink_monitors(next_due, id)""",
    """CREATE INDEX IF NOT EXISTS backlink_monitor_history ON backlink_monitor_checks(monitor_id, id DESC)""",
    """CREATE TABLE IF NOT EXISTS backlink_anchor_options (
        keyword TEXT NOT NULL, target_url TEXT NOT NULL, anchor TEXT NOT NULL,
        anchor_type TEXT NOT NULL, created_at TEXT NOT NULL,
        PRIMARY KEY(keyword, target_url, anchor)
    )""",
)


def migrate_fixture(db):
    """Called only by the private session fixture factory, outside the main app migration."""
    from core.backlink_storage import hold_fixture_path

    with hold_fixture_path(db.db_path), db.connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        apply_schema(conn)
        install_editorial_schema(conn)
        install_campaign_schema(conn)


def apply_schema(conn):
    version = conn.execute("PRAGMA user_version").fetchone()[0]
    if version not in (0, 1, SCHEMA_VERSION):
        raise ValueError("BACKLINK_SCHEMA_UNSUPPORTED")
    for ddl in DDL:
        conn.execute(ddl)
    conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
