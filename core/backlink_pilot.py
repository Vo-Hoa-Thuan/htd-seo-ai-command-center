"""Durable approval and budget for the sole controlled Backlink HTTP path."""

import hashlib
import json
import math
import os
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from time import monotonic, sleep, time
from urllib.parse import urlsplit
from uuid import uuid4

from core.backlink_pilot_scope import HOST_INTERVAL, PilotPlan
from scripts.offline_guard import network_isolated

_ROOT = Path(__file__).resolve().parents[1]
_POLICY = {"WP_READ_ONLY_MODE": "true", "ALLOW_AUTOPUBLISH": "false",
           "ALLOW_AUTO_OUTREACH": "false", "ALLOW_PAID_API": "false"}


class PilotError(PermissionError):
    """Stable codes without raw URLs, credentials, or exception strings."""


def bound_approval_hash(plan, workspace, stat, nonce):
    key = os.path.normcase(str(workspace))
    data = f"{plan.approval_hash}\n{key}\n{stat.st_dev}:{stat.st_ino}\n{nonce}"
    return hashlib.sha256(data.encode()).hexdigest()


class PilotLedger:
    def __init__(self, workspace, *, wall=time, clock=monotonic):
        offline = network_isolated()
        if not offline and (os.getenv("HTD_BACKLINK_PILOT_ISOLATED") != "1"
                            or wall is not time or clock is not monotonic):
            raise PilotError("PILOT_ISOLATION_REQUIRED")
        root = Path(workspace).resolve()
        if not root.is_dir() or root == _ROOT or _ROOT in root.parents:
            raise PilotError("PILOT_SEPARATE_WORKSPACE_REQUIRED")
        if not offline:
            app_db = Path(os.getenv("SQLITE_PATH", "")).resolve()
            if (app_db.parent != root or app_db.is_dir()
                    or os.getenv("DATABASE_URL") != "sqlite:///" + app_db.as_posix()):
                raise PilotError("PILOT_ISOLATION_REQUIRED")
            from core.config import _pilot_configuration

            if not _pilot_configuration:
                raise PilotError("PILOT_ISOLATION_REQUIRED")
        from core.backlink_storage import LocalBacklinkDatabase

        self.db = LocalBacklinkDatabase(Path(workspace))
        self.wall, self.clock = wall, clock
        self._workspace = root

    @contextmanager
    def _write(self):
        with self.db.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            yield conn

    @staticmethod
    def _review(actor, confirmed):
        from services.backlink_publication import Operator

        if type(actor) is not Operator or confirmed is not True:
            raise PilotError("PILOT_EXPLICIT_APPROVAL_REQUIRED")
        actor.require_reviewer()

    def approve(self, plan, *, actor, expected_hash, confirmed=False):
        self._review(actor, confirmed)
        with self._write() as conn:
            if expected_hash != self._approval_hash(conn, plan):
                raise PilotError("PILOT_APPROVAL_MISMATCH")
            if plan.expires <= self.wall():
                raise PilotError("PILOT_APPROVAL_EXPIRED")
            inserted = conn.execute("""INSERT OR IGNORE INTO backlink_pilots
                                     (id,binding,approval_hash,reviewer,seen_wall,seen_tick)
                                     VALUES (?,?,?,?,?,?)""",
                                    (plan.id, plan.serialized(), expected_hash, actor.identity,
                                     self.wall(), self.clock())).rowcount
            if not inserted:
                raise PilotError("PILOT_ID_ALREADY_USED")
            self._audit(conn, plan, "PILOT_APPROVED", "AUTHORIZED", {})
        return expected_hash

    def _approval_hash(self, conn, plan):
        if type(plan) is not PilotPlan:
            raise PilotError("PILOT_APPROVAL_MISMATCH")
        store = conn.execute("SELECT nonce FROM backlink_pilot_store WHERE id=1").fetchone()
        if store is None:
            raise PilotError("PILOT_STORE_IDENTITY_MISSING")
        stat = self.db.db_path.stat()
        return bound_approval_hash(plan, self._workspace, stat, store["nonce"])

    def _audit(self, conn, plan, action, status, payload):
        wall = self.wall()
        timestamp = datetime.fromtimestamp(wall, UTC) if math.isfinite(wall) else datetime.now(UTC)
        conn.execute("""INSERT INTO audit_logs(actor,action_type,entity_type,entity_id,details_json,status,created_at)
                     VALUES ('PILOT_LEDGER',?,'BACKLINK_PILOT',?,?,?,?)""",
                     (action, plan.id, json.dumps(payload, ensure_ascii=False), status,
                      timestamp.isoformat()))

    def approval_hash(self, plan):
        """Hash to show the reviewer. A copy or replacement store needs fresh approval."""
        with self.db.connect(write=False) as conn:
            return self._approval_hash(conn, plan)

    def _binding(self, conn, plan):
        expected = self._approval_hash(conn, plan)
        row = conn.execute("SELECT * FROM backlink_pilots WHERE id=?", (plan.id,)).fetchone()
        if row is None:
            raise PilotError("PILOT_APPROVAL_REQUIRED")
        if row["approval_hash"] != expected or row["binding"] != plan.serialized():
            raise PilotError("PILOT_APPROVAL_MISMATCH")
        return row

    @staticmethod
    def _runtime(plan):
        if plan.mode == "MOCK":
            if not network_isolated():
                raise PilotError("PILOT_MOCK_REQUIRES_OFFLINE_GUARD")
        elif (network_isolated() or os.getenv("HTD_OFFLINE_TESTING") == "1"
              or os.getenv("HTD_TEST_ISOLATION") == "1"
              or os.getenv("HTD_BACKLINK_PILOT_ISOLATED") != "1"
              or os.getenv("ALLOW_EXTERNAL_CRAWL") != "true"
              or any(os.getenv(name) != value for name, value in _POLICY.items())):
            raise PilotError("PILOT_LIVE_NOT_ENABLED")

    def _active(self, conn, plan, visit=None, *, record_clock=False):
        row = self._binding(conn, plan)
        if row["stopped"]:
            raise PilotError(row["stopped"])
        self._runtime(plan)
        wall, tick = self.wall(), self.clock()
        if not math.isfinite(wall) or not math.isfinite(tick) or wall < row["seen_wall"] or tick < row["seen_tick"]:
            raise PilotError("PILOT_CLOCK_ROLLBACK")
        remaining = plan.expires - wall
        if remaining <= 0:
            raise PilotError("PILOT_APPROVAL_EXPIRED")
        if row["started_wall"] is not None:
            remaining = min(remaining, row["started_wall"] + plan.limits.duration - wall,
                            row["started_tick"] + plan.limits.duration - tick)
            if remaining <= 0:
                raise PilotError("PILOT_DEADLINE")
        if visit is not None and not conn.execute("SELECT 1 FROM backlink_pilot_visits WHERE id=? AND pilot_id=?",
                                                  (visit, plan.id)).fetchone():
            raise PilotError("PILOT_VISIT_NOT_ACTIVE")
        if record_clock:
            conn.execute("UPDATE backlink_pilots SET seen_wall=?,seen_tick=? WHERE id=?", (wall, tick, plan.id))
        return remaining, wall, tick

    @staticmethod
    def _totals(conn, plan):
        return conn.execute("""SELECT COUNT(*) AS requests,COALESCE(SUM(charge),0) AS bytes FROM
                            backlink_pilot_requests WHERE pilot_id=?""", (plan.id,)).fetchone()

    @contextmanager
    def visit(self, plan, url):
        plan.authorize(url)
        identity = uuid4().hex
        with self._write() as conn:
            remaining, wall, tick = self._active(conn, plan, record_clock=True)
            totals = self._totals(conn, plan)
            if totals["requests"] >= plan.limits.requests or totals["bytes"] >= plan.limits.total_bytes:
                raise PilotError("PILOT_BUDGET_EXHAUSTED")
            slots = conn.execute("SELECT COUNT(*) FROM backlink_pilot_visits WHERE pilot_id=?", (plan.id,)).fetchone()[0]
            if slots >= plan.limits.concurrency:
                raise PilotError("PILOT_CONCURRENCY_EXHAUSTED")
            conn.execute("""UPDATE backlink_pilots SET started_wall=?,started_tick=?
                         WHERE id=? AND started_wall IS NULL""", (wall, tick, plan.id))
            conn.execute("INSERT INTO backlink_pilot_visits VALUES (?,?)", (identity, plan.id))
        try:
            yield _PilotVisit(self, plan, identity), min(remaining, plan.limits.duration)
        finally:
            with self._write() as conn:
                conn.execute("DELETE FROM backlink_pilot_visits WHERE id=? AND pilot_id=?", (identity, plan.id))

    def stop(self, plan, *, actor, confirmed=False, revoke=False):
        self._review(actor, confirmed)
        with self._write() as conn:
            self._binding(conn, plan)
            code = "PILOT_APPROVAL_REVOKED" if revoke else "PILOT_EMERGENCY_STOP"
            self._stop(conn, plan, code)

    def _stop(self, conn, plan, code):
        updated = conn.execute("""UPDATE backlink_pilots SET stopped=? WHERE id=? AND stopped!=?
                                AND stopped!='PILOT_APPROVAL_REVOKED'""", (code, plan.id, code)).rowcount
        if updated:
            self._audit(conn, plan, "PILOT_STOPPED", "STOPPED", {"reason": code})

    def status(self, plan):
        with self.db.connect(write=False) as conn:
            row = self._binding(conn, plan)
            counts = self._totals(conn, plan)
            slots = conn.execute("SELECT COUNT(*) FROM backlink_pilot_visits WHERE pilot_id=?", (plan.id,)).fetchone()[0]
            return {**dict(counts), "approval_hash": row["approval_hash"],
                    "active_visits": slots, "stopped": row["stopped"]}


