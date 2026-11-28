"""04. Từ khóa & Cơ hội SEO (Keyword Opportunities & GSC/GA4 Intelligence).
Rank tracking intelligence, transparent Opportunity Scoring (0-100), and striking distance analytics.
"""
import pandas as pd
import streamlit as st

from core.db import db_manager
from ui.theme import inject_theme
from ui.sidebar import render_sidebar
from ui.topbar import render_topbar
from ui.components import (
    render_kpi_card_v2,
    render_section_header,
    render_empty_state_v2,
)

st.set_page_config(
    page_title="04. Cơ hội Từ khóa | HTD Command Center",
    page_icon="🎯",
    layout="wide",
)

inject_theme()
db_manager.init_db()

from ui.surfaces import render_hero_command_panel, render_section_title

# Enterprise Sidebar
render_sidebar(current_page="opportunities")

# Row 1 — Hero Command Panel (Level 3 Header Surface)
with st.container(border=True):
    render_hero_command_panel(page_title="Cơ hội Từ khóa", section_name="OVERVIEW")
    st.title("Phân Tích Cơ Hội Từ Khóa & Điểm Tiềm Năng")
    st.caption(
        "Xếp hạng ưu tiên tăng trưởng thứ hạng dựa trên 7 thành phần trọng số minh bạch: "
        "Vị trí, Lượt hiển thị, Tính thương mại, Trùng lặp, Kỹ thuật, Nỗ lực và Mức tin cậy"
    )

# Opportunity Summary KPIs
opps_all = db_manager.fetch_all(
    """
    SELECT
        stt, target_keyword, recommended_action, priority_tier, cluster,
        position_bucket, opportunity_score, expected_impact, confidence_level,
        effort_estimate, data_source_label, target_url, explanation
    FROM opportunities
    ORDER BY opportunity_score DESC, stt ASC
    """
)
df_all = pd.DataFrame(opps_all)

total_kw = len(df_all)
avg_score = round(df_all["opportunity_score"].mean(), 1) if not df_all.empty else 0.0
p0_count = len(df_all[df_all["priority_tier"] == "P0"]) if not df_all.empty else 0
striking_dist = len(df_all[df_all["position_bucket"].isin(["4-10", "11-20"])]) if not df_all.empty else 0

