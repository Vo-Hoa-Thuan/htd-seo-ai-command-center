"""
HTD SEO AI Command Center — Workflow Orchestrator (V5 Production-Hardened).
Implements complete DAG Workflow Engine:
- DAG job queue backed by SQLite (workflow_jobs)
- START ALL SEO AUTOMATION 1-Click execution
- Idempotency & deduplication keys
- Cooperative control: start, pause, resume, safe stop, rerun failed
- Real GSC / GA4 sync via connectors (with credential/error detection, no fake SUCCESS)
- Full Technical Audit with batching, rate limiting, checkpointing, and resume
- Prioritizes UPDATE (optimizing existing pages) over NEW topics
- Pre-deployment QA (Layers 01-14)
- Hard stop at HUMAN APPROVAL GATE: never auto-deploys to live WordPress
- Post-deployment verification (Layer 15) and rollback support
- Automatic recovery on startup
"""
from __future__ import annotations
from contextlib import closing

import json
import threading
import time
import uuid
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Optional, Set, Tuple

from core.db import DatabaseManager, db_manager, utc_now_iso
from core.logging_utils import get_logger
from core.automation_runtime import RuntimeStore
from core.workflow_progress import emit_progress,progress_context

logger = get_logger("orchestrator")


class JobStatus:
    PENDING = "PENDING"
    QUEUED = "QUEUED"
    RUNNING = "RUNNING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    PARTIAL = "PARTIAL"
    NOT_VERIFIED = "NOT_VERIFIED"
    PAUSED = "PAUSED"
    BLOCKED = "BLOCKED"
    SKIPPED = "SKIPPED"
    APPROVAL_PENDING = "APPROVAL_PENDING"
    CANCELLED = "CANCELLED"
    NEEDS_RECONCILIATION = "NEEDS_RECONCILIATION"


