"""Local campaign configuration, fenced queue, and calendar scheduling."""
import json
import re
import uuid
from datetime import timedelta
from zoneinfo import ZoneInfo

from core.approvals import content_binding_hash
from core.backlink_urls import normalize_external_url, safe_url_record
from services.backlink_editorial import DAILY_LIMIT, MONTHLY_LIMIT, TASK_LIMIT, _text
from services.backlink_evidence import (
    ANDROID,
    CAMERA,
    hostname,
    htd_target,
    keyword_key,
)

STAGES = ("DISCOVERY", "GAP", "SCORING", "FILTER", "RANK", "PROPOSAL", "QA", "APPROVAL", "PUBLISHER",
          "MONITORING", "REPORT")
SCHEDULES = {
    "DAILY_DISCOVERY": ("DISCOVERY", False), "DAILY_VERIFICATION": ("MONITORING", False),
    "WEEKLY_COMPETITOR": ("GAP", True), "WEEKLY_CONTENT": ("PROPOSAL", True),
    "WEEKLY_GROWTH": ("REPORT", True), "LOST_ALERT": ("LOST_ALERT", False),
    "APPROVAL_REMINDER": ("APPROVAL_REMINDER", False), "FAILED_NOTIFICATION": ("FAILED_NOTIFICATION", False),
}
LOCAL_TZ = ZoneInfo("Asia/Ho_Chi_Minh")
LEASE, TIMEOUT, MAX_ATTEMPTS = 35, 90, 3


def _decoded(row, field):
    result = dict(row)
    result[field] = json.loads(result[field])
    return safe_url_record(result)


