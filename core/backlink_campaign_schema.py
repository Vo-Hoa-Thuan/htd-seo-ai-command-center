"""Campaign jobs and checkpoints in the isolated Backlink SQLite store."""

_DDL = (
    """CREATE TABLE IF NOT EXISTS backlink_campaigns (
        id TEXT PRIMARY KEY, name TEXT NOT NULL, keyword TEXT NOT NULL, target_url TEXT NOT NULL,
        priority INTEGER NOT NULL, audience TEXT NOT NULL, config TEXT NOT NULL,
        budget_tokens INTEGER NOT NULL, budget_cents INTEGER NOT NULL,
        state TEXT NOT NULL CHECK(state IN ('ACTIVE','PAUSED','CANCELLED')),
        created_at TEXT NOT NULL, UNIQUE(keyword,target_url)
    )""",
    """CREATE TABLE IF NOT EXISTS backlink_campaign_jobs (
        id TEXT PRIMARY KEY, campaign_id TEXT NOT NULL REFERENCES backlink_campaigns(id),
        slot TEXT NOT NULL, stage TEXT NOT NULL, predecessor TEXT REFERENCES backlink_campaign_jobs(id),
        state TEXT NOT NULL CHECK(state IN ('QUEUED','RUNNING','WAITING','SUCCEEDED','FAILED','CANCELLED')),
        attempts INTEGER NOT NULL DEFAULT 0, available_at INTEGER NOT NULL, owner TEXT,
        lease_until INTEGER, deadline INTEGER, heartbeat INTEGER, result TEXT NOT NULL DEFAULT '{}',
        reason TEXT NOT NULL DEFAULT '', cancel_requested INTEGER NOT NULL DEFAULT 0, UNIQUE(campaign_id,slot,stage)
    )""",
    """CREATE INDEX IF NOT EXISTS idx_backlink_campaign_due
       ON backlink_campaign_jobs(state,available_at,campaign_id)""",
    """CREATE TABLE IF NOT EXISTS backlink_campaign_events (
        id INTEGER PRIMARY KEY, campaign_id TEXT REFERENCES backlink_campaigns(id),
        job_id TEXT REFERENCES backlink_campaign_jobs(id), stage TEXT NOT NULL,
        event TEXT NOT NULL, reason TEXT NOT NULL, at INTEGER NOT NULL
    )""",
    """CREATE INDEX IF NOT EXISTS idx_backlink_campaign_events
       ON backlink_campaign_events(campaign_id,id DESC)""",
    """CREATE TABLE IF NOT EXISTS backlink_campaign_schedules (
        campaign_id TEXT NOT NULL REFERENCES backlink_campaigns(id), kind TEXT NOT NULL,
        hour INTEGER NOT NULL, minute INTEGER NOT NULL, weekday INTEGER NOT NULL,
        enabled INTEGER NOT NULL CHECK(enabled IN (0,1)), last_slot TEXT,
        PRIMARY KEY(campaign_id,kind)
    )""",
    """CREATE TABLE IF NOT EXISTS backlink_campaign_runtime (
        id INTEGER PRIMARY KEY CHECK(id=1), stopped INTEGER NOT NULL CHECK(stopped IN (0,1))
    )""",
    """CREATE TABLE IF NOT EXISTS backlink_campaign_links (
        campaign_id TEXT NOT NULL REFERENCES backlink_campaigns(id),
        source_url TEXT NOT NULL, target_url TEXT NOT NULL, opportunity TEXT NOT NULL,
        PRIMARY KEY(campaign_id,source_url,target_url)
    )""",
    """CREATE TABLE IF NOT EXISTS backlink_campaign_monitors (
        campaign_id TEXT NOT NULL REFERENCES backlink_campaigns(id),
        monitor_id TEXT NOT NULL REFERENCES backlink_monitors(id), PRIMARY KEY(campaign_id,monitor_id)
    )""",
    """CREATE TABLE IF NOT EXISTS backlink_campaign_costs (
        job_id TEXT PRIMARY KEY REFERENCES backlink_campaign_jobs(id),
        campaign_id TEXT NOT NULL REFERENCES backlink_campaigns(id), day TEXT NOT NULL,
        tokens INTEGER NOT NULL, cents INTEGER NOT NULL
    )""",
    """CREATE TABLE IF NOT EXISTS backlink_campaign_growth (
        id TEXT PRIMARY KEY, campaign_id TEXT NOT NULL REFERENCES backlink_campaigns(id),
        source TEXT NOT NULL, label TEXT NOT NULL, start TEXT NOT NULL, end TEXT NOT NULL,
        payload TEXT NOT NULL
    )""",
)


def install_campaign_schema(conn):
    for statement in _DDL:
        conn.execute(statement)