class WorkflowOrchestrator:
    """Điều phối toàn bộ quy trình SEO Automation theo mô hình Directed Acyclic Graph (DAG)."""

    _instance: Optional["WorkflowOrchestrator"] = None
    _lock = threading.RLock()

    def __new__(cls, *args, **kwargs):
        with cls._lock:
            if cls._instance is None:
                cls._instance = super().__new__(cls)
                cls._instance._initialized = False
            return cls._instance

    def __init__(self, db: Optional[DatabaseManager] = None):
        if self._initialized:
            return
        self.db = db or db_manager
        self._pause_event = threading.Event()
        self._pause_event.set()  # Mặc định: đang chạy (không pause)
        self._stop_event = threading.Event()
        self._worker_thread: Optional[threading.Thread] = None
        self.worker_id = uuid.uuid4().hex
        self._execution = threading.local()
        self._initialized = True
        logger.info("WorkflowOrchestrator khởi tạo thành công")

    # --- Startup & Recovery ---

    def recover_on_startup(self) -> int:
        """Khôi phục các job bị gián đoạn do restart hệ thống."""
        recovered = RuntimeStore(self.db).recover()
        if recovered:
            logger.info("Recovered %d expired/unowned jobs from checkpoints", recovered)
        return recovered

    # --- Job Queue Management ---

    def submit_job(
        self,
        job_type: str,
        input_data: Optional[Dict[str, Any]] = None,
        priority: int = 5,
        dependencies: Optional[List[str]] = None,
        deduplicate_key: Optional[str] = None,
        max_attempts: int = 3,
    ) -> str:
        with self._lock:
            return self._submit_job(job_type, input_data, priority, dependencies, deduplicate_key, max_attempts)

    def _submit_job(self, job_type, input_data, priority, dependencies, deduplicate_key, max_attempts):
        import hashlib
        input_data, dependencies = input_data or {}, dependencies or []
        raw = deduplicate_key or f"{job_type}_{json.dumps(input_data, sort_keys=True)}"
        base = hashlib.md5(raw.encode()).hexdigest()
        with self.db.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            if conn.execute("SELECT 1 FROM automation_leases WHERE resource='emergency-stop'").fetchone():
                raise PermissionError('EMERGENCY_STOP_ACTIVE')
            active = conn.execute("SELECT job_id FROM workflow_jobs WHERE (job_id=? OR job_id LIKE ?) AND status IN ('PENDING','QUEUED','RUNNING','PAUSED','APPROVAL_PENDING','NEEDS_RECONCILIATION') ORDER BY id DESC LIMIT 1", (base,base+':%')).fetchone()
            if active:
                return active['job_id']
            exists = conn.execute("SELECT 1 FROM workflow_jobs WHERE job_id=?", (base,)).fetchone()
            job_id = base+':'+uuid.uuid4().hex if exists else base
            conn.execute("INSERT INTO workflow_jobs (job_id,job_type,status,priority,dependencies_json,input_json,max_attempts,created_at,updated_at) VALUES (?,?,'PENDING',?,?,?,?,?,?)", (job_id,job_type,priority,json.dumps(dependencies),json.dumps(input_data,ensure_ascii=False),max(1,max_attempts),utc_now_iso(),utc_now_iso()))
        return job_id

    def get_job_status(self, job_id: str) -> Optional[Dict[str, Any]]:
        """Lấy thông tin và trạng thái chi tiết của một job."""
        return self.db.fetch_one("SELECT * FROM workflow_jobs WHERE job_id = ?", (job_id,))

    def update_job_status(
        self,
        job_id: str,
        status: str,
        result: Optional[Dict[str, Any]] = None,
        error: str = "",
    ) -> None:
        """Cập nhật trạng thái và kết quả của job."""
        now_str = utc_now_iso()
        fields = ["status = ?", "updated_at = ?"]
        params: List[Any] = [status, now_str]

        if result is not None:
            fields.append("result_json = ?")
            params.append(json.dumps(result, ensure_ascii=False))

        if error:
            fields.append("error = ?")
            params.append(error)

        if status == JobStatus.RUNNING:
            fields.append("started_at = COALESCE(started_at, ?)")
            params.append(now_str)
        elif status in (JobStatus.COMPLETED, JobStatus.FAILED, JobStatus.CANCELLED, JobStatus.SKIPPED):
            fields.append("finished_at = ?")
            params.append(now_str)

        params.append(job_id)
        self.db.execute(
            f"UPDATE workflow_jobs SET {', '.join(fields)} WHERE job_id = ?",
            tuple(params),
        )

    # --- 1-Click Master DAG Orchestration ---

    def start_all_seo_automation(self) -> Dict[str, Any]:
        with self._lock:
            if RuntimeStore(self.db).emergency_active():raise PermissionError('EMERGENCY_STOP_REQUIRES_EXPLICIT_RESUME')
            RuntimeStore(self.db).set_state("RUNNING" if self._pause_event.is_set() else "PAUSED", True)
            return self._start_all_seo_automation()

    def _start_all_seo_automation(self) -> Dict[str, Any]:
        """
        Kích hoạt toàn bộ quy trình SEO Automation qua DAG Pipeline:
        Bước 1: Đồng bộ GSC / GA4 (thực qua connector)
        Bước 2: Quét sitemap đệ quy (độc lập với Google sync)
        Bước 3: Technical audit kỹ thuật trang ưu tiên (phụ thuộc Bước 2)
        Bước 4: Kiểm tra đối thủ và khoảng trống từ khóa (phụ thuộc Bước 2)
        Bước 5: Opportunity scoring (cần GSC thành công và Bước 3; GA4/đối thủ độc lập)
        Bước 6: Content proposals & QA 01-14 (phụ thuộc Bước 5, ưu tiên UPDATE)
        Bước 7: Gated tại HUMAN APPROVAL GATE (tuyệt đối không tự ý đẩy WordPress)
        """
        # Idempotency check: Tránh submit lại khi pipeline đang hoạt động
        active_jobs = self.db.fetch_all(
            """
            SELECT job_id, job_type, status FROM workflow_jobs
            WHERE job_type IN ('gsc_ga4_sync', 'sitemap_crawl', 'technical_audit', 'competitor_audit', 'opportunity_scoring', 'content_optimization_proposals')
              AND status IN (?, ?, ?, ?, ?)
            """,
            (JobStatus.PENDING, JobStatus.QUEUED, JobStatus.RUNNING, JobStatus.PAUSED, JobStatus.APPROVAL_PENDING),
        )
        if active_jobs:
            logger.info("Start All đã được kích hoạt trước đó với %d jobs đang hoạt động", len(active_jobs))
            self.start_worker()
            return {
                "status": "ALREADY_RUNNING",
                "message": f"Quy trình SEO Automation đang hoạt động ({len(active_jobs)} tác vụ trong hàng đợi).",
                "jobs_submitted": 0,
                "active_jobs": [j["job_id"] for j in active_jobs],
            }

        submitted = []

        # Bước 1: GSC & GA4 Real Sync
        j1 = self.submit_job(
            "gsc_ga4_sync",
            {"days": 28},
            priority=1,
            deduplicate_key="daily_gsc_sync",
        )
        submitted.append(("gsc_ga4_sync", j1))

        # Bước 2: Sitemap crawl độc lập với Google sync
        j2 = self.submit_job(
            "sitemap_crawl",
            {"max_depth": 3},
            priority=2,
            deduplicate_key="daily_sitemap_crawl",
        )
        submitted.append(("sitemap_crawl", j2))

        # Bước 3: Technical audit (URL quan trọng, phụ thuộc j2)
        j3 = self.submit_job(
            "technical_audit",
            {"scope": "priority_urls"},
            priority=3,
            dependencies=[j2],
            deduplicate_key="daily_technical_audit",
        )
        submitted.append(("technical_audit", j3))

        # Bước 4: Competitor Intelligence & Keyword Gap (phụ thuộc j2)
        j_comp = self.submit_job(
            "competitor_audit",
            {},
            priority=3,
            dependencies=[j2],
            deduplicate_key="daily_competitor_audit",
        )
        submitted.append(("competitor_audit", j_comp))

        # Bước 5: Opportunity scoring (cần GSC của j1 và audit j3)
        j4 = self.submit_job(
            "opportunity_scoring",
            {"required_sources": ["gsc"]},
            priority=4,
            dependencies=[j1, j3],
            deduplicate_key="daily_opportunity_score",
        )
        submitted.append(("opportunity_scoring", j4))

        # Bước 6: Content optimization proposals (phụ thuộc j4, ưu tiên UPDATE)
        j5 = self.submit_job(
            "content_optimization_proposals",
            {"max_proposals": 5},
            priority=5,
            dependencies=[j4],
            deduplicate_key="daily_content_proposals",
        )
        submitted.append(("content_optimization_proposals", j5))

        logger.info("Start All SEO Automation: đã thêm %d jobs vào hàng đợi", len(submitted))

        self.db.execute(
            """
            INSERT INTO audit_logs (actor, action_type, entity_type, entity_id, details_json, status, created_at)
            VALUES ('system', 'START_ALL_AUTOMATION', 'workflow', 'all', ?, 'SUCCESS', ?)
            """,
            (
                json.dumps({"jobs": [{"type": t, "id": i} for t, i in submitted]}, ensure_ascii=False),
                utc_now_iso(),
            ),
        )

        # Đảm bảo background worker và scheduler đang hoạt động
        self.start_worker()

        return {"status": "STARTED", "jobs_submitted": len(submitted), "jobs": submitted}

    def pause_all(self) -> None:
        """Tạm dừng toàn bộ worker."""
        self._pause_event.clear()
        RuntimeStore(self.db).set_state("PAUSED")
        self.db.execute(
            "UPDATE workflow_jobs SET status = ? WHERE status IN (?, ?)",
            (JobStatus.PAUSED, JobStatus.QUEUED, JobStatus.PENDING),
        )
        logger.info("Đã tạm dừng toàn bộ automation")

    def resume_all(self) -> None:
        """Tiếp tục sau khi pause."""
        self._pause_event.set()
        self._stop_event.clear()
        RuntimeStore(self.db).set_state("RUNNING", True, clear_emergency=True)
        self.db.execute(
            "UPDATE workflow_jobs SET status = ? WHERE status = ?",
            (JobStatus.PENDING, JobStatus.PAUSED),
        )
        logger.info("Đã tiếp tục automation")

    def safe_stop(self) -> None:
        """Dừng an toàn — để job đang chạy hoàn thành, không nhận job mới."""
        self._stop_event.set()
        RuntimeStore(self.db).set_state("STOPPED", False)
        logger.info("Safe Stop đã được kích hoạt — không nhận job mới")

    def emergency_stop(self) -> int:
        self._stop_event.set()
        self._pause_event.clear()
        count=RuntimeStore(self.db).emergency_stop()
        logger.warning('Emergency Stop: fenced %d jobs; in-flight external I/O may require reconciliation',count)
        return count

    def stop_worker(self) -> None:
        """Dừng hoàn toàn background worker thread."""
        # Process shutdown preserves saved intent; Safe Stop is an explicit control.
        self._stop_event.set()
        with self._lock:
            if self._worker_thread and self._worker_thread.is_alive():
                self._worker_thread.join(timeout=2.0)
        stopped=not self._worker_thread or not self._worker_thread.is_alive()
        logger.info('Background worker %s', 'stopped' if stopped else 'still draining; new jobs blocked')
        return stopped

    def run_failed_tasks(self) -> int:
        """Chạy lại các task thất bại."""
        result=0
        for row in self.db.fetch_all("SELECT * FROM workflow_jobs WHERE status IN ('FAILED','PARTIAL')"):
            if self._hold_external_retry(row):continue
            result+=self.db.execute("UPDATE workflow_jobs SET status='PENDING',attempts=0,error='',updated_at=? WHERE job_id=? AND status IN ('FAILED','PARTIAL')",(utc_now_iso(),row['job_id']))
        logger.info("Đã reset %d job thất bại để chạy lại", result)
        if result:self.start_worker()
        return result

    def cancel_job(self, job_id: str) -> bool:
        """Hủy một tác vụ cụ thể trong hàng đợi nếu chưa hoàn thành."""
        row = self.db.fetch_one("SELECT * FROM workflow_jobs WHERE job_id = ?", (job_id,))
        if not row:
            return False
        if row["status"] in (JobStatus.COMPLETED, JobStatus.CANCELLED):
            return False
        if row['status']=='RUNNING' and self._hold_external_retry(row):return True
        self.update_job_status(job_id, JobStatus.CANCELLED, error="Đã bị hủy bởi người dùng")
        logger.info("Đã hủy job '%s'", job_id)
        return True

    def cancel_all(self) -> int:
        """Hủy toàn bộ các tác vụ chưa hoàn thành trong hàng đợi."""
        rows = self.db.fetch_all(
            "SELECT job_id FROM workflow_jobs WHERE status IN (?, ?, ?, ?)",
            (JobStatus.PENDING, JobStatus.QUEUED, JobStatus.RUNNING, JobStatus.PAUSED),
        )
        count = 0
        for r in rows:
            if self.cancel_job(r["job_id"]):
                count += 1
        logger.info("Đã hủy tổng cộng %d jobs", count)
        return count

    def retry_job(self, job_id: str) -> bool:
        """Thử lại một job cụ thể đã thất bại, bị hủy hoặc bị chặn."""
        row = self.db.fetch_one("SELECT * FROM workflow_jobs WHERE job_id = ?", (job_id,))
        if not row or row["status"] not in (JobStatus.FAILED, JobStatus.CANCELLED, JobStatus.BLOCKED, JobStatus.PARTIAL, JobStatus.NOT_VERIFIED):
            return False
        if self._hold_external_retry(row):return False
        self.update_job_status(job_id, JobStatus.PENDING, error="")
        self.db.execute("UPDATE workflow_jobs SET attempts = 0 WHERE job_id = ?", (job_id,))
        self.start_worker()
        return True

    def _hold_external_retry(self,row):
        with self.db.connect() as conn:
            state=RuntimeStore.external_outcome(conn,row)
            if not state and not RuntimeStore.checkpoint_valid(row):
                conn.execute("UPDATE workflow_jobs SET status='NOT_VERIFIED',error='INVALID_RECOVERY_CHECKPOINT',updated_at=? WHERE job_id=?",(utc_now_iso(),row['job_id']))
                return True
            if state:
                conn.execute("UPDATE workflow_jobs SET status=?,error='EXTERNAL_WRITE_REQUIRES_VERIFIED_RECEIPT',updated_at=? WHERE job_id=?",(state,utc_now_iso(),row['job_id']))
                return True
        return False

    def get_pending_approvals(self) -> List[Dict[str, Any]]:
        """Lấy danh sách các bản thảo đang chờ duyệt ở HUMAN APPROVAL GATE."""
        return self.db.fetch_all(
            """
            SELECT aq.id as queue_id, aq.draft_id, aq.status as approval_status,
                   aq.requested_by, aq.notes, aq.created_at as queued_at,
                   d.seo_title, d.primary_keyword, d.recommended_action,
                   d.target_existing_url, d.qa_status, d.qa_report_json,
                   d.word_count
            FROM approval_queue aq
            JOIN article_drafts d ON aq.draft_id = d.id
            WHERE aq.status = 'PENDING'
            ORDER BY aq.id DESC
            """
        )

    def deploy_approved_draft(
        self,
        draft_id: int,
        actor: str = "Admin",
        user_confirmed: bool = False,
        mock_mode: bool = False,
    ) -> Dict[str, Any]:
        """
        Triển khai bản thảo đã được phê duyệt lên WordPress:
        - Yêu cầu xác nhận rõ ràng (user_confirmed=True).
        - Kiểm tra quyền Read-Only (WP_READ_ONLY_MODE).
        - Đẩy WordPress / Lưu bản thảo WordPress.
        - Kích hoạt xác minh hậu triển khai QA Layer 15 trên trang LIVE.
        """
        from connectors.wordpress import WordPressConnector

        # 1. Kiểm tra trạng thái phê duyệt trong approval_queue
        appr = self.db.fetch_one(
            "SELECT status FROM approval_queue WHERE draft_id = ? ORDER BY id DESC LIMIT 1",
            (draft_id,),
        )
        if not appr or appr.get("status") != "APPROVED":
            raise PermissionError(
                f"CHẶN AN TOÀN: Bản thảo #{draft_id} chưa được phê duyệt tại Human Approval Gate."
            )

        # 2. Bắt buộc có xác nhận tường minh
        if not user_confirmed:
            raise PermissionError(
                "Yêu cầu xác nhận tường minh từ người dùng (`user_confirmed=True`) trước khi triển khai WordPress."
            )

        # 3. Bảo vệ Read-Only
        wp_conn = WordPressConnector(self.db)
        if wp_conn.read_only_mode and not mock_mode:
            raise PermissionError("Hệ thống đang bật chế độ Read-Only (`WP_READ_ONLY_MODE=true`). Không thể đẩy live.")

        draft = self.db.fetch_one("SELECT * FROM article_drafts WHERE id = ?", (draft_id,))
        if not draft:
            raise ValueError(f"Không tìm thấy bản thảo #{draft_id}")

        from core.approvals import require_approval
        require_approval(self.db, draft,
                         post_id=draft.get("mock_post_id" if mock_mode else "wp_post_id"),
                         mock_mode=mock_mode)

        rec_act = draft.get("recommended_action") or "NEW"
        if rec_act == "MERGE_REVIEW":
            deploy_res = wp_conn.stage_existing_post_update_review(
                draft_id=draft_id,
                actor=actor,
                user_confirmed=user_confirmed,
            )
            live_post_id = deploy_res.get("target_wp_post_id")
            return {"status": "STAGED", "deploy_result": deploy_res,
                    "post_deployment_qa": {"status": "NOT_APPLICABLE"}}
        else:
            deploy_res = wp_conn.push_or_update_draft(
                draft_id=draft_id,
                actor=actor,
                user_confirmed=user_confirmed,
                mock_mode=mock_mode,
            )
            live_post_id = deploy_res.get("wp_post_id") or deploy_res.get("mock_post_id")

        # 4. Kích hoạt QA Layer 15 xác minh hậu triển khai
        target_url = draft.get("target_existing_url") or deploy_res.get("post_url") or ""
        l15_res = {"status": "NOT_APPLICABLE", "layer_15_status": "NOT_APPLICABLE"}
        if not mock_mode and deploy_res.get("wp_status") == "publish":
            l15_res = self._handle_post_deployment_verification({
            "draft_id": draft_id,
            "target_url": target_url,
            "live_post_id": live_post_id,
                "live_verified": False,
            })

        return {
            "status": "DEPLOYED",
            "deploy_result": deploy_res,
            "post_deployment_qa": l15_res,
        }

    def rollback_deployed_draft(
        self,
        draft_id: int,
        actor: str = "Admin",
        mock_mode: bool = False,
        user_confirmed: bool = False,
    ) -> Dict[str, Any]:
        """Khôi phục nội dung bản thảo và bài viết WordPress về phiên bản snapshot trước đó."""
        from connectors.wordpress import WordPressConnector
        wp_conn = WordPressConnector(self.db)
        return wp_conn.rollback_draft(draft_id=draft_id, actor=actor, mock_mode=mock_mode, user_confirmed=user_confirmed)

    def run_daily_audit_now(self, full_scope: bool = False) -> str:
        """Kích hoạt full technical audit ngay lập tức."""
        scope = "full" if full_scope else "priority_urls"
        job_id = self.submit_job(
            "technical_audit",
            {"scope": scope, "triggered_by": "manual"},
            priority=1,
            deduplicate_key=f"manual_technical_audit_{scope}",
        )
        self.start_worker()
        return job_id

    # --- Stats & Monitoring ---

    def get_automation_stats(self) -> Dict[str, Any]:
        """Lấy thống kê tổng quan automation."""
        all_jobs = self.db.fetch_all("SELECT status, COUNT(*) as cnt FROM workflow_jobs GROUP BY status")
        stats = {row["status"]: row["cnt"] for row in all_jobs}

        total = sum(stats.values())
        running = stats.get(JobStatus.RUNNING, 0)
        completed = stats.get(JobStatus.COMPLETED, 0)
        failed = stats.get(JobStatus.FAILED, 0)
        pending = stats.get(JobStatus.PENDING, 0) + stats.get(JobStatus.QUEUED, 0)
        approval = stats.get(JobStatus.APPROVAL_PENDING, 0)

        # Token usage today
        token_today = self.db.fetch_one(
            """
            SELECT SUM(total_tokens) as tokens, SUM(cost_usd) as cost
            FROM token_usage_log
            WHERE SUBSTR(created_at, 1, 10) = strftime('%Y-%m-%d', 'now')
               OR DATE(created_at) = DATE('now')
            """
        ) or {}

        return {
            "total_jobs": total,
            "running": running,
            "completed": completed,
            "failed": failed,
            "partial": stats.get(JobStatus.PARTIAL, 0),
            "not_verified": stats.get(JobStatus.NOT_VERIFIED, 0),
            "pending": pending,
            "approval_pending": approval,
            "token_today": int(token_today.get("tokens") or 0),
            "cost_today_usd": float(token_today.get("cost") or 0.0),
            "is_paused": not self._pause_event.is_set(),
            "worker_alive": self._worker_thread is not None and self._worker_thread.is_alive(),
            "worker_health": RuntimeStore(self.db).worker_health(),
            "needs_reconciliation": stats.get(JobStatus.NEEDS_RECONCILIATION,0),
        }

    # --- Background Worker Execution ---

    def start_worker(self, restore_only: bool = False) -> None:
        """Khởi động background worker thread nếu chưa chạy."""
        with self._lock:
            if RuntimeStore(self.db).emergency_active():return
            if self._worker_thread is not None and self._worker_thread.is_alive():
                return
            if restore_only:
                state = RuntimeStore(self.db).state()
                if not state or state["mode"] == "STOPPED":
                    return
            self._stop_event.clear()
            if not restore_only:
                RuntimeStore(self.db).set_state("RUNNING" if self._pause_event.is_set() else "PAUSED")
            self.recover_on_startup()
            self._worker_thread = threading.Thread(
                target=self._worker_loop, daemon=True, name="htd-orchestrator-worker"
            )
            self._worker_thread.start()
            logger.info("Background Worker Thread đã khởi động thành công.")

    def _worker_loop(self) -> None:
        """Separate process heartbeat continues during idle, pause and long jobs."""
        from core.automation_runtime import WORKER_HEARTBEAT_SECONDS
        store=RuntimeStore(self.db);done=threading.Event()
        def beat():
            while not done.is_set():
                try:store.worker_heartbeat(self.worker_id)
                except Exception as exc:logger.warning('Worker heartbeat unavailable: %s',type(exc).__name__)
                done.wait(WORKER_HEARTBEAT_SECONDS)
        thread=threading.Thread(target=beat,daemon=True,name='htd-worker-heartbeat')
        thread.start()
        try:self._run_worker_loop()
        finally:
            done.set();thread.join(timeout=2)
            try:store.worker_stopped(self.worker_id)
            except Exception as exc:logger.warning('Worker shutdown marker unavailable: %s',type(exc).__name__)

    def _run_worker_loop(self) -> None:
        """Vòng lặp lấy job sẵn sàng theo thứ tự phụ thuộc (DAG) và thực thi."""
        logger.info("Worker loop bắt đầu xử lý hàng đợi jobs.")
        while not self._stop_event.is_set():
            try:
                state = RuntimeStore(self.db).state()
            except Exception as exc:
                logger.warning("Runtime control unavailable: %s", type(exc).__name__)
                self._stop_event.wait(1)
                continue
            if state and state["mode"] == "STOPPED":
                self._stop_event.set()
                break
            if state and state["mode"] == "PAUSED":
                self._pause_event.clear()
            elif state:
                self._pause_event.set()
            if not self._pause_event.is_set():
                self._stop_event.wait(0.2)
                continue

            try:
                job = self._fetch_next_executable_job()
                if job:
                    self._execute_job(job)
                else:
                    self.recover_on_startup()
                    self._stop_event.wait(0.2)
            except Exception as exc:
                logger.error("Lỗi ngoại lệ trong worker loop: %s", type(exc).__name__)
                self._stop_event.wait(0.2)

    def _fetch_next_executable_job(self) -> Optional[Dict[str, Any]]:
        def sync_dependency(dep):
            if dep.get('job_type') in ('gsc_ga4_sync', 'daily_gsc_sync'):
                return True
            if dep.get('job_type') == 'agent_step':
                try:
                    return json.loads(dep.get('result_json') or '{}').get('agent_tool') == 'sync_google'
                except (ValueError, AttributeError):
                    return False
            return False
        candidates = self.db.fetch_all("SELECT * FROM workflow_jobs WHERE status='PENDING' ORDER BY priority,created_at,id")
        waiting = {'PENDING','QUEUED','RUNNING','PAUSED'}
        for job in candidates:
            if job['job_type'] == 'manual_draft_review':
                try:
                    retry_at = json.loads(job.get('result_json') or '{}').get('retry_at', '')
                    if retry_at > utc_now_iso(): continue
                except (ValueError, TypeError, AttributeError):
                    self.update_job_status(job['job_id'], JobStatus.BLOCKED, error='INVALID_MANUAL_QA_CHECKPOINT'); continue
            if job['job_type'] == 'agent_step':
                from services.agent_schedule import admission as content_admission
                if not content_admission(self.db, job['job_id']): continue
            try:
                deps = json.loads(job.get('dependencies_json') or '[]')
                data = json.loads(job.get('input_json') or '{}')
                required = data.get('required_sources', [])
                if not isinstance(deps,list) or not isinstance(required,list) or any(x not in ('gsc','ga4') for x in required):
                    raise ValueError('Invalid dependency policy')
            except (ValueError,TypeError):
                self.update_job_status(job['job_id'], JobStatus.BLOCKED, error='Invalid dependency policy')
                continue
            ready, reason = True, ''
            for dep_id in deps:
                dep = self.get_job_status(dep_id)
                if not dep:
                    reason = 'Missing dependency'; break
                if dep['status'] in waiting:
                    ready = False; continue
                if sync_dependency(dep) and required:
                    try:
                        result = json.loads(dep.get('result_json') or '{}')
                        statuses = result.get('source_statuses') or {k:v.get('status') for k,v in result.get('details',{}).items()}
                    except (ValueError,TypeError,AttributeError):
                        statuses = {}
                    failed = [source for source in required if statuses.get(source) != 'SUCCESS']
                    if failed:
                        reason = 'Required source not verified: '+','.join(failed); break
                elif dep['status'] != 'COMPLETED':
                    reason = 'Required dependency '+dep_id+' is '+dep['status']; break
            if required and not any(sync_dependency(self.get_job_status(d) or {}) for d in deps):
                reason = 'Source requirement has no sync dependency'
            if reason:
                self.update_job_status(job['job_id'], JobStatus.BLOCKED, error=reason)
            elif ready:
                if job['job_type'] == 'agent_analyze':
                    from services.agent_wait import admission
                    if admission(self.db, job['job_id']) is not None:
                        continue
                return job
        return None

    def _execute_job(self, job: Dict[str, Any]) -> None:
        store = RuntimeStore(self.db)
        token = self.worker_id + ':' + uuid.uuid4().hex
        claimed = store.claim_job(job['job_id'], token)
        if not claimed:
            return
        job_id = claimed['job_id']
        self._execution.owner = token
        attempts, maximum = claimed['attempts'], claimed['max_attempts']
        done = threading.Event()
        lost = threading.Event()
        def heartbeat():
            while not done.wait(10):
                try:
                    if not store.renew('job:'+job_id, token, 120):
                        lost.set()
                        self._stop_event.set()
                        return
                    control = store.state()
                    if control and control['mode'] == 'STOPPED':
                        self._stop_event.set()
                    elif control and control['mode'] == 'PAUSED':
                        self._pause_event.clear()
                except Exception as exc:
                    logger.warning('Lease heartbeat delayed: %s', type(exc).__name__)
        thread = threading.Thread(target=heartbeat, daemon=True, name='htd-job-heartbeat')
        thread.start()
        try:
            data = json.loads(claimed.get('input_json') or '{}')
            with progress_context(self.db,job_id,token):
                emit_progress('STARTED','Bắt đầu công đoạn: '+claimed['job_type'])
                result = self._dispatch_handler(claimed['job_type'], data, job_id)
                emit_progress('FINISHED','Kết thúc công đoạn: '+str(result.get('status','Chưa có kết quả')))
            checkpoint=json.loads((self.get_job_status(job_id) or {}).get('result_json') or '{}')
            for field in ('live_progress','progress_events','external_write'):
                if field in checkpoint:result[field]=checkpoint[field]
            state = result.get('status')
            final = {'SUCCESS':'COMPLETED','COMPLETED':'COMPLETED','SKIPPED':'SKIPPED',
                     'WAITING':'PENDING',
                     'PAUSED':'PAUSED','STOPPED':'PENDING','APPROVAL_PENDING':'APPROVAL_PENDING',
                     'BLOCKED_BY_CONFIGURATION':'BLOCKED','BLOCKED':'BLOCKED',
                     'PARTIAL':'PARTIAL','NOT_VERIFIED':'NOT_VERIFIED'}.get(state, 'FAILED')
            if state=='NEEDS_RECONCILIATION':final=JobStatus.NEEDS_RECONCILIATION
            if not lost.is_set():
                store.finish_job(job_id, token, final, result=result, cooperative=state in ('PAUSED','STOPPED','WAITING'))
            logger.info('Job %s result=%s owner=%s', job_id, final, self.worker_id)
        except Exception as exc:
            with self.db.connect() as conn:
                current=conn.execute('SELECT * FROM workflow_jobs WHERE job_id=?',(job_id,)).fetchone()
                external=store.external_outcome(conn,current) if current else None
            final = external or ('PENDING' if attempts < maximum else 'FAILED')
            logger.error('Job %s failed: %s', job_id, type(exc).__name__)
            store.finish_job(job_id, token, final, error=type(exc).__name__)
        finally:
            done.set()
            thread.join(timeout=2)
            self._execution.owner = None

    def _dispatch_handler(self, job_type: str, input_data: Dict[str, Any], job_id: str) -> Dict[str, Any]:
        """Điều phối đến dịch vụ tương ứng dựa trên job_type."""
        if job_type == 'manual_draft_review':
            from services.draft_review import run_review
            return run_review(self.db, input_data, job_id)
        if job_type == 'agent_analyze':
            from services.seo_agent import analyze
            return analyze(self.db, input_data.get('request_id'), job_id, owner=getattr(self._execution, 'owner', None))
        if job_type == 'agent_step':
            from services.seo_agent import execute
            return execute(self.db, input_data, job_id, self)
        if job_type == 'guided_seo_audit':
            from services.guided_seo import run
            return run(self.db, input_data, job_id, self)
        if job_type in ("gsc_ga4_sync", "daily_gsc_sync"):
            return self._handle_gsc_sync(input_data)
        elif job_type in ("sitemap_crawl", "daily_sitemap_crawl"):
            return self._handle_sitemap_crawl(input_data)
        elif job_type in ("technical_audit", "daily_technical_audit", "technical_audit_full"):
            return self._handle_technical_audit(input_data, job_id)
        elif job_type in ("competitor_audit", "daily_competitor_audit", "competitor_check", "daily_competitor_check"):
            return self._handle_competitor_audit(input_data)
        elif job_type in ("opportunity_scoring", "daily_opportunity_score"):
            return self._handle_opportunity_scoring(input_data)
        elif job_type in ("content_optimization_proposals", "daily_content_proposals"):
            return self._handle_content_proposals(input_data, job_id)
        elif job_type=='qa_review_pending':
            from services.qa_recovery import run
            return run(self.db,job_id)
        elif job_type=='agent_draft_delivery':
            from services.agent_draft_delivery import run
            return run(self.db,job_id,owner=getattr(self._execution,'owner',None))
        elif job_type in ("post_deployment_verification",):
            return self._handle_post_deployment_verification(input_data)
        elif job_type in ("db_backup",):
            return self._handle_db_backup(input_data)
        else:
            return {"status": "UNKNOWN_JOB_TYPE", "job_type": job_type}

    # --- Handlers ---

    def _handle_gsc_sync(self, input_data: Dict[str, Any]) -> Dict[str, Any]:
        from connectors.gsc import GSCConnector
        from connectors.ga4 import GA4Connector
        days = int(input_data.get('days',28))
        details = {}
        for name, factory in (('gsc',GSCConnector),('ga4',GA4Connector)):
            try:
                emit_progress('SOURCE_CONNECTION','Đang kiểm tra quyền đọc '+name.upper())
                connector = factory(self.db)
                connected, label, message = connector.test_connection()
                if not connected:
                    result = {'status':'BLOCKED' if label in ('DEMO','CONFIG_REQUIRED','AUTH_REQUIRED') else 'FAILED', 'reason':message, 'data_label':'NONE', 'rows_processed':0}
                else:
                    emit_progress('SOURCE_SYNC','Đang tải và lưu dữ liệu '+name.upper()+'; chờ API trả kết quả.')
                    result = dict(connector.sync_incremental(days=days,lookback=int(input_data.get('lookback',3))))
                    raw = result.get('status')
                    result['status'] = ('SUCCESS' if raw=='SUCCESS' else 'BLOCKED' if raw in ('BLOCKED','BLOCKED_BY_CONFIGURATION','CONFIG_REQUIRED','AUTH_REQUIRED') else 'NOT_VERIFIED' if raw in ('SKIPPED','NOT_VERIFIED','PENDING') else 'FAILED')
                    if result['status'] != 'SUCCESS':
                        result['reason'] = result.get('reason') or result.get('message') or str(raw)
                details[name] = result
                emit_progress('SOURCE_RESULT',name.upper()+': '+str(result['status'])+f"; đã lưu {int(result.get('rows_processed') or 0)} dòng.")
            except Exception as exc:
                details[name] = {'status':'FAILED','reason':type(exc).__name__,'data_label':'NONE','rows_processed':0}
        statuses = {key:value['status'] for key,value in details.items()}
        success = [v for v in details.values() if v['status']=='SUCCESS']
        overall = ('SUCCESS' if len(success)==2 else 'PARTIAL' if success else 'FAILED' if 'FAILED' in statuses.values() else 'BLOCKED_BY_CONFIGURATION' if 'BLOCKED' in statuses.values() else 'NOT_VERIFIED')
        labels = {v.get('data_label','NONE') for v in success}
        label = next(iter(labels)) if len(labels)==1 else 'MIXED' if labels else 'NONE'
        total = sum(int(v.get('rows_processed') or 0) for v in success)
        message = '; '.join(k+'='+v['status']+(' ('+str(v.get('reason',''))+')' if v['status']!='SUCCESS' else '') for k,v in details.items())
        if overall == 'BLOCKED_BY_CONFIGURATION':
            message = 'Chưa cấu hình OAuth: '+message
        self.db.log_sync_run('gsc_incremental','google_search_console+google_analytics_4',overall,records_processed=total,data_label=label,error_details=message)
        count = self.db.fetch_one('SELECT COUNT(*) AS cnt FROM gsc_queries') or {}
        return {'status':overall,'source_statuses':statuses,'details':details,'data_label':label,'rows_synced':total,'queries_in_db':count.get('cnt',0),'message':message}

    def _handle_sitemap_crawl(self, input_data: Dict[str, Any]) -> Dict[str, Any]:
        """Xử lý quét đệ quy sitemap."""
        from services.sitemap_crawler import LiveSitemapCrawler
        emit_progress('SITEMAP','Đang đọc sitemap và cập nhật danh sách URL HTD.')
        crawler = LiveSitemapCrawler(self.db)
        result=crawler.sync_live_sitemap()
        from core.config import settings
        if settings.autonomous_mode and result.get('status')=='SUCCESS':
            if not result.get('urls_synced'):
                return dict(result,status='NOT_VERIFIED',reason='NO_SITEMAP_URLS_VERIFIED')
            from services.autonomous_seo import prepare_inputs
            result['autonomous_preparation']=prepare_inputs(self.db)
        return result

    def _handle_competitor_audit(self, input_data: Dict[str, Any]) -> Dict[str, Any]:
        """Xử lý kiểm tra đối thủ cạnh tranh và phân tích khoảng trống từ khóa."""
        from services.competitor_monitor import CompetitorIntelligenceService
        service=CompetitorIntelligenceService(self.db)
        emit_progress('COMPETITOR_DISCOVERY','Đang tìm URL đối thủ từ SERP và kiểm tra cấu hình/cache.')
        from core.config import settings
        discovery=service.discover_targets() if settings.autonomous_mode and 'targets' not in input_data else None
        targets=input_data.get('targets')
        if settings.autonomous_mode and 'targets' not in input_data:
            configured=service.configuration().get('targets',[])
            if configured:
                targets=configured[-max(1,min(10,settings.autonomous_serp_keywords_per_run)):]
        emit_progress('COMPETITOR_AUDIT','Đang xác minh HTTP và bằng chứng SERP của URL đối thủ.')
        result=service.audit_configured(targets)
        if settings.autonomous_mode:
            result['audit_scope']='AUTONOMOUS_BOUNDED_BATCH'
            result['configured_targets_total']=len(service.configuration().get('targets',[]))
        if discovery is not None:result['discovery']=discovery
        return result

    def _handle_technical_audit(self, input_data: Dict[str, Any], job_id: str = "") -> Dict[str, Any]:
        """
        Xử lý kiểm toán kỹ thuật với:
        - Quét toàn bộ sitemap khi scope='full'
        - Xử lý theo lô (batching) & điều tiết tốc độ (rate limiting)
        - Checkpoint & resume: bỏ qua URL đã quét gần đây để tiếp tục sau gián đoạn
        - Cập nhật tiến độ liên tục vào result_json
        """
        from services.page_auditor import PageAuditorService
        from core.config import settings

        auditor = PageAuditorService(self.db)
        scope = input_data.get("scope", "priority_urls")
        if job_id:
            stored_job = self.get_job_status(job_id) or {}
            if stored_job.get("job_type") == "technical_audit_full":
                scope = "full"
        batch_size = int(input_data.get("batch_size") or 15)
        rate_limit_sec = float(input_data.get("rate_limit_seconds", settings.crawler_rate_limit_seconds or 0.0))
        if batch_size < 1 or rate_limit_sec < 0:
            raise ValueError("Audit batch size must be positive and rate limit nonnegative")

        # Lấy danh sách URL hợp lệ trong sitemap
        if scope == "full":
            all_urls = self.db.fetch_all(
                """
                SELECT url FROM sitemap_urls
                WHERE is_active = 1
                  AND url NOT LIKE '%#%'
                  AND url NOT LIKE '%?%'
                ORDER BY lastmod DESC
                """
            )
        else:
            all_urls = self.db.fetch_all(
                """
                SELECT url FROM sitemap_urls
                WHERE is_active = 1
                  AND url NOT LIKE '%#%'
                  AND url NOT LIKE '%?%'
                ORDER BY lastmod DESC LIMIT 15
                """
            )

        total_urls = len(all_urls)
        if total_urls == 0:
            return {"status": "SKIPPED", "urls_audited": 0, "message": "Không có URL nào trong sitemap."}

        # Checkpoint: Lấy danh sách URL đã audit trong vòng 24 giờ qua để cho phép resume
        recent_audited = self.db.fetch_all(
            "SELECT normalized_url FROM crawled_pages WHERE crawled_at >= DATETIME('now', '-24 hours') AND http_status BETWEEN 200 AND 499 AND http_status != 429"
        )
        recent_set = {r["normalized_url"].rstrip("/") for r in recent_audited if r.get("normalized_url")}

        pending_urls = [u["url"] for u in all_urls if u["url"].rstrip("/") not in recent_set]
        already_audited = total_urls - len(pending_urls)
        logger.info(
            "Technical Audit scope='%s': Tổng %d URLs (Đã audit gần đây: %d, Cần audit: %d)",
            scope, total_urls, already_audited, len(pending_urls),
        )

        audited_count = 0
        error_count = 0

        # Xử lý theo lô có rate limiting và checkpoint
        for i in range(0, len(pending_urls), batch_size):
            if self._stop_event.is_set():
                logger.info("Technical Audit dừng do yêu cầu safe stop.")
                break
            if not self._pause_event.is_set():
                logger.info("Technical Audit tạm dừng do pause_all.")
                break

            batch = pending_urls[i : i + batch_size]
            for url in batch:
                if self._stop_event.is_set():
                    break
                emit_progress('AUDIT_URL','Đang kiểm tra kỹ thuật trang HTD.',target=url,completed=already_audited+audited_count+error_count,total=total_urls)
                try:
                    response = auditor.crawl_live_url(url)
                    if response.get("error") or response.get("http_status") == 0 or int(response.get("http_status") or 200) >= 500 or response.get("http_status") == 429:
                        error_count += 1
                    else:
                        audited_count += 1
                except Exception as exc:
                    error_count += 1
                    logger.warning("Audit thất bại URL %s: %s", url, exc)
                if rate_limit_sec > 0:
                    self._stop_event.wait(rate_limit_sec)

            # Cập nhật checkpoint & tiến độ liên tục
            progress = {
                "scope": scope,
                "total_urls": total_urls,
                "audited": already_audited + audited_count,
                "pending": max(0, len(pending_urls) - audited_count),
                "errors": error_count,
                "progress_percent": round(((already_audited + audited_count) / max(1, total_urls)) * 100, 1),
                "batch_index": (i // batch_size) + 1,
                "total_batches": max(1, (len(pending_urls) + batch_size - 1) // batch_size),
            }
            if job_id:
                stored=json.loads((self.get_job_status(job_id) or {}).get('result_json') or '{}')
                for field in ('live_progress','progress_events'):
                    if field in stored:progress[field]=stored[field]
                owner = getattr(self._execution, "owner", None)
                if owner:
                    if not RuntimeStore(self.db).checkpoint_job(job_id, owner, progress):
                        self._stop_event.set()
                        break
                else:
                    self.db.execute("UPDATE workflow_jobs SET result_json = ?, updated_at = ? WHERE job_id = ?", (json.dumps(progress, ensure_ascii=False), utc_now_iso(), job_id))

        return {
            "status": ("STOPPED" if self._stop_event.is_set() else "PAUSED" if not self._pause_event.is_set()
                       else "PARTIAL" if error_count or already_audited + audited_count < total_urls else "SUCCESS"),
            "scope": scope,
            "urls_audited": audited_count,
            "previously_cached": already_audited,
            "total_urls": total_urls,
            "errors": error_count,
        }

    def _handle_opportunity_scoring(self, input_data: Dict[str, Any]) -> Dict[str, Any]:
        """Xử lý tính điểm cơ hội SEO chuẩn hóa, không cộng trùng."""
        from services.opportunity_scorer import OpportunityScorerService
        emit_progress('SEO_SCORING','Đang đối chiếu keyword/URL và chấm điểm cơ hội SEO từ dữ liệu đã đồng bộ.')
        from core.config import settings
        if settings.autonomous_mode:
            if not self.db.fetch_one('SELECT 1 AS ok FROM content_master LIMIT 1') or not self.db.fetch_one('SELECT 1 AS ok FROM product_facts LIMIT 1'):
                return {'status':'BLOCKED_BY_CONFIGURATION','reason':'VERIFIED_MASTER_DATA_REQUIRED'}
            from services.content_matcher import ContentMatcherService
            ContentMatcherService(self.db).match_all_master_keywords()
        scorer = OpportunityScorerService(self.db)
        return scorer.build_all_opportunities()

    def scheduled_dependencies(self, job_type):
        required = {'technical_audit':['sitemap_crawl'],
                    'opportunity_scoring':['gsc_ga4_sync','technical_audit'],
                    'content_optimization_proposals':['opportunity_scoring']}.get(job_type, [])
        deps = []
        for kind in required:
            row = self.db.fetch_one('SELECT job_id FROM workflow_jobs WHERE job_type=? ORDER BY id DESC LIMIT 1',(kind,))
            # Missing prerequisites must remain explicit blocked dependencies.
            deps.append(row['job_id'] if row else 'missing:'+kind)
        return deps, {'required_sources':['gsc']} if job_type=='opportunity_scoring' else {}

    def _handle_content_proposals(self, input_data: Dict[str, Any], job_id: str) -> Dict[str, Any]:
        from core.config import settings
        if settings.autonomous_mode:
            from services.autonomous_seo import run_cycle
            return run_cycle(self.db,job_id,int(input_data.get('max_proposals',settings.autonomous_daily_article_limit)))
        from services.content_generator import ContentGeneratorService
        from services.qa_pipeline import Advanced15LayerQAPipeline
        from services.content_optimization import DailyContentOptimization
        return DailyContentOptimization(self.db, ContentGeneratorService(self.db), Advanced15LayerQAPipeline(self.db)).run(job_id,int(input_data.get('max_proposals',5)))

    def _handle_post_deployment_verification(self, input_data: Dict[str, Any]) -> Dict[str, Any]:
        """Xử lý xác minh hậu triển khai (Layer 15) sau khi bản thảo được người dùng duyệt đẩy."""
        from services.qa_pipeline import Advanced15LayerQAPipeline
        qa_pipeline = Advanced15LayerQAPipeline(self.db)
        draft_id = input_data.get("draft_id")
        target_url = input_data.get("target_url") or ""
        live_post_id = input_data.get("live_post_id")

        draft = self.db.fetch_one("SELECT * FROM article_drafts WHERE id = ?", (draft_id,))
        if not draft:
            return {"status": "FAILED", "reason": f"Không tìm thấy bản thảo #{draft_id}"}

        res_l15 = qa_pipeline.run_layer_15_post_deployment(
            html_content=draft.get("html_content") or "",
            target_url=target_url or draft.get("target_existing_url") or "",
            draft_id=draft_id,
            is_post_deployment=True,
            live_verified=bool(input_data.get("live_verified", False)),
        )

        return {
            "status": "SUCCESS" if res_l15.status == "PASS" else "WARNING",
            "layer_15_status": res_l15.status,
            "layer_15_score": res_l15.score,
            "issues": [i.message for i in res_l15.issues],
            "warnings": res_l15.warnings,
        }

    def _handle_db_backup(self, input_data: Dict[str, Any]) -> Dict[str, Any]:
        """Sao lưu cơ sở dữ liệu SQLite định kỳ an toàn."""
        import sqlite3
        from pathlib import Path
        backup_dir = self.db.db_path.resolve().parent / "backups"
        backup_dir.mkdir(parents=True, exist_ok=True)
        backup_file = backup_dir / f"htd_seo_backup_{datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S_%f')}.db"
        if Path(self.db.db_path).exists():
            started = time.monotonic()
            def progress(*_args):
                if time.monotonic() - started > 60:
                    raise TimeoutError("SQLite backup exceeded 60 seconds")
            with closing(sqlite3.connect(self.db.db_path.resolve().as_uri() + '?mode=ro', uri=True, timeout=5)) as source, closing(sqlite3.connect(backup_file)) as target:
                source.backup(target, pages=256, progress=progress, sleep=0.05)
                if target.execute('PRAGMA quick_check').fetchone()[0] != 'ok':
                    raise RuntimeError("SQLite backup integrity failure")
            return {"status": "SUCCESS", "backup_path": str(backup_file)}
        return {"status": "SKIPPED", "reason": "DB file not found"}


# Singleton
orchestrator = WorkflowOrchestrator()
