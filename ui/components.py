"""Reusable UI Components for HTD SEO AI Command Center.
Colorful Premium SaaS components: Multi-accent KPI Cards, Action Chips, QA Scorecards, and Step Wizards.
"""
from typing import Any, Dict, List, Optional
import html
import streamlit as st


def render_kpi_card_v2(
    title: str,
    value: Any,
    unit: str = "",
    change: Optional[str] = None,
    trend: str = "neutral",
    tooltip: Optional[str] = None,
    badge: Optional[str] = None,
    footer_text: Optional[str] = None,
    color: str = "blue",
    icon: Optional[str] = None,
) -> None:
    """Renders a single high-finish SaaS KPI Card with colorful top strip and icon badge."""
    trend_color = {
        "up": "color: #16A34A;",
        "down": "color: #DC2626;",
        "neutral": "color: #64748B;",
    }.get(trend, "color: #64748B;")

    color_cls = f"htd-kpi-{color.lower()}"
    icon_html = f'<span class="htd-kpi-icon-box">{icon}</span>' if icon else ""
    change_html = f'<span style="font-size: 0.8125rem; font-weight: 700; {trend_color}">{html.escape(change)}</span>' if change else ""
    
    badge_html = ""
    if badge:
        b_upper = badge.upper()
        if "P0" in b_upper:
            badge_html = f'<span class="htd-badge htd-chip-p0">{html.escape(badge)}</span>'
        elif "SCORE" in b_upper or "TB" in b_upper:
            badge_html = f'<span class="htd-badge htd-badge-snapshot">{html.escape(badge)}</span>'
        elif "DEMO" in b_upper:
            badge_html = f'<span class="htd-badge htd-badge-demo">{html.escape(badge)}</span>'
        elif "LIVE" in b_upper:
            badge_html = f'<span class="htd-badge htd-badge-live">{html.escape(badge)}</span>'
        else:
            badge_html = f'<span class="htd-badge htd-badge-snapshot">{html.escape(badge)}</span>'

    unit_html = f'<span class="htd-kpi-unit">{html.escape(unit)}</span>' if unit else ""
    footer_html = f'<div class="htd-kpi-footer"><span style="color: #64748B; font-weight: 600;">{html.escape(footer_text)}</span>{change_html}</div>' if (footer_text or change_html) else ""

    card_html = (
        f'<div class="htd-kpi-card-v2 {color_cls}" title="{html.escape(tooltip or title)}">'
        f'<div class="htd-kpi-header">'
        f'<div class="htd-kpi-header-left">'
        f'{icon_html}'
        f'<span class="htd-kpi-title">{html.escape(title)}</span>'
        f'</div>'
        f'{badge_html}'
        f'</div>'
        f'<div class="htd-kpi-value-row">'
        f'<span class="htd-kpi-big-num">{html.escape(str(value))}</span>'
        f'{unit_html}'
        f'</div>'
        f'{footer_html}'
        f'</div>'
    )
    st.markdown(card_html, unsafe_allow_html=True)


def render_surface_card(
    title: str,
    content_html: str,
    color: str = "blue",
    badge: Optional[str] = None,
    icon: Optional[str] = None,
    footer_text: Optional[str] = None,
) -> None:
    """Renders a reusable tinted SaaS surface card with contextual color and border."""
    color_cls = f"htd-kpi-{color.lower()}"
    icon_html = f'<span class="htd-kpi-icon-box">{icon}</span>' if icon else ""
    badge_html = f'<span class="htd-badge htd-badge-snapshot">{html.escape(badge)}</span>' if badge else ""
    footer_html = f'<div class="htd-kpi-footer"><span style="color: #64748B; font-weight: 600;">{html.escape(footer_text)}</span></div>' if footer_text else ""

    card_html = (
        f'<div class="htd-kpi-card-v2 {color_cls}">'
        f'<div class="htd-kpi-header">'
        f'<div class="htd-kpi-header-left">'
        f'{icon_html}'
        f'<span class="htd-kpi-title">{html.escape(title)}</span>'
        f'</div>'
        f'{badge_html}'
        f'</div>'
        f'<div style="font-size: 0.875rem; color: #1E293B; line-height: 1.6; margin: 0.35rem 0;">'
        f'{content_html}'
        f'</div>'
        f'{footer_html}'
        f'</div>'
    )
    st.markdown(card_html, unsafe_allow_html=True)



