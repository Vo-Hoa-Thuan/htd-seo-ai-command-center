"""Layered Surface Components and Section Wrappers for HTD SEO AI Command Center.
Implements the 4-Level Surface Architecture to reduce white space, establish depth,
and provide structured containers for all major logical areas.
"""
from datetime import datetime
from typing import Optional, List, Dict, Any
import html
import textwrap
import streamlit as st

from core.config import settings
from core.db import db_manager


def render_hero_command_panel(
    page_title: str,
    section_name: str = "OVERVIEW",
    subtitle: Optional[str] = None,
    show_date_selector: bool = False,
    data_label_override: Optional[str] = None,
) -> int:
    """Renders the cohesive Level 3 Hero Command Panel at the top of pages.
    Includes breadcrumbs with module color badge, domain info, provenance tag,
    sync timestamp, page title, subtitle, date window selector, and primary CTA.
    """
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
    
    sec_key = section_name.upper()
    module_class = {
        "OVERVIEW": "htd-module-overview",
        "CONTENT": "htd-module-content",
        "ANALYTICS": "htd-module-analytics",
        "SYSTEM": "htd-module-system",
    }.get(sec_key, "htd-module-overview")

    col_meta, col_actions = st.columns([6.8, 3.2])
    with col_meta:
        hero_meta_html = textwrap.dedent(f"""
<div style="display: flex; flex-direction: column; gap: 0.35rem; padding-top: 0.35rem;">
<div class="htd-breadcrumb">
<span style="color: #64748B; font-weight: 700;">HTD SEO AI</span>
<span class="htd-breadcrumb-sep">/</span>
<span class="htd-breadcrumb-module-tag {module_class}">{html.escape(section_name)}</span>
<span class="htd-breadcrumb-sep">/</span>
<span style="color: #2563EB; font-weight: 800;">{html.escape(page_title)}</span>
</div>
<div style="display: flex; align-items: center; gap: 0.75rem; margin-top: 0.2rem;">
<span style="font-size: 0.8125rem; font-weight: 700; color: #334155;">
Tên miền: <b style="color: #0F172A;">{settings.target_website_url.replace('https://', '')}</b>
</span>
<span class="htd-badge {badge_class}">{badge_text}</span>
<span style="font-size: 0.8125rem; font-weight: 600; color: #64748B;">Đồng bộ: {last_sync}</span>
</div>
</div>
""").strip()
        st.markdown(hero_meta_html, unsafe_allow_html=True)
        
    selected_window = 28
    with col_actions:
        c_win, c_act = st.columns([1, 1.3])
        with c_win:
            if show_date_selector:
                selected_window = st.selectbox(
                    "Chu kỳ:",
                    options=[28, 7, 90],
                    format_func=lambda d: f"{d} ngày",
                    label_visibility="collapsed",
                    key="hero_date_select",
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


def render_section_title(
    title: str,
    subtitle: Optional[str] = None,
    badge: Optional[str] = None,
    badge_type: str = "snapshot",
    icon: Optional[str] = None,
) -> None:
    """Renders a styled header for section containers (Level 3)."""
    badge_html = f'<span class="htd-badge htd-badge-{badge_type}" style="margin-left: 0.5rem;">{html.escape(badge)}</span>' if badge else ""
    icon_html = f'<span style="margin-right: 0.45rem;">{icon}</span>' if icon else ""
    sub_html = f'<p style="font-size: 0.875rem; color: #475569; font-weight: 500; margin: 0.2rem 0 0.75rem 0; line-height: 1.5;">{html.escape(subtitle)}</p>' if subtitle else ""
    
    header_html = (
        f'<div style="margin-bottom: 0.85rem;">'
        f'<div style="display: flex; align-items: center;">'
        f'{icon_html}'
        f'<span style="font-size: 1.05rem; font-weight: 800; color: #0F172A; letter-spacing: -0.02em;">{html.escape(title)}</span>'
        f'{badge_html}'
        f'</div>'
        f'{sub_html}'
        f'</div>'
    )
    st.markdown(header_html, unsafe_allow_html=True)
