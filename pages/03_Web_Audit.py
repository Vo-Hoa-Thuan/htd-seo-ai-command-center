"""03. Quét website & Kiểm tra Kỹ thuật SEO (Web SEO Auditor).
Technical audit suite with live URL inspection, indexability diagnosis, and PageSpeed Insights.
"""
import pandas as pd
import streamlit as st

from connectors.pagespeed import PageSpeedConnector
from core.config import settings
from core.db import db_manager
from services.page_auditor import PageAuditorService
from ui.theme import inject_theme
from ui.sidebar import render_sidebar
from ui.components import (
    render_kpi_card_v2,
    render_empty_state_v2,
)
from ui.surfaces import render_hero_command_panel, render_section_title

st.set_page_config(
    page_title="03. Kiểm toán Website | HTD Command Center",
    page_icon="🕷️",
    layout="wide",
)

inject_theme()
db_manager.init_db()

# Sidebar
render_sidebar(current_page="audit")

# Row 1 — Hero Command Panel (Level 3 Elevated Surface)
with st.container(border=True):
    render_hero_command_panel(page_title="Kiểm toán Website", section_name="ANALYTICS")
    st.title("Kiểm Toán Kỹ Thuật Website (Web SEO Audit)")
    st.caption("Chẩn đoán mã HTTP Status, thẻ Canonical, Noindex, Alt ảnh, cấu trúc H1 và PageSpeed")

    # Clarification Banner inside Hero
    st.markdown(
        """
        <div class="htd-banner-v2 htd-banner-info" style="margin-top: 0.75rem;">
            <span>ℹ️</span>
            <div>
                <b>Quy chuẩn kỹ thuật:</b> Cột <code>technical_indexability</code> là đánh giá kỹ thuật cục bộ (dựa vào HTTP 200, thẻ Meta Robots, X-Robots-Tag và Canonical hợp lệ).
                Trạng thái Google index thực tế được kiểm tra riêng biệt qua GSC URL Inspection API tại cột <code>gsc_index_status</code>.
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

# Website Health Summary Metrics
total_pages = (db_manager.fetch_one("SELECT COUNT(*) AS c FROM crawled_pages") or {}).get("c", 0)
crit_issues = (db_manager.fetch_one("SELECT COUNT(*) AS c FROM crawl_issues WHERE severity = 'Critical'") or {}).get("c", 0)
high_issues = (db_manager.fetch_one("SELECT COUNT(*) AS c FROM crawl_issues WHERE severity = 'High'") or {}).get("c", 0)
missing_alt = (db_manager.fetch_one("SELECT SUM(missing_alt_count) AS c FROM crawled_pages") or {}).get("c", 0) or 0

# Row 2 — Website Health Summary (Level 3 Section Container)
with st.container(border=True):
    render_section_title(
        "Chỉ Số Sức Khỏe Kỹ Thuật (Audit Overview)",
        "Tổng hợp trạng thái URL, mức độ nghiêm trọng của lỗi và thẻ hình ảnh",
        badge="SITE HEALTH",
        badge_type="live",
        icon="🏥",
    )
    h1, h2, h3, h4 = st.columns(4)
    with h1:
        render_kpi_card_v2("Tổng Trang Đã Quét", f"{total_pages}", "URLs", badge="Snapshot", footer_text="Cơ sở dữ liệu", color="cyan", icon="🌐")
    with h2:
        render_kpi_card_v2("Lỗi Nghiêm Trọng", f"{crit_issues}", "lỗi", badge="Critical", trend="down" if crit_issues > 0 else "neutral", footer_text="Cần sửa ngay", color="rose", icon="🚨")
    with h3:
        render_kpi_card_v2("Lỗi Cảnh Báo", f"{high_issues}", "lỗi", badge="High", trend="down" if high_issues > 0 else "neutral", footer_text="Cần tối ưu", color="amber", icon="⚠️")
    with h4:
        render_kpi_card_v2("Ảnh Thiếu Thẻ Alt", f"{missing_alt}", "ảnh", badge="SEO Onpage", footer_text="Bổ sung văn bản thay thế", color="violet", icon="🖼️")

# Row 3 — Live Single URL Inspector (Level 3 Section Container)
with st.container(border=True):
    render_section_title(
        "Quét Chẩn Đoán Trực Tiếp 01 URL (Live Crawler)",
        "Chẩn đoán mã HTTP, thẻ Meta Robots, X-Robots-Tag, Canonical và cấu trúc DOM",
        badge="INSPECTION",
        badge_type="snapshot",
        icon="🕷️",
    )
    col_u1, col_u2 = st.columns([4, 1])
    with col_u1:
        url_to_audit = st.text_input(
            "Nhập URL cần quét (tự động tuân thủ robots.txt & rate limit):",
            value=f"{settings.target_website_url}/android-box-o-to-loai-nao-tot-theo-nhu-cau-va-ngan-sach/",
        )
    with col_u2:
        st.write("")
        st.write("")
        audit_btn = st.button("🚀 Quét URL Này", use_container_width=True)

    if audit_btn:
        auditor = PageAuditorService(db_manager)
        with st.spinner("Đang kết nối và phân tích tài nguyên trang..."):
            res = auditor.crawl_live_url(url_to_audit)
        st.json(res)

# Row 4 — Crawled Pages Directory (Level 3 Section Container)
with st.container(border=True):
    render_section_title(
        "Danh Mục Trang Đã Quét (Crawled Pages Directory)",
        "Bộ lọc nâng cao theo HTTP Status, từ khóa hoặc thẻ H1",
        badge="URL MATRIX",
        badge_type="snapshot",
        icon="📑",
    )
    
    st.markdown('<div class="htd-toolbar-panel">', unsafe_allow_html=True)
    c_s1, c_s2 = st.columns([3, 1])
    with c_s1:
        search_q = st.text_input("🔍 Tìm kiếm URL, tiêu đề hoặc thẻ H1:", value="")
    with c_s2:
        status_filter = st.selectbox("Lọc theo HTTP Status:", ["Tất cả", "200 OK", "301 Redirect", "404 Not Found"])
    st.markdown('</div>', unsafe_allow_html=True)

    pages = db_manager.fetch_all(
        """
        SELECT url, http_status, technical_indexability, gsc_index_status, canonical_url,
               title, h1, word_count, image_count, missing_alt_count, crawled_at
        FROM crawled_pages
        ORDER BY crawled_at DESC
        """
    )
    df_pages = pd.DataFrame(pages)
    if not df_pages.empty:
        if search_q:
            df_pages = df_pages[
                df_pages["url"].str.contains(search_q, case=False, na=False)
                | df_pages["title"].str.contains(search_q, case=False, na=False)
                | df_pages["h1"].fillna("").str.contains(search_q, case=False, na=False)
            ]
        if status_filter == "200 OK":
            df_pages = df_pages[df_pages["http_status"] == 200]
        elif status_filter == "301 Redirect":
            df_pages = df_pages[df_pages["http_status"].isin([301, 302, 307, 308])]
        elif status_filter == "404 Not Found":
            df_pages = df_pages[df_pages["http_status"] == 404]

        st.dataframe(df_pages, use_container_width=True)
        st.download_button(
            "📥 Xuất CSV Danh Sách URL Đã Quét",
            data=df_pages.to_csv(index=False).encode("utf-8-sig"),
            file_name="htd_crawled_pages.csv",
            mime="text/csv",
        )
    else:
        render_empty_state_v2("Chưa Có Dữ Liệu Quét", "Chưa có trang nào trong cơ sở dữ liệu crawled_pages.", "🕷️")

# Row 5 — Technical Issues Matrix (Level 3 Section Container)
with st.container(border=True):
    render_section_title(
        "Bảng Lỗi Kỹ Thuật Cần Khắc Phục (Crawl Issues Matrix)",
        "Phân loại theo mức độ rủi ro Critical/High/Medium/Low kèm giải pháp đề xuất",
        badge="ISSUES",
        badge_type="snapshot",
        icon="⚠️",
    )
    
    st.markdown('<div class="htd-toolbar-panel">', unsafe_allow_html=True)
    sev_filter = st.multiselect(
        "Lọc theo mức độ rủi ro:",
        options=["Critical", "High", "Medium", "Low"],
        default=["Critical", "High", "Medium", "Low"],
    )
    st.markdown('</div>', unsafe_allow_html=True)

    issues = db_manager.fetch_all("SELECT page_url, issue_code, severity, issue_type, description, evidence, recommended_fix FROM crawl_issues ORDER BY detected_at DESC")
    df_issues = pd.DataFrame(issues)
    if not df_issues.empty and sev_filter:
        df_issues = df_issues[df_issues["severity"].isin(sev_filter)]
        st.dataframe(df_issues, use_container_width=True)
    else:
        st.success("Không phát hiện lỗi kỹ thuật nào theo bộ lọc đã chọn.")

# Row 6 — PageSpeed Insights (Level 3 Section Container)
with st.container(border=True):
    render_section_title(
        "Đo Lường Google PageSpeed Insights & Core Web Vitals",
        "Kiểm tra hiệu suất tải trang trên cả hai nền tảng Mobile & Desktop",
        badge="PAGE SPEED",
        badge_type="live",
        icon="⚡",
    )
    col_p1, col_p2 = st.columns([3, 1])
    with col_p1:
        psi_url = st.text_input("URL kiểm tra Core Web Vitals:", value=settings.target_website_url)
    with col_p2:
        st.write("")
        st.write("")
        run_psi = st.button("⚡ Đo Tốc Độ Mobile & Desktop", use_container_width=True)

    if run_psi:
        psi = PageSpeedConnector(db_manager)
        with st.spinner("Đang gọi Google PageSpeed Insights API..."):
            res_m = psi.analyze_url(psi_url, strategy="mobile")
            res_d = psi.analyze_url(psi_url, strategy="desktop")
        
        col_m, col_d = st.columns(2)
        with col_m:
            st.markdown("**Kết quả Mobile:**")
            st.json(res_m)
        with col_d:
            st.markdown("**Kết quả Desktop:**")
            st.json(res_d)
