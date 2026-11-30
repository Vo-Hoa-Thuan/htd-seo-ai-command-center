"""Custom Enterprise Left Sidebar for HTD SEO AI Command Center.
Colorful Premium SaaS styling with distinct module section colors, vibrant icons, and clear status indicators.
"""
import textwrap
import streamlit as st
from core.config import settings
from core.db import db_manager
from ui.theme import is_dark_mode


def render_sidebar(current_page: str = "", *, show_runtime: bool = True) -> None:
    """Renders the 240-260px structured enterprise sidebar with rich group accents."""
    
    if show_runtime:
        from core.automation_runtime import RuntimeStore
        health=RuntimeStore(db_manager).worker_health()
        st.sidebar.caption('Worker: '+health['status']+' · intent: '+health['intent'])
    # Header Branding
    header_html = textwrap.dedent(f"""
<div class="htd-sidebar-header">
<div class="htd-brand-logo">🚗</div>
<div class="htd-brand-text">
<span class="htd-brand-name">HTD SEO AI</span>
<span class="htd-brand-sub">Command Center</span>
</div>
</div>
<div style="font-size: 0.8125rem; color: #334155; margin-bottom: 0.55rem; padding: 0 0.25rem; font-weight: 600;">
Quản trị: <a href="{settings.target_website_url}" target="_blank" style="color: #2563EB; text-decoration: underline; font-weight: 700;">{settings.target_website_url.replace('https://', '')}</a>
</div>
""").strip()
    st.sidebar.markdown(header_html, unsafe_allow_html=True)

    # Helper to render page link safely
    def _nav_link(page_path: str, label: str, icon: str, page_id: str):
        if hasattr(st.sidebar, "page_link"):
            try:
                st.sidebar.page_link(page_path, label=label, icon=icon)
                return
            except Exception:
                pass
        # Fallback to HTML link
        active_cls = "active" if current_page == page_id else ""
        link_html = f'<a href="{page_path}" class="htd-nav-item {active_cls}"><span class="htd-nav-icon">{icon}</span><span>{label}</span></a>'
        st.sidebar.markdown(link_html, unsafe_allow_html=True)

    # 0. AUTOMATION Group (Amber + Violet)
    st.sidebar.markdown('<div class="htd-sidebar-group-label grp-system" style="color: #D97706;"><span class="htd-grp-dot" style="background: #D97706;"></span>AUTOMATION</div>', unsafe_allow_html=True)
    _nav_link("pages/00_Automation_Center.py", "Automation Center", "⚡", "automation")
    _nav_link("pages/01_SEO_Agent.py", "SEO Agent", "🤖", "agent")

    # 1. OVERVIEW Group (Blue + Cyan)
    st.sidebar.markdown('<div class="htd-sidebar-group-label grp-overview"><span class="htd-grp-dot"></span>OVERVIEW</div>', unsafe_allow_html=True)
    _nav_link("app.py", "Dashboard", "📊", "dashboard")
    _nav_link("pages/04_Keyword_Opportunities.py", "Cơ hội SEO", "🎯", "opportunities")
    _nav_link("pages/13_SEO_Growth_Center.py", "SEO Growth Center", "🌱", "category-growth")
    _nav_link("pages/14_Backlink_Discovery.py", "Backlink Discovery", "🔎", "backlink-discovery")
    _nav_link("pages/09_60_Day_Plan.py", "Kế hoạch 60 ngày", "🗓️", "plan")

    # 2. CONTENT Group (Violet + Indigo)
    st.sidebar.markdown('<div class="htd-sidebar-group-label grp-content"><span class="htd-grp-dot"></span>CONTENT</div>', unsafe_allow_html=True)
    _nav_link("pages/05_Content_Master.py", "Content Master", "📚", "master")
    _nav_link("pages/06_AI_Writer.py", "AI SEO Writer", "✍️", "writer")
    _nav_link("pages/12_QA_Center.py", "15-Layer QA Center", "🛡️", "qa")
    _nav_link("pages/07_Internal_Links.py", "Internal Links", "🔗", "links")
    _nav_link("pages/08_WordPress_Drafts.py", "Duyệt & xuất bài" if settings.manual_review_only else "WordPress Drafts", "📝", "drafts")

    # 3. ANALYTICS Group (Teal + Emerald)
    st.sidebar.markdown('<div class="htd-sidebar-group-label grp-analytics"><span class="htd-grp-dot"></span>ANALYTICS</div>', unsafe_allow_html=True)
    _nav_link("pages/03_Web_Audit.py", "Kiểm toán Web Audit", "🕷️", "audit")
    _nav_link("pages/10_Reports.py", "Báo cáo hiệu suất", "📈", "reports")

    # 4. SYSTEM Group (Amber + Slate)
    st.sidebar.markdown('<div class="htd-sidebar-group-label grp-system"><span class="htd-grp-dot"></span>SYSTEM</div>', unsafe_allow_html=True)
    _nav_link("pages/02_Connections.py", "Kết nối API", "🔌", "connections")
    _nav_link("pages/11_Settings.py", "Cài đặt hệ thống", "⚙️", "settings")

    if not show_runtime:
        return

    # Footer Connection Statuses
    st.sidebar.markdown("<div style='margin-top: 0.5rem;'></div>", unsafe_allow_html=True)
    
    # Query database for exact provenance labels
    from html import escape
    from services.operation_status import source_status
    gsc = source_status(db_manager, "GSC")
    ga4 = source_status(db_manager, "GA4")
    gsc_label = escape(gsc["label"])
    ga4_label = escape(ga4["label"])
    wp_label = "TỰ ĐĂNG THỦ CÔNG" if settings.manual_review_only else "DRAFT-ONLY"
    
    footer_html = textwrap.dedent(f"""
<div class="htd-sidebar-footer">
<div style="font-weight: 800; font-size: 0.75rem; margin-bottom: 0.45rem; color: #0F172A; text-transform: uppercase; letter-spacing: 0.06em;">TRẠNG THÁI KẾT NỐI</div>
<div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 0.35rem;">
<span style="font-size: 0.8125rem; font-weight: 600; color: #334155;">GSC Search:</span>
<span class="htd-badge {'htd-badge-live' if gsc_label == 'LIVE' else ('htd-badge-demo' if gsc_label == 'DEMO' else 'htd-badge-not-connected')}">{gsc_label}</span>
</div>
<div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 0.35rem;">
<span style="font-size: 0.8125rem; font-weight: 600; color: #334155;">GA4 Analytics:</span>
<span class="htd-badge htd-badge-not-connected">{ga4_label}</span>
</div>
<div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 0.45rem;">
<span style="font-size: 0.8125rem; font-weight: 600; color: #334155;">WordPress:</span>
<span class="htd-badge htd-badge-not-connected">{wp_label}</span>
</div>
<div style="display: flex; justify-content: space-between; align-items: center; border-top: 1.5px solid #D9E2EC; padding-top: 0.45rem; font-size: 0.8125rem; font-weight: 600; color: #334155;">
<span>Phiên bản:</span>
<b style="color: #2563EB;">v4.3 Colorful SaaS</b>
</div>
</div>
""").strip()
    st.sidebar.markdown(footer_html, unsafe_allow_html=True)
    for name, evidence in (("GSC", gsc), ("GA4", ga4)):
        if evidence["through_date"]:
            st.sidebar.caption(name + " đến " + evidence["through_date"] + (" · cần đồng bộ" if evidence["stale"] else ""))

    # Theme toggle in utility box
    st.sidebar.markdown('<div class="htd-sidebar-util">', unsafe_allow_html=True)
    col_t1, col_t2 = st.sidebar.columns([3, 1])
    with col_t1:
        dark_toggle = st.checkbox("Chế độ Dark Mode", value=is_dark_mode(), key="htd_sidebar_theme_toggle")
        if dark_toggle != is_dark_mode():
            st.session_state["htd_dark_mode"] = dark_toggle
            st.rerun()
    st.sidebar.markdown('</div>', unsafe_allow_html=True)
