"""09. Kế hoạch SEO 60 Ngày & Bảng Quản lý Kanban (60-Day Roadmap Engine).
Sprint phase tracking, weekly milestone timeline, and interactive task status board.
"""
import pandas as pd
import streamlit as st

from core.db import db_manager, utc_now_iso
from core.config import settings
from services.task_planner import TaskPlannerService
from ui.theme import inject_theme
from ui.sidebar import render_sidebar
from ui.components import (
    render_kpi_card_v2,
    render_empty_state_v2,
)
from ui.surfaces import render_hero_command_panel, render_section_title

st.set_page_config(
    page_title="09. Kế hoạch 60 ngày | HTD Command Center",
    page_icon="🗓️",
    layout="wide",
)

inject_theme()
db_manager.init_db()

# Enterprise Sidebar
render_sidebar(current_page="plan")

# Fetch Aggregated Stats
tasks_all = db_manager.fetch_all("SELECT * FROM seo_tasks ORDER BY day_number ASC, opportunity_score DESC")
df_all = pd.DataFrame(tasks_all)

total_tasks = len(df_all)
done_tasks = len(df_all[df_all["kanban_status"] == "Done"]) if not df_all.empty else 0
doing_tasks = len(df_all[df_all["kanban_status"].isin(["Doing", "In Progress", "Review"])]) if not df_all.empty else 0
p0_tasks = len(df_all[df_all["priority"] == "P0"]) if not df_all.empty else 0

# Row 1 — Hero Command Panel (Level 3 Elevated Surface)
with st.container(border=True):
    render_hero_command_panel(
        page_title="Kế hoạch 60 ngày",
        section_name="OVERVIEW",
    )
    col_t, col_btn = st.columns([7, 3])
    with col_t:
        st.title("Lộ Trình SEO 60 Ngày & Quản Trị Kanban")
        st.caption(
            "Phân bổ 8 tuần công việc có tính toán công sức thực tế, bảo vệ các đề tài HOLD "
            "và tập trung vào các Quick-Wins thứ hạng cao nhất của htd.net.vn"
        )
    with col_btn:
        st.write("")
        if st.button("🔄 Tái Tạo Lộ Trình 60 Ngày", use_container_width=True, type="primary"):
            with st.spinner("Đang tính toán lại lộ trình công việc..."):
                if settings.autonomous_mode:
                    from services.autonomous_planner import AutonomousPlanner
                    res=AutonomousPlanner(db_manager).run('manual-ai-planning')
                    if res['status']=='SUCCESS':st.success(f"AI đã lập kế hoạch {res['items']} mục có bằng chứng; worker xử lý việc đến hạn.")
                    else:st.warning('AI chưa lập được kế hoạch: '+str(res.get('reason',res['status'])))
                else:
                    planner = TaskPlannerService(db_manager)
                    res = planner.generate_60_day_plan()
                    st.success(f"Đã lập {res['tasks_created']} tác vụ trong 60 ngày ({res['hold_topics_protected']} đề tài HOLD được bảo vệ)!")
                    st.rerun()
if settings.autonomous_mode:
    st.info("Kế hoạch AI được tự tạo sau đồng bộ/audit/scoring. Bạn không cần bấm tái tạo hoặc cập nhật Kanban; worker xử lý các mục đến hạn và đưa bài đạt QA vào Automation Center để bạn duyệt. Chủ đề thiếu tư liệu thật được giữ lại.")

# Row 2 — Summary KPI Section (Level 3 Section Container)
with st.container(border=True):
    render_section_title(
        "Tổng Quan Tiến Độ & Phân Bổ Nhiệm Vụ",
        "Theo dõi 60 ngày thực thi chia theo các trạng thái Kanban và mức độ ưu tiên P0",
        badge="60-DAY SPRINT",
        badge_type="live",
        icon="📊",
    )
    k1, k2, k3, k4 = st.columns(4)
    with k1:
        render_kpi_card_v2("Tổng Tác Vụ 60 Ngày", f"{total_tasks}", "tasks", badge="Roadmap", footer_text="Phân bổ theo ngày", color="blue", icon="🗓️")
    with k2:
        render_kpi_card_v2("Đã Hoàn Thành (Done)", f"{done_tasks}", "tác vụ", badge="Done", trend="up", footer_text="Tiến độ thực tế", color="green", icon="✅")
    with k3:
        render_kpi_card_v2("Đang Xử Lý (In Progress)", f"{doing_tasks}", "tác vụ", badge="Doing", trend="neutral", footer_text="Cần theo dõi sát", color="violet", icon="⚡")
    with k4:
        render_kpi_card_v2("Nhiệm Vụ Cấp Thiết (P0)", f"{p0_tasks}", "tác vụ", badge="P0", trend="up", footer_text="Ưu tiên làm trước", color="rose", icon="🔥")

