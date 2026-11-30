"""Local Backlink extensions which do not change the discovery schema version."""
from core.models import DDL_STATEMENTS

EDITORIAL_DDL = (
    """CREATE TABLE IF NOT EXISTS backlink_editorial_drafts (
        id TEXT PRIMARY KEY, opportunity TEXT NOT NULL, revision INTEGER NOT NULL,
        payload TEXT NOT NULL, fingerprint TEXT NOT NULL, qa TEXT NOT NULL, created_at TEXT NOT NULL
    )""",
    """CREATE TABLE IF NOT EXISTS backlink_editorial_revisions (
        draft_id TEXT REFERENCES backlink_editorial_drafts(id), revision INTEGER,
        payload TEXT NOT NULL, fingerprint TEXT NOT NULL, qa TEXT NOT NULL, created_at TEXT NOT NULL,
        PRIMARY KEY(draft_id, revision)
    )""",
    """CREATE TABLE IF NOT EXISTS backlink_publish_approvals (
        id TEXT PRIMARY KEY, draft_id TEXT NOT NULL REFERENCES backlink_editorial_drafts(id),
        revision INTEGER NOT NULL, fingerprint TEXT NOT NULL, action TEXT NOT NULL, account TEXT NOT NULL,
        destination TEXT NOT NULL, post_id TEXT NOT NULL, mode TEXT NOT NULL CHECK(mode='MOCK'),
        actor TEXT NOT NULL, expires INTEGER NOT NULL, revoked INTEGER NOT NULL DEFAULT 0
    )""",
    """CREATE TABLE IF NOT EXISTS backlink_publish_jobs (
        id TEXT PRIMARY KEY, approval_id TEXT NOT NULL REFERENCES backlink_publish_approvals(id),
        draft_id TEXT NOT NULL, state TEXT NOT NULL, receipt TEXT NOT NULL, updated_at TEXT NOT NULL
    )""",
    """CREATE TABLE IF NOT EXISTS backlink_publish_control (
        id INTEGER PRIMARY KEY CHECK(id=1), stopped INTEGER NOT NULL
    )""",
    """CREATE TABLE IF NOT EXISTS backlink_outreach_partners (
        id TEXT PRIMARY KEY, domain TEXT NOT NULL, email TEXT NOT NULL UNIQUE, source_url TEXT NOT NULL,
        status TEXT NOT NULL, follow_up TEXT, suppressed INTEGER NOT NULL DEFAULT 0
    )""",
    """CREATE TABLE IF NOT EXISTS backlink_outreach_history (
        id INTEGER PRIMARY KEY, partner_id TEXT NOT NULL REFERENCES backlink_outreach_partners(id),
        event TEXT NOT NULL, detail TEXT NOT NULL, created_at TEXT NOT NULL,
        UNIQUE(partner_id, event, detail)
    )""",
    """CREATE TABLE IF NOT EXISTS backlink_outreach_drafts (
        id TEXT PRIMARY KEY, partner_id TEXT NOT NULL REFERENCES backlink_outreach_partners(id),
        draft_id TEXT NOT NULL REFERENCES backlink_editorial_drafts(id),
        fingerprint TEXT NOT NULL, status TEXT NOT NULL, receipt TEXT UNIQUE,
        UNIQUE(partner_id, draft_id), UNIQUE(partner_id, fingerprint)
    )""",
    """CREATE TABLE IF NOT EXISTS backlink_generation_cache (
        key TEXT PRIMARY KEY, tokens INTEGER NOT NULL, created_at TEXT NOT NULL, state TEXT NOT NULL, body TEXT
    )""",
    """CREATE TABLE IF NOT EXISTS backlink_generation_ledger (
        id INTEGER PRIMARY KEY, cache_key TEXT NOT NULL, tokens INTEGER NOT NULL, created_at TEXT NOT NULL
    )""",
    """CREATE TABLE IF NOT EXISTS backlink_mock_tokens (account TEXT PRIMARY KEY, encrypted BLOB NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS backlink_mock_posts (
        id TEXT PRIMARY KEY, platform TEXT NOT NULL, account TEXT NOT NULL, destination TEXT NOT NULL,
        fingerprint TEXT NOT NULL, status TEXT NOT NULL, url TEXT NOT NULL
    )""",
    """CREATE TABLE IF NOT EXISTS backlink_mock_responses (
        request_key TEXT PRIMARY KEY, post_id TEXT NOT NULL, receipt TEXT NOT NULL
    )""",
)


def install_editorial_schema(conn):
    for ddl in EDITORIAL_DDL:
        conn.execute(ddl)
    for name in ("integration_settings", "automation_leases", "token_usage_log"):
        conn.execute(DDL_STATEMENTS[name])
