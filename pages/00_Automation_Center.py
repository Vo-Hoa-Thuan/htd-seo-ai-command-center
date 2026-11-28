"""
HTD SEO AI Command Center — Automation Control Center (Trang 00).
Giao diện điều khiển One-Click SEO Automation toàn diện:
- START ALL SEO AUTOMATION
- PAUSE ALL, RESUME ALL, SAFE STOP, RUN FAILED TASKS, RUN DAILY AUDIT NOW
- Giám sát tiến độ DAG, Token Budget, Chi phí API và Hàng đợi duyệt
"""
from pathlib import Path
import json
import sys
import pandas as pd
import streamlit as st

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from core.db import db_manager, utc_now_iso
from core.config import settings,reload_writer_settings
from services.writer_provider import writer_label
from services.agent_draft_delivery import AgentDraftPolicy
from core.orchestrator import orchestrator, JobStatus
from core.scheduler import scheduler
from core.automation_runtime import RuntimeStore
from core.token_budget import token_budget
from ui.theme import inject_theme,is_dark_mode
from ui.sidebar import render_sidebar
from ui.components import render_kpi_card_v2, render_section_header
from ui.surfaces import render_section_title

st.set_page_config(
    page_title="00. Automation Center | HTD SEO Command Center",
    page_icon="⚡",
    layout="wide",
    initial_sidebar_state="expanded",
)

inject_theme()
db_manager.init_db()

# Enterprise Sidebar
render_sidebar(current_page="automation")

# Compact page header and controls.
st.markdown("""<style>
[data-testid="stMainBlockContainer"]:has(#htd-automation-page){padding-top:1.25rem}
[data-testid="stMainBlockContainer"]:has(#htd-automation-page) h1,[data-testid="stMainBlockContainer"]:has(#htd-automation-page) h1 span{font-size:30px!important;letter-spacing:-1px!important;padding:.15rem 0 .15rem;line-height:1.25!important;font-weight:700!important}
[data-testid="stMainBlockContainer"]:has(#htd-automation-page) .stButton button{font-size:13px;min-height:40px;border-radius:10px}
[data-testid="stMainBlockContainer"]:has(#htd-automation-page) .stButton button[kind="primary"]{background:#5851d8;border-color:#5851d8}
[data-testid="stMainBlockContainer"]:has(#htd-automation-page) .stButton button[kind="primary"],[data-testid="stMainBlockContainer"]:has(#htd-automation-page) .stButton button[kind="primary"] p,[data-testid="stMainBlockContainer"]:has(#htd-automation-page) .stButton button[kind="primary"] span{color:#fff!important;font-weight:600!important}
.htd-auto-brand{display:flex;justify-content:space-between;align-items:center;gap:10px;color:#8b94a5;font-size:10px;letter-spacing:1.5px;font-weight:650;padding:0 0 4px}
.htd-auto-brand span:last-child{letter-spacing:0;font-weight:450;font-size:11px}
.htd-approval-heading{display:flex;align-items:center;gap:9px;font-size:17px;font-weight:650;color:#1b2840;margin:8px 0 12px}
.htd-approval-heading span{display:inline-flex;align-items:center;justify-content:center;min-width:23px;height:23px;border-radius:7px;background:#efeeff;font-size:11px;color:#655fd3}
.htd-approval-empty{display:flex;align-items:center;gap:15px;border:1px dashed #dce2ec;background:#ffffff70;padding:22px 24px;border-radius:16px;color:#7e8b9e;margin:0 0 12px}
.htd-approval-empty svg{width:32px;height:32px;fill:none;stroke:#a6aec0;stroke-width:1.3;stroke-linecap:round;stroke-linejoin:round;flex-shrink:0}
.htd-approval-empty strong{font-size:13px;font-weight:600;color:#5b6880;display:block;margin-bottom:4px}
.htd-approval-empty p{font-size:12px;line-height:1.5;margin:0}
</style><div class="htd-auto-brand" id="htd-automation-page"><span>HTD · TRUNG TÂM SEO</span><span>Không xuất bản công khai</span></div>""",unsafe_allow_html=True)
st.title("SEO tự động")
if settings.manual_review_only:
    st.info("Chế độ duyệt và xuất bài tại máy. AI làm việc theo Plan; bạn tự đăng lên WordPress.")
