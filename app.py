"""HTD SEO AI Command Center — Main Application Entry Point (Executive Dashboard).
Enterprise SaaS Dashboard following Linear, Vercel, and Stripe standards.
Website: https://htd.net.vn
"""
import importlib.util
from pathlib import Path
import sys

ROOT_DIR = Path(__file__).resolve().parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

_sc_path = ROOT_DIR / "sitecustomize.py"
if _sc_path.exists():
    _spec = importlib.util.spec_from_file_location("sitecustomize", str(_sc_path))
    if _spec and _spec.loader:
        _mod = importlib.util.module_from_spec(_spec)
        _spec.loader.exec_module(_mod)

from services.operation_status import daily_chart_rows, top10_keyword_count
import pandas as pd
import streamlit as st
import altair as alt

from core.config import settings
from core.db import db_manager
from services.task_planner import TaskPlannerService
from ui.theme import inject_theme, get_chart_palette
from ui.sidebar import render_sidebar
from ui.topbar import render_topbar
from ui.components import (
    render_kpi_card_v2,
    render_section_header,
    render_empty_state_v2,
    render_action_chip,
)
from ui.charts import build_gsc_time_series_chart, build_opportunity_donut_chart


def _fetch_gsc_summary(label: str, window_days: int) -> dict:
    from services.incremental_sync import gsc_summary
    canonical = gsc_summary(db_manager, label, window_days)
    if canonical is not None:
        return canonical
    """Lấy số liệu GSC có trọng số cho một nhãn (LIVE/DEMO) trong window_days ngày gần nhất."""
    row = db_manager.fetch_one(
        """
        WITH selected_window AS (
            SELECT date_range_start, date_range_end FROM gsc_queries
            WHERE data_label = ? AND date_range_end >= DATE('now', '-' || ? || ' day')
            ORDER BY date_range_end DESC, imported_at DESC, id DESC LIMIT 1
        )
        SELECT
            SUM(clicks)       AS total_clicks,
            SUM(impressions)  AS total_impr,
            CASE WHEN SUM(impressions) > 0
                 THEN CAST(SUM(clicks) AS REAL) / SUM(impressions)
                 ELSE 0 END   AS weighted_ctr,
            CASE WHEN SUM(impressions) > 0 THEN SUM(average_position * impressions) / SUM(impressions) ELSE 0 END AS avg_pos,
            COUNT(DISTINCT query) AS kw_count
        FROM gsc_queries
        WHERE data_label = ?
          AND (date_range_start, date_range_end) IN (SELECT date_range_start, date_range_end FROM selected_window)
        """,
        (label, window_days, label),
    )
    return row or {}


