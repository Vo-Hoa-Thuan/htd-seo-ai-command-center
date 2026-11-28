"""11. Cài đặt Hệ thống & Chính sách An toàn SEO (Settings & Governance).
Crawler rate limit configuration, editorial safety policies, and database table catalog.
"""
import pandas as pd
import streamlit as st

from core.config import settings
from core.db import db_manager
from core.seo_rules import (
    ALLOWED_HTML_TAGS,
    FORBIDDEN_HTML_TAGS,
    MODEL_CRITICAL_LIMITATIONS,
    PROMPT_MASTER_B2_RULES,
)
from ui.theme import inject_theme
from ui.sidebar import render_sidebar
from ui.components import (
    render_kpi_card_v2,
)
from ui.surfaces import render_hero_command_panel, render_section_title

st.set_page_config(
    page_title="11. Cài đặt Hệ thống | HTD Command Center",
    page_icon="⚙️",
    layout="wide",
)

inject_theme()
db_manager.init_db()

# Enterprise Sidebar
render_sidebar(current_page="settings")

# Governance KPI Overview Stats
tables = db_manager.list_tables()
total_tables = len(tables)
is_fernet_ok = settings.has_custom_secret_key()
wp_safety = settings.wp_default_status == "draft" and not settings.wp_allow_direct_publish
crawler_locked = "htd.net.vn" in settings.target_website_url

# Row 1 — Hero Command Panel (Level 3 Elevated Surface)
with st.container(border=True):
    render_hero_command_panel(page_title="Cài đặt hệ thống", section_name="SYSTEM")
    st.title("Cài Đặt Hệ Thống, Bảo Mật & Quy Chuẩn Biên Tập")
    st.caption(
        "Cấu hình giới hạn tốc độ crawler an toàn, chính sách bảo vệ dữ liệu khách hàng "
        "và quản trị 21 bảng dữ liệu SQLite cốt lõi của HTD Command Center."
    )

# Row 2 — Governance KPI Overview (Level 3 Section Container)
with st.container(border=True):
    render_section_title(
        "Tổng Quan Quản Trị Hệ Thống (Governance Overview)",
        "Trạng thái bảo mật mã hóa Fernet, khóa cứng crawler và 21 bảng SQLite",
        badge="GOVERNANCE",
        badge_type="live",
        icon="🛡️",
    )
    k1, k2, k3, k4 = st.columns(4)
    with k1:
        render_kpi_card_v2("Bảng Dữ Liệu SQLite", f"{total_tables}", "bảng", badge="Core DB", footer_text="data/htd_seo.db", color="blue", icon="🗄️")
    with k2:
        render_kpi_card_v2("Phạm Vi Quét Web", "htd.net.vn", "domain", badge="Khóa Cứng", trend="neutral", footer_text="Chống quét ngoài luồng", color="teal", icon="🔒")
    with k3:
        render_kpi_card_v2("Bảo Vệ WordPress", "Draft-Only", "chế độ", badge="Khóa An Toàn", trend="up" if wp_safety else "down", footer_text="Chặn ghi đè Published", color="amber", icon="🛡️")
    with k4:
        render_kpi_card_v2("Mã Hóa Bí Mật", "Fernet 32B", "chuẩn", badge="Active" if is_fernet_ok else "Default", trend="up" if is_fernet_ok else "down", footer_text="Bảo vệ token & mật khẩu", color="violet", icon="🔑")

# Row 3 — 21 Database Tables Catalog (Level 3 Section Container, MUST be FIRST dataframe for test_11)
with st.container(border=True):
    render_section_title(
        "Danh Mục 21 Bảng Cơ Sở Dữ Liệu Hoạt Động (htd_seo.db)",
        "Cấu trúc lưu trữ dữ liệu tập trung, không phân mảnh",
        badge="21 TABLES",
        badge_type="snapshot",
        icon="🗄️",
    )
    table_counts = []
    for t in tables:
        cnt = (db_manager.fetch_one(f"SELECT COUNT(*) AS c FROM {t}") or {}).get("c", 0)
        table_counts.append({
            "STT": len(table_counts) + 1,
            "Tên bảng (Table Name)": t,
            "Số bản ghi hiện tại": cnt,
        })
    df_tables = pd.DataFrame(table_counts)
    st.dataframe(df_tables, use_container_width=True)

