"""
HTD SEO AI Command Center — Job Scheduler.
Lịch tự động hằng ngày/tuần; tích hợp Windows Task Scheduler (tùy chọn).
"""
from __future__ import annotations

import json
import threading
import time
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from core.db import db_manager, utc_now_iso
from core.logging_utils import get_logger
from core.automation_runtime import RuntimeStore
from core.config import settings
from core.orchestrator import orchestrator

logger = get_logger("scheduler")


# Cấu hình lịch mặc định (có thể chỉnh trong Settings)
DEFAULT_SCHEDULE: List[Dict[str, Any]] = [
    {
        "name": "gsc_ga4_daily_sync",
        "job_type": "gsc_ga4_sync",
        "interval_hours": 24,
        "priority": 1,
        "enabled": True,
        "description": "Đồng bộ GSC/GA4 incremental hằng ngày",
    },
    {
        "name": "sitemap_daily_check",
        "job_type": "sitemap_crawl",
        "interval_hours": 24,
        "priority": 2,
        "enabled": True,
        "description": "Phát hiện thay đổi sitemap và URL hằng ngày",
    },
    {
        "name": "technical_audit_priority",
        "job_type": "technical_audit",
        "interval_hours": 24,
        "priority": 3,
        "enabled": True,
        "description": "Audit kỹ thuật URL ưu tiên hằng ngày",
    },
    {
        "name": "technical_audit_full",
        "job_type": "technical_audit_full",
        "interval_hours": 168,  # 7 ngày
        "priority": 5,
        "enabled": True,
        "description": "Audit kỹ thuật toàn site hằng tuần",
    },
    {
        "name": "opportunity_scoring_daily",
        "job_type": "opportunity_scoring",
        "interval_hours": 24,
        "priority": 4,
        "enabled": True,
        "description": "Tính toán opportunity score sau khi đồng bộ dữ liệu",
    },
    {
        "name": "competitor_check_daily",
        "job_type": "competitor_audit",
        "interval_hours": 24,
        "priority": 4,
        "enabled": True,
        "description": "Kiểm tra đối thủ và khoảng trống từ khóa hằng ngày",
    },
    {
        "name": "daily_content_optimization",
        "job_type": "content_optimization_proposals",
        "interval_hours": 24,
        "priority": 6,
        "enabled": True,
        "description": "Đề xuất tối ưu URL có dữ liệu mới sau đồng bộ/audit/scoring; dừng chờ duyệt",
    },
    {
        "name": "backup_integrity_check",
        "job_type": "db_backup",
        "interval_hours": 24,
        "priority": 9,
        "enabled": True,
        "description": "Sao lưu DB và kiểm tra tính toàn vẹn dữ liệu",
    },
]


def runtime_schedules(db=None):
    schedules = list(DEFAULT_SCHEDULE)
    if settings.groq_free_review_mode:
        schedules.append({'name':'pending_qa_review','job_type':'qa_review_pending','interval_hours':1/60,
            'priority':6,'enabled':True,'description':'Tiếp tục phúc khảo bản thảo đã lưu; không viết bài hoặc gửi WordPress'})
    if db is not None:
        from services.agent_draft_delivery import AgentDraftPolicy
        if AgentDraftPolicy(db).enabled():
            schedules.append({'name':'agent_draft_delivery','job_type':'agent_draft_delivery','interval_hours':1/60,
                'priority':7,'enabled':True,'description':'Ủy quyền Agent gửi bản nháp đã đủ QA; không publish hoặc sửa bài public'})
    return schedules


