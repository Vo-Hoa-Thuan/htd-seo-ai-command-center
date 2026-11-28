"""10. Báo cáo Hiệu suất 28 Ngày & Nhật ký Hệ thống (Reports & Audit Trail).
Attribution insights, Before/After performance comparison, and system audit logs.
"""
import pandas as pd
import streamlit as st

from connectors.ga4 import GA4Connector
from core.db import db_manager
from ui.theme import inject_theme
from ui.sidebar import render_sidebar
from ui.components import (
    render_kpi_card_v2,
    render_empty_state_v2,
)
from ui.surfaces import render_hero_command_panel, render_section_title

st.set_page_config(
    page_title="10. Báo cáo & Lịch sử | HTD Command Center",
    page_icon="📈",
    layout="wide",
)

inject_theme()
db_manager.init_db()

# Enterprise Sidebar
render_sidebar(current_page="reports")

# Fetch Aggregated Stats
ga4_conn = GA4Connector(db_manager)
joined = ga4_conn.get_joined_gsc_ga4_by_url()
df_j = pd.DataFrame(joined) if joined else pd.DataFrame()

total_urls = len(df_j)
total_clicks = int(df_j["clicks"].sum()) if not df_j.empty and "clicks" in df_j.columns else 0
total_sessions = int(df_j["ga4_sessions"].sum()) if not df_j.empty and "ga4_sessions" in df_j.columns else 0
log_count = (db_manager.fetch_one("SELECT COUNT(*) AS c FROM audit_logs") or {}).get("c", 0)