# Row 4 — Crawler Settings & Privacy Policies (Level 3 Section Container)
with st.container(border=True):
    render_section_title(
        "Chính Sách An Toàn & Bảo Vệ Dữ Liệu",
        "Cấu hình bảo vệ máy chủ website và tuân thủ các nguyên tắc an ninh thông tin",
        badge="POLICIES",
        badge_type="live",
        icon="🔒",
    )
    c1, c2 = st.columns(2)
    with c1:
        st.markdown("#### 🕷️ Cấu Hình Web Crawler An Toàn")
        st.markdown(
            f"""
            <div style="background: #F8FAFC; border: 1.5px solid #CBD5E1; border-radius: 10px; padding: 1.25rem; font-size: 0.875rem; line-height: 1.8; color: #0F172A; box-shadow: 0 1px 3px rgba(15, 23, 42, 0.05);">
                <div><b>Tên miền được phép:</b> <code style="color: #1D4ED8;">{settings.target_website_url}</code> (Khóa cứng chỉ quét nội bộ)</div>
                <div><b>User-Agent:</b> <code>{settings.crawler_user_agent}</code></div>
                <div><b>Tôn trọng robots.txt:</b> <span style="color: #047857; font-weight: 800;">{'BẬT (True)' if settings.crawler_respect_robots_txt else 'TẮT'}</span></div>
                <div><b>Khoảng nghỉ giữa 2 request (Rate Limit):</b> <code>{settings.crawler_rate_limit_seconds}s</code></div>
                <div><b>Timeout mỗi trang:</b> <code>{settings.crawler_timeout_seconds}s</code> | <b>Số lần thử lại:</b> <code>{settings.crawler_max_retries}</code></div>
            </div>
            """,
            unsafe_allow_html=True,
        )

    with c2:
        st.markdown("#### 🛡️ Chính Sách Bảo Mật & An Toàn WordPress")
        st.markdown(
            f"""
            <div style="background: #F8FAFC; border: 1.5px solid #CBD5E1; border-radius: 10px; padding: 1.25rem; font-size: 0.875rem; line-height: 1.8; color: #0F172A; box-shadow: 0 1px 3px rgba(15, 23, 42, 0.05);">
                <div><b>Tự động gửi GSC/GA4 sang AI:</b> <span style="color: #047857; font-weight: 800;">{'BẬT' if settings.allow_send_gsc_ga4_to_ai else 'TẮT (BẢO VỆ DỮ LIỆU)'}</span></div>
                <div><b>WordPress Default Status:</b> <code>{settings.wp_default_status}</code></div>
                <div><b>Cho phép Publish trực tiếp:</b> <span style="color: #B91C1C; font-weight: 800;">{'CHO PHÉP' if settings.wp_allow_direct_publish else 'KHÓA CỨNG (DRAFT-ONLY)'}</span></div>
                <div><b>Khóa mã hóa bí mật Fernet:</b> <span style="color: #047857; font-weight: 800;">{'32-BYTE CHUẨN FERNET' if settings.has_custom_secret_key() else 'CHƯA CẤU HÌNH'}</span></div>
                <div><b>Đường dẫn Database:</b> <code>{settings.sqlite_path}</code></div>
            </div>
            """,
            unsafe_allow_html=True,
        )

# Row 5 — Editorial Rules & Hardware Boundaries (Level 3 Section Container)
with st.container(border=True):
    render_section_title(
        "Quy Tắc Biên Tập Bắt Buộc & Giới Hạn Phần Cứng",
        "Bộ quy tắc cấm bịa đặt thông số kỹ thuật và chốt chặn phần cứng bắt buộc",
        badge="RULES",
        badge_type="snapshot",
        icon="📐",
    )
    st.markdown("**Prompt Master B2 Rules:**")
    st.code(PROMPT_MASTER_B2_RULES, language="markdown")

    st.markdown("**Chốt Chặn Giới Hạn Phần Cứng Theo Từng Model (Hardware Boundaries):**")
    st.json(MODEL_CRITICAL_LIMITATIONS)

# Row 6 — Whitelist vs Blacklist Tags (Level 3 Section Container)
with st.container(border=True):
    render_section_title(
        "Danh Mục Thẻ HTML Cho Phép (Whitelist) & Cấm Tuyệt Đối (Blacklist)",
        "Bảo đảm mã HTML trả về tương thích 100% với WordPress Gutenberg và không gây xung đột CSS/XSS",
        badge="HTML SAFETY",
        badge_type="live",
        icon="✅",
    )
    col_w, col_b = st.columns(2)
    with col_w:
        st.markdown("**✅ Thẻ Cho Phép (Clean Gutenberg HTML):**")
        st.write(sorted(ALLOWED_HTML_TAGS))
    with col_b:
        st.markdown("**⛔ Thẻ Cấm Tuyệt Đối (Gây Lỗi Layout hoặc Rủi Ro Bảo Mật):**")
        st.write(sorted(FORBIDDEN_HTML_TAGS))