draft_policy = AgentDraftPolicy(db_manager)
auto_drafts = draft_policy.enabled()
st.caption('Agent tự gửi bản nháp mới sau khi đủ QA 01–14. Bài public được giữ nguyên.' if auto_drafts else 'AI chuẩn bị nội dung. Bạn duyệt bài.')
with st.expander('Chế độ Agent · quyền gửi bản nháp'):
    st.write('Tự gửi bản nháp chỉ áp dụng cho bài tạo sau khi bật quyền, đủ QA 01–14 và phúc khảo độc lập. NEW gửi draft; UPDATE bài public chỉ tạo autosave/revision. Không áp dụng hồi tố cho bài cũ, không publish, không bật Social.')
    if auto_drafts:
        st.success('Đang bật quyền tự gửi nháp; không cần duyệt riêng từng bài mới đủ điều kiện.')
        if st.button('Tắt tự gửi nháp', key='disable_agent_drafts'):
            draft_policy.configure(False, actor='Admin', user_confirmed=True)
            st.rerun()
    elif st.button('Bật tự gửi nháp sau QA', key='enable_agent_drafts', disabled=settings.manual_review_only):
        try:
            draft_policy.configure(True, actor='Admin', user_confirmed=True)
            st.rerun()
        except (PermissionError, ValueError) as exc: st.error(str(exc))
    if auto_drafts and (not settings.wp_username or not settings.wp_app_password):
        st.warning('BLOCKED_BY_CONFIGURATION: cần WP_USERNAME và WP_APP_PASSWORD trong Kết nối API. Chưa gửi bài nào từ bước cấu hình này.')
    deliveries = db_manager.fetch_all('SELECT draft_id,status,delivery_type,remote_id,error,updated_at FROM agent_wp_deliveries ORDER BY updated_at DESC LIMIT 5')
    if deliveries: st.dataframe(deliveries, hide_index=True, use_container_width=True)

control=db_manager.fetch_one('SELECT mode FROM automation_runtime WHERE id=1') or {}
reconciliation=db_manager.fetch_one("SELECT COUNT(*) AS n FROM workflow_jobs WHERE status='NEEDS_RECONCILIATION'") or {}
if reconciliation.get('n'):
    st.warning('NEEDS_RECONCILIATION: có tác vụ ghi chưa rõ kết quả. Xác minh receipt trước khi thử lại; hệ thống không tự gửi lại.')
start_col,pause_col,stop_col,more_col,_=st.columns([1.5,1.2,1.4,1.1,2.8])
with start_col:
    if st.button("START ALL",icon=":material/play_arrow:",type="primary",use_container_width=True,help="Khởi động quy trình SEO tự động"):
        if RuntimeStore(db_manager).emergency_active():
            st.error('Emergency Stop đang bật. Dùng Tiếp tục để xác nhận khôi phục trước khi START ALL.');st.stop()
        with st.spinner("Đang bắt đầu…"):
            try:reload_writer_settings()
            except ValueError as exc:
                st.error(str(exc));st.stop()
            if settings.autonomous_mode:orchestrator.resume_all()
            orchestrator.start_all_seo_automation()
            scheduler.start_background_scheduler()
        st.rerun()
with pause_col:
    if control.get('mode') in ('PAUSED','STOPPED'):
        if st.button("Tiếp tục",icon=":material/play_arrow:",use_container_width=True):
            orchestrator.resume_all()
            orchestrator.start_worker()
            scheduler.start_background_scheduler()
            st.rerun()
    elif st.button("Tạm dừng",icon=":material/pause:",use_container_width=True):
        orchestrator.pause_all()
        st.rerun()
