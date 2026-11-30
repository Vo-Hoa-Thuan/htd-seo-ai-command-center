"""Local public-contact records, personal drafts, and human receipt tracking."""
import json
import re
from datetime import date

from core.approvals import content_binding_hash
from core.backlink_urls import normalize_external_url
from services.backlink_editorial import EditorialStudio, _text, format_proposal
from services.backlink_evidence import hostname

_MAILBOX = re.compile(r"(?:info|contact|sales|support|office|service|editorial|press|lienhe|hotro|kinhdoanh)")
_TRANSITIONS = {
    "DISCOVERED": {"REVIEWED", "CLOSED"},
    "REVIEWED": {"DRAFT_READY", "DECLINED", "CLOSED"},
    "DRAFT_READY": {"APPROVED", "DECLINED", "CLOSED"},
    "APPROVED": {"CONTACTED", "DECLINED", "CLOSED"},
    "CONTACTED": {"RESPONDED", "DECLINED", "CLOSED"},
    "RESPONDED": {"PARTNERSHIP", "DECLINED", "CLOSED"},
    "DECLINED": {"CLOSED"},
    "PARTNERSHIP": {"CLOSED"},
    "CLOSED": set(),
}


class OutreachManager:
    def __init__(self, engine):
        self.engine, self.db = engine, engine.db

    def contact(self, email, evidence_url):
        address = _text(email, 160).casefold()
        alias, _, domain = address.partition("@")
        source = normalize_external_url(evidence_url)
        if not _MAILBOX.fullmatch(alias) or domain != hostname(source).removeprefix("www."):
            raise ValueError("PUBLIC_ROLE_MAILBOX_REQUIRED")
        key = content_binding_hash(address)
        self.db.execute("INSERT OR IGNORE INTO backlink_outreach_partners VALUES (?,?,?,?,'DISCOVERED',NULL,0)",
                        (key, domain, address, source))
        return key

    @staticmethod
    def _partner(conn, key):
        row = conn.execute("SELECT * FROM backlink_outreach_partners WHERE id=?", (key,)).fetchone()
        if not row or row["suppressed"]:
            raise PermissionError("CONTACT_BLOCKED_OR_SUPPRESSED")
        return row

    def _change(self, conn, row, target, detail=""):
        if target not in _TRANSITIONS[row["status"]]:
            raise ValueError("INVALID_CONTACT_TRANSITION")
        conn.execute("UPDATE backlink_outreach_partners SET status=? WHERE id=?", (target, row["id"]))
        conn.execute("INSERT OR IGNORE INTO backlink_outreach_history(partner_id,event,detail,created_at) VALUES (?,?,?,?)",
                     (row["id"], target, detail, self.engine.now().isoformat()))

    def change_status(self, key, target, actor):
        actor.require_reviewer()
        if target in {"DRAFT_READY", "APPROVED", "CONTACTED"}:
            raise PermissionError("USE_BOUND_OUTREACH_ACTION")
        with self.db.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            self._change(conn, self._partner(conn, key), target)

    def draft(self, partner_id, kind, keyword, target, *, context, opportunity=""):
        context = _text(context, 350)
        if not context or kind not in {"PARTNERSHIP", "RECOVERY", "OUTREACH"}:
            raise ValueError("BUSINESS_CONTEXT_REQUIRED")
        with self.db.connect(write=False) as conn:
            partner = self._partner(conn, partner_id)
            if partner["status"] not in {"REVIEWED", "DRAFT_READY"}:
                raise PermissionError("CONTACT_REVIEW_REQUIRED")
            if kind == "RECOVERY":
                from services.backlink_evidence import htd_target
                lost = conn.execute("SELECT source_url FROM backlink_monitors WHERE status='LOST' AND target_url=?",
                                    (htd_target(target),)).fetchall()
                if not any(hostname(row["source_url"]).removeprefix("www.") == partner["domain"] for row in lost):
                    raise PermissionError("LOST_EVIDENCE_REQUIRED")
        studio = EditorialStudio(self.engine)
        payload = studio.prepare("EMAIL", kind, keyword, target, opportunity=opportunity)
        payload["body"] = f"Gửi đội ngũ {partner['domain']},\n\nBối cảnh đề xuất: {context}\n\n" + payload["body"]
        payload["mode"] = "LOCAL"
        payload["outreach_managed"] = True
        identity = studio.save(payload)
        with self.db.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            partner = self._partner(conn, partner_id)
            if partner["status"] not in {"REVIEWED", "DRAFT_READY"}:
                raise PermissionError("CONTACT_REVIEW_REQUIRED")
            fingerprint = conn.execute("SELECT fingerprint FROM backlink_editorial_drafts WHERE id=?", (identity,)).fetchone()[0]
            key = content_binding_hash([partner_id, fingerprint])
            conn.execute("INSERT OR IGNORE INTO backlink_outreach_drafts VALUES (?,?,?,?,'DRAFT_READY',NULL)",
                         (key, partner_id, identity, fingerprint))
            if partner["status"] == "REVIEWED":
                self._change(conn, partner, "DRAFT_READY", identity)
            return key

    def _draft(self, conn, identity, expected):
        row = conn.execute("""SELECT o.*,d.qa,d.fingerprint AS current_hash FROM backlink_outreach_drafts o
                            JOIN backlink_editorial_drafts d ON d.id=o.draft_id WHERE o.id=?""", (identity,)).fetchone()
        if not row or row["status"] != expected or row["fingerprint"] != row["current_hash"]:
            raise PermissionError("OUTREACH_DRAFT_NOT_CURRENT")
        if json.loads(row["qa"])["blockers"]:
            raise PermissionError("CONTENT_QA_BLOCKED")
        return row, self._partner(conn, row["partner_id"])

    def approve(self, identity, actor, *, expected_hash, confirmed=False):
        actor.require_reviewer()
        if not confirmed:
            raise PermissionError("EXPLICIT_REVIEW_REQUIRED")
        with self.db.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            draft, partner = self._draft(conn, identity, "DRAFT_READY")
            if expected_hash != draft["fingerprint"]:
                raise PermissionError("OUTREACH_REVIEW_STALE")
            self._change(conn, partner, "APPROVED", draft["id"])
            conn.execute("UPDATE backlink_outreach_drafts SET status='APPROVED' WHERE id=?", (identity,))

    def record_manual_receipt(self, identity, receipt, actor):
        actor.require_reviewer()
        if not re.fullmatch(r"[A-Za-z0-9_-]{4,64}", receipt):
            raise ValueError("INVALID_MANUAL_RECEIPT_ID")
        with self.db.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            draft, partner = self._draft(conn, identity, "APPROVED")
            if conn.execute("SELECT 1 FROM backlink_outreach_drafts WHERE receipt=?", (receipt,)).fetchone():
                raise ValueError("DUPLICATE_RECEIPT")
            self._change(conn, partner, "CONTACTED", "MANUAL:" + receipt)
            conn.execute("UPDATE backlink_outreach_drafts SET status='CONTACTED',receipt=? WHERE id=?", (receipt, draft["id"]))

    def schedule_follow_up(self, key, when, actor):
        actor.require_reviewer()
        proposed = date.fromisoformat(when)
        if proposed <= self.engine.now().date() or (proposed - self.engine.now().date()).days > 90:
            raise ValueError("INVALID_FOLLOW_UP_DATE")
        with self.db.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            if self._partner(conn, key)["status"] not in {"CONTACTED", "RESPONDED"}:
                raise PermissionError("CONTACT_NOT_READY")
            conn.execute("UPDATE backlink_outreach_partners SET follow_up=? WHERE id=?", (proposed.isoformat(), key))
            conn.execute("INSERT OR IGNORE INTO backlink_outreach_history(partner_id,event,detail,created_at) "
                         "VALUES (?,'FOLLOW_UP_PLANNED',?,?)", (key, proposed.isoformat(), self.engine.now().isoformat()))

    def opt_out(self, key, actor):
        actor.require_reviewer()
        with self.db.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute("UPDATE backlink_outreach_partners SET suppressed=1,status='CLOSED',follow_up=NULL WHERE id=?", (key,))
            conn.execute("UPDATE backlink_outreach_drafts SET status='SUPPRESSED' WHERE partner_id=? AND status!='CONTACTED'",
                         (key,))
            if conn.execute("SELECT 1 FROM backlink_outreach_partners WHERE id=?", (key,)).fetchone():
                conn.execute("INSERT OR IGNORE INTO backlink_outreach_history(partner_id,event,detail,created_at) VALUES (?,'OPT_OUT','',?)",
                             (key, self.engine.now().isoformat()))

    def partners(self):
        return self.db.fetch_all("SELECT * FROM backlink_outreach_partners ORDER BY domain,email LIMIT 200")

    def history(self, partner):
        return self.db.fetch_all("SELECT event,detail,created_at FROM backlink_outreach_history WHERE partner_id=? ORDER BY id DESC LIMIT 100", (partner,))

    def drafts(self, partner):
        return self.db.fetch_all("SELECT * FROM backlink_outreach_drafts WHERE partner_id=? ORDER BY id LIMIT 100", (partner,))

    def preview(self, identity, actor, *, export=False):
        actor.require_reviewer()
        with self.db.connect(write=False) as conn:
            conn.execute("BEGIN")
            record = conn.execute("SELECT status FROM backlink_outreach_drafts WHERE id=?", (identity,)).fetchone()
            if not record or record["status"] not in ({"APPROVED"} if export else {"DRAFT_READY", "APPROVED"}):
                raise PermissionError("OUTREACH_REVIEW_REQUIRED")
            draft, partner = self._draft(conn, identity, record["status"])
            if partner["status"] not in ({"APPROVED"} if export else {"DRAFT_READY", "APPROVED"}):
                raise PermissionError("OUTREACH_REVIEW_REQUIRED")
            row = conn.execute("SELECT payload,revision FROM backlink_editorial_drafts WHERE id=?", (draft["draft_id"],)).fetchone()
            payload = json.loads(row["payload"])
            return dict(format_proposal(payload), recipient=partner["email"], evidence_url=partner["source_url"],
                        revision=row["revision"], fingerprint=draft["fingerprint"], qa=json.loads(draft["qa"]))
