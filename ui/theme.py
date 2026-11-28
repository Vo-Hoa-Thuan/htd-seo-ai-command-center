"""Theme tokens and state management for HTD SEO AI Command Center.
Layered Surfaces System: 4-Level Background Architecture (Reduce White, Increase Depth).
Inspired by Linear, ClickUp, Stripe, Ahrefs, and modern analytics dashboards.
"""
from typing import Dict, Any
import streamlit as st


# Color Design Tokens — 4-Level Layered Surface System (WCAG 2.2 AA Compliant)
THEME_LIGHT = {
    # Level 1 — App Background (Warm Slate/Blue-Gray tint, NOT pure white)
    "app_bg": "#EEF3F8",
    
    # Level 2 — Sidebar & Page Shell
    "sidebar_bg": "#F7FAFC",
    "page_shell": "#F4F7FB",
    
    # Level 3 — Section Containers
    "section_bg": "#FFFFFF",
    "section_blue_tint": "#F7FAFF",
    "section_violet_tint": "#FAF8FF",
    "section_teal_tint": "#F3FBFA",
    "section_amber_tint": "#FFF9F1",
    "toolbar_bg": "#F1F5F9",
    
    # Level 4 — Cards & Widgets (Tinted Surfaces, NOT plain white)
    "surface": "#FFFFFF",
    "surface_hover": "#F8FAFC",
    "card_bg": "#F2F7FF",
    "card_alt_bg": "#F8FAFC",
    
    # Specific Card Variant Backgrounds & Borders
    "card_blue_bg": "#F2F7FF",
    "card_blue_border": "#BFDBFE",
    "card_blue_accent": "#2563EB",
    
    "card_violet_bg": "#F7F3FF",
    "card_violet_border": "#DDD6FE",
    "card_violet_accent": "#7C3AED",
    
    "card_teal_bg": "#F0FDFA",
    "card_teal_border": "#99F6E4",
    "card_teal_accent": "#0D9488",
    
    "card_cyan_bg": "#ECFEFF",
    "card_cyan_border": "#A5F3FC",
    "card_cyan_accent": "#0891B2",
    
    "card_green_bg": "#F0FDF4",
    "card_green_border": "#BBF7D0",
    "card_green_accent": "#16A34A",
    
    "card_amber_bg": "#FFF7ED",
    "card_amber_border": "#FED7AA",
    "card_amber_accent": "#D97706",
    
    "card_rose_bg": "#FFF1F2",
    "card_rose_border": "#FECDD3",
    "card_rose_accent": "#E11D48",
    
    "card_indigo_bg": "#EEF2FF",
    "card_indigo_border": "#C7D2FE",
    "card_indigo_accent": "#4F46E5",
    
    "card_neutral_bg": "#F1F5F9",
    "card_neutral_border": "#CBD5E1",
    "card_neutral_accent": "#475569",
    
    # Structural Borders & Dividers
    "border": "#D9E2EC",
    "border_hover": "#CBD5E1",
    "border_focus": "#2563EB",
    
    # Typography
    "text_primary": "#0F172A",
    "text_secondary": "#334155",
    "text_muted": "#64748B",
    
    # Brand Primary
    "accent": "#2563EB",
    "accent_hover": "#1D4ED8",
    "accent_subtle": "#EFF6FF",
    "accent_border": "#BFDBFE",
    
    # Accent Color System
    "blue": "#2563EB",
    "blue_subtle": "#EFF6FF",
    "blue_border": "#BFDBFE",
    
    "cyan": "#06B6D4",
    "cyan_subtle": "#ECFEFF",
    "cyan_border": "#A5F3FC",
    
    "violet": "#7C3AED",
    "violet_subtle": "#F5F3FF",
    "violet_border": "#DDD6FE",
    
    "indigo": "#4F46E5",
    "indigo_subtle": "#EEF2FF",
    "indigo_border": "#C7D2FE",
    
    "teal": "#0D9488",
    "teal_subtle": "#F0FDFA",
    "teal_border": "#99F6E4",
    
    "emerald": "#16A34A",
    "emerald_subtle": "#F0FDF4",
    "emerald_border": "#BBF7D0",
    
    "orange": "#EA580C",
    "orange_subtle": "#FFF7ED",
    "orange_border": "#FED7AA",
    
    "amber": "#D97706",
    "amber_subtle": "#FFFBEB",
    "amber_border": "#FDE68A",
    
    "rose": "#E11D48",
    "rose_subtle": "#FFF1F2",
    "rose_border": "#FECDD3",
    
    # Semantic Status
    "success": "#16A34A",
    "success_subtle": "#DCFCE7",
    "success_border": "#86EFAC",
    
    "warning": "#D97706",
    "warning_subtle": "#FEF3C7",
    "warning_border": "#FDE68A",
    
    "danger": "#DC2626",
    "danger_subtle": "#FEE2E2",
    "danger_border": "#FECACA",
    
    "info": "#0284C7",
    "info_subtle": "#E0F2FE",
    "info_border": "#BAE6FD",
}