with stop_col:
    if st.button("Dừng an toàn",icon=":material/stop:",use_container_width=True,help="Ngừng nhận việc mới; để bước đang chạy hoàn tất"):
        scheduler.stop_background_scheduler()
        orchestrator.safe_stop()
        st.rerun()
with more_col:
    with st.popover("Khác",icon=":material/more_horiz:",use_container_width=True):
        if st.button("Chạy lại tác vụ lỗi",icon=":material/replay:",use_container_width=True):
            orchestrator.run_failed_tasks()
            st.rerun()
        if st.button("Kiểm tra SEO ngay",icon=":material/search:",use_container_width=True):
            orchestrator.run_daily_audit_now()
            st.rerun()
        if st.button("Hủy tác vụ",icon=":material/close:",use_container_width=True,help="Hủy các tác vụ đang chờ và đang chạy"):
            orchestrator.cancel_all()
            st.rerun()
        if st.button("Dừng khẩn cấp",icon=":material/emergency_home:",use_container_width=True,
                     help="Chặn việc mới; yêu cầu xác minh tác vụ ghi chưa rõ kết quả. Request đang gửi có thể cần hoàn tất."):
            orchestrator.emergency_stop()
            scheduler.stop_background_scheduler()
            st.rerun()

# -----------------------------------------------------------------
# Row 2 — Real-time Stats & Token Budget
# -----------------------------------------------------------------
if settings.groq_free_review_mode:
    if st.button('Tiếp tục QA bản thảo đã lưu',icon=':material/fact_check:',disabled=control.get('mode')!='RUNNING',help='Chỉ phúc khảo các bản thảo đang chờ, không chạy lại đồng bộ hoặc viết bài'):
        from services.groq_free_review import enable_resume
        enable_resume(db_manager)
        orchestrator.submit_job('qa_review_pending',priority=6,deduplicate_key='pending_qa_review')
        orchestrator.start_worker(restore_only=True)
        scheduler.start_background_scheduler()
        st.rerun()

from ui.workflow_monitor import render_workflow_monitor,render_workflow_diagnostics
from ui.workflow_visuals import build_activity_timeline

