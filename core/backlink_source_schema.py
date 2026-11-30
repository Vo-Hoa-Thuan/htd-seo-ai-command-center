"""Local V1.1 provider batches and observations. No production schema registration."""

DDL = (
    """CREATE TABLE IF NOT EXISTS backlink_source_batches (
        id TEXT PRIMARY KEY, provider TEXT NOT NULL, keyword TEXT NOT NULL, campaign_target TEXT NOT NULL,
        competitor TEXT NOT NULL, query TEXT NOT NULL, dataset TEXT NOT NULL,
        observed_on TEXT, imported_at TEXT NOT NULL, accepted INTEGER NOT NULL,
        errors_json TEXT NOT NULL
    )""",
    """CREATE TABLE IF NOT EXISTS backlink_source_evidence (
        batch_id TEXT NOT NULL REFERENCES backlink_source_batches(id) ON DELETE CASCADE,
        id TEXT NOT NULL, kind TEXT NOT NULL, source_url TEXT NOT NULL, domain TEXT NOT NULL,
        target_url TEXT NOT NULL, target_domain TEXT NOT NULL, evidence_url TEXT NOT NULL,
        title TEXT NOT NULL, context TEXT NOT NULL, anchor TEXT NOT NULL, rel_json TEXT NOT NULL,
        category TEXT NOT NULL,
        PRIMARY KEY (batch_id, id)
    )""",
    """CREATE INDEX IF NOT EXISTS backlink_source_scope
       ON backlink_source_batches(keyword, campaign_target, imported_at DESC, id)""",
)


def install_source_schema(conn):
    for statement in DDL:
        conn.execute(statement)