class _PilotVisit:
    def __init__(self, ledger, plan, identity):
        self.ledger, self.plan, self.id = ledger, plan, identity

    def authorize(self, url, *, robots=False):
        return self.plan.authorize(url, robots=robots)

    def _capacity(self, conn):
        counts = self.ledger._totals(conn, self.plan)
        limits = self.plan.limits
        cap = min(limits.response_bytes, limits.total_bytes - counts["bytes"])
        if counts["requests"] >= limits.requests or cap <= 0:
            raise PilotError("PILOT_BUDGET_EXHAUSTED")
        return cap

    def _host_delay(self, conn, host, tick, *, exclude=""):
        if conn.execute("""SELECT 1 FROM backlink_pilot_requests WHERE pilot_id=? AND host=?
                           AND outcome='RESERVED' AND id!=? LIMIT 1""",
                        (self.plan.id, host, exclude)).fetchone():
            raise PilotError("PILOT_HOST_BUSY")
        send_end, retry_until = conn.execute(
            """SELECT MAX(COALESCE(e.send_ended_tick,r.sent_tick)), MAX(e.retry_until)
               FROM backlink_pilot_requests r LEFT JOIN backlink_pilot_request_evidence e
               ON r.id=e.request_id WHERE r.pilot_id=? AND r.host=? AND r.id!=?""",
            (self.plan.id, host, exclude),
        ).fetchone()
        if send_end is not None and tick < send_end:
            raise PilotError("PILOT_CLOCK_ROLLBACK")
        return max(0, (send_end + HOST_INTERVAL - tick) if send_end is not None else 0,
                   (retry_until - tick) if retry_until is not None else 0)

    @contextmanager
    def _host_slot(self, host, deadline, wait):
        while True:
            with self.ledger._write() as conn:
                remaining, _, tick = self.ledger._active(conn, self.plan, self.id, record_clock=True)
                cap = self._capacity(conn)
                delay = self._host_delay(conn, host, tick)
                budget = min(remaining, deadline - tick)
                if budget <= 0:
                    raise PilotError("FETCH_OVERALL_TIMEOUT")
                if not delay:
                    yield conn, cap, tick, tick + budget
                    return
            if delay > 10:
                raise PilotError("RATELIMIT_COOLDOWN")
            wait(min(delay, budget))
            if self.ledger.clock() == tick:
                raise PilotError("PILOT_CLOCK_STALLED")

    def ready(self, url, deadline, wait):
        with self._host_slot(urlsplit(url).hostname, deadline, wait) as (_, _, _, limit):
            return limit

    @contextmanager
    def reserve(self, url, address, *, robots, deadline=None, wait=sleep):
        url = self.authorize(url, robots=robots)
        deadline = self.ledger.clock() + 25 if deadline is None else deadline
        host = urlsplit(url).hostname
        with self._host_slot(host, deadline, wait) as (conn, cap, tick, limit):
            identity = uuid4().hex
            conn.execute("""INSERT INTO backlink_pilot_requests
                         (id,pilot_id,visit,url_hash,host,address,charge,reserved_tick) VALUES (?,?,?,?,?,?,?,?)""",
                         (identity, self.plan.id, self.id, hashlib.sha256(url.encode()).hexdigest(),
                          host, address, cap, tick))
            conn.execute("""INSERT INTO backlink_pilot_request_evidence(request_id,reserved_bytes)
                         VALUES(?,?)""", (identity, cap))
        attempt = _PilotRequest(self, identity, url, address, cap, limit)
        try:
            yield attempt
        finally:
            with self.ledger._write() as conn:
                if attempt.receipt is None:
                    # An intent with no durable send-end must retain ownership on restart.
                    conn.execute("""UPDATE backlink_pilot_requests SET outcome='FAILED' WHERE id=? AND
                                 (sent_tick IS NULL OR EXISTS(SELECT 1 FROM backlink_pilot_request_evidence
                                  WHERE request_id=? AND send_ended_tick IS NOT NULL))""", (identity, identity))
                else:
                    status, wire, decoded, retry_until = attempt.receipt
                    conn.execute("""UPDATE backlink_pilot_requests SET outcome='COMPLETE',status=?,charge=?
                                 WHERE id=? AND sent_tick IS NOT NULL""", (status, max(wire, decoded), identity))
                    conn.execute("""UPDATE backlink_pilot_request_evidence
                                 SET wire_bytes=?,decoded_bytes=?,retry_until=? WHERE request_id=?""",
                                 (wire, decoded, retry_until, identity))

    def restricted(self):
        with self.ledger._write() as conn:
            if not self.ledger._binding(conn, self.plan)["stopped"]:
                self.ledger._stop(conn, self.plan, "PILOT_REMOTE_RESTRICTION")

    def audit(self, action, status, payload):
        with self.ledger._write() as conn:
            self.ledger._binding(conn, self.plan)
            self.ledger._audit(conn, self.plan, action, status, payload)