def render_section_header(title: str, subtitle: Optional[str] = None) -> None:
    """Renders a clean 18px section heading with 14px high-contrast subtitle."""
    sub_html = f'<p style="font-size: 0.875rem; color: #334155; font-weight: 500; margin: 0.2rem 0 0.65rem 0; line-height: 1.5;">{html.escape(subtitle)}</p>' if subtitle else ""
    header_html = (
        f'<div style="margin-top: 1.15rem; margin-bottom: 0.35rem;">'
        f'<h2 style="font-size: 1.125rem; font-weight: 800; color: #0F172A; margin: 0; letter-spacing: -0.02em;">{html.escape(title)}</h2>'
        f'{sub_html}'
        f'</div>'
    )
    st.markdown(header_html, unsafe_allow_html=True)


def render_empty_state_v2(
    title: str,
    description: str,
    icon: str = "🎯",
    action_label: Optional[str] = None,
    action_url: Optional[str] = None,
) -> None:
    """Renders a clear, actionable empty state with high contrast."""
    btn_html = ""
    if action_label and action_url:
        btn_html = f'<a href="{action_url}" style="display: inline-block; padding: 0.5rem 1.15rem; background: linear-gradient(135deg, #2563EB 0%, #1D4ED8 100%); color: #FFFFFF; text-decoration: none; border-radius: 8px; font-weight: 700; font-size: 0.875rem; box-shadow: 0 2px 8px rgba(37, 99, 235, 0.28);">{html.escape(action_label)}</a>'
        
    empty_html = (
        f'<div class="htd-empty-box">'
        f'<div class="htd-empty-icon">{icon}</div>'
        f'<div class="htd-empty-heading">{html.escape(title)}</div>'
        f'<div class="htd-empty-paragraph">{html.escape(description)}</div>'
        f'{btn_html}'
        f'</div>'
    )
    st.markdown(empty_html, unsafe_allow_html=True)


def render_action_chip(action: str) -> str:
    """Generates HTML tag for action types and priority tiers with colorful accents."""
    act = (action or "NEW").upper()
    badge_map = {
        "UPDATE": "htd-chip-update",
        "NEW": "htd-chip-new",
        "HOLD": "htd-chip-hold",
        "MERGE_REVIEW": "htd-chip-merge",
        "MERGE": "htd-chip-merge",
        "TECH_FIX": "htd-chip-tech",
        "P0": "htd-chip-p0",
        "P1": "htd-chip-p1",
        "P2": "htd-chip-p2",
    }
    cls = badge_map.get(act, "htd-badge-snapshot")
    return f'<span class="htd-badge {cls}">{html.escape(act)}</span>'


def render_workflow_steps(steps: List[str], current_index: int) -> None:
    """Renders an interactive step wizard indicator with rich colorful accents."""
    items_html = []
    for idx, name in enumerate(steps):
        state_class = "done" if idx < current_index else ("active" if idx == current_index else "")
        check_symbol = "✓" if idx < current_index else str(idx + 1)
        step_box = f'<div class="htd-wizard-step {state_class}"><span class="htd-wizard-circle">{check_symbol}</span><span>{html.escape(name)}</span></div>'
        items_html.append(step_box)
        if idx < len(steps) - 1:
            items_html.append('<span class="htd-wizard-arrow">→</span>')

    wizard_html = f'<div class="htd-wizard">{"".join(items_html)}</div>'
    st.markdown(wizard_html, unsafe_allow_html=True)