def render_app() -> None:
    st.set_page_config(
        page_title="Tổng quan SEO | HTD SEO AI Command Center",
        page_icon="🚗",
        layout="wide",
        initial_sidebar_state="expanded",
    )

    inject_theme()
    db_manager.init_db()

    # Left Sidebar Navigation
    render_sidebar(current_page="dashboard")

    # Data Provenance Detection — ưu tiên LIVE nếu có, nếu không thì DEMO
    gsc_meta = db_manager.fetch_one(
        "SELECT data_label AS label, COUNT(*) OVER() AS cnt FROM gsc_queries ORDER BY CASE data_label WHEN 'LIVE' THEN 0 WHEN 'SNAPSHOT' THEN 1 ELSE 2 END, date_range_end DESC, id DESC LIMIT 1"
    ) or {}
    data_label = gsc_meta.get("label") or "NOT CONNECTED"
    from services.incremental_sync import active_gsc_label
    data_label = active_gsc_label(db_manager) or data_label

    from ui.surfaces import render_hero_command_panel, render_section_title

    # Row 1 — Hero Command Panel (Level 3 Header Surface)
    with st.container(border=True):
        window_days = render_hero_command_panel(
            page_title="Dashboard",
            section_name="OVERVIEW",
            show_date_selector=True,
            data_label_override=data_label,
        )
        st.title("Tổng quan SEO")
        st.caption("Theo dõi hiệu suất tìm kiếm và cơ hội tăng trưởng của htd.net.vn")

    # Fetch Database Snapshot Metrics
    master_cnt = (db_manager.fetch_one("SELECT COUNT(*) AS c FROM content_master") or {}).get("c", 0)
    prod_cnt = (db_manager.fetch_one("SELECT COUNT(*) AS c FROM products") or {}).get("c", 0)
    fact_cnt = (db_manager.fetch_one("SELECT COUNT(*) AS c FROM product_facts") or {}).get("c", 0)
    url_cnt = (db_manager.fetch_one("SELECT COUNT(*) AS c FROM sitemap_urls") or {}).get("c", 0)

    matches = db_manager.fetch_all(
        "SELECT recommended_action, COUNT(*) AS cnt FROM keyword_url_matches GROUP BY recommended_action"
    )
    m_dict = {r["recommended_action"]: r["cnt"] for r in matches}

    # Lấy GSC summary tách LIVE/DEMO — dùng CTR có trọng số
    gsc_live = _fetch_gsc_summary("LIVE", window_days)
    gsc_demo = _fetch_gsc_summary("DEMO", window_days)
    if data_label == "LIVE":
        gsc_summary = gsc_live
    elif data_label == "DEMO":
        gsc_summary = gsc_demo
    elif data_label in ("MOCK", "IMPORTED"):
        gsc_summary = _fetch_gsc_summary(data_label, window_days)
    else:
        gsc_summary = {}

    p0_count = (db_manager.fetch_one("SELECT COUNT(*) AS c FROM opportunities WHERE priority_tier = 'P0'") or {}).get("c", 0)
    tech_issues_count = (db_manager.fetch_one("SELECT COUNT(*) AS c FROM crawl_issues WHERE severity IN ('Critical', 'High')") or {}).get("c", 0)
    pages_needing_attention = tech_issues_count + m_dict.get("MERGE_REVIEW", 0)

    # Row 2 — Business Snapshot Overview (Level 3 Section Container)
    with st.container(border=True):
        render_section_title("Hồ Sơ Doanh Nghiệp & Dữ Liệu HTD (Business Snapshot)", "Tổng hợp dữ liệu chuẩn hóa từ Master Product và Sitemap", icon="🏢")
        m1, m2, m3, m4 = st.columns(4)
        with m1:
            st.metric(
                label="Đề tài Content Master",
                value=f"{master_cnt} bài",
                delta="117 đề tài chuẩn SEO",
            )
        with m2:
            st.metric(
                label="Hồ sơ MASTER PRODUCT",
                value=f"{prod_cnt} sản phẩm",
                delta=f"{fact_cnt} thông số kỹ thuật",
            )
        with m3:
            st.metric(
                label="Sitemap Snapshot",
                value=f"{url_cnt} URLs",
                delta="URL đã lưu trong sitemap",
            )
        with m4:
            st.metric(
                label="Nhiệm vụ Cực Kỳ Ưu Tiên (P0)",
                value=f"{p0_count} đề tài",
                delta="Tác động chuyển đổi cao",
            )

    # Row 3 — Search KPI Overview (Level 3 Section Container)
    with st.container(border=True):
        render_section_title("Chỉ Số Hiệu Suất Tìm Kiếm (KPI Overview)", "Số liệu Organic Search Console và rủi ro nội bộ trong chu kỳ", icon="📊")

        row1_c1, row1_c2, row1_c3 = st.columns(3)
        clicks_val = f"{int(gsc_summary.get('total_clicks') or 0):,}" if data_label in ("LIVE", "DEMO") else "—"
        impr_val = f"{int(gsc_summary.get('total_impr') or 0):,}" if data_label in ("LIVE", "DEMO") else "—"

        # CTR có trọng số (clicks / impressions)
        raw_ctr = float(gsc_summary.get("weighted_ctr") or 0.0)
        if raw_ctr > 0:
            # Nếu giá trị < 1 thì đang ở dạng thập phân (0.035 = 3.5%)
            ctr_formatted = f"{raw_ctr * 100:.1f}%" if raw_ctr <= 1.0 else f"{raw_ctr:.1f}%"
        else:
            ctr_formatted = "—"

        with row1_c1:
            render_kpi_card_v2(
                title="Organic Clicks",
                value=clicks_val,
                unit="lượt nhấp",
                change=f"[{data_label}]",
                trend="neutral",
                tooltip="Tổng số lượt nhấp chuột từ kết quả tìm kiếm tự nhiên của Google",
                footer_text=f"Nguồn: {data_label} • Chu kỳ {window_days} ngày",
                color="blue",
                icon="📈",
            )
        with row1_c2:
            render_kpi_card_v2(
                title="Lượt Hiển Thị (Impressions)",
                value=impr_val,
                unit="lượt",
                change=f"{gsc_summary.get('kw_count', 0)} từ khóa",
                trend="neutral",
                tooltip="Tổng số lần website xuất hiện trên kết quả tìm kiếm Google",
                footer_text=f"Nguồn: {data_label}",
                color="violet",
                icon="👁️",
            )
        with row1_c3:
            render_kpi_card_v2(
                title="Tỷ Lệ Nhấp Trung Bình (CTR)",
                value=ctr_formatted,
                unit="",
                change="Mục tiêu > 3.5%",
                trend="neutral",
                tooltip="CTR có trọng số = Tổng clicks / Tổng impressions (không phải trung bình đơn giản)",
                footer_text="Weighted Click-Through Rate",
                color="green",
                icon="🎯",
            )

        row2_c1, row2_c2, row2_c3 = st.columns(3)
        raw_pos = float(gsc_summary.get("avg_pos") or 0.0)
        pos_formatted = f"#{raw_pos:.1f}" if raw_pos > 0 else "—"

        with row2_c1:
            render_kpi_card_v2(
                title="Vị Trí Thứ Hạng Trung Bình",
                value=pos_formatted,
                unit="",
                change="Toàn bộ từ khóa",
                trend="neutral",
                tooltip="Thứ hạng trung bình trên Google Search Results",
                footer_text="Average Position SERP",
                color="orange",
                icon="📍",
            )
        with row2_c2:
            top10_count = top10_keyword_count(db_manager, data_label, window_days)
            render_kpi_card_v2(
                title="Từ Khóa Có Vị Trí TB ≤ 10",
                value="—" if top10_count is None else str(top10_count),
                unit="từ khóa",
                change="Trang 1 SERP",
                trend="up",
                tooltip="Số truy vấn có vị trí trung bình theo impressions không quá 10 trong kỳ; không phải thứ hạng SERP tức thời",
                footer_text="GSC · cùng nguồn và kỳ dữ liệu",
                color="cyan",
                icon="⭐",
            )
        with row2_c3:
            render_kpi_card_v2(
                title="Trang Cần Can Thiệp Ngay",
                value=f"{pages_needing_attention}",
                unit="vấn đề",
                change=f"{tech_issues_count} lỗi kỹ thuật • {m_dict.get('MERGE_REVIEW', 0)} trùng",
                trend="down" if pages_needing_attention > 0 else "neutral",
                tooltip="Tổng số trang có lỗi kỹ thuật nghiêm trọng hoặc nguy cơ ăn thịt từ khóa",
                footer_text="Rủi ro kỹ thuật & trùng lặp",
                color="rose",
                icon="⚠️",
            )

    # Row 4 — Performance Analytics (Level 3 Section Container)
    with st.container(border=True):
        render_section_title("Phân Tích Hiệu Suất & Cơ Cấu Đề Tài (Performance Analytics)", "Biểu đồ Organic Clicks theo chuỗi ngày và tỷ lệ phân bổ hành động", icon="📈")
        chart_c1, chart_c2 = st.columns([7, 5])

        with chart_c1:
            daily_rows = daily_chart_rows(db_manager, data_label, window_days)
            if daily_rows and len(daily_rows) > 1:
                st.caption("Biểu đồ Organic Clicks & Impressions theo ngày (Nguồn GSC Daily Metrics):")
                df_daily = pd.DataFrame(daily_rows)
                chart_ts = build_gsc_time_series_chart(df_daily, height=270)
                st.altair_chart(chart_ts, use_container_width=True)
            else:
                render_empty_state_v2(
                    icon="📈",
                    title="Chưa Có Chuỗi Thời Gian GSC Daily Metrics",
                    description="Khi kết nối Google Search Console API tại mục Connections, biểu đồ đường Clicks và Impressions theo ngày sẽ được vẽ tự động.",
                    action_label="Đi tới Kết nối API",
                    action_url="pages/02_Connections.py",
                )

        with chart_c2:
            if matches:
                st.caption("Cơ cấu phân bổ đề tài theo nhóm hành động khắc phục:")
                df_m = pd.DataFrame(matches)
                chart_donut = build_opportunity_donut_chart(df_m, height=270)
                st.altair_chart(chart_donut, use_container_width=True)
            else:
                render_empty_state_v2("🍩", "Chưa có cơ cấu phân loại", "Chạy đối chiếu Content Master để tạo dữ liệu.")

    # Row 5 — Today's Priorities (Level 3 Section Container)
    with st.container(border=True):
        render_section_title("Nhiệm Vụ Ưu Tiên Cao Nhất Hôm Nay (Today's Priorities)", "Sắp xếp theo Opportunity Score và mức độ tác động kinh doanh", icon="🎯")
        planner = TaskPlannerService(db_manager)
        top_tasks = planner.get_top_10_tasks_today()

        if top_tasks:
            formatted_tasks = []
            for t in top_tasks:
                formatted_tasks.append({
                    "Ngày": f"Ngày {t.get('day_number', 1)}",
                    "Mức Ưu Tiên": t.get("priority", "P1"),
                    "Hành Động": t.get("recommended_action", "UPDATE"),
                    "Tên Nhiệm Vụ": t.get("task_title", ""),
                    "Từ Khóa Mục Tiêu": t.get("target_keyword", ""),
                    "Điểm Tiềm Năng": f"{t.get('opportunity_score', 0):.1f}/100",
                    "Khối Lượng": t.get("effort_level", "Medium"),
                    "Trạng Thái": t.get("kanban_status", "Backlog"),
                })
            st.dataframe(pd.DataFrame(formatted_tasks), use_container_width=True)
            col_dl, _ = st.columns([3, 7])
            with col_dl:
                st.download_button(
                    "📥 Tải CSV Top 10 Việc Hôm Nay",
                    data=pd.DataFrame(formatted_tasks).to_csv(index=False).encode("utf-8-sig"),
                    file_name="htd_top_10_tasks_today.csv",
                    mime="text/csv",
                )
        else:
            render_empty_state_v2("📋", "Chưa Có Nhiệm Vụ Nào Được Lập", "Vào mục 09. Kế hoạch 60 ngày để tái tạo lịch trình công việc.")

    # Row 6 — Website Health & Technical Alerts (Level 3 Section Container)
    with st.container(border=True):
        render_section_title("Sức Khỏe Kỹ Thuật & Cảnh Báo An Toàn (Website Health)", "Tổng hợp lỗi từ Web Audit và tình trạng rủi ro ăn thịt từ khóa", icon="🛡️")

        h_c1, h_c2, h_c3, h_c4 = st.columns(4)
        with h_c1:
            render_kpi_card_v2("Lỗi Nghiêm Trọng (Critical)", f"{tech_issues_count}", "lỗi", badge="Site Audit", footer_text="Cần sửa ngay", color="rose", icon="⚠️")
        with h_c2:
            render_kpi_card_v2("Rà Soát Trùng Lặp (MERGE)", f"{m_dict.get('MERGE_REVIEW', 0)}", "cụm", badge="SEO Risk", footer_text="Cạnh tranh nội bộ", color="violet", icon="🔄")
        with h_c3:
            render_kpi_card_v2("Chờ Chứng Cứ Thật (HOLD)", f"{m_dict.get('HOLD', 0)}", "bài", badge="Khóa An Toàn", footer_text="Chưa mở khóa", color="amber", icon="🔒")
        with h_c4:
            render_kpi_card_v2("Chế Độ Xuất Bản WordPress", "DRAFT-ONLY", "", badge="Bảo Vệ", footer_text="Khóa tự động Publish", color="emerald", icon="🛡️")

        issues = db_manager.fetch_all(
            """
            SELECT page_url AS 'URL Gặp Lỗi', issue_code AS 'Mã Lỗi', severity AS 'Mức Độ',
                   description AS 'Mô Tả Lỗi', recommended_fix AS 'Hướng Khắc Phục'
            FROM crawl_issues
            WHERE severity IN ('Critical', 'High')
            LIMIT 10
            """
        )
        if issues:
            st.dataframe(pd.DataFrame(issues), use_container_width=True)
        else:
            st.success("Hệ thống Web Audit không phát hiện lỗi Critical nào trong danh sách quét.")


if __name__ == "__main__":
    render_app()
