"""05. Content Master & Kiểm soát Ăn thịt Từ khóa (Cannibalization Matrix).
Multi-layer keyword-to-URL matching, entity disambiguation (Android Box vs Android Auto), and MASTER PRODUCT fact catalog.
"""
import pandas as pd
import streamlit as st

from core.db import db_manager
from services.content_matcher import ContentMatcherService
from ui.theme import inject_theme
from ui.sidebar import render_sidebar
from ui.components import (
    render_kpi_card_v2,
    render_empty_state_v2,
)
from ui.surfaces import render_hero_command_panel, render_section_title

st.set_page_config(
    page_title="05. Content Master | HTD Command Center",
    page_icon="📚",
    layout="wide",
)

inject_theme()
db_manager.init_db()

# Enterprise Sidebar
render_sidebar(current_page="master")

# Fetch Aggregated Stats
matches = db_manager.fetch_all(
    "SELECT recommended_action, COUNT(*) AS cnt FROM keyword_url_matches GROUP BY recommended_action"
)
action_counts = {r["recommended_action"]: r["cnt"] for r in matches}
total_master = (db_manager.fetch_one("SELECT COUNT(*) AS c FROM content_master") or {}).get("c", 117)

# Row 1 — Hero Command Panel (Level 3 Elevated Surface)
with st.container(border=True):
    render_hero_command_panel(page_title="Content Master", section_name="CONTENT")
    st.title("Ma Trận 117 Đề Tài & Chống Trùng Lặp (Cannibalization)")
    st.caption(
        "Đối chiếu đa tầng giữa 117 từ khóa Content Master và 182 URL Sitemap thực tế của htd.net.vn. "
        "Phân biệt rõ thực thể Android Box vs Android Auto để ngăn chặn việc tạo bài trùng lặp."
    )

    # Clarification Banner inside Hero
    st.markdown(
        """
        <div class="htd-banner-v2 htd-banner-info" style="margin-top: 0.75rem;">
            <span>📚</span>
            <div>
                <b>Quy chuẩn đối chiếu thực tế:</b> Dù trong file kế hoạch ghi <i>Chưa viết</i>, hệ thống luôn đối chiếu với 182 URL sitemap thực tế.
                Nếu website đã có 1 bài cùng Search Intent → chỉ định <code>UPDATE</code>; nếu có từ 2 URL cạnh tranh thứ hạng → chỉ định <code>MERGE_REVIEW</code>;
                chỉ khi hoàn toàn chưa có URL nào bao quát chủ đề này → mới cho phép viết <code>NEW</code>.
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

# Row 2 — Summary KPI Section (Level 3 Section Container)
with st.container(border=True):
    render_section_title(
        "Tổng Quan Kế Hoạch & Hành Động Đề Xuất",
        "Thống kê phân bổ hành động SEO UPDATE, MERGE_REVIEW và NEW",
        badge="CONTENT PLAN",
        badge_type="live",
        icon="📊",
    )
    k1, k2, k3, k4 = st.columns(4)
    with k1:
        render_kpi_card_v2("Tổng Đề Tài Kế Hoạch", f"{total_master}", "đề tài", badge="Master", footer_text="Content Plan gốc", color="blue", icon="📑")
    with k2:
        render_kpi_card_v2("Tối Ưu Bài Cũ (UPDATE)", f"{action_counts.get('UPDATE', 0)}", "URLs", badge="Đã có URL", trend="up", footer_text="Tận dụng URL hiện hữu", color="teal", icon="🔄")
    with k3:
        render_kpi_card_v2("Nguy Cơ Trùng Lặp (MERGE)", f"{action_counts.get('MERGE_REVIEW', 0)}", "cụm", badge="Cảnh báo", trend="down" if action_counts.get('MERGE_REVIEW', 0) > 0 else "neutral", footer_text="Cần gộp/chuyển hướng", color="amber", icon="🔀")
    with k4:
        render_kpi_card_v2("Bài Mới An Toàn (NEW)", f"{action_counts.get('NEW', 0)}", "đề tài", badge="An toàn", trend="up", footer_text="Không trùng URL sitemap", color="green", icon="✨")

# Row 3 — Filter Toolbar & Content Master Table (Level 3 Section Container)
with st.container(border=True):
    render_section_title(
        "Ma Trận Phân Loại Kế Hoạch Nội Dung",
        "Lọc theo chuyên mục WordPress, hành động SEO và cụm sản phẩm",
        badge="117 TOPICS",
        badge_type="snapshot",
        icon="📑",
    )
    
    st.markdown('<div class="htd-toolbar-panel">', unsafe_allow_html=True)
    c1, c2, c3, c4 = st.columns([2, 2, 2, 3])
    with c1:
        cat_sel = st.multiselect(
            "Chuyên mục WordPress:",
            options=["HƯỚNG DẪN", "NHẬT KÝ LẮP ĐẶT", "Ô TÔ MỚI", "SỰ KIỆN"],
            default=["HƯỚNG DẪN", "NHẬT KÝ LẮP ĐẶT", "Ô TÔ MỚI", "SỰ KIỆN"],
            key="cm_filter_cat",
        )
    with c2:
        act_sel = st.multiselect(
            "Hành động đề xuất (Action):",
            options=["UPDATE", "MERGE_REVIEW", "NEW", "HOLD", "TECH_FIX"],
            default=["UPDATE", "MERGE_REVIEW", "NEW", "HOLD", "TECH_FIX"],
            key="cm_filter_act",
        )
    with c3:
        clus_sel = st.multiselect(
            "SEO Cluster:",
            options=["Android Box", "Android Auto", "VinFast", "Camera", "TPMS", "Ô tô mới", "Sự kiện HTD"],
            default=["Android Box", "Android Auto", "VinFast", "Camera", "TPMS", "Ô tô mới", "Sự kiện HTD"],
            key="cm_filter_clus",
        )
    with c4:
        kw_search = st.text_input("🔍 Tìm kiếm từ khóa hoặc URL:", value="", placeholder="Nhập từ khóa...")
    st.markdown('</div>', unsafe_allow_html=True)

    query = """
        SELECT
            m.stt,
            m.wp_category,
            m.seo_cluster,
            m.primary_keyword,
            m.search_intent,
            m.priority,
            m.excel_status,
            km.recommended_action,
            km.primary_matched_url,
            km.candidate_urls_json,
            km.confidence,
            km.match_layer,
            km.evidence_reason
        FROM content_master m
        LEFT JOIN keyword_url_matches km ON m.stt = km.stt
        ORDER BY m.stt ASC
    """
    rows = db_manager.fetch_all(query)
    df = pd.DataFrame(rows)

    if not df.empty:
        df_filtered = df[
            df["wp_category"].isin(cat_sel)
            & df["recommended_action"].isin(act_sel)
            & df["seo_cluster"].isin(clus_sel)
        ]
        if kw_search:
            df_filtered = df_filtered[
                df_filtered["primary_keyword"].str.contains(kw_search, case=False, na=False)
                | df_filtered["primary_matched_url"].fillna("").str.contains(kw_search, case=False, na=False)
            ]

        display_df = df_filtered.rename(
            columns={
                "stt": "STT",
                "wp_category": "Chuyên Mục",
                "seo_cluster": "Cụm SEO",
                "primary_keyword": "Từ Khóa Chính",
                "search_intent": "Ý Định Tìm Kiếm",
                "priority": "Ưu Tiên",
                "excel_status": "Trạng Thái Gốc",
                "recommended_action": "Hành Động Đề Xuất",
                "primary_matched_url": "URL Trùng Khớp Chính",
                "confidence": "Độ Tin Cậy",
                "match_layer": "Tầng Đối Chiếu",
                "evidence_reason": "Căn Cứ Bằng Chứng",
            }
        )

        st.dataframe(
            display_df,
            use_container_width=True,
            column_config={
                "URL Trùng Khớp Chính": st.column_config.LinkColumn("URL Trùng Khớp"),
            },
        )

        c_dl, _ = st.columns([3, 7])
        with c_dl:
            st.download_button(
                "📥 Xuất CSV Bảng Content Master",
                data=df_filtered.to_csv(index=False).encode("utf-8-sig"),
                file_name="htd_content_master_matched.csv",
                mime="text/csv",
            )
    else:
        render_empty_state_v2("Chưa có đề tài nào", "Nạp lại dữ liệu Content Master tại mục Connections.", "📚")

# Row 4 — MASTER PRODUCT Catalog (Level 3 Section Container)
with st.container(border=True):
    render_section_title(
        "Hồ Sơ Kỹ Thuật 29 Sản Phẩm MASTER PRODUCT",
        "Thông số phần cứng, CPU, RAM/ROM, tính năng và tọa độ ô nguồn Excel phục vụ QA AI Writer",
        badge="FACT CATALOG",
        badge_type="live",
        icon="🔍",
    )
    prod_rows = db_manager.fetch_all(
        """
        SELECT product_code, product_group, cpu, ram_rom, ch_play_sim_4g, independent_gps,
               hdmi_out, camera_adas, vehicle_connection, warranty, promotion_gift, product_url, source_sheet
        FROM products
        ORDER BY id ASC
        """
    )
    if prod_rows:
        df_prod = pd.DataFrame(prod_rows).rename(
            columns={
                "product_code": "Mã Sản Phẩm",
                "product_group": "Nhóm",
                "cpu": "Vi Xử Lý (CPU)",
                "ram_rom": "RAM / ROM",
                "ch_play_sim_4g": "CH Play & SIM 4G",
                "independent_gps": "GPS Độc Lập",
                "hdmi_out": "Cổng HDMI Out",
                "camera_adas": "Camera ADAS",
                "vehicle_connection": "Kết Nối Xe",
                "warranty": "Bảo Hành",
                "promotion_gift": "Quà Tặng Kèm",
                "product_url": "Link Sản Phẩm",
                "source_sheet": "Sheet Nguồn",
            }
        )
        st.dataframe(
            df_prod,
            use_container_width=True,
            column_config={
                "Link Sản Phẩm": st.column_config.LinkColumn("Link Sản Phẩm"),
            },
        )
