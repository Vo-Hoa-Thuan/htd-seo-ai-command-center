"""Human approvals bound to the reviewed payload and WordPress destination.

Bindings live in approval_queue.notes so existing databases need no migration.
Unbound historical approvals deliberately require a new human review.
"""
import hashlib
import json
from core.db import utc_now_iso
from core.normalization import normalize_url


def content_binding_hash(payload):
    return hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def payload_hash(draft):
    fields = ("html_content", "seo_title", "meta_description", "slug", "excerpt",
              "primary_keyword", "wp_category", "recommended_action")
    return content_binding_hash({k: draft.get(k) for k in fields})


def validate_qa(draft, db=None):
    try:
        report = json.loads(draft.get("qa_report_json") or "{}")
    except (TypeError, ValueError) as exc:
        raise ValueError("QA report is invalid; rerun QA") from exc
    if (draft.get("qa_status") not in ("PASS", "WARNING")
            or report.get("overall_status") not in ("PASS", "WARNING", "READY_FOR_APPROVAL")
            or report.get("blocker_count", 0) or report.get("high_count", 0)
            or report.get("can_deploy_or_approve") is False
            or report.get("can_export_wp_draft") is False):
        raise ValueError("QA has not passed; approval/deployment is blocked")
    digest = hashlib.sha256((draft.get("html_content") or "").encode()).hexdigest()
    if report.get("content_hash") != digest:
        raise ValueError("QA is stale or unbound; rerun QA for the current content")
    from core.config import settings
    if settings.qa_independent_review_required:
        from services.independent_reviewer import IndependentReviewer
        review = report.get("independent_review") or {}
        if not db or review.get("review_mode") != "LLM_REVIEWED" or review.get("status") != "PASS":
            raise ValueError("Mandatory independent review has not passed")
        reviewer = IndependentReviewer(db)
        key, _ = reviewer.prepare(draft.get("html_content") or "", draft.get("primary_keyword") or "", review.get("review_context"))
        proof = reviewer.cached(key)
        if review.get("review_key") != key or not proof or proof.get("status") != "PASS":
            raise ValueError("Independent review is stale, expired or unverified")


def binding(draft, post_id=None, mock_mode=False, base_url=None):
    from core.config import settings
    return {"content_hash": payload_hash(draft),
            "site_url": normalize_url(base_url or settings.wp_base_url),
            "target_url": normalize_url(draft.get("target_existing_url") or ""),
            "post_id": int(post_id) if post_id else None,
            "mode": "LOCAL_MOCK" if mock_mode else "LIVE"}


def approve_draft(db, draft_id, *, actor, user_confirmed=False, post_id=None, mock_mode=False):
    if not user_confirmed:
        raise PermissionError("Explicit human confirmation is required")
    with db.connect() as conn:
        row = conn.execute("SELECT * FROM article_drafts WHERE id = ?", (draft_id,)).fetchone()
        if not row:
            raise ValueError("Draft does not exist")
        draft = dict(row)
        validate_qa(draft, db)
        destination = post_id or draft.get("mock_post_id" if mock_mode else "wp_post_id")
        if draft.get("recommended_action") in ("UPDATE", "MERGE_REVIEW") and not destination:
            raise ValueError("UPDATE approval requires the destination Post ID")
        now = utc_now_iso()
        conn.execute("UPDATE approval_queue SET status = 'SUPERSEDED' WHERE draft_id = ? AND status IN ('PENDING','APPROVED')", (draft_id,))
        conn.execute("INSERT INTO approval_queue (draft_id,status,requested_by,decided_by,decided_at,notes) VALUES (?, 'APPROVED', ?, ?, ?, ?)",
                     (draft_id, actor, actor, now, json.dumps(binding(draft, destination, mock_mode))))
        conn.execute("UPDATE article_drafts SET approval_status = 'APPROVED', approved_by = ?, approved_at = ? WHERE id = ?", (actor, now, draft_id))


def require_approval(db, draft, *, post_id=None, mock_mode=False, base_url=None):
    validate_qa(draft, db)
    row = db.fetch_one("SELECT status, notes FROM approval_queue WHERE draft_id = ? ORDER BY id DESC LIMIT 1", (draft["id"],))
    if not row or row["status"] != "APPROVED":
        raise PermissionError("Draft has no current human approval")
    try:
        approved = json.loads(row["notes"])
    except (TypeError, ValueError) as exc:
        raise PermissionError("Historical approval is unbound; review this draft again") from exc
    if approved != binding(draft, post_id, mock_mode, base_url):
        raise PermissionError("Approval does not match current content, URL, Post ID or execution mode")