# Row 1 — Hero Command Panel (Level 3 Elevated Surface)
with st.container(border=True):
    render_hero_command_panel(page_title="Báo cáo hiệu suất", section_name="ANALYTICS")
    st.title("Báo Cáo Hiệu Suất 28 Ngày & Nhật Ký Kiểm Toán")
    st.caption(
        "Đo lường tác động trước và sau khi tối ưu bài viết, theo dõi lịch sử chỉnh sửa bản thảo "
        "và ghi nhận nhật ký thao tác bảo đảm tính minh bạch toàn hệ thống."
    )

    # Disclaimer Banner inside Hero
    st.markdown(
        """
        <div class="htd-banner-v2 htd-banner-info" style="margin-top: 0.75rem;">
            <span>📈</span>
            <div>
                <b>Lưu ý giải thích hiệu quả (Attribution Disclaimer):</b> Khi so sánh chỉ số Trước và Sau khi tối ưu bài viết,
                sự thay đổi về Clicks, Impressions và Organic Sessions có thể chịu ảnh hưởng đồng thời từ tính mùa vụ mua sắm phụ kiện ô tô,
                các đợt cập nhật thuật toán tìm kiếm của Google và các chiến dịch quảng cáo ngoài luồng.
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

# Row 2 — Performance & Audit Summary Metrics (Level 3 Section Container)
with st.container(border=True):
    render_section_title(
        "Chỉ Số Tổng Hợp GSC + GA4 & Kiểm Toán",
        "Thống kê lưu lượng truy cập tìm kiếm, phiên người dùng và hồ sơ tuân thủ",
        badge="28-DAY SUMMARY",
        badge_type="live",
        icon="📊",
    )
    k1, k2, k3, k4 = st.columns(4)
    with k1:
        render_kpi_card_v2("URLs Đối Soát GSC+GA4", f"{total_urls}", "URLs", badge="Integrated", footer_text="Liên kết đa kênh", color="cyan", icon="🌐")
    with k2:
        render_kpi_card_v2("Tổng Organic Clicks", f"{total_clicks:,}", "clicks", badge="GSC", trend="up", footer_text="Dữ liệu tìm kiếm", color="blue", icon="📈")
    with k3:
        render_kpi_card_v2("Tổng Phiên Truy Cập", f"{total_sessions:,}", "sessions", badge="GA4", trend="up", footer_text="Lưu lượng trang đích", color="violet", icon="👥")
    with k4:
        render_kpi_card_v2("Nhật Ký Thao Tác", f"{log_count}", "records", badge="Audit", trend="neutral", footer_text="Bảo đảm tuân thủ", color="amber", icon="📜")

# Row 3 — Integrated GSC + GA4 Performance Table (Level 3 Section Container)
with st.container(border=True):
    render_section_title(
        "Báo Cáo Tích Hợp Hiệu Suất GSC + GA4 Theo URL Đích",
        "Đối soát trực tiếp giữa lượt Clicks từ Google Search và Phiên truy cập thực tế từ Google Analytics 4",
        badge="CROSS-CHANNEL",
        badge_type="snapshot",
        icon="📈",
    )

    if not df_j.empty:
        display_j = df_j.rename(
            columns={
                "page_url": "URL Trang Đích",
                "clicks": "Lượt Clicks (GSC)",
                "impressions": "Lượt Hiển Thị (GSC)",
                "ctr": "CTR (%)",
                "average_position": "Vị Trí TB",
                "ga4_sessions": "Phiên GA4",
                "ga4_engaged_sessions": "Phiên Tương Tác",
                "data_label": "Nguồn Dữ Liệu",
            }
        )
        st.dataframe(
            display_j,
            use_container_width=True,
            column_config={
                "URL Trang Đích": st.column_config.LinkColumn("URL Trang Đích"),
            },
        )
        c_dl1, _ = st.columns([3, 7])
        with c_dl1:
            st.download_button(
                "📥 Xuất Báo Cáo GSC + GA4 (CSV)",
                data=df_j.to_csv(index=False).encode("utf-8-sig"),
                file_name="htd_gsc_ga4_joined_report.csv",
                mime="text/csv",
            )
    else:
        render_empty_state_v2("Chưa có dữ liệu kết nối GSC/GA4", "Đồng bộ tài khoản Google hoặc nạp snapshot tại mục Connections.", "📈")

# Row 4 — Article Versions History (Level 3 Section Container)
with st.container(border=True):
    render_section_title(
        "Lịch Sử Các Phiên Bản Bản Thảo (Article Versions)",
        "Lưu trữ mọi lần cập nhật nội dung bài viết và lý do thay đổi",
        badge="REVISIONS",
        badge_type="snapshot",
        icon="📝",
    )
    versions = db_manager.fetch_all(
        """
        SELECT id, draft_id, version_number, change_reason, seo_title, qa_status, created_by, created_at
        FROM article_versions
        ORDER BY id DESC
        """
    )
    if versions:
        df_ver = pd.DataFrame(versions).rename(
            columns={
                "id": "Mã",
                "draft_id": "Mã Draft",
                "version_number": "Phiên Bản",
                "change_reason": "Lý Do Sửa Đổi",
                "seo_title": "Tiêu Đề Bài Viết",
                "qa_status": "Trạng Thái QA",
                "created_by": "Người Tạo",
                "created_at": "Thời Gian",
            }
        )
        st.dataframe(df_ver, use_container_width=True)
    else:
        st.info("ℹ️ Chưa có phiên bản chỉnh sửa nào được lưu lại trong cơ sở dữ liệu.")

# Row 5 — Audit Trail Logs (Level 3 Section Container)
with st.container(border=True):
    render_section_title(
        "Nhật Ký Thao Tác Toàn Hệ Thống (Audit Logs)",
        "Ghi nhận mọi hành động đồng bộ, chỉnh sửa, kiểm duyệt và xuất bản bảo đảm an toàn",
        badge="AUDIT TRAIL",
        badge_type="live",
        icon="🛡️",
    )
    logs = db_manager.fetch_all("SELECT * FROM audit_logs ORDER BY id DESC LIMIT 100")
    if logs:
        df_logs = pd.DataFrame(logs).rename(
            columns={
                "id": "ID",
                "action": "Hành Động",
                "actor": "Người Thực Hiện",
                "entity_type": "Thực Thể",
                "entity_id": "Mã Thực Thể",
                "details": "Chi Tiết Thao Tác",
                "created_at": "Thời Gian",
            }
        )
        st.dataframe(df_logs, use_container_width=True)
        c_dl2, _ = st.columns([3, 7])
        with c_dl2:
            st.download_button(
                "📥 Xuất Nhật Ký Hệ Thống (CSV)",
                data=df_logs.to_csv(index=False).encode("utf-8-sig"),
                file_name="htd_audit_logs.csv",
                mime="text/csv",
            )