# Row 3 — Roadmap Phases (Level 3 Section Container with Tinted Phase Cards)
with st.container(border=True):
    render_section_title(
        "Chiến Lược Lộ Trình 4 Giai Đoạn (Sprint Phases)",
        "Quy trình tối ưu hóa lũy tiến từ xử lý kỹ thuật nền tảng đến lấp khoảng trống nội dung",
        badge="4 PHASES",
        badge_type="snapshot",
        icon="🗺️",
    )
    st.markdown(
        """
        <div style="display: grid; grid-template-columns: repeat(auto-fit, minmax(250px, 1fr)); gap: 1rem; margin-top: 0.25rem;">
            <div style="background: #F2F7FF; border: 1.5px solid #BFDBFE; border-top: 3.5px solid #2563EB; border-radius: 14px; padding: 1.25rem; box-shadow: 0 1px 3px rgba(37, 99, 235, 0.08);">
                <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 0.5rem;">
                    <span style="font-weight: 800; font-size: 0.95rem; color: #1D4ED8;">Tuần 1–2: Nền tảng & Quick-Wins</span>
                    <span style="background: #DBEAFE; color: #1E40AF; font-size: 0.72rem; font-weight: 800; padding: 2px 8px; border-radius: 6px;">P0 SÁT TOP</span>
                </div>
                <div style="font-size: 0.85rem; line-height: 1.6; color: #1E3A8A;">
                    Khắc phục lỗi kỹ thuật audit, xử lý trùng lặp (MERGE_REVIEW) và tối ưu nhóm P0 sát Top (vị trí 4–10).
                </div>
            </div>
            <div style="background: #F0FDF4; border: 1.5px solid #BBF7D0; border-top: 3.5px solid #16A34A; border-radius: 14px; padding: 1.25rem; box-shadow: 0 1px 3px rgba(5, 150, 105, 0.08);">
                <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 0.5rem;">
                    <span style="font-weight: 800; font-size: 0.95rem; color: #047857;">Tuần 3–4: Nâng cấp Nội dung</span>
                    <span style="background: #DCFCE7; color: #15803D; font-size: 0.72rem; font-weight: 800; padding: 2px 8px; border-radius: 6px;">UPDATE</span>
                </div>
                <div style="font-size: 0.85rem; line-height: 1.6; color: #064E3B;">
                    Cập nhật (ACTION: UPDATE) các URL vị trí 4–10 và 11–20 có sẵn trên Sitemap và bổ sung thẻ heading/FAQ.
                </div>
            </div>
            <div style="background: #FFF7ED; border: 1.5px solid #FED7AA; border-top: 3.5px solid #D97706; border-radius: 14px; padding: 1.25rem; box-shadow: 0 1px 3px rgba(217, 119, 6, 0.08);">
                <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 0.5rem;">
                    <span style="font-weight: 800; font-size: 0.95rem; color: #B45309;">Tuần 5–6: Lấp Content Gap</span>
                    <span style="background: #FFEDD5; color: #9A3412; font-size: 0.72rem; font-weight: 800; padding: 2px 8px; border-radius: 6px;">NEW CONTENT</span>
                </div>
                <div style="font-size: 0.85rem; line-height: 1.6; color: #78350F;">
                    Viết mới (ACTION: NEW) các chủ đề thiếu bài viết có đầy đủ facts MASTER PRODUCT + bơm Internal Links.
                </div>
            </div>
            <div style="background: #F7F3FF; border: 1.5px solid #DDD6FE; border-top: 3.5px solid #7C3AED; border-radius: 14px; padding: 1.25rem; box-shadow: 0 1px 3px rgba(124, 58, 237, 0.08);">
                <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 0.5rem;">
                    <span style="font-weight: 800; font-size: 0.95rem; color: #6D28D9;">Tuần 7–8: Đo lường & Mở HOLD</span>
                    <span style="background: #EDE9FE; color: #5B21B6; font-size: 0.72rem; font-weight: 800; padding: 2px 8px; border-radius: 6px;">MEASURE</span>
                </div>
                <div style="font-size: 0.85rem; line-height: 1.6; color: #4C1D95;">
                    Đo lường 28 ngày Trước/Sau tối ưu, cải thiện CTR/FAQ và bổ sung tư liệu thật để mở khóa bài HOLD.
                </div>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

# Row 4 — Task List / Kanban Table (Level 3 Section Container)
with st.container(border=True):
    render_section_title(
        "Danh Sách Tác Vụ Phân Bổ Theo Giai Đoạn",
        "Lọc các nhiệm vụ cụ thể theo tuần và theo dõi tiến độ chi tiết",
        icon="📋",
    )
    
    st.markdown('<div class="htd-toolbar-panel">', unsafe_allow_html=True)
    phase_filter = st.multiselect(
        "Lọc theo giai đoạn tuần:",
        options=[
            "AI Autonomous Plan", "Daily Optimization",
            "Tuần 1–2: Xử lý lỗi kỹ thuật, chống trùng lặp & Quick-Wins P0",
            "Tuần 3–4: Nâng cấp chuyên sâu (UPDATE) các URL gần Top (4–10 & 11–20)",
            "Tuần 5–6: Lấp khoảng trống nội dung (NEW Content Gap) & Bơm Internal Links",
            "Tuần 7–8: Đo lường hiệu quả 28 ngày Before/After & Tối ưu CTR/FAQ",
        ],
        default=[
            "AI Autonomous Plan", "Daily Optimization",
            "Tuần 1–2: Xử lý lỗi kỹ thuật, chống trùng lặp & Quick-Wins P0",
            "Tuần 3–4: Nâng cấp chuyên sâu (UPDATE) các URL gần Top (4–10 & 11–20)",
            "Tuần 5–6: Lấp khoảng trống nội dung (NEW Content Gap) & Bơm Internal Links",
            "Tuần 7–8: Đo lường hiệu quả 28 ngày Before/After & Tối ưu CTR/FAQ",
        ],
        key="plan_phase_filter",
    )
    st.markdown('</div>', unsafe_allow_html=True)

    if not df_all.empty:
        df_filtered = df_all[df_all["phase_week"].isin(phase_filter)]
        display_df = df_filtered[
            [
                "id", "phase_week", "day_number", "priority", "recommended_action",
                "task_title", "target_keyword", "target_url", "opportunity_score",
                "expected_impact", "effort_level", "owner", "due_date", "kanban_status",
            ]
        ].rename(
            columns={
                "id": "Mã",
                "phase_week": "Giai Đoạn",
                "day_number": "Ngày",
                "priority": "Ưu Tiên",
                "recommended_action": "Hành Động",
                "task_title": "Tên Nhiệm Vụ",
                "target_keyword": "Từ Khóa",
                "target_url": "URL Đích",
                "opportunity_score": "Điểm Tiềm Năng",
                "expected_impact": "Tác Động Kỳ Vọng",
                "effort_level": "Mức Nỗ Lực",
                "owner": "Phụ Trách",
                "due_date": "Hạn Hoàn Thành",
                "kanban_status": "Trạng Thái Kanban",
            }
        )

        st.dataframe(
            display_df,
            use_container_width=True,
            column_config={
                "Điểm Tiềm Năng": st.column_config.ProgressColumn(
                    "Điểm Tiềm Năng",
                    format="%d",
                    min_value=0,
                    max_value=100,
                ),
                "URL Đích": st.column_config.LinkColumn("URL Đích"),
            },
        )

        c_dl, _ = st.columns([3, 7])
        with c_dl:
            st.download_button(
                "📥 Xuất CSV Kế Hoạch SEO 60 Ngày",
                data=df_filtered.to_csv(index=False).encode("utf-8-sig"),
                file_name="htd_60_day_seo_plan.csv",
                mime="text/csv",
            )
    else:
        render_empty_state_v2("Chưa có kế hoạch", "Bấm nút 'Tái Tạo Lộ Trình 60 Ngày' ở trên để khởi tạo danh sách công việc.", "🗓️")

# Row 5 — Kanban Status Updater (Level 3 Section Container)
with st.container(border=True):
    render_section_title(
        "Cập Nhật Trạng Thái Tác Vụ Kanban",
        "Chuyển trạng thái quy trình: Backlog → Doing → Review → Done có ghi log kiểm toán",
        badge="KANBAN BOARD",
        badge_type="live",
        icon="⚡",
    )
    if tasks_all and not settings.autonomous_mode:
        c1, c2, c3 = st.columns(3)
        with c1:
            t_id = st.selectbox("Chọn mã tác vụ (Task ID):", [t["id"] for t in tasks_all])
        with c2:
            new_status = st.selectbox("Trạng thái mới:", ["Backlog", "Doing", "Review", "Done"])
        with c3:
            log_note = st.text_input("Ghi chú tiến độ thực hiện:", value="Cập nhật tiến độ hoàn thành")

        if st.button("💾 Lưu Trạng Thái Tác Vụ", use_container_width=True):
            db_manager.execute(
                "UPDATE seo_tasks SET kanban_status = ?, change_log = ?, updated_at = ? WHERE id = ?",
                (new_status, log_note, utc_now_iso(), t_id),
            )
            st.success(f"Đã cập nhật tác vụ Task #{t_id} sang trạng thái '{new_status}'.")
            st.rerun()
