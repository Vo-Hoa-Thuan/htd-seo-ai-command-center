"""07. Internal Links & Phát hiện Trang Mồ Côi (Cluster Linking Engine).
Cluster-based internal link suggestions, context snippets, and orphan page detection.
"""
import pandas as pd
import streamlit as st

from core.config import settings
from core.db import db_manager
from services.internal_links import InternalLinkService
from ui.theme import inject_theme
from ui.sidebar import render_sidebar
from ui.components import (
    render_kpi_card_v2,
    render_empty_state_v2,
)
from ui.surfaces import render_hero_command_panel, render_section_title

st.set_page_config(
    page_title="07. Liên kết Nội bộ | HTD Command Center",
    page_icon="🔗",
    layout="wide",
)

inject_theme()
db_manager.init_db()

# Enterprise Sidebar
render_sidebar(current_page="links")

# Fetch Aggregated Stats
total_links = (db_manager.fetch_one("SELECT COUNT(*) AS c FROM internal_link_suggestions") or {}).get("c", 0)
orphan_cnt = (
    db_manager.fetch_one(
        "SELECT COUNT(*) AS c FROM crawled_pages WHERE internal_links_in = 0 AND in_sitemap = 1"
    )
    or {}
).get("c", 0)
android_box_links = (
    db_manager.fetch_one("SELECT COUNT(*) AS c FROM internal_link_suggestions WHERE cluster = 'Android Box'") or {}
).get("c", 0)
other_links = max(0, total_links - android_box_links)