def render_live_stats_and_queue():
    stats = orchestrator.get_automation_stats()
    budget = token_budget.get_today_usage()
    
    with st.container(border=True):
        render_section_title("Trạng Thái Hàng Đợi & Ngân Sách Hôm Nay", "Tự cập nhật mỗi 3 giây; số tác vụ tổng hợp gồm lịch sử, token/chi phí tính hôm nay", icon="📊")
    
        k1, k2, k3, k4, k5, k6 = st.columns(6)
        with k1:
            st.metric("Tác vụ Đang Chạy", stats["running"], delta="Đang xử lý")
        with k2:
            st.metric("Đã Hoàn Thành", stats["completed"], delta="Thành công")
        with k3:
            fail_delta = "Cần kiểm tra" if stats["failed"] > 0 else "Tốt"
            st.metric("Thất Bại (Failed)", stats["failed"], delta=fail_delta, delta_color="inverse" if stats["failed"] > 0 else "normal")
        with k4:
            st.metric("Chờ Xử Lý (Queue)", stats["pending"])
        with k5:
            st.metric("Chờ Bạn Duyệt", stats["approval_pending"], delta="Approval Gate")
        with k6:
            st.metric("Chi Phí Hôm Nay", f"${budget['cost_usd']:.4f}", f"/ ${budget['cost_limit_usd']:.2f}")
    
        # Token progress bar
        pct = budget["token_percent"]
        bar_color = "🟢" if pct < 70 else ("🟡" if pct < 90 else "🔴")
        st.progress(min(1.0, max(0.0, pct / 100.0)), text=f"{bar_color} Ngân sách Token hôm nay: {budget['tokens_used']:,} / {budget['token_budget']:,} tokens ({pct}%)")
    
        if budget["budget_exceeded"]:
            st.error("🚨 Đã chạm ngưỡng ngân sách chi phí/token hôm nay! Các tác vụ AI mới sẽ được tự động hoãn lại để bảo vệ chi phí.")
    
    # -----------------------------------------------------------------
    # Row 3 — Automation Workflow Jobs Queue (Live Table)
    # -----------------------------------------------------------------
    with st.container(border=True):
        render_section_title("Hàng Đợi Công Việc (Workflow Task Queue)", "Danh sách các tác vụ tự động trong quy trình DAG", icon="📋")
    
        jobs = db_manager.fetch_all(
            """
            SELECT job_id, job_type, status, priority, attempts, error, started_at, finished_at, created_at
            FROM workflow_jobs
            ORDER BY updated_at DESC
            LIMIT 25
            """
        )
        if jobs:
            df_j = pd.DataFrame(jobs)
            df_j["job_id"] = df_j["job_id"].apply(lambda x: f"{x[:10]}...")
            df_j = df_j.rename(columns={
                "job_id": "Mã Job",
                "job_type": "Loại Tác Vụ",
                "status": "Trạng Thái",
                "priority": "Ưu Tiên",
                "attempts": "Số Lần Thử",
                "error": "Chi Tiết Lỗi",
                "started_at": "Bắt Đầu",
                "finished_at": "Kết Thúc",
                "created_at": "Thời Gian Tạo",
            })
            st.dataframe(df_j, use_container_width=True)
        else:
            st.info("Chưa có tác vụ nào trong hàng đợi. Nhấn **🚀 START ALL** ở trên để kích hoạt quy trình!")
    


