"""Custom Enterprise Topbar for HTD SEO AI Command Center.
Features breadcrumbs with module color badges, managed website domain, rolling date selector,
strict data provenance badge, last sync timestamp, and prominent gradient CTA button.
"""
from datetime import datetime
from typing import Optional
import html
import textwrap
import streamlit as st

from core.config import settings
from core.db import db_manager


def render_topbar(
    page_title: str,
    section_name: str = "OVERVIEW",
    show_date_selector: bool = False,
    data_label_override: Optional[str] = None,
) -> int:
    """Renders the executive topbar. Returns selected window days if show_date_selector is True."""
    
    # Check data provenance dynamically from DB
    if data_label_override:
        current_data_label = data_label_override
    else:
        sample_q = db_manager.fetch_one("SELECT data_label FROM gsc_queries LIMIT 1") or {}
        current_data_label = sample_q.get("data_label") or "SNAPSHOT"
        from services.incremental_sync import active_gsc_label
        current_data_label = active_gsc_label(db_manager) or current_data_label

    badge_class = {
        "LIVE": "htd-badge-live",
        "DEMO": "htd-badge-demo",
        "SNAPSHOT": "htd-badge-snapshot",
        "NOT CONNECTED": "htd-badge-not-connected",
        "ERROR": "htd-badge-error",
    }.get(current_data_label, "htd-badge-snapshot")

    badge_text = {
        "LIVE": "Dữ liệu LIVE",
        "DEMO": "Mô phỏng (DEMO)",
        "SNAPSHOT": "Snapshot Nhập Sẵn",
        "NOT CONNECTED": "Chưa kết nối",
        "ERROR": "Lỗi kết nối",
    }.get(current_data_label, current_data_label)

    last_sync = datetime.now().strftime("%H:%M • %d/%m/%Y")
    
    # Module style tag
    sec_key = section_name.upper()
    module_class = {
        "OVERVIEW": "htd-module-overview",
        "CONTENT": "htd-module-content",
        "ANALYTICS": "htd-module-analytics",
        "SYSTEM": "htd-module-system",
    }.get(sec_key, "htd-module-overview")
    
    # Layout with columns for clean alignment
    col_left, col_right = st.columns([6.2, 3.8])
    
    with col_left:
        topbar_html = textwrap.dedent(f"""
<div style="display: flex; flex-direction: column; gap: 0.2rem; padding: 0.1rem 0;">
<div class="htd-breadcrumb">
<span style="color: #64748B; font-weight: 700;">HTD SEO AI</span>
<span class="htd-breadcrumb-sep">/</span>
<span class="htd-breadcrumb-module-tag {module_class}">{html.escape(section_name)}</span>
<span class="htd-breadcrumb-sep">/</span>
<span style="color: #2563EB; font-weight: 800;">{html.escape(page_title)}</span>
</div>
<div style="display: flex; align-items: center; gap: 0.75rem; margin-top: 0.25rem;">
<span style="font-size: 0.85rem; font-weight: 700; color: #334155;">
Tên miền: <b style="color: #0F172A;">{settings.target_website_url.replace('https://', '')}</b>
</span>
<span class="htd-badge {badge_class}">{badge_text}</span>
<span style="font-size: 0.8125rem; font-weight: 600; color: #64748B;">Đồng bộ: {last_sync}</span>
</div>
</div>
""").strip()
        st.markdown(topbar_html, unsafe_allow_html=True)
        
    selected_window = 28
    with col_right:
        c_win, c_act = st.columns([1, 1.25])
        with c_win:
            if show_date_selector:
                selected_window = st.selectbox(
                    "Chu kỳ:",
                    options=[28, 7, 90],
                    format_func=lambda d: f"{d} ngày",
                    label_visibility="collapsed",
                    key="topbar_date_select",
                )
        with c_act:
            if hasattr(st, "page_link"):
                try:
                    st.page_link("pages/06_AI_Writer.py", label="+ Tạo bài SEO", icon="✍️")
                except Exception:
                    st.markdown(
                        '<a href="pages/06_AI_Writer.py" class="htd-topbar-btn">✍️ + Tạo bài SEO</a>',
                        unsafe_allow_html=True,
                    )
            else:
                st.markdown(
                    '<a href="pages/06_AI_Writer.py" class="htd-topbar-btn">✍️ + Tạo bài SEO</a>',
                    unsafe_allow_html=True,
                )

    return selected_window