# Module Branding Colors
MODULE_PALETTES = {
    "OVERVIEW": {
        "primary": "#2563EB",
        "accent": "#06B6D4",
        "bg_subtle": "#EFF6FF",
        "section_tint": "#F7FAFF",
        "border": "#BFDBFE",
        "label": "Tổng Quan Chiến Lược",
    },
    "CONTENT": {
        "primary": "#7C3AED",
        "accent": "#4F46E5",
        "bg_subtle": "#F5F3FF",
        "section_tint": "#FAF8FF",
        "border": "#DDD6FE",
        "label": "Biên Tập Nội Dung AI",
    },
    "ANALYTICS": {
        "primary": "#0D9488",
        "accent": "#16A34A",
        "bg_subtle": "#F0FDFA",
        "section_tint": "#F3FBFA",
        "border": "#99F6E4",
        "label": "Đo Lường & Kiểm Toán",
    },
    "SYSTEM": {
        "primary": "#D97706",
        "accent": "#64748B",
        "bg_subtle": "#FFFBEB",
        "section_tint": "#FFF9F1",
        "border": "#FDE68A",
        "label": "Hạ Tầng & Tích Hợp",
}
}


# Reusable Card Variants (Tinted Surfaces, Borders & Chips)
CARD_VARIANTS = {
    "blue": {
        "bg": "#F2F7FF",
        "border": "#BFDBFE",
        "accent": "#2563EB",
        "chip": "#DBEAFE",
        "chip_text": "#1D4ED8",
    },
    "violet": {
        "bg": "#F7F3FF",
        "border": "#DDD6FE",
        "accent": "#7C3AED",
        "chip": "#EDE9FE",
        "chip_text": "#6D28D9",
    },
    "teal": {
        "bg": "#F0FDFA",
        "border": "#99F6E4",
        "accent": "#0D9488",
        "chip": "#CCFBF1",
        "chip_text": "#0F766E",
    },
    "cyan": {
        "bg": "#ECFEFF",
        "border": "#A5F3FC",
        "accent": "#0891B2",
        "chip": "#CFFAFE",
        "chip_text": "#0E7490",
    },
    "green": {
        "bg": "#F0FDF4",
        "border": "#BBF7D0",
        "accent": "#16A34A",
        "chip": "#DCFCE7",
        "chip_text": "#15803D",
    },
    "emerald": {
        "bg": "#ECFDF5",
        "border": "#A7F3D0",
        "accent": "#059669",
        "chip": "#D1FAE5",
        "chip_text": "#047857",
    },
    "amber": {
        "bg": "#FFF7ED",
        "border": "#FED7AA",
        "accent": "#D97706",
        "chip": "#FFEDD5",
        "chip_text": "#B45309",
    },
    "orange": {
        "bg": "#FFF7ED",
        "border": "#FED7AA",
        "accent": "#EA580C",
        "chip": "#FFEDD5",
        "chip_text": "#C2410C",
    },
    "rose": {
        "bg": "#FFF1F2",
        "border": "#FECDD3",
        "accent": "#E11D48",
        "chip": "#FFE4E6",
        "chip_text": "#BE123C",
    },
    "indigo": {
        "bg": "#EEF2FF",
        "border": "#C7D2FE",
        "accent": "#4F46E5",
        "chip": "#E0E7FF",
        "chip_text": "#3730A3",
    },
    "neutral": {
        "bg": "#F1F5F9",
        "border": "#CBD5E1",
        "accent": "#475569",
        "chip": "#E2E8F0",
        "chip_text": "#334155",
    },
}