# Row 2 — Summary Section Container (Level 3 Surface)
with st.container(border=True):
    render_section_title("Tổng Quan Cơ Hội & Trọng Số Ưu Tiên", "Phân tích 117 từ khóa chuẩn SEO và phát hiện cơ hội bứt phá Top", icon="🎯")
    k1, k2, k3, k4 = st.columns(4)
    with k1:
        render_kpi_card_v2("Tổng Từ Khóa Cơ Hội", f"{total_kw}", "từ khóa", badge="Snapshot", footer_text="Cơ sở dữ liệu HTD", color="cyan", icon="🎯")
    with k2:
        render_kpi_card_v2("Điểm Tiềm Năng TB", f"{avg_score}", "/100", badge="Score", trend="up" if avg_score > 60 else "neutral", footer_text="Trung bình toàn bộ", color="indigo", icon="⚡")
    with k3:
        render_kpi_card_v2("Ưu Tiên Cao Nhất (P0)", f"{p0_count}", "tác vụ", badge="P0 Tier", trend="up", footer_text="Cần xử lý trong Sprint", color="rose", icon="🔥")
    with k4:
        render_kpi_card_v2("Sát Top (Vị trí 4–20)", f"{striking_dist}", "từ khóa", badge="Striking", trend="up", footer_text="Tiềm năng bứt phá Top 3", color="orange", icon="🚀")

    # Transparent Methodology Banner (Cyan Tint)
    st.markdown(
        """
        <div class="htd-banner-v2 htd-banner-cyan" style="margin-top: 1rem; margin-bottom: 0.25rem;">
            <span style="font-size: 1.2rem;">🎯</span>
            <div>
                <b style="color: #0E7490;">Công thức chấm điểm Opportunity Score (0–100):</b> Phản ánh thứ tự ưu tiên hành động nội bộ của HTD Việt Nam.
                Gồm 7 tiêu chí: <i>Position Bucket (0–25)</i> + <i>Impressions (0–20)</i> + <i>Tính thương mại (0–20)</i> +
                <i>Trùng lặp/Content Gap (0–15)</i> + <i>Lỗi kỹ thuật (0–10)</i> + <i>Ước lượng công sức (0–5)</i> + <i>Mức tin cậy (0–5)</i>.
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

# Row 3 — Filters Toolbar & Opportunities Table (Level 3 Section Container)
with st.container(border=True):
    render_section_title("Bảng Xếp Hạng Cơ Hội Tăng Trưởng SEO", "Lọc theo hành động đề xuất, cấp độ ưu tiên và vị trí Google", icon="📊")
    
    st.markdown('<div class="htd-toolbar-panel">', unsafe_allow_html=True)
    c1, c2, c3, c4 = st.columns([2, 2, 2, 3])
    with c1:
        action_filter = st.multiselect(
            "Hành động đề xuất:",
            options=["UPDATE", "MERGE_REVIEW", "NEW", "TECH_FIX", "HOLD"],
            default=["UPDATE", "MERGE_REVIEW", "NEW", "TECH_FIX"],
            key="opp_filter_action",
        )
    with c2:
        prio_filter = st.multiselect(
            "Cấp độ ưu tiên:",
            options=["P0", "P1", "P2"],
            default=["P0", "P1", "P2"],
            key="opp_filter_prio",
        )
    with c3:
        bucket_filter = st.multiselect(
            "Nhóm thứ hạng:",
            options=["1-3", "4-10", "11-20", "21-30", "NO_GSC_DATA"],
            default=["1-3", "4-10", "11-20", "21-30", "NO_GSC_DATA"],
            key="opp_filter_bucket",
        )
    with c4:
        search_query = st.text_input("🔍 Tìm theo từ khóa / URL:", "", placeholder="Ví dụ: android box, camera 360...")
    st.markdown('</div>', unsafe_allow_html=True)

    if not df_all.empty:
        df_filtered = df_all[
            df_all["recommended_action"].isin(action_filter)
            & df_all["priority_tier"].isin(prio_filter)
            & df_all["position_bucket"].isin(bucket_filter)
        ]
        if search_query:
            q_lower = search_query.strip().lower()
            df_filtered = df_filtered[
                df_filtered["target_keyword"].str.lower().str.contains(q_lower, na=False)
                | df_filtered["target_url"].str.lower().str.contains(q_lower, na=False)
            ]

        # Friendly Display Columns
        display_df = df_filtered.rename(
            columns={
                "stt": "STT",
                "target_keyword": "Từ Khóa Mục Tiêu",
                "recommended_action": "Hành Động",
                "priority_tier": "Ưu Tiên",
                "opportunity_score": "Điểm Tiềm Năng (0-100)",
                "position_bucket": "Nhóm Vị Trí",
                "cluster": "Cụm Sản Phẩm",
                "expected_impact": "Tác Động Kỳ Vọng",
                "confidence_level": "Độ Tin Cậy",
                "target_url": "URL Đích",
                "explanation": "Lý Do & Giải Thích",
            }
        )

        st.dataframe(
            display_df,
            use_container_width=True,
            column_config={
                "Điểm Tiềm Năng (0-100)": st.column_config.ProgressColumn(
                    "Điểm Tiềm Năng",
                    help="Điểm ưu tiên tính toán từ 0 đến 100",
                    format="%d",
                    min_value=0,
                    max_value=100,
                ),
                "URL Đích": st.column_config.LinkColumn("URL Đích"),
            },
        )

        col_dl, col_action = st.columns([3, 7])
        with col_dl:
            st.download_button(
                "📥 Xuất CSV Bảng Cơ Hội SEO",
                data=df_filtered.to_csv(index=False).encode("utf-8-sig"),
                file_name="htd_seo_opportunities.csv",
                mime="text/csv",
            )
    else:
        render_empty_state_v2("Chưa có cơ hội nào", "Hãy chạy nạp lại dữ liệu gốc hoặc khởi tạo chấm điểm cơ hội.", "🎯")

# Row 4 — Deep-dive GSC Queries (Level 3 Section Container)
with st.container(border=True):
    render_section_title(
        "Truy Vấn Google Search Console Sát Top (Striking Distance)",
        "Các từ khóa vị trí 4–10 và 11–20 có lượng hiển thị cao nhất cần tối ưu trước",
        badge="STRIKING DISTANCE",
        badge_type="snapshot",
        icon="🔍",
    )

    gsc_rows = db_manager.fetch_all(
        """
        SELECT query, page_url, clicks, impressions, ctr, average_position, position_bucket, data_label
        FROM gsc_queries
        WHERE position_bucket IN ('4-10', '11-20')
        ORDER BY impressions DESC
        LIMIT 100
        """
    )
    if gsc_rows:
        df_gsc = pd.DataFrame(gsc_rows).rename(
            columns={
                "query": "Từ Khóa Truy Vấn",
                "page_url": "Trang Đích",
                "clicks": "Số Clicks",
                "impressions": "Lượt Hiển Thị",
                "ctr": "Tỷ Lệ CTR (%)",
                "average_position": "Vị Trí TB",
                "position_bucket": "Nhóm Vị Trí",
                "data_label": "Nguồn Dữ Liệu",
            }
        )
        st.dataframe(df_gsc, use_container_width=True)
    else:
        render_empty_state_v2(
            "Chưa Có Dữ Liệu GSC Sát Top",
            "Dữ liệu sẽ xuất hiện khi kết nối Google Search Console thực tế hoặc nạp snapshot tại mục Connections.",
            "🔍",
        )

