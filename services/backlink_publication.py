"""Atomic, expiring approval and reconciliation for Phase 04 MOCK writes."""
import json
import re
import uuid
from dataclasses import dataclass
from datetime import timedelta

from connectors.backlink_publish_mock import (
    BloggerMockOAuth,
    MockAmbiguousResult,
    MockPublishingHTTP,
    authorized_destination,
    publish_key,
    request_for,
)
from core.approvals import content_binding_hash
from services.backlink_editorial import format_proposal


@dataclass(frozen=True)
class Operator:
    identity: str
    role: str

    def require_reviewer(self):
        if self.role != "REVIEWER" or not re.fullmatch(r"[A-Za-z0-9_.-]{1,64}", self.identity):
            raise PermissionError("REVIEWER_REQUIRED")


class PublicationQueue:
    def __init__(self, engine, transport=None, blogger_oauth=None):
        self.engine, self.db = engine, engine.db
        self.transport = transport if transport is not None else MockPublishingHTTP()
        if type(self.transport) is not MockPublishingHTTP:
            raise PermissionError("MOCK_TRANSPORT_REQUIRED")
        if blogger_oauth is not None and type(blogger_oauth) is not BloggerMockOAuth:
            raise PermissionError("MOCK_OAUTH_REQUIRED")
        self.blogger_oauth = blogger_oauth

    def _draft(self, conn, draft_id):
        draft = conn.execute("SELECT * FROM backlink_editorial_drafts WHERE id=?", (draft_id,)).fetchone()
        if draft is None:
            raise ValueError("UNKNOWN_DRAFT")
        payload = json.loads(draft["payload"])
        qa = json.loads(draft["qa"])
        if qa["blockers"] or qa["status"] not in {"PASS", "WARNING"}:
            raise PermissionError("CONTENT_QA_BLOCKED")
        if content_binding_hash(payload) != draft["fingerprint"]:
            raise PermissionError("STALE_CONTENT")
        return draft, payload

    def approve(self, draft_id, actor, account, destination, *, action, expected_hash, expected_revision,
                post_id="", confirmed=False,
                lifetime=900, mode="MOCK"):
        actor.require_reviewer()
        if mode != "MOCK" or not confirmed:
            raise PermissionError("EXPLICIT_MOCK_REVIEW_REQUIRED")
        if type(lifetime) is not int or not 1 <= lifetime <= 86400:
            raise ValueError("INVALID_APPROVAL_LIFETIME")
        with self.db.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            draft, payload = self._draft(conn, draft_id)
            if (expected_hash, expected_revision) != (draft["fingerprint"], draft["revision"]):
                raise PermissionError("APPROVAL_REVIEW_STALE")
            platform = payload["platform"]
            dest = authorized_destination(platform, account, destination)
            request_for(platform, dest, action, post_id, format_proposal(payload))
            identity = uuid.uuid4().hex
            conn.execute("""INSERT INTO backlink_publish_approvals
                         (id,draft_id,revision,fingerprint,action,account,destination,post_id,mode,actor,expires)
                         VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
                         (identity, draft_id, draft["revision"], draft["fingerprint"], action, account,
                          dest, post_id, mode, actor.identity, int(self.engine.now().timestamp()) + lifetime))
            self.engine._audit(conn, "MOCK_APPROVAL", identity, {"actor": actor.identity, "action": action}, "APPROVED")
            return identity

    def _approved(self, conn, identity, *, account=None, destination=None):
        row = conn.execute("SELECT * FROM backlink_publish_approvals WHERE id=?", (identity,)).fetchone()
        if not row or row["revoked"] or row["expires"] <= int(self.engine.now().timestamp()) or row["mode"] != "MOCK":
            raise PermissionError("APPROVAL_INVALID_OR_EXPIRED")
        draft, payload = self._draft(conn, row["draft_id"])
        if (row["revision"], row["fingerprint"]) != (draft["revision"], draft["fingerprint"]):
            raise PermissionError("APPROVAL_STALE")
        if (account is not None and account != row["account"]) or (
            destination is not None and destination != row["destination"]
        ):
            raise PermissionError("APPROVAL_DESTINATION_MISMATCH")
        authorized_destination(payload["platform"], row["account"], row["destination"])
        return dict(row, platform=payload["platform"]), payload

    def enqueue(self, approval, actor, *, account=None, destination=None):
        actor.require_reviewer()
        with self.db.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            binding, _ = self._approved(conn, approval, account=account, destination=destination)
            key = publish_key(binding)
            inserted = conn.execute("INSERT OR IGNORE INTO backlink_publish_jobs VALUES (?,?,?,'QUEUED','{}',?)",
                                    (key, approval, binding["draft_id"], self.engine.now().isoformat())).rowcount
            if inserted:
                self.engine._audit(conn, "MOCK_QUEUE", key, {"actor": actor.identity}, "QUEUED")
            else:
                # A renewed, identical approval can reauthorize a job which has not run.
                conn.execute("UPDATE backlink_publish_jobs SET approval_id=? WHERE id=? AND state='QUEUED'",
                             (approval, key))
            return key

    def preview(self, approval, actor):
        actor.require_reviewer()
        with self.db.connect(write=False) as conn:
            binding, payload = self._approved(conn, approval)
            return {"mode": "MOCK", "account": binding["account"], "destination": binding["destination"],
                    "action": binding["action"], "post_id": binding["post_id"], "preview": format_proposal(payload)}

    def revoke(self, identity, actor):
        actor.require_reviewer()
        with self.db.connect() as conn:
            if conn.execute("UPDATE backlink_publish_approvals SET revoked=1 WHERE id=?", (identity,)).rowcount:
                self.engine._audit(conn, "MOCK_APPROVAL_REVOKE", identity, {"actor": actor.identity}, "REVOKED")

    def emergency_stop(self, stopped, actor):
        actor.require_reviewer()
        with self.db.connect() as conn:
            conn.execute("INSERT INTO backlink_publish_control VALUES(1,?) ON CONFLICT(id) DO UPDATE SET stopped=excluded.stopped",
                         (int(bool(stopped)),))
            self.engine._audit(conn, "MOCK_PUBLISH_STOP", "backlink", {"actor": actor.identity}, "STOPPED" if stopped else "READY")

    def _write_state(self, conn, key, state, receipt):
        conn.execute("UPDATE backlink_publish_jobs SET state=?,receipt=?,updated_at=? WHERE id=?",
                     (state, json.dumps(receipt), self.engine.now().isoformat(), key))
        self.engine._audit(conn, "MOCK_PUBLICATION", key, {}, state)
        return {"state": state, "receipt": receipt}

    def execute(self, key, actor, *, mode="MOCK"):
        actor.require_reviewer()
        if mode != "MOCK":
            raise PermissionError("LIVE_PUBLISHING_NOT_APPROVED")
        with self.db.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            job = conn.execute("SELECT * FROM backlink_publish_jobs WHERE id=?", (key,)).fetchone()
            if not job:
                raise ValueError("UNKNOWN_JOB")
            if job["state"] != "QUEUED":
                return {"state": job["state"], "receipt": json.loads(job["receipt"])}
            controls = conn.execute("SELECT stopped FROM backlink_publish_control WHERE id=1").fetchone()
            campaign_stop = conn.execute("SELECT stopped FROM backlink_campaign_runtime WHERE id=1").fetchone()
            if (controls and controls["stopped"]) or (campaign_stop and campaign_stop["stopped"]):
                raise PermissionError("EMERGENCY_STOP_ACTIVE")
            binding, payload = self._approved(conn, job["approval_id"])
            if publish_key(binding) != key:
                raise PermissionError("APPROVAL_JOB_MISMATCH")
            start = (self.engine.now() - timedelta(minutes=1)).isoformat()
            sent = conn.execute(
                "SELECT COUNT(*) FROM audit_logs WHERE action_type='MOCK_PUBLICATION' AND created_at>?", (start,)
            ).fetchone()[0]
            if sent >= 10:
                raise PermissionError("MOCK_RATE_LIMIT")
            auth = None
            if binding["platform"] == "BLOGGER":
                if self.blogger_oauth is None:
                    raise PermissionError("BLOCKED_BY_CONFIGURATION")
                auth = "Bearer " + self.blogger_oauth.access(conn, binding["account"], int(self.engine.now().timestamp()))
            request = request_for(binding["platform"], binding["destination"], binding["action"],
                                  binding["post_id"], format_proposal(payload))
            try:
                receipt = self.transport.submit(conn, request, binding, key, authorization=auth)
            except MockAmbiguousResult:
                return self._write_state(conn, key, "NEEDS_RECONCILIATION", {})
            except ValueError:
                return self._write_state(conn, key, "REJECTED", {"reason": "DESTINATION_POST_NOT_READY"})
            return self._write_state(conn, key, receipt["status"], receipt)

    def reconcile(self, key, actor):
        actor.require_reviewer()
        with self.db.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            job = conn.execute("SELECT state FROM backlink_publish_jobs WHERE id=?", (key,)).fetchone()
            if not job or job["state"] != "NEEDS_RECONCILIATION":
                raise ValueError("RECONCILIATION_NOT_REQUIRED")
            receipt = self.transport.lookup(conn, key)
            if receipt is None:
                return {"state": "NEEDS_RECONCILIATION", "receipt": {}}
            return self._write_state(conn, key, receipt["status"], receipt)

    def history(self):
        return [dict(row, receipt=json.loads(row["receipt"])) for row in self.db.fetch_all(
            "SELECT * FROM backlink_publish_jobs ORDER BY updated_at DESC,id LIMIT 200"
        )]

    def approvals(self, draft_id):
        return self.db.fetch_all(
            """SELECT id,revision,action,account,destination,post_id,expires,revoked
               FROM backlink_publish_approvals WHERE draft_id=? ORDER BY rowid DESC LIMIT 100""", (draft_id,),
        )

    def track_published(self, key, actor):
        actor.require_reviewer()
        row = self.db.fetch_one("""SELECT j.state,j.receipt,r.payload FROM backlink_publish_jobs j
                               JOIN backlink_publish_approvals a ON a.id=j.approval_id
                               JOIN backlink_editorial_revisions r ON r.draft_id=a.draft_id AND r.revision=a.revision
                               WHERE j.id=?""", (key,))
        if not row or row["state"] != "PUBLISHED":
            raise PermissionError("MOCK_PUBLICATION_REQUIRED")
        from services.backlink_monitoring import BacklinkMonitor
        return BacklinkMonitor(self.engine).register(json.loads(row["receipt"])["url"],
                                                      json.loads(row["payload"])["target_url"])