# -----------------------------------------------------------------
# Row 4 — Pending Human Approval Queue
# -----------------------------------------------------------------
def render_live_approval_queue():
    approvals = orchestrator.get_pending_approvals()
    
    with st.container():
        st.markdown(f'<div class="htd-approval-heading">Bài chờ duyệt <span>{len(approvals)}</span></div>',unsafe_allow_html=True)
    
        if approvals:
            for item in approvals:
                draft_id = item["draft_id"]
                title = item.get("seo_title") or f"Bản thảo #{draft_id}"
                kw = item.get("primary_keyword") or "—"
                action = item.get("recommended_action") or "NEW"
                qa_stat = item.get("qa_status") or "PENDING"
                target_u = item.get("target_existing_url") or "—"
    
                with st.expander(f"📝 {title}"):
                    st.caption(f"{action} · QA {qa_stat} · #{draft_id}")
                    col_d1, col_d2 = st.columns([7, 3])
                    with col_d1:
                        st.write(f"**Từ khóa mục tiêu:** `{kw}`")
                        st.write(f"**URL đích:** {target_u}")
                        if settings.autonomous_mode:
                            from bs4 import BeautifulSoup
                            preview=db_manager.fetch_one('SELECT html_content,meta_description FROM article_drafts WHERE id=?',(draft_id,))
                            st.write('**Mô tả SEO:** '+(preview.get('meta_description') or ''))
                            st.text_area('Nội dung bài để bạn duyệt',value=BeautifulSoup(preview['html_content'],'html.parser').get_text('\n',strip=True),height=350,disabled=True,key=f'approval_preview_{draft_id}')
                        # Parse QA report summary if available
                        qa_rep_raw = item.get("qa_report_json")
                        if qa_rep_raw:
                            try:
                                rep = json.loads(qa_rep_raw) if isinstance(qa_rep_raw, str) else qa_rep_raw
                                st.write(f"**Điểm QA Tổng Hợp:** `{rep.get('composite_score', '—')}/100`")
                                if rep.get("all_warnings"):
                                    st.caption(f"Cảnh báo QA ({len(rep['all_warnings'])}): " + "; ".join(rep["all_warnings"][:3]))
                            except Exception:
                                pass
                    with col_d2:
                        st.write("**Hành động duyệt:**")
                        col_act1, col_act2 = st.columns(2)
                        with col_act1:
                            if st.button("✅ Duyệt để xuất bài" if settings.manual_review_only else "✅ Duyệt & gửi nháp WP" if settings.autonomous_mode else "✅ Phê duyệt", key=f"appr_{draft_id}", type="primary", use_container_width=True):
                                from core.approvals import approve_draft
                                try:
                                    if settings.manual_review_only:
                                        from services.manual_export import ManualExportService
                                        ManualExportService(db_manager).approve(draft_id, actor='Admin', user_confirmed=True)
                                        st.success('Đã duyệt tại máy. Mở Duyệt & xuất bài để tải gói nội dung.')
                                        st.rerun()
                                    elif settings.autonomous_mode:
                                        from services.human_wp_delivery import HumanDraftDelivery
                                        delivered=HumanDraftDelivery(db_manager).approve_and_send(draft_id,actor='Admin',user_confirmed=True)
                                        if delivered['status']=='DELIVERED':
                                            label='Bản sửa nháp (autosave/revision), giữ nguyên bài public' if delivered['delivery_type']=='AUTOSAVE_REVISION' else 'Bản nháp WordPress'
                                            st.success(f"{label}: ID #{delivered['remote_id']}. Chưa xuất bản.")
                                        else:st.warning('Chưa gửi được bản nháp: '+str(delivered.get('reason','Đang xử lý')))
                                    else:
                                        approve_draft(db_manager, draft_id, actor="Admin", user_confirmed=True)
                                        st.success(f"Đã duyệt bản thảo #{draft_id}!")
                                        st.rerun()
                                except (ValueError, PermissionError) as exc:
                                    st.error(str(exc))
                        with col_act2:
                            if st.button("❌ Từ chối", key=f"rejc_{draft_id}", use_container_width=True):
                                db_manager.execute(
                                    "UPDATE approval_queue SET status = 'REJECTED', decided_at = ? WHERE draft_id = ?",
                                    (utc_now_iso(), draft_id)
                                )
                                db_manager.execute(
                                    "UPDATE article_drafts SET approval_status = 'REJECTED' WHERE id = ?",
                                    (draft_id,)
                                )
                                if settings.autonomous_mode:
                                    db_manager.execute("UPDATE seo_tasks SET kanban_status='Rejected',updated_at=? WHERE id IN (SELECT task_id FROM content_optimization_runs WHERE draft_id=?)",(utc_now_iso(),draft_id))
                                    db_manager.execute("UPDATE content_optimization_runs SET status='QA_FAILED',error='HUMAN_REJECTED' WHERE draft_id=?",(draft_id,))
                                st.warning(f"Đã từ chối bản thảo #{draft_id}.")
                                st.rerun()
        else:
            st.markdown('<div class="htd-approval-empty"><svg viewBox="0 0 32 32" aria-hidden="true"><path d="M8 4h12l5 5v19H8zM19 4v6h6M12 15h9M12 20h9"/></svg><div><strong>Chưa có bài mới</strong><p>Bài đủ QA sẽ xuất hiện tại đây.</p></div></div>',unsafe_allow_html=True)
    
        # Hiển thị các bản thảo đã phê duyệt sẵn sàng triển khai WordPress (Gated Deployment)
        approved_list = db_manager.fetch_all(
            """
            SELECT aq.draft_id, aq.decided_at, d.seo_title, d.primary_keyword, d.recommended_action,
                   d.target_existing_url, d.wp_post_id, d.mock_post_id, d.approval_status
            FROM approval_queue aq
            JOIN article_drafts d ON aq.draft_id = d.id
            WHERE aq.status = 'APPROVED'
            ORDER BY aq.id DESC LIMIT 5
            """
        )
        if approved_list and not settings.autonomous_mode and not settings.manual_review_only:
            st.write("---")
            st.markdown("##### 🚀 Bản thảo đã duyệt — Triển khai có kiểm soát (Human-Gated Deployment)")
            for a_item in approved_list:
                a_draft_id = a_item["draft_id"]
                a_title = a_item.get("seo_title") or f"Bản thảo #{a_draft_id}"
                a_status = a_item.get("approval_status") or "APPROVED"
                c_a1, c_a2, c_a3 = st.columns([6, 2, 2])
                with c_a1:
                    st.write(f"**#{a_draft_id}**: {a_title} `[{a_status}]`")
                with c_a2:
                    if st.button("🚀 Triển khai WP", key=f"deploy_{a_draft_id}", type="primary", use_container_width=True):
                        try:
                            d_res = orchestrator.deploy_approved_draft(a_draft_id, user_confirmed=True, mock_mode=False)
                            st.success(f"✅ Đã triển khai #{a_draft_id}! L15: {d_res['post_deployment_qa'].get('status')}")
                            st.rerun()
                        except PermissionError as p_err:
                            st.warning(f"🛡️ Read-Only Mode: {p_err}")
                        except Exception as ex:
                            st.error(f"Lỗi triển khai: {ex}")
                with c_a3:
                    if st.button("↩️ Rollback", key=f"roll_{a_draft_id}", use_container_width=True):
                        try:
                            r_res = orchestrator.rollback_deployed_draft(a_draft_id, user_confirmed=True)
                            st.info(f"↩️ {r_res.get('message')}")
                            st.rerun()
                        except Exception as ex:
                            st.error(f"Lỗi rollback: {ex}")
    