# Row 1 — Hero Command Panel (Level 3 Elevated Surface)
with st.container(border=True):
    render_hero_command_panel(page_title="Liên kết nội bộ", section_name="CONTENT")
    st.title("Quản Lý Liên Kết Nội Bộ & Khắc Phục Trang Mồ Côi")
    st.caption(
        f"Xây dựng cấu trúc liên kết hình phễu theo Cụm chủ đề (Pillar ↔ Supporting ↔ Product Pages) "
        f"cho website {settings.target_website_url} nhằm tối ưu dòng chảy PageRank và chuyển đổi."
    )

    # Linking Methodology Banner inside Hero
    st.markdown(
        """
        <div class="htd-banner-v2 htd-banner-info" style="margin-top: 0.75rem;">
            <span>🔗</span>
            <div>
                <b>Quy chuẩn liên kết theo Cụm (Cluster Linking):</b> Mọi liên kết do hệ thống gợi ý đều thuộc cùng cụm chủ đề,
                dẫn dắt người đọc từ bài kiến thức/hướng dẫn sang bài đánh giá chuyên sâu và trang đặt mua sản phẩm HTD chính hãng.
                Chỉ liên kết đến URL trả mã HTTP 200 và cần được biên tập viên kiểm tra ngữ cảnh trước khi chèn vào bài.
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

# Row 2 — Summary KPI Section (Level 3 Section Container)
with st.container(border=True):
    render_section_title(
        "Chỉ Số Mạng Lưới Liên Kết & Trang Mồ Côi",
        "Thống kê phân bổ liên kết theo cụm chủ đề và cảnh báo trang thiếu liên kết trỏ về",
        badge="CLUSTER GRAPH",
        badge_type="live",
        icon="📊",
    )
    k1, k2, k3, k4 = st.columns(4)
    with k1:
        render_kpi_card_v2("Tổng Gợi Ý Liên Kết", f"{total_links}", "links", badge="Cluster", footer_text="Gợi ý ngữ cảnh phù hợp", color="indigo", icon="🔗")
    with k2:
        render_kpi_card_v2("Cụm Android Box", f"{android_box_links}", "liên kết", badge="Chủ lực", trend="up", footer_text="Trọng tâm kinh doanh", color="blue", icon="📦")
    with k3:
        render_kpi_card_v2("Cụm Phụ Kiện Khác", f"{other_links}", "liên kết", badge="Hỗ trợ", trend="neutral", footer_text="Camera, TPMS, VinFast", color="teal", icon="🚗")
    with k4:
        render_kpi_card_v2(
            "Trang Mồ Côi (Orphans)",
            f"{orphan_cnt}",
            "URLs",
            badge="Cảnh báo",
            trend="down" if orphan_cnt > 0 else "neutral",
            footer_text="Có trong sitemap, 0 link trỏ về",
            color="rose",
            icon="⚠️",
        )

# Row 3 — Cluster Links Suggestions Table (Level 3 Section Container)
with st.container(border=True):
    render_section_title(
        "Danh Sách Gợi Ý Liên Kết Nội Bộ Hợp Lệ",
        "Lọc theo cụm sản phẩm và xem ngữ cảnh văn bản gợi ý",
        badge="SUGGESTIONS",
        badge_type="snapshot",
        icon="🔗",
    )

    st.markdown('<div class="htd-toolbar-panel">', unsafe_allow_html=True)
    c_btn, c_flt = st.columns([1.5, 3.5])
    with c_btn:
        if st.button("🔄 Tạo Lại Gợi Ý Internal Links", use_container_width=True):
            with st.spinner("Đang phân tích cấu trúc cụm và sinh gợi ý liên kết..."):
                svc = InternalLinkService(db_manager)
                res = svc.generate_cluster_link_suggestions(limit=150)
                st.success(f"Đã tạo thành công {res['suggestions_created']} gợi ý liên kết nội bộ theo cụm!")
    with c_flt:
        cluster_filter = st.multiselect(
            "Lọc theo cụm chủ đề (Cluster):",
            options=["Android Box", "Camera", "TPMS", "VinFast"],
            default=["Android Box", "Camera", "TPMS", "VinFast"],
            key="il_cluster_filter",
        )
    st.markdown('</div>', unsafe_allow_html=True)

    links = db_manager.fetch_all(
        """
        SELECT id, cluster, source_url, target_url, target_type, suggested_anchor,
               relevance_reason, context_snippet, target_http_status, status
        FROM internal_link_suggestions
        ORDER BY id ASC
        """
    )
    df_links = pd.DataFrame(links)

    if not df_links.empty:
        df_filtered = df_links[df_links["cluster"].isin(cluster_filter)]
        display_df = df_filtered.rename(
            columns={
                "id": "ID",
                "cluster": "Cụm Chủ Đề",
                "source_url": "Trang Nguồn (Đặt Link)",
                "target_url": "Trang Đích (Nhận Link)",
                "target_type": "Loại Trang Đích",
                "suggested_anchor": "Anchor Text Gợi Ý",
                "relevance_reason": "Lý Do Liên Quan",
                "context_snippet": "Đoạn Văn Cảnh Gợi Ý",
                "target_http_status": "Mã HTTP Đích",
                "status": "Trạng Thái",
            }
        )
        st.dataframe(
            display_df,
            use_container_width=True,
            column_config={
                "Trang Nguồn (Đặt Link)": st.column_config.LinkColumn("Trang Nguồn"),
                "Trang Đích (Nhận Link)": st.column_config.LinkColumn("Trang Đích"),
            },
        )
        c_dl, _ = st.columns([3, 7])
        with c_dl:
            st.download_button(
                "📥 Xuất CSV Gợi Ý Internal Links",
                data=df_filtered.to_csv(index=False).encode("utf-8-sig"),
                file_name="htd_internal_link_suggestions.csv",
                mime="text/csv",
            )
    else:
        render_empty_state_v2("Chưa có gợi ý liên kết nào", "Bấm nút 'Tạo Lại Gợi Ý Internal Links' ở trên để phân tích.", "🔗")

# Row 4 — Orphan Pages Warning Table (Level 3 Section Container)
with st.container(border=True):
    render_section_title(
        "Trang Có Nguy Cơ Mồ Côi (Orphan URLs)",
        "Các trang tồn tại trong Sitemap XML nhưng không có liên kết nội bộ nào trỏ về trong cơ sở dữ liệu quét",
        badge="ORPHANS ALERT",
        badge_type="error",
        icon="⚠️",
    )
    orphans = db_manager.fetch_all(
        """
        SELECT url, title, image_count, internal_links_in, in_sitemap
        FROM crawled_pages
        WHERE internal_links_in = 0 AND in_sitemap = 1
        LIMIT 50
        """
    )
    if orphans:
        df_orphans = pd.DataFrame(orphans).rename(
            columns={
                "url": "URL Bị Mồ Côi",
                "title": "Tiêu Đề Trang",
                "image_count": "Số Ảnh",
                "internal_links_in": "Số Link Trỏ Đến",
                "in_sitemap": "Có Trong Sitemap",
            }
        )
        st.dataframe(
            df_orphans,
            use_container_width=True,
            column_config={
                "URL Bị Mồ Côi": st.column_config.LinkColumn("URL"),
            },
        )
    else:
        st.success("✅ Không phát hiện trang mồ côi nào trong dữ liệu quét hiện tại.")
