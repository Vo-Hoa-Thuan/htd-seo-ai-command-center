"""Pilot authorization and durable attempt accounting in the isolated store."""

_DDL = (
    """CREATE TABLE IF NOT EXISTS backlink_pilot_store (
        id INTEGER PRIMARY KEY CHECK(id=1), nonce TEXT NOT NULL
    )""",
    "INSERT OR IGNORE INTO backlink_pilot_store VALUES(1,lower(hex(randomblob(32))))",
    """CREATE TABLE IF NOT EXISTS backlink_pilots (
        id TEXT PRIMARY KEY, binding TEXT NOT NULL, approval_hash TEXT NOT NULL,
        reviewer TEXT NOT NULL, started_wall REAL, started_tick REAL,
        seen_wall REAL NOT NULL, seen_tick REAL NOT NULL, stopped TEXT NOT NULL DEFAULT ''
    )""",
    """CREATE TABLE IF NOT EXISTS backlink_pilot_visits (
        id TEXT PRIMARY KEY, pilot_id TEXT NOT NULL REFERENCES backlink_pilots(id)
    )""",
    """CREATE TABLE IF NOT EXISTS backlink_pilot_requests (
        id TEXT PRIMARY KEY, pilot_id TEXT NOT NULL REFERENCES backlink_pilots(id),
        visit TEXT NOT NULL, url_hash TEXT NOT NULL, host TEXT NOT NULL, address TEXT NOT NULL,
        charge INTEGER NOT NULL CHECK(charge>=0), reserved_tick REAL NOT NULL, sent_tick REAL,
        outcome TEXT NOT NULL DEFAULT 'RESERVED', status INTEGER
    )""",
    "CREATE INDEX IF NOT EXISTS backlink_pilot_request_scope ON backlink_pilot_requests(pilot_id,host,sent_tick)",
    """CREATE TABLE IF NOT EXISTS backlink_pilot_request_evidence (
        request_id TEXT PRIMARY KEY REFERENCES backlink_pilot_requests(id),
        reserved_bytes INTEGER NOT NULL CHECK(reserved_bytes>0),
        send_ended_tick REAL, send_completed INTEGER CHECK(send_completed IN (0,1)),
        wire_bytes INTEGER, decoded_bytes INTEGER, retry_until REAL
    )""",
)


def install_pilot_schema(conn):
    for statement in _DDL:
        conn.execute(statement)
