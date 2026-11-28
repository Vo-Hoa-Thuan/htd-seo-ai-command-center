"""60-Day SEO Campaign & Task Planner Engine for HTD SEO AI Command Center.
Strictly implements Section 11 of Master Prompt:
- Organizes actionable tasks across 4 2-week sprints (Weeks 1-2, Weeks 3-4, Weeks 5-6, Weeks 7-8).
- Prioritizes GSC Position 4-10 & 11-20 quick wins, Cannibalization/Merge reviews, Technical fixes, and P0/P1 Content Gaps.
- Generates `Top 10 việc nên làm hôm nay` and Kanban statuses (`Backlog`, `Doing`, `Review`, `Done`).
- Never forces a blind publishing quota onto `HOLD` items (Targets 25-35 high-evidence new/updated articles in 60 days).
"""
from datetime import datetime, timedelta
import json
from typing import Any, Dict, List, Optional

from core.db import DatabaseManager, db_manager, utc_now_iso
from core.logging_utils import get_logger

logger = get_logger("task_planner")


class TaskPlannerService:
    """Generates and manages the 60-Day SEO Roadmap & Daily Action Queue for HTD."""

    def __init__(self, db: Optional[DatabaseManager] = None):
        self.db = db or db_manager

    def build_evidence_roadmap(self,report,horizon,start_date):
        """Pure planning extension; never inserts runnable seo_tasks or schedules."""
        if type(horizon) is not int or horizon not in (7,14,30,60,90):raise ValueError('INVALID_ROADMAP_HORIZON')
        start=datetime.strptime(start_date,'%Y-%m-%d').date()
        from connectors.woocommerce_categories import digest
        tasks=[]
        root=digest([report['run_id'],'AUDIT',report['pillar']])
        tasks.append({'id':root,'action':'AUDIT','keyword_cluster':report['scope_name'],'keyword':None,'target_url':report['pillar'],
            'priority':100,'evidence':report['sources'],'dependencies':[],
            'expected_outcome':'Hypothesis: verify current pillar and inventory before content execution.',
            'qa_requirements':['READ_ONLY_EVIDENCE','NO_CMS_WRITE'],'approval_status':'PENDING'})
        seen=set()
        for item in sorted(report['opportunities'],key=lambda x:(-(x['priority']['score'] or 0),x['keyword_key'])):
            if item['intent']=='UNKNOWN':continue
            action=item['action'];target=item.get('proposed_target_url')
            if item.get('cannibalization') or not item['metrics_fresh'] and not item.get('serp'):action='AUDIT'
            key=target if target else item['topic_key']
            if key in seen:continue
            seen.add(key)
            tasks.append({'id':digest([report['run_id'],key,action]),'action':action,'keyword_cluster':item['topic_group'],
                'keyword':item['keyword'],'search_intent':item['intent'],'target_url':target,'priority':item['priority']['score'],
                'evidence':{'keyword_key':item['keyword_key'],'sources':item['sources'],'target_status':item['target_status']},
                'dependencies':[root],'expected_outcome':'Hypothesis: improve intent coverage and qualified organic visits; measure after approved changes.',
                'qa_requirements':['QA01-14','INDEPENDENT_REVIEW_COMPLETE','QA15_POST_DEPLOYMENT_ONLY','SEPARATE_CMS_APPROVAL'],
                'approval_status':'PENDING'})
        targets={t['target_url']:t['id'] for t in tasks if t.get('target_url')}
        for link in report['internal_links'][:10]:
            tasks.append({'id':digest([report['run_id'],link['id']]),'action':'LINK','keyword_cluster':report['scope_name'],
                'keyword':None,'target_url':link['target_url'],'source_url':link['source_url'],'priority':30,
                'evidence':link,'dependencies':sorted({root}|{targets[u] for u in (link['source_url'],link['target_url']) if u in targets}),'expected_outcome':'Hypothesis: improve navigation/context after individual review.',
                'qa_requirements':['LINK_CONTEXT_REVIEW','FRESH_ENDPOINT_CHECK','SEPARATE_CMS_APPROVAL'],'approval_status':'PENDING'})
        # Spread draft tasks without a publishing quota; retain prerequisite order.
        from core.config import settings
        daily=max(1,settings.autonomous_daily_article_limit);counts={}
        for index,t in enumerate(tasks):
            day=min(horizon-1,index*(horizon-1)//max(1,len(tasks)-1))
            if t['action'] in ('CREATE','UPDATE'):
                while day<horizon and counts.get(day,0)>=daily:day+=1
                if day<horizon:counts[day]=counts.get(day,0)+1
            t['due_date']=(start+timedelta(days=day)).isoformat() if day<horizon else None
            t['planning_status']='SCHEDULE_PROPOSED' if t['due_date'] else 'BACKLOG_CAPACITY_LIMIT'
        by_id={t['id']:t for t in tasks}
        for t in tasks:
            prerequisites=[by_id[d]['due_date'] for d in t['dependencies']]
            if prerequisites and any(d is None for d in prerequisites):
                t['due_date']=None;t['planning_status']='BLOCKED_BY_DEPENDENCY'
            elif t['due_date'] and prerequisites:t['due_date']=max([t['due_date']]+prerequisites)
        return {'scope':report['pillar'],'horizon_days':horizon,'start_date':start.isoformat(),'tasks':tasks,
            'approval_status':'DRAFT','execution_enabled':False,'cms_write_authorized':False,
            'disclaimer':'Planning consent never authorizes CMS writes, redirects or canonicals; no ranking-time guarantee.'}

    def generate_60_day_plan(self, target_article_count: int = 32, start_date: Optional[datetime] = None, reschedule_backlog: bool = False) -> Dict[str, Any]:
        """Build the 60-day phased roadmap from scored opportunities and technical issues."""
        opps = self.db.fetch_all(
            """
            SELECT * FROM opportunities
            WHERE recommended_action != 'HOLD'
            ORDER BY opportunity_score DESC, stt ASC
            """
        )
        hold_opps = self.db.fetch_all(
            "SELECT * FROM opportunities WHERE recommended_action = 'HOLD' ORDER BY stt ASC"
        )

        # Dùng start_date truyền vào hoặc ngày hiện tại (không hardcode ngày cụ thể)
        if start_date is None:
            start_date = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
        now_str = utc_now_iso()
        tasks_created = 0

        with self.db.connect() as conn:
            # KHÔNG xóa toàn bộ seo_tasks — chỉ UPSERT từng task theo opportunity_id

            # Phase 1: Tuần 1–2 (Ngày 1–14): Nền tảng dữ liệu, xử lý Cannibalization & Tối ưu nhóm P0 sát Top (4-10)
            # Phase 2: Tuần 3–4 (Ngày 15–28): Nâng cấp (UPDATE) các URL vị trí 4–10 & 11–20 có sẵn trên Sitemap
            # Phase 3: Tuần 5–6 (Ngày 29–42): Viết mới (NEW) các chủ đề Content Gap P0/P1 có đủ dữ liệu MASTER PRODUCT + Internal Links
            # Phase 4: Tuần 7–8 (Ngày 43–60): Đo lường Before/After 28 ngày, thu thập tư liệu thật mở khóa bài HOLD & tối ưu CTR

            selected_opps = opps[:target_article_count]
            for idx, opp in enumerate(selected_opps, 1):
                action = opp["recommended_action"]
                kw = opp["target_keyword"]
                url = opp["target_url"]
                score = float(opp["opportunity_score"])

                if idx <= 8:
                    phase_week = "Tuần 1–2: Xử lý lỗi kỹ thuật, chống trùng lặp & Quick-Wins P0"
                    day_num = idx
                    kanban = "Doing" if idx <= 3 else "Backlog"
                elif idx <= 18:
                    phase_week = "Tuần 3–4: Nâng cấp chuyên sâu (UPDATE) các URL gần Top (4–10 & 11–20)"
                    day_num = 10 + (idx - 8)
                    kanban = "Backlog"
                elif idx <= 26:
                    phase_week = "Tuần 5–6: Lấp khoảng trống nội dung (NEW Content Gap) & Bơm Internal Links"
                    day_num = 28 + (idx - 18) * 2
                    kanban = "Backlog"
                else:
                    phase_week = "Tuần 7–8: Đo lường hiệu quả 28 ngày Before/After & Tối ưu CTR/FAQ"
                    day_num = 44 + (idx - 26) * 2
                    kanban = "Backlog"

                due_dt = (start_date + timedelta(days=min(59, day_num))).strftime("%Y-%m-%d")

                if action == "MERGE_REVIEW":
                    title = f"[Rà soát trùng lặp] Hợp nhất / chọn URL chuẩn cho '{kw}'"
                    t_type = "Cannibalization Review"
                elif action == "UPDATE":
                    title = f"[Nâng cấp bài cũ] Tối ưu chuẩn MASTER PRODUCT cho '{kw}' ({url})"
                    t_type = "Content Update"
                elif action == "TECH_FIX":
                    title = f"[Sửa lỗi kỹ thuật] Khắc phục trạng thái HTTP/Canonical/Indexability tại {url}"
                    t_type = "Technical Fix"
                else:
                    title = f"[Viết bài mới] Tạo bài chuẩn HTML WordPress cho '{kw}'"
                    t_type = "New Content"

                # UPSERT an toàn: kiểm tra task đã có theo opportunity_id trước khi INSERT
                existing_task = conn.execute(
                    "SELECT id, kanban_status, after_metrics_json, change_log FROM seo_tasks WHERE opportunity_id = ?",
                    (opp["id"],),
                ).fetchone()

                if existing_task:
                    if not reschedule_backlog or existing_task["kanban_status"] != "Backlog":
                        continue
                    # Chỉ đổi lịch Backlog khi người vận hành yêu cầu rõ ràng.
                    conn.execute(
                        """
                        UPDATE seo_tasks
                        SET phase_week = ?, day_number = ?, due_date = ?, updated_at = ?
                        WHERE opportunity_id = ?
                        """,
                        (phase_week, day_num, due_dt, now_str, opp["id"]),
                    )
                else:
                    # Task chưa có: INSERT mới
                    conn.execute(
                        """
                        INSERT INTO seo_tasks (
                            opportunity_id, master_id, phase_week, day_number, task_title,
                            task_type, recommended_action, target_keyword, target_url,
                            priority, opportunity_score, expected_impact, effort_level,
                            owner, due_date, kanban_status, baseline_metrics_json,
                            after_metrics_json, change_log, created_at, updated_at
                        )
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'SEO Content Specialist', ?, ?, ?, '{}', ?, ?, ?)
                        """,
                        (
                            opp["id"],
                            opp["master_id"],
                            phase_week,
                            day_num,
                            title,
                            t_type,
                            action,
                            kw,
                            url,
                            opp["priority_tier"],
                            score,
                            opp["expected_impact"],
                            opp["effort_estimate"],
                            due_dt,
                            kanban,
                            json.dumps({"data_source": opp["data_source_label"], "position_bucket": opp["position_bucket"]}, ensure_ascii=False),
                            f"Khởi tạo từ Opportunity Score {score}/100",
                            now_str,
                            now_str,
                        ),
                    )
                tasks_created += 1

            # Add dedicated Evidence Collection task in Weeks 5-6 for HOLD topics (without forcing fake writing)
            if hold_opps and not conn.execute("SELECT 1 FROM seo_tasks WHERE task_type=? LIMIT 1", ("Evidence Collection (Unblock HOLD)",)).fetchone():
                conn.execute(
                    """
                    INSERT INTO seo_tasks (
                        phase_week, day_number, task_title, task_type, recommended_action,
                        target_keyword, target_url, priority, opportunity_score,
                        expected_impact, effort_level, owner, due_date, kanban_status,
                        change_log, created_at, updated_at
                    )
                    VALUES (
                        'Tuần 5–6: Lấp khoảng trống nội dung (NEW Content Gap) & Bơm Internal Links',
                        35,
                        ?,
                        'Evidence Collection (Unblock HOLD)',
                        'HOLD',
                        'Nhóm bài NHẬT KÝ LẮP ĐẶT & SỰ KIỆN đang chờ tư liệu',
                        'https://htd.net.vn/',
                        'P1',
                        25.0,
                        'Medium',
                        'M (Phối hợp đội Kỹ thuật/Sự kiện)',
                        'Marketing & Kỹ thuật HTD',
                        ?,
                        'Backlog',
                        'Chỉ mở khóa viết bài sau khi nhận đủ ảnh thực tế, dòng xe và biên bản lắp đặt thật.',
                        ?, ?
                    )
                    """,
                    (
                        f"[Thu thập tư liệu thật] Bổ sung hình ảnh/case thực tế cho {len(hold_opps)} chủ đề đang HOLD",
                        (start_date + timedelta(days=35)).strftime("%Y-%m-%d"),
                        now_str,
                        now_str,
                    ),
                )
                tasks_created += 1

        return {
            "status": "SUCCESS",
            "tasks_created": tasks_created,
            "hold_topics_protected": len(hold_opps),
            "disclaimer": (
                "Kế hoạch 60 ngày ưu tiên tối ưu các URL có cơ hội thực tế cao nhất. "
                "So sánh hiệu suất 28 ngày trước/sau có thể chịu ảnh hưởng bởi tính mùa vụ, cập nhật thuật toán Google và các thay đổi chồng chéo."
            ),
        }

    def build_distribution_calendar(self,items,horizon,start_date):
        """Draft slots only; not runtime schedules or publishing permission."""
        if type(horizon) is not int or horizon not in (7,14,30):raise ValueError('DISTRIBUTION_HORIZON_INVALID')
        start=datetime.strptime(start_date,'%Y-%m-%d')
        ordered=sorted(items,key=lambda x:(-x['priority'],x['channel']))
        return [{'item_id':i['id'],'channel':i['channel'],'priority':i['priority'],
            'scheduled_at':(start+timedelta(days=n*(horizon-1)//max(1,len(ordered)-1),hours=10)).strftime('%Y-%m-%d %H:%M:%S UTC'),
            'approval_status':'PENDING','execution_enabled':False} for n,i in enumerate(ordered)]

    def get_top_10_tasks_today(self) -> List[Dict[str, Any]]:
        return self.db.fetch_all(
            """
            SELECT * FROM seo_tasks
            WHERE kanban_status IN ('Doing', 'Backlog')
            AND recommended_action != 'HOLD'
            ORDER BY opportunity_score DESC, day_number ASC
            LIMIT 10
            """
        )