@st.fragment(run_every=3)
def render_live_control_center():
    health=RuntimeStore(db_manager).worker_health()
    st.caption('Worker: '+health['status']+' · intent: '+health['intent'])
    view=render_workflow_monitor(db_manager,auto_refresh=False,details=False)
    render_live_approval_queue()
    with st.expander("Chi tiết và lịch sử",expanded=False):
        activity,diagnostics,budget=st.tabs(["Hoạt động","Chẩn đoán","Ngân sách"])
        with activity:st.markdown(build_activity_timeline(view,is_dark_mode()),unsafe_allow_html=True)
        with diagnostics:render_workflow_diagnostics(view)
        with budget:render_live_stats_and_queue()

render_live_control_center()

# -----------------------------------------------------------------
# Row 5 — Scheduled Jobs Management
# -----------------------------------------------------------------
with st.expander("Lịch tự động",expanded=False):

    sched_status = scheduler.get_schedule_status()
    if sched_status:
        df_s = pd.DataFrame(sched_status)
        df_s["Tình Trạng"] = df_s["overdue"].apply(lambda x: "⚠️ Đến hạn / Quá hạn" if x else "✅ Đúng lịch")
        df_s = df_s.rename(columns={
            "name": "Mã Lịch Trình",
            "description": "Nội Dung Tác Vụ",
            "interval_hours": "Chu Kỳ (Giờ)",
            "last_run": "Lần Chạy Cuối",
            "next_run": "Lần Chạy Kế Tiếp",
            "enabled": "Kích Hoạt",
        }).drop(columns=["overdue"], errors="ignore")
        st.dataframe(df_s, use_container_width=True)


with st.expander("Cách hoạt động & quy tắc duyệt",expanded=False):
    st.write("AI đồng bộ dữ liệu, chọn việc, viết và kiểm tra QA 01–14. Bạn chọn bài để gửi nháp WordPress. Bài đang công khai được giữ nguyên, bản sửa lưu dưới dạng autosave/revision.")
    st.caption(f"{writer_label()} lập kế hoạch và viết; Groq phúc khảo độc lập. Thiếu bằng chứng hoặc chưa đạt QA thì không chuyển bài sang hàng duyệt.")