THEME_DARK = {
    "app_bg": "#0B1120",
    "sidebar_bg": "#0F172A",
    "page_shell": "#0F172A",
    "section_bg": "#1E293B",
    "surface": "#1E293B",
    "surface_hover": "#334155",
    "card_bg": "#1E293B",
    "card_alt_bg": "#243248",
    "border": "#334155",
    "border_hover": "#475569",
    "border_focus": "#38BDF8",
    "text_primary": "#F8FAFC",
    "text_secondary": "#CBD5E1",
    "text_muted": "#94A3B8",
    "accent": "#38BDF8",
    "accent_hover": "#0284C7",
    "accent_subtle": "#0C4A6E",
    "accent_border": "#0369A1",
    "blue": "#38BDF8",
    "cyan": "#22D3EE",
    "violet": "#A78BFA",
    "indigo": "#818CF8",
    "teal": "#2DD4BF",
    "emerald": "#34D399",
    "orange": "#FB923C",
    "amber": "#FBBF24",
    "rose": "#FB7185",
    "success": "#34D399",
    "success_subtle": "#064E3B",
    "success_border": "#047857",
    "warning": "#FBBF24",
    "warning_subtle": "#78350F",
    "warning_border": "#B45309",
    "danger": "#F87171",
    "danger_subtle": "#7F1D1D",
    "danger_border": "#B91C1C",
    "info": "#38BDF8",
    "info_subtle": "#0C4A6E",
    "info_border": "#0369A1",
}


def init_theme_state() -> None:
    """Initialize theme session state defaults."""
    if "htd_dark_mode" not in st.session_state:
        st.session_state["htd_dark_mode"] = False
    if "htd_window_choice" not in st.session_state:
        st.session_state["htd_window_choice"] = 28


def inject_theme() -> None:
    """Injects modern colorful SaaS stylesheet and sets up theme tokens."""
    init_theme_state()
    from ui.styles import CSS_STYLES
    st.markdown(CSS_STYLES, unsafe_allow_html=True)


def is_dark_mode() -> bool:
    init_theme_state()
    return bool(st.session_state.get("htd_dark_mode", False))


def get_tokens() -> Dict[str, str]:
    return THEME_DARK if is_dark_mode() else THEME_LIGHT


def get_chart_palette() -> Dict[str, Any]:
    """Altair chart colors matching Colorful Premium SaaS design tokens."""
    tokens = get_tokens()
    return {
        "primary": tokens.get("blue", "#2563EB"),          # #2563EB Clicks
        "secondary": tokens.get("violet", "#7C3AED"),      # #7C3AED Impressions
        "success": tokens.get("emerald", "#16A34A"),       # #16A34A CTR / New
        "warning": tokens.get("amber", "#D97706"),         # #D97706 Hold
        "danger": tokens.get("rose", "#E11D48"),           # #E11D48 Attention
        "info": tokens.get("cyan", "#06B6D4"),             # #06B6D4 Opportunities
        "orange": tokens.get("orange", "#EA580C"),         # #EA580C Position
        "indigo": tokens.get("indigo", "#4F46E5"),         # #4F46E5 Priority
        "teal": tokens.get("teal", "#0D9488"),             # #0D9488 Tech Fix
        "neutral": tokens["text_secondary"],               # #334155
        "bg_card": tokens["surface"],                      # #FFFFFF
        "text": tokens["text_primary"],                    # #0F172A
        "axis": tokens["text_secondary"],                  # #334155
        "grid": tokens["border"],                          # #D9E2EC
    }


def get_card_variant_styles(color: str = "blue") -> Dict[str, str]:
    """Returns style token dictionary (bg, border, accent, chip) for a given card variant color."""
    c = (color or "blue").lower()
    return CARD_VARIANTS.get(c, CARD_VARIANTS["blue"])