class _PilotRequest:
    def __init__(self, visit, identity, url, address, cap, deadline):
        self.visit, self.id, self.url, self.address, self.cap = visit, identity, url, address, cap
        self.deadline = deadline
        self.receipt = None

    def remaining(self, url, address):
        if (url, address) != (self.url, self.address):
            raise PilotError("PILOT_TRANSPORT_MISMATCH")
        visit = self.visit
        with visit.ledger.db.connect(write=False) as conn:
            budget, _, tick = visit.ledger._active(conn, visit.plan, visit.id)
            self._reservation(conn)
            return self._budget(budget, tick)

    def _budget(self, remaining, tick):
        budget = min(remaining, self.deadline - tick)
        if budget <= 0:
            raise PilotError("FETCH_OVERALL_TIMEOUT")
        return budget

    def _reservation(self, conn):
        request = conn.execute("""SELECT * FROM backlink_pilot_requests WHERE id=? AND pilot_id=? AND visit=?
                                AND url_hash=? AND address=? AND charge=?""",
                               (self.id, self.visit.plan.id, self.visit.id, hashlib.sha256(self.url.encode()).hexdigest(),
                                self.address, self.cap)).fetchone()
        if request is None or request["outcome"] != "RESERVED" or request["sent_tick"] is not None:
            raise PilotError("PILOT_REQUEST_NOT_RESERVED")
        return request

    @contextmanager
    def dispatch(self, url, address):
        if (url, address) != (self.url, self.address):
            raise PilotError("PILOT_TRANSPORT_MISMATCH")
        visit = self.visit
        with visit.ledger._write() as conn:
            remaining, _, now = visit.ledger._active(conn, visit.plan, visit.id, record_clock=True)
            request = self._reservation(conn)
            if visit._host_delay(conn, request["host"], now, exclude=self.id):
                raise PilotError("PILOT_HOST_PACING")
            budget = self._budget(remaining, now)
            conn.execute("UPDATE backlink_pilot_requests SET sent_tick=? WHERE id=?", (now, self.id))
        # A committed one-shot intent holds the host. Never hold SQLite across the send.
        completed = False
        try:
            yield budget
            completed = True
        finally:
            self._end_send(completed)

    def _end_send(self, completed):
        visit = self.visit
        ledger = visit.ledger
        with ledger._write() as conn:
            row = ledger._binding(conn, visit.plan)
            wall, tick = ledger.wall(), ledger.clock()
            bad_clock = (not math.isfinite(wall) or not math.isfinite(tick)
                         or wall < row["seen_wall"] or tick < row["seen_tick"])
            if bad_clock and not row["stopped"]:
                ledger._stop(conn, visit.plan, "PILOT_CLOCK_ROLLBACK")
            elif not bad_clock:
                conn.execute("UPDATE backlink_pilots SET seen_wall=?,seen_tick=? WHERE id=?",
                             (wall, tick, visit.plan.id))
                conn.execute("""UPDATE backlink_pilot_request_evidence SET send_ended_tick=?,send_completed=?
                             WHERE request_id=?""", (tick, int(completed), self.id))
        if bad_clock:
            raise PilotError("PILOT_CLOCK_ROLLBACK")

    def measured(self, status, wire, decoded):
        if (type(status) is not int or not 100 <= status <= 599 or type(wire) is not int
                or type(decoded) is not int or not 0 <= wire <= self.cap or not 0 <= decoded <= self.cap):
            raise PilotError("PILOT_RESPONSE_TOO_LARGE")
        self.receipt = status, wire, decoded, None

    def defer(self, delay):
        if self.receipt is not None:
            self.receipt = (*self.receipt[:3], self.visit.ledger.clock() + delay)