class CampaignQueue:
    def __init__(self, engine):
        self.engine, self.db = engine, engine.db

    def _now(self):
        return int(self.engine.now().timestamp())

    def local_now(self):
        return self.engine.now().astimezone(LOCAL_TZ)

    def _event(self, conn, campaign, job, stage, event, reason=""):
        conn.execute("""INSERT INTO backlink_campaign_events(campaign_id,job_id,stage,event,reason,at)
                     VALUES (?,?,?,?,?,?)""", (campaign, job, stage, event, reason, self._now()))

    def create(self, name, keyword, target, *, priority=2, audience="Chủ xe", competitors=(), sources=("FIXTURE",),
               channels=("WORDPRESS",), budget_tokens=4000, budget_cents=0, existing_id=None):
        name, key, url = _text(name, 120), keyword_key(_text(keyword, 160)), htd_target(target)
        audience = _text(audience, 180)
        if not all((name, key, audience)) or type(priority) is not int or not 1 <= priority <= 5:
            raise ValueError("CAMPAIGN_FIELDS_INVALID")
        if (type(budget_tokens) is not int or not 0 <= budget_tokens <= MONTHLY_LIMIT
                or type(budget_cents) is not int or budget_cents != 0):
            raise ValueError("CAMPAIGN_BUDGET_INVALID")
        if (not 1 <= len(sources) <= 2 or set(sources) - {"FIXTURE", "LOCAL_CSV"}
                or not 1 <= len(channels) <= 4 or set(channels) - {"WORDPRESS", "BLOGGER", "OTOSAIGON", "TINHTE"}
                or len(competitors) > 5):
            raise ValueError("CAMPAIGN_SCOPE_INVALID")
        hosts = []
        for value in competitors:
            destination = normalize_external_url(value if "://" in value else f"https://{value}")
            host = hostname(destination)
            if host.removeprefix("www.") == "htd.net.vn" or host.endswith(".htd.net.vn"):
                raise ValueError("CAMPAIGN_COMPETITOR_INVALID")
            hosts.append(host)
        config = json.dumps({"competitors": sorted(set(hosts)), "sources": list(dict.fromkeys(sources)),
                             "channels": list(dict.fromkeys(channels)), "content_plan": {"kind": "EDITORIAL",
                             "cadence": "WEEKLY_PROPOSALS"}}, ensure_ascii=False)
        identity = content_binding_hash([key, url])
        with self.db.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            if existing_id is not None:
                # Keyword/target are the immutable attribution scope of an existing campaign.
                current = conn.execute("SELECT id FROM backlink_campaigns WHERE id=? AND state!='CANCELLED'", (existing_id,)).fetchone()
                if identity != existing_id or not current:
                    raise ValueError("CAMPAIGN_SCOPE_IMMUTABLE")
                if conn.execute("SELECT 1 FROM backlink_campaign_jobs WHERE campaign_id=? AND state='RUNNING'", (identity,)).fetchone():
                    raise PermissionError("CAMPAIGN_BUSY")
                conn.execute("""UPDATE backlink_campaigns SET name=?,priority=?,audience=?,config=?,budget_tokens=?,
                             budget_cents=? WHERE id=?""",
                             (name, priority, audience, config, budget_tokens, budget_cents, identity))
                self._event(conn, identity, None, "CAMPAIGN", "UPDATED")
            else:
                changed = conn.execute("INSERT OR IGNORE INTO backlink_campaigns VALUES (?,?,?,?,?,?,?,?,?,'ACTIVE',?)",
                                       (identity, name, key, url, priority, audience, config, budget_tokens,
                                        budget_cents, self.engine.now().isoformat())).rowcount
                if changed:
                    self._event(conn, identity, None, "CAMPAIGN", "CREATED")
        return identity

    def seed_defaults(self):
        return (
            self.create("Camera hành trình ô tô", "camera hành trình ô tô", CAMERA, priority=1),
            self.create("Android Box ô tô", "android box ô tô", ANDROID, priority=2),
        )

    def campaigns(self):
        return [_decoded(row, "config") for row in self.db.fetch_all(
            "SELECT * FROM backlink_campaigns ORDER BY priority,id LIMIT 200"
        )]

    def get(self, campaign):
        row = self.db.fetch_one("SELECT * FROM backlink_campaigns WHERE id=?", (campaign,))
        if not row:
            raise ValueError("UNKNOWN_CAMPAIGN")
        return _decoded(row, "config")

    def jobs(self, campaign):
        return [_decoded(row, "result") for row in self.db.fetch_all(
            "SELECT * FROM backlink_campaign_jobs WHERE campaign_id=? ORDER BY slot DESC,rowid LIMIT 150", (campaign,)
        )]

    def events(self, campaign):
        return self.db.fetch_all("SELECT * FROM backlink_campaign_events WHERE campaign_id=? ORDER BY id DESC LIMIT 100",
                                 (campaign,))

    def _enqueue(self, conn, campaign, slot, stage, predecessor=None):
        key = content_binding_hash([campaign, slot, stage])
        inserted = conn.execute("""INSERT OR IGNORE INTO backlink_campaign_jobs
                                (id,campaign_id,slot,stage,predecessor,state,available_at)
                                VALUES (?,?,?,?,?,'QUEUED',?)""",
                                (key, campaign, slot, stage, predecessor, self._now())).rowcount
        if inserted:
            self._event(conn, campaign, key, stage, "QUEUED")
        elif predecessor:
            conn.execute("""UPDATE backlink_campaign_jobs SET predecessor=? WHERE id=? AND predecessor IS NULL
                         AND state IN ('QUEUED','WAITING')""", (predecessor, key))
        return key

    def enqueue(self, campaign, stage="ALL"):
        if stage != "ALL" and stage not in {*STAGES, *(s[0] for s in SCHEDULES.values())}:
            raise ValueError("UNKNOWN_LOCAL_STAGE")
        with self.db.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute("SELECT state FROM backlink_campaigns WHERE id=?", (campaign,)).fetchone()
            if not row or row["state"] == "CANCELLED":
                raise PermissionError("CAMPAIGN_NOT_AVAILABLE")
            if self._stopped(conn):
                raise PermissionError("EMERGENCY_STOP_ACTIVE")
            ids = []
            slot = self.local_now().date().isoformat()
            for step in STAGES if stage == "ALL" else (stage,):
                ids.append(self._enqueue(conn, campaign, slot, step, ids[-1] if ids else None))
            return ids

    def configure_schedule(self, campaign, kind, *, hour=8, minute=0, weekday=0, enabled=False):
        if (kind not in SCHEDULES or type(hour) is not int or not 0 <= hour <= 23 or type(minute) is not int
                or not 0 <= minute <= 59 or type(weekday) is not int or not 0 <= weekday <= 6
                or type(enabled) is not bool):
            raise ValueError("INVALID_CAMPAIGN_SCHEDULE")
        self.get(campaign)
        weekly = SCHEDULES[kind][1]
        now = self.local_now()
        lag = (now.weekday() - weekday) % 7 if weekly else 0
        latest = (now - timedelta(days=lag)).replace(hour=hour, minute=minute, second=0, microsecond=0)
        period = timedelta(days=7 if weekly else 1)
        if latest >= now or latest.date() == now.date():
            latest -= period
        floor = latest.date().isoformat()
        self.db.execute("""INSERT INTO backlink_campaign_schedules VALUES (?,?,?,?,?,?,?)
                        ON CONFLICT(campaign_id,kind) DO UPDATE SET hour=excluded.hour,minute=excluded.minute,
                        weekday=excluded.weekday,enabled=excluded.enabled,
                        last_slot=CASE WHEN backlink_campaign_schedules.enabled=0 AND excluded.enabled=1
                                       THEN excluded.last_slot ELSE backlink_campaign_schedules.last_slot END""",
                        (campaign, kind, hour, minute, weekday, int(enabled), floor))

    def schedules(self, campaign):
        return self.db.fetch_all("SELECT * FROM backlink_campaign_schedules WHERE campaign_id=? ORDER BY kind", (campaign,))

    def tick(self):
        now = self.local_now()
        today = now.date().isoformat()
        with self.db.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            if self._stopped(conn):
                return []
            rows = conn.execute("""SELECT s.* FROM backlink_campaign_schedules s JOIN backlink_campaigns c
                                ON c.id=s.campaign_id WHERE s.enabled=1 AND c.state='ACTIVE'
                                ORDER BY c.priority,s.campaign_id,s.kind LIMIT 1000""").fetchall()
            ids = []
            for row in rows:
                stage, weekly = SCHEDULES[row["kind"]]
                lag = (now.weekday() - row["weekday"]) % 7 if weekly else 0
                slot = (now - timedelta(days=lag)).replace(hour=row["hour"], minute=row["minute"], second=0, microsecond=0)
                if now < slot:
                    slot -= timedelta(days=7 if weekly else 1)
                scheduled = slot.date().isoformat()
                if row["last_slot"] is None and scheduled != today:
                    continue
                if row["last_slot"] is None or scheduled > row["last_slot"]:
                    # Coalesce gaps to one run and deduplicate against today's one-click.
                    predecessor = None
                    steps = STAGES[:STAGES.index("APPROVAL") + 1] if stage == "PROPOSAL" else (stage,)
                    for step in steps:
                        predecessor = self._enqueue(conn, row["campaign_id"], today, step, predecessor)
                        ids.append(predecessor)
                    conn.execute("UPDATE backlink_campaign_schedules SET last_slot=? WHERE campaign_id=? AND kind=?",
                                 (scheduled, row["campaign_id"], row["kind"]))
            return list(dict.fromkeys(ids))

    @staticmethod
    def _stopped(conn):
        row = conn.execute("SELECT stopped FROM backlink_campaign_runtime WHERE id=1").fetchone()
        return bool(row and row["stopped"])

    def stopped(self):
        with self.db.connect(write=False) as conn:
            return self._stopped(conn)

    def emergency_stop(self, stopped, actor):
        actor.require_reviewer()
        with self.db.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute("INSERT OR REPLACE INTO backlink_campaign_runtime VALUES(1,?)", (int(bool(stopped)),))
            if stopped:
                conn.execute("INSERT OR REPLACE INTO backlink_publish_control VALUES(1,1)")
            self._event(conn, None, None, "SECURITY", "STOPPED" if stopped else "REARMED")

    def control(self, campaign, state):
        if state not in {"ACTIVE", "PAUSED", "CANCELLED"}:
            raise ValueError("INVALID_CAMPAIGN_CONTROL")
        with self.db.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            updated = conn.execute("UPDATE backlink_campaigns SET state=? WHERE id=? AND state!='CANCELLED'",
                                   (state, campaign)).rowcount
            if not updated:
                raise PermissionError("CAMPAIGN_NOT_AVAILABLE")
            if state == "CANCELLED":
                conn.execute("""UPDATE backlink_campaign_jobs SET state='CANCELLED',reason='CAMPAIGN_CANCELLED'
                             WHERE campaign_id=? AND state IN ('QUEUED','WAITING','FAILED')""", (campaign,))
            if state == "ACTIVE":
                conn.execute("""UPDATE backlink_campaign_jobs SET state='QUEUED',reason='',available_at=?
                             WHERE campaign_id=? AND state='WAITING'""", (self._now(), campaign))
            self._event(conn, campaign, None, "CAMPAIGN", state)
            return True

    def retry(self, key):
        with self.db.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute("SELECT * FROM backlink_campaign_jobs WHERE id=?", (key,)).fetchone()
            if not row or row["state"] != "FAILED" or row["attempts"] >= MAX_ATTEMPTS:
                raise PermissionError("RETRY_NOT_AVAILABLE")
            conn.execute("UPDATE backlink_campaign_jobs SET state='QUEUED',available_at=?,reason='' WHERE id=?",
                         (self._now(), key))
            self._event(conn, row["campaign_id"], key, row["stage"], "MANUAL_RETRY")

    def cancel_job(self, campaign, key):
        with self.db.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute("SELECT stage,state FROM backlink_campaign_jobs WHERE id=? AND campaign_id=?",
                               (key, campaign)).fetchone()
            if not row or row["state"] in {"SUCCEEDED", "CANCELLED"}:
                raise PermissionError("CANCEL_NOT_AVAILABLE")
            # Keep a running owner's reservation until it cooperates or expires.
            conn.execute("""WITH RECURSIVE downstream(id) AS (
                            SELECT ? UNION ALL SELECT j.id FROM backlink_campaign_jobs j JOIN downstream d
                            ON j.predecessor=d.id WHERE j.campaign_id=?)
                            UPDATE backlink_campaign_jobs SET cancel_requested=1,reason='JOB_CANCELLED',
                            state=CASE WHEN state='RUNNING' THEN state ELSE 'CANCELLED' END
                            WHERE id IN downstream AND state!='SUCCEEDED'""", (key, campaign))
            self._event(conn, campaign, key, row["stage"], "CANCEL_REQUESTED")

    def _recover(self, conn, now):
        rows = conn.execute("""SELECT j.*,c.state AS campaign_state FROM backlink_campaign_jobs j
                            JOIN backlink_campaigns c ON c.id=j.campaign_id
                            WHERE j.state='RUNNING' AND (j.lease_until<=? OR j.deadline<=?)""", (now, now)).fetchall()
        for row in rows:
            reason = "STAGE_TIMEOUT" if row["deadline"] <= now else "LEASE_EXPIRED"
            status = "CANCELLED" if row["campaign_state"] == "CANCELLED" or row["cancel_requested"] else (
                "FAILED" if row["attempts"] >= MAX_ATTEMPTS else "QUEUED")
            conn.execute("""UPDATE backlink_campaign_jobs SET state=?,owner=NULL,reason=?,available_at=?,lease_until=NULL,
                         deadline=NULL WHERE id=?""", (status, reason, now + 2 ** row["attempts"] * 5, row["id"]))
            self._event(conn, row["campaign_id"], row["id"], row["stage"], status, reason)

    def claim(self, campaign=None):
        now = self._now()
        with self.db.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            self._recover(conn, now)
            if self._stopped(conn) or conn.execute("SELECT 1 FROM backlink_campaign_jobs WHERE state='RUNNING'").fetchone():
                return None
            row = conn.execute("""SELECT j.* FROM backlink_campaign_jobs j JOIN backlink_campaigns c
                               ON c.id=j.campaign_id LEFT JOIN backlink_campaign_jobs p ON p.id=j.predecessor
                               WHERE j.state='QUEUED' AND c.state='ACTIVE' AND j.available_at<=?
                               AND (? IS NULL OR j.campaign_id=?) AND (j.predecessor IS NULL OR p.state='SUCCEEDED')
                               ORDER BY c.priority,j.slot,j.rowid LIMIT 1""", (now, campaign, campaign)).fetchone()
            if row:
                owner = uuid.uuid4().hex
                conn.execute("""UPDATE backlink_campaign_jobs SET state='RUNNING',owner=?,attempts=attempts+1,
                             lease_until=?,deadline=?,heartbeat=? WHERE id=?""",
                             (owner, now + LEASE, now + TIMEOUT, now, row["id"]))
                self._event(conn, row["campaign_id"], row["id"], row["stage"], "RUNNING")
                return dict(_decoded(row, "result"), owner=owner, attempts=row["attempts"] + 1, deadline=now + TIMEOUT)
        return None

    def heartbeat(self, job):
        now = self._now()
        with self.db.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            if self._stopped(conn):
                raise PermissionError("EMERGENCY_STOP_ACTIVE")
            updated = conn.execute("""UPDATE backlink_campaign_jobs SET heartbeat=?,lease_until=min(deadline,?)
                                   WHERE id=? AND owner=? AND state='RUNNING' AND lease_until>? AND deadline>?
                                   AND cancel_requested=0
                                   AND campaign_id IN (SELECT id FROM backlink_campaigns WHERE state='ACTIVE')""",
                                   (now, now + LEASE, job["id"], job["owner"], now, now)).rowcount
            if not updated:
                raise PermissionError("JOB_OWNERSHIP_LOST")

    def finish(self, job, status, result=None, reason=""):
        if status not in {"SUCCEEDED", "WAITING", "FAILED", "QUEUED"}:
            raise ValueError("INVALID_STAGE_OUTCOME")
        if not re.fullmatch(r"[A-Z0-9_]{0,60}", reason):
            reason = "LOCAL_STAGE_ERROR"
        now = self._now()
        with self.db.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            self._recover(conn, now)
            row = conn.execute("""SELECT c.state AS campaign_state,j.cancel_requested FROM backlink_campaign_jobs j JOIN backlink_campaigns c
                               ON c.id=j.campaign_id WHERE j.id=? AND j.owner=? AND j.state='RUNNING'""",
                               (job["id"], job["owner"])).fetchone()
            if not row:
                return False
            if row["cancel_requested"]:
                status, reason = "CANCELLED", "JOB_CANCELLED"
            elif row["campaign_state"] == "CANCELLED":
                status, reason = "CANCELLED", "CAMPAIGN_CANCELLED"
            elif self._stopped(conn) or row["campaign_state"] == "PAUSED":
                status, reason = "WAITING", "CAMPAIGN_SUSPENDED"
            if reason in {"JOB_CANCELLED", "CAMPAIGN_CANCELLED", "CAMPAIGN_SUSPENDED"}:
                result = None
            if status == "QUEUED" and job["attempts"] >= MAX_ATTEMPTS:
                status = "FAILED"
            conn.execute("""UPDATE backlink_campaign_jobs SET state=?,result=?,reason=?,available_at=?,owner=NULL,
                         lease_until=NULL,deadline=NULL,attempts=CASE WHEN ?='WAITING' THEN 0 ELSE attempts END
                         WHERE id=?""", (status, json.dumps(safe_url_record(result or {}), ensure_ascii=False), reason,
                                         now + (2 ** job["attempts"] * 5 if status == "QUEUED" else 0), status, job["id"]))
            self._event(conn, job["campaign_id"], job["id"], job["stage"], status, reason)
            return True

    def checkpoint(self, job, stage):
        row = self.db.fetch_one("""SELECT result FROM backlink_campaign_jobs WHERE campaign_id=? AND slot<=?
                                AND stage=? AND state='SUCCEEDED' ORDER BY slot DESC LIMIT 1""",
                                (job["campaign_id"], job["slot"], stage))
        return json.loads(row["result"]) if row else {}

    def _assert_owned(self, conn, job):
        now = self._now()
        if self._stopped(conn) or not conn.execute("""SELECT 1 FROM backlink_campaign_jobs j
                JOIN backlink_campaigns c ON c.id=j.campaign_id WHERE j.id=? AND j.owner=? AND j.state='RUNNING'
                AND j.lease_until>? AND j.deadline>? AND j.cancel_requested=0 AND c.state='ACTIVE'""",
                (job["id"], job["owner"], now, now)).fetchone():
            raise PermissionError("JOB_OWNERSHIP_LOST")

    def reserve(self, job, tokens):
        with self.db.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            self._reserve(conn, job, tokens)

    def _reserve(self, conn, job, tokens):
        self._assert_owned(conn, job)
        if type(tokens) is not int or not 0 <= tokens <= TASK_LIMIT:
            raise PermissionError("CAMPAIGN_BUDGET_EXCEEDED")
        prior = conn.execute("SELECT tokens FROM backlink_campaign_costs WHERE job_id=?", (job["id"],)).fetchone()
        if prior and prior["tokens"] == tokens:
            return
        day = self.local_now().date().isoformat()
        cap = conn.execute("SELECT budget_tokens FROM backlink_campaigns WHERE id=?", (job["campaign_id"],)).fetchone()[0]
        global_day, global_month, campaign_month = conn.execute("""SELECT
            COALESCE(SUM(CASE WHEN day=? THEN tokens END),0), COALESCE(SUM(tokens),0),
            COALESCE(SUM(CASE WHEN campaign_id=? THEN tokens END),0)
            FROM backlink_campaign_costs WHERE substr(day,1,7)=? AND job_id!=?""",
            (day, job["campaign_id"], day[:7], job["id"])).fetchone()
        if global_day + tokens > DAILY_LIMIT or global_month + tokens > MONTHLY_LIMIT or campaign_month + tokens > cap:
            raise PermissionError("CAMPAIGN_BUDGET_EXCEEDED")
        conn.execute("""INSERT INTO backlink_campaign_costs VALUES (?,?,?,?,0)
                     ON CONFLICT(job_id) DO UPDATE SET day=excluded.day,tokens=excluded.tokens""",
                     (job["id"], job["campaign_id"], day, tokens))

    def usage(self, campaign):
        day = self.local_now().date().isoformat()
        return self.db.fetch_one("""SELECT COALESCE(SUM(tokens),0) AS estimated_tokens,COALESCE(SUM(cents),0) AS cents
                                 FROM backlink_campaign_costs WHERE campaign_id=? AND substr(day,1,7)=?""",
                                 (campaign, day[:7]))