class JobScheduler:
    """Lên lịch và kích hoạt jobs theo chu kỳ, lưu trạng thái vào SQLite."""

    _instance: Optional["JobScheduler"] = None
    _lock = threading.Lock()

    def __new__(cls):
        with cls._lock:
            if cls._instance is None:
                cls._instance = super().__new__(cls)
                cls._instance._initialized = False
            return cls._instance

    def __init__(self):
        if self._initialized:
            return
        self.db = db_manager
        self._scheduler_thread: Optional[threading.Thread] = None
        self._stop_event = threading.Event()
        self._initialized = True
        self.owner = uuid.uuid4().hex
        self.worker = None

    def _get_last_run(self, schedule_name: str, job_type: str = "") -> Optional[str]:
        """Lấy thời gian chạy lần cuối của lịch trình từ workflow_jobs hoặc sync_runs."""
        import hashlib
        job_id = hashlib.md5(schedule_name.encode("utf-8")).hexdigest()

        # 1. Tra cứu từ workflow_jobs theo job_id (md5 của schedule_name) hoặc job_type
        row = self.db.fetch_one(
            """
            SELECT finished_at, started_at, created_at FROM workflow_jobs
            WHERE (job_id = ? OR job_type = ? OR job_type = ?) AND status IN ('SUCCESS', 'COMPLETED', 'FAILED', 'BLOCKED', 'CANCELLED', 'PARTIAL', 'NOT_VERIFIED', 'SKIPPED', 'APPROVAL_PENDING')
            ORDER BY id DESC LIMIT 1
            """,
            (job_id, schedule_name, job_type),
        )
        if row and (row.get("finished_at") or row.get("started_at") or row.get("created_at")):
            return row.get("finished_at") or row.get("started_at") or row.get("created_at")

        # 2. Tra cứu từ sync_runs
        s_row = self.db.fetch_one(
            """
            SELECT finished_at, started_at FROM sync_runs
            WHERE (sync_type = ? OR sync_type = ?) AND status IN ('SUCCESS', 'COMPLETED')
            ORDER BY id DESC LIMIT 1
            """,
            (schedule_name, job_type),
        )
        if s_row:
            return s_row.get("finished_at") or s_row.get("started_at")
        return None

    def _has_active_job(self, job_type: str, schedule_name: str) -> bool:
        """Kiểm tra xem đã có job tương tự đang PENDING hoặc RUNNING chưa."""
        import hashlib
        job_id = hashlib.md5(schedule_name.encode("utf-8")).hexdigest()

        row = self.db.fetch_one(
            """
            SELECT id FROM workflow_jobs
            WHERE (job_id = ? OR job_type = ?) AND (status IN ('PENDING', 'RUNNING', 'QUEUED', 'PAUSED','NEEDS_RECONCILIATION') OR (status='APPROVAL_PENDING' AND job_type!='content_optimization_proposals'))
            LIMIT 1
            """,
            (job_id, job_type),
        )
        return bool(row)

    def _should_run(self, schedule: Dict[str, Any]) -> bool:
        """Kiểm tra xem lịch trình có cần chạy không."""
        if not schedule.get("enabled", True):
            return False
        if schedule['job_type']=='qa_review_pending':
            from services.qa_recovery import due
            if not due(self.db):return False
        if schedule['job_type']=='agent_draft_delivery':
            from services.agent_draft_delivery import due
            if not due(self.db):return False
        last_run = self._get_last_run(schedule["name"], schedule.get("job_type", ""))
        if last_run is None:
            return True
        try:
            last_dt = datetime.fromisoformat(last_run.replace(" UTC", "+00:00"))
            if last_dt.tzinfo is None:
                last_dt = last_dt.replace(tzinfo=timezone.utc)
        except Exception:
            return True
        interval = timedelta(hours=schedule["interval_hours"])
        return datetime.now(timezone.utc) >= last_dt + interval

    def check_and_trigger(self) -> List[str]:
        """Fence concurrent ticks, including callers outside the background loop."""
        store=RuntimeStore(self.db);token=uuid.uuid4().hex
        if not store.acquire('scheduler-tick',token,30):return []
        try:return self._check_and_trigger(token)
        finally:store.release('scheduler-tick',token)

    def _check_and_trigger(self,token) -> List[str]:
        """Kiểm tra và kích hoạt các lịch trình đến hạn. Tránh tạo job trùng lặp."""
        worker = self.worker or orchestrator
        control = RuntimeStore(self.db).state()
        if not control or control["mode"] != "RUNNING" or worker._stop_event.is_set() or not worker._pause_event.is_set():
            return []
        triggered = []
        for schedule in RuntimeStore(self.db).schedules(runtime_schedules(self.db)):
            if not RuntimeStore(self.db).renew('scheduler-tick',token,30):break
            if self._should_run(schedule):
                if self._has_active_job(schedule["job_type"], schedule["name"]):
                    logger.info("Scheduler: Bỏ qua kích hoạt '%s' do đã có job đang hoạt động.", schedule["name"])
                    continue
                try:
                    dependencies, policy = worker.scheduled_dependencies(schedule['job_type'])
                    key = schedule['name'] + (':'+utc_now_iso()[:10] if schedule['job_type']=='content_optimization_proposals' else '')
                    job_id = worker.submit_job(
                        job_type=schedule["job_type"],
                        input_data={"triggered_by": "scheduler", "schedule_name": schedule["name"], **policy},
                        priority=schedule["priority"],
                        dependencies=dependencies,
                        deduplicate_key=key,
                    )
                    triggered.append(job_id)
                    logger.info(
                        "Scheduler kích hoạt job '%s' (type='%s', id='%s')",
                        schedule["name"],
                        schedule["job_type"],
                        job_id,
                    )
                except Exception as exc:
                    logger.error("Scheduler lỗi khi kích hoạt '%s': %s", schedule["name"], exc)
        if triggered and not worker._stop_event.is_set() and worker._pause_event.is_set():
            worker.start_worker(restore_only=True)
        return triggered

    def get_schedule_status(self) -> List[Dict[str, Any]]:
        """Lấy trạng thái tất cả lịch trình."""
        result = []
        for schedule in RuntimeStore(self.db).schedules(runtime_schedules(self.db),persist=False):
            last_run = self._get_last_run(schedule["name"], schedule.get("job_type", ""))
            if last_run:
                try:
                    last_dt = datetime.fromisoformat(last_run.replace(" UTC", "+00:00"))
                    if last_dt.tzinfo is None:
                        last_dt = last_dt.replace(tzinfo=timezone.utc)
                    next_dt = last_dt + timedelta(hours=schedule["interval_hours"])
                    next_run = next_dt.strftime("%Y-%m-%d %H:%M UTC")
                    overdue = datetime.now(timezone.utc) >= next_dt
                except Exception:
                    next_run = "Chưa xác định"
                    overdue = False
            else:
                next_run = "Chưa chạy lần nào"
                overdue = True

            result.append({
                "name": schedule["name"],
                "description": schedule["description"],
                "interval_hours": schedule["interval_hours"],
                "enabled": schedule["enabled"],
                "last_run": last_run or "Chưa chạy",
                "next_run": next_run,
                "overdue": overdue,
            })
        return result

    def start_background_scheduler(self) -> None:
        with self._lock:
            self._start_background_scheduler()

    def _start_background_scheduler(self) -> None:
        if self._scheduler_thread and self._scheduler_thread.is_alive():
            return
        store = RuntimeStore(self.db)
        if store.emergency_active():return
        if not store.acquire('scheduler', self.owner, 30):
            logger.info('Scheduler already owned by another process')
            return
        self._stop_event.clear()
        def run():
            next_check = 0.0
            try:
                while not self._stop_event.is_set():
                    if not store.renew('scheduler', self.owner, 30):
                        break
                    control = store.state()
                    if control and control['mode'] == 'STOPPED':
                        break
                    if time.monotonic() >= next_check:
                        self.check_and_trigger()
                        next_check = time.monotonic()+300
                    self._stop_event.wait(5)
            except Exception as exc:
                logger.error('Scheduler stopped after error: %s', type(exc).__name__)
            finally:
                store.release('scheduler', self.owner)
        self._scheduler_thread = threading.Thread(target=run,daemon=True,name='htd-scheduler')
        self._scheduler_thread.start()

    def stop_background_scheduler(self) -> None:
        self._stop_event.set()
        thread = self._scheduler_thread
        if thread and thread is not threading.current_thread():
            thread.join(timeout=2)


scheduler = JobScheduler()