def render_qa_scorecard_v2(qa_report: Any) -> None:
    """Renders a comprehensive 5-Pillar Quality Assurance Audit Scorecard with visual KPI cards,
    pillar progress bars, and itemized diagnostic evidence.
    """
    if not qa_report:
        return

    # Support dict or Pydantic model
    if isinstance(qa_report, dict):
        overall = qa_report.get("overall_status", "UNKNOWN")
        quality_score = qa_report.get("quality_score", 100)
        pillar_scores = qa_report.get("pillar_scores", {})
        pillar_status = qa_report.get("pillar_status", {})
        raw_checks = qa_report.get("checks", [])
    else:
        overall = getattr(qa_report, "overall_status", "UNKNOWN")
        quality_score = getattr(qa_report, "quality_score", 100)
        pillar_scores = getattr(qa_report, "pillar_scores", {})
        pillar_status = getattr(qa_report, "pillar_status", {})
        raw_checks = getattr(qa_report, "checks", []) or []

    pass_count = sum(1 for c in raw_checks if (c.get("status") if isinstance(c, dict) else getattr(c, "status", "")) == "PASS")
    warn_count = sum(1 for c in raw_checks if (c.get("status") if isinstance(c, dict) else getattr(c, "status", "")) == "WARNING")
    block_count = sum(1 for c in raw_checks if (c.get("status") if isinstance(c, dict) else getattr(c, "status", "")) == "BLOCK")

    overall_badge = {
        "PASS": "htd-badge-live",
        "WARNING": "htd-badge-demo",
        "BLOCK": "htd-badge-error",
    }.get(overall, "htd-badge-demo")

    score_color = "#15803D" if quality_score >= 90 else ("#D97706" if quality_score >= 70 else "#DC2626")
    score_bg = "#F0FDF4" if quality_score >= 90 else ("#FFF7ED" if quality_score >= 70 else "#FFF1F2")

    # Definition of the 5 Main Pillars for the Top Summary Cards
    pillars_meta = [
        ("DATA_ACCURACY", "Dữ Liệu Kỹ Thuật", "📊", "Chip, RAM/ROM, SIM 4G, GPS, Camera"),
        ("TERMINOLOGY", "Thuật Ngữ Ô Tô", "🚗", "CarPlay, Android Auto, Plug&Play, Màn zin"),
        ("TONE_EDITORIAL", "Giọng Từ & Anti-Fluff", "🎙️", "Khách quan, không nói quá, an toàn lái xe"),
        ("WORDING_READABILITY", "Câu Từ & Mobile", "✍️", "Chống lặp từ, ngắt đoạn <120 từ, People-first"),
        ("IMAGE_MEDIA", "Hình Ảnh & Media", "🖼️", "Ảnh thật HTD, ALT chuẩn SEO, có caption"),
    ]

    pillar_cards_html = []
    for p_id, p_name, p_icon, p_desc in pillars_meta:
        p_sc = pillar_scores.get(p_id, 100)
        p_st = pillar_status.get(p_id, "PASS")
        p_color = "#15803D" if p_st == "PASS" else ("#B45309" if p_st == "WARNING" else "#B91C1C")
        p_bg = "#F0FDF4" if p_st == "PASS" else ("#FFF7ED" if p_st == "WARNING" else "#FFF1F2")
        p_border = "#BBF7D0" if p_st == "PASS" else ("#FED7AA" if p_st == "WARNING" else "#FECDD3")

        pillar_cards_html.append(
            f'<div style="background: {p_bg}; border: 1.5px solid {p_border}; border-radius: 10px; padding: 0.75rem 0.85rem; flex: 1; min-width: 170px;">'
            f'<div style="display: flex; align-items: center; justify-content: space-between; margin-bottom: 0.35rem;">'
            f'<span style="font-size: 0.825rem; font-weight: 800; color: #0F172A;">{p_icon} {p_name}</span>'
            f'<span style="font-size: 0.75rem; font-weight: 800; color: {p_color};">[{p_st}]</span>'
            f'</div>'
            f'<div style="font-size: 1.25rem; font-weight: 900; color: {p_color};">{p_sc}<span style="font-size: 0.75rem; font-weight: 600; color: #64748B;">/100</span></div>'
            f'<div style="font-size: 0.72rem; color: #475569; margin-top: 0.25rem; line-height: 1.3;">{p_desc}</div>'
            f'</div>'
        )

    # Itemized Diagnostic Rows
    pillar_tag_labels = {
        "DATA_ACCURACY": ("DỮ LIỆU", "#0369A1", "#E0F2FE"),
        "TERMINOLOGY": ("THUẬT NGỮ", "#4338CA", "#EEF2FF"),
        "TONE_EDITORIAL": ("GIỌNG TỪ", "#6D28D9", "#F5F3FF"),
        "WORDING_READABILITY": ("CÂU TỪ", "#B45309", "#FEF3C7"),
        "IMAGE_MEDIA": ("HÌNH ẢNH", "#0D9488", "#CCFBF1"),
        "SEO_TECHNICAL": ("KỸ THUẬT SEO", "#334155", "#F1F5F9"),
    }

    rows_html = []
    for c in raw_checks:
        rule_code = c.get("rule_code", "") if isinstance(c, dict) else getattr(c, "rule_code", "")
        rule_name = c.get("rule_name", rule_code) if isinstance(c, dict) else getattr(c, "rule_name", rule_code)
        status = c.get("status", "UNKNOWN") if isinstance(c, dict) else getattr(c, "status", "UNKNOWN")
        msg = c.get("message", "") if isinstance(c, dict) else getattr(c, "message", "")
        evidence = c.get("evidence", "") if isinstance(c, dict) else getattr(c, "evidence", "")
        pillar = c.get("pillar", "SEO_TECHNICAL") if isinstance(c, dict) else getattr(c, "pillar", "SEO_TECHNICAL")

        p_label, p_txt_col, p_bg_col = pillar_tag_labels.get(pillar, ("KIỂM TRA", "#334155", "#F1F5F9"))

        status_class = {
            "PASS": "color: #15803D; font-weight: 800;",
            "WARNING": "color: #B45309; font-weight: 800;",
            "BLOCK": "color: #B91C1C; font-weight: 800;",
        }.get(status, "color: #475569; font-weight: 700;")

        row_style = {
            "PASS": "background: #F0FDF4; border: 1.5px solid #BBF7D0; border-left: 4.5px solid #16A34A;",
            "WARNING": "background: #FFF7ED; border: 1.5px solid #FED7AA; border-left: 4.5px solid #D97706;",
            "BLOCK": "background: #FFF1F2; border: 1.5px solid #FECDD3; border-left: 4.5px solid #DC2626;",
        }.get(status, "background: #F1F5F9; border: 1.5px solid #CBD5E1; border-left: 4.5px solid #64748B;")

        status_icon = "✓" if status == "PASS" else ("⚠" if status == "WARNING" else "✕")

        evidence_html = ""
        if evidence and evidence not in ("Verified clean", "Clean", "0 placeholders", "Thuật ngữ ô tô chuẩn xác 100%"):
            evidence_html = (
                f'<div style="margin-top: 0.35rem; font-size: 0.775rem; font-family: monospace; '
                f'background: rgba(15, 23, 42, 0.05); padding: 0.25rem 0.5rem; border-radius: 4px; color: #1E293B;">'
                f'<b>Bằng chứng kiểm tra:</b> {html.escape(str(evidence)[:220])}'
                f'</div>'
            )

        rows_html.append(
            f'<div style="display: flex; align-items: flex-start; justify-content: space-between; padding: 0.75rem 1rem; border-radius: 8px; margin-bottom: 0.5rem; {row_style} font-size: 0.875rem;">'
            f'<div style="flex: 1; padding-right: 0.85rem;">'
            f'<div style="display: flex; align-items: center; gap: 0.45rem; flex-wrap: wrap;">'
            f'<span style="background: {p_bg_col}; color: {p_txt_col}; font-size: 0.7rem; font-weight: 800; padding: 0.15rem 0.45rem; border-radius: 4px;">{p_label}</span>'
            f'<span style="font-weight: 700; color: #0F172A;">{html.escape(rule_name)}</span>'
            f'<span style="font-size: 0.725rem; color: #64748B; font-family: monospace; font-weight: 600;">[{html.escape(rule_code)}]</span>'
            f'</div>'
            f'<div style="font-size: 0.8125rem; color: #334155; margin-top: 0.3rem; font-weight: 500; line-height: 1.5;">{html.escape(msg)}</div>'
            f'{evidence_html}'
            f'</div>'
            f'<div style="{status_class}; white-space: nowrap; margin-left: 0.5rem;"><span>{status_icon} {html.escape(status)}</span></div>'
            f'</div>'
        )

    card_container_style = {
        "PASS": "background: #F0FDF4; border: 1.5px solid #BBF7D0; border-top: 4px solid #16A34A;",
        "WARNING": "background: #FFF7ED; border: 1.5px solid #FED7AA; border-top: 4px solid #D97706;",
        "BLOCK": "background: #FFF1F2; border: 1.5px solid #FECDD3; border-top: 4px solid #DC2626;",
    }.get(overall, "background: #F7F3FF; border: 1.5px solid #DDD6FE; border-top: 4px solid #7C3AED;")

    scorecard_html = (
        f'<div style="{card_container_style} border-radius: 14px; padding: 1.25rem; margin-bottom: 1.25rem; box-shadow: 0 1px 3px rgba(15, 23, 42, 0.06);">'
        f'<div style="display: flex; align-items: center; justify-content: space-between; border-bottom: 1.5px solid rgba(15, 23, 42, 0.1); padding-bottom: 0.85rem; margin-bottom: 1rem; flex-wrap: wrap; gap: 0.75rem;">'
        f'<div>'
        f'<div style="display: flex; align-items: center; gap: 0.65rem;">'
        f'<span style="font-size: 1.1rem; font-weight: 800; color: #0F172A;">Hệ Thống Kiểm Định Chất Lượng Nội Dung 5 Trụ Cột</span>'
        f'<span class="htd-badge {overall_badge}">KẾT QUẢ: {overall}</span>'
        f'</div>'
        f'<div style="font-size: 0.825rem; color: #475569; margin-top: 0.25rem;">'
        f'Kiểm tra tự động Dữ liệu kỹ thuật, Thuật ngữ ô tô, Giọng từ Anti-Fluff, Câu từ Mobile và Hình ảnh Media'
        f'</div>'
        f'</div>'
        f'<div style="display: flex; align-items: center; gap: 0.75rem;">'
        f'<div style="background: {score_bg}; border: 1.5px solid {score_color}; border-radius: 10px; padding: 0.35rem 0.85rem; text-align: center;">'
        f'<div style="font-size: 0.7rem; font-weight: 800; color: #64748B; text-transform: uppercase;">Chỉ Số Chất Lượng (CQI)</div>'
        f'<div style="font-size: 1.45rem; font-weight: 900; color: {score_color}; line-height: 1.1;">{quality_score}<span style="font-size: 0.8rem; font-weight: 700; color: #64748B;">/100</span></div>'
        f'</div>'
        f'<div style="display: flex; flex-direction: column; gap: 0.3rem;">'
        f'<span class="htd-badge htd-badge-live">{pass_count} ĐẠT (PASS)</span>'
        f'<span class="htd-badge htd-badge-demo">{warn_count} CẢNH BÁO (WARN)</span>'
        f'<span class="htd-badge htd-badge-error">{block_count} CHẶN (BLOCK)</span>'
        f'</div>'
        f'</div>'
        f'</div>'
        # 5 Pillar Cards
        f'<div style="display: flex; gap: 0.65rem; margin-bottom: 1rem; flex-wrap: wrap;">'
        f'{"".join(pillar_cards_html)}'
        f'</div>'
        # Checklist Header
        f'<div style="font-size: 0.875rem; font-weight: 800; color: #0F172A; margin-bottom: 0.65rem; display: flex; align-items: center; justify-content: space-between;">'
        f'<span>Chi Tiết Báo Cáo Kiểm Tra ({len(raw_checks)} Tiêu Chí):</span>'
        f'<span style="font-size: 0.775rem; color: #64748B; font-weight: 600;">Xem chi tiết cảnh báo & bằng chứng bên dưới</span>'
        f'</div>'
        f'{"".join(rows_html)}'
        f'</div>'
    )
    st.markdown(scorecard_html, unsafe_allow_html=True)



# Backwards compatibility aliases
def render_kpi_card(title: str, value: Any, unit: str = "", trend: str = "neutral", change: Optional[str] = None, **kw) -> None:
    render_kpi_card_v2(title=title, value=value, unit=unit, change=change, trend=trend, **kw)


def render_page_header(title: str, subtitle: str = "", badge: str = "", sync_status: str = "", **kw) -> None:
    pass


def render_sidebar_navigation() -> None:
    from ui.sidebar import render_sidebar
    render_sidebar()


def render_empty_state(icon: str, title: str, description: str, **kw) -> None:
    render_empty_state_v2(title=title, description=description, icon=icon, **kw)
