"""CSS Stylesheet and Enterprise SaaS Design System for HTD SEO AI Command Center.
4-LEVEL LAYERED SURFACES ARCHITECTURE (Reduced White, Deep Visual Hierarchy, Structured Containers).
Level 1: App Background (#EEF3F8)
Level 2: Sidebar (#F7FAFC) & Shell
Level 3: Section Containers (#FFFFFF, #F7FAFF, #FAF8FF, #F3FBFA, #FFF9F1)
Level 4: Cards & Widgets (#FFFFFF, #FBFDFF)
"""

CSS_STYLES = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800;900&family=JetBrains+Mono:wght@500;700&display=swap');

:root {
    --htd-font: 'Inter', -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
    --htd-mono: 'JetBrains Mono', monospace;
    
    /* Level 1 — App Background (Warm Slate/Blue-Gray tint, NOT pure white) */
    --htd-app-bg: #EEF3F8;
    
    /* Level 2 — Sidebar & Page Shell */
    --htd-sidebar-bg: #F7FAFC;
    --htd-page-shell: #F4F7FB;
    
    /* Level 3 — Section Containers */
    --htd-section-bg: #FFFFFF;
    --htd-section-blue: #F7FAFF;
    --htd-section-violet: #FAF8FF;
    --htd-section-teal: #F3FBFA;
    --htd-section-amber: #FFF9F1;
    --htd-toolbar-bg: #F1F5F9;
    
    /* Level 4 — Cards & Widgets */
    --htd-surface: #FFFFFF;
    --htd-surface-hover: #F8FAFC;
    --htd-card-bg: #FFFFFF;
    --htd-card-alt-bg: #FBFDFF;
    
    /* Structural Borders & Dividers */
    --htd-border: #D9E2EC;
    --htd-border-hover: #CBD5E1;
    --htd-border-focus: #2563EB;
    
    /* Text Typography */
    --htd-text-primary: #0F172A;
    --htd-text-secondary: #334155;
    --htd-text-muted: #64748B;
    
    /* Brand Primary */
    --htd-accent: #2563EB;
    --htd-accent-hover: #1D4ED8;
    --htd-accent-subtle: #EFF6FF;
    --htd-accent-border: #BFDBFE;
    
    /* Accent Color Palette System */
    --htd-blue: #2563EB;
    --htd-blue-subtle: #EFF6FF;
    --htd-blue-border: #BFDBFE;
    
    --htd-cyan: #06B6D4;
    --htd-cyan-subtle: #ECFEFF;
    --htd-cyan-border: #A5F3FC;
    
    --htd-violet: #7C3AED;
    --htd-violet-subtle: #F5F3FF;
    --htd-violet-border: #DDD6FE;
    
    --htd-indigo: #4F46E5;
    --htd-indigo-subtle: #EEF2FF;
    --htd-indigo-border: #C7D2FE;
    
    --htd-teal: #0D9488;
    --htd-teal-subtle: #F0FDFA;
    --htd-teal-border: #99F6E4;
    
    --htd-emerald: #16A34A;
    --htd-emerald-subtle: #F0FDF4;
    --htd-emerald-border: #BBF7D0;
    
    --htd-orange: #EA580C;
    --htd-orange-subtle: #FFF7ED;
    --htd-orange-border: #FED7AA;
    
    --htd-amber: #D97706;
    --htd-amber-subtle: #FFFBEB;
    --htd-amber-border: #FDE68A;
    
    --htd-rose: #E11D48;
    --htd-rose-subtle: #FFF1F2;
    --htd-rose-border: #FECDD3;
    
    /* Semantic Status */
    --htd-success: #16A34A;
    --htd-success-subtle: #DCFCE7;
    --htd-success-border: #86EFAC;
    
    --htd-warning: #D97706;
    --htd-warning-subtle: #FEF3C7;
    --htd-warning-border: #FDE68A;
    
    --htd-danger: #DC2626;
    --htd-danger-subtle: #FEE2E2;
    --htd-danger-border: #FECACA;
    
    --htd-info: #0284C7;
    --htd-info-subtle: #E0F2FE;
    --htd-info-border: #BAE6FD;
    
    /* Elevation & Shapes */
    --htd-radius-sm: 6px;
    --htd-radius-md: 10px;
    --htd-radius-lg: 14px;
    --htd-radius-xl: 18px;
    
    --htd-shadow-section: 0 1px 3px 0 rgba(15, 23, 42, 0.05), 0 1px 2px -1px rgba(15, 23, 42, 0.03);
    --htd-shadow-card: 0 1px 3px 0 rgba(15, 23, 42, 0.06), 0 1px 2px -1px rgba(15, 23, 42, 0.04);
    --htd-shadow-hover: 0 6px 12px -2px rgba(15, 23, 42, 0.08), 0 3px 6px -3px rgba(15, 23, 42, 0.04);
}

/* Core Document Reset — Level 1 App Background */
html, body, [class*="css"], [data-testid="stAppViewContainer"] {
    font-family: var(--htd-font) !important;
    color: var(--htd-text-primary);
    background-color: var(--htd-app-bg) !important;
}

/* Hide Streamlit default fixed top header overlay and decoration */
header[data-testid="stHeader"], [data-testid="stHeader"] {
    display: none !important;
    height: 0 !important;
    background: transparent !important;
}

[data-testid="stDecoration"] {
    display: none !important;
}

/* Hide Streamlit default auto-generated sidebar multi-page navigation links */
[data-testid="stSidebarNav"] {
    display: none !important;
}

/* Layout Container & Spacing (max-width 1440px friendly) */
.block-container {
    padding-top: 1.5rem !important;
    padding-bottom: 2.5rem !important;
    padding-left: 1.75rem !important;
    padding-right: 1.75rem !important;
    max-width: 1440px !important;
}

/* =========================================================================
   LEVEL 3 — SECTION WRAPPER CONTAINERS (ST.CONTAINER BORDER=TRUE)
   ========================================================================= */
div[data-testid="stVerticalBlockBorderWrapper"] {
    background-color: #FFFFFF !important;
    border: 1.5px solid #D9E2EC !important;
    border-radius: 18px !important;
    box-shadow: 0 2px 8px rgba(15, 23, 42, 0.05), 0 1px 2px rgba(15, 23, 42, 0.03) !important;
    margin-bottom: 1.5rem !important;
    overflow: visible !important;
}

div[data-testid="stVerticalBlockBorderWrapper"] > div {
    background-color: #FFFFFF !important;
    border: none !important;
    border-radius: 18px !important;
    padding: 1.25rem 1.5rem !important;
}

/* Hero Panel Surface (Level 3 Header Surface) */
.htd-hero-panel {
    background: var(--htd-surface);
    border: 1.5px solid var(--htd-border);
    border-radius: var(--htd-radius-xl);
    padding: 1.15rem 1.45rem;
    margin-bottom: 1.25rem;
    box-shadow: var(--htd-shadow-section);
}

/* Inset Toolbar Surface (Level 3 Inset Container) */
.htd-toolbar-panel {
    background: var(--htd-toolbar-bg);
    border: 1.5px solid var(--htd-border);
    border-radius: var(--htd-radius-md);
    padding: 0.85rem 1.15rem;
    margin-bottom: 1.0rem;
}

/* Typography Hierarchy */
h1 {
    font-size: 1.5rem !important; /* 24px */
    font-weight: 800 !important;
    color: var(--htd-text-primary) !important;
    letter-spacing: -0.025em !important;
    margin-top: 0.15rem !important;
    margin-bottom: 0.25rem !important;
    line-height: 1.25 !important;
}

h2 {
    font-size: 1.075rem !important; /* 17px */
    font-weight: 700 !important;
    color: var(--htd-text-primary) !important;
    letter-spacing: -0.02em !important;
    margin-top: 0.35rem !important;
    margin-bottom: 0.35rem !important;
}

h3 {
    font-size: 0.95rem !important; /* 15px */
    font-weight: 700 !important;
    color: var(--htd-text-primary) !important;
    margin-top: 0.35rem !important;
    margin-bottom: 0.35rem !important;
}

p, span, label {
    font-size: 0.875rem; /* 14px */
    color: var(--htd-text-secondary);
}

.stCaption, p.stCaption, [data-testid="stCaptionContainer"] {
    font-size: 0.875rem !important; /* 14px */
    color: var(--htd-text-secondary) !important;
    font-weight: 500 !important;
    line-height: 1.5 !important;
    margin-bottom: 0.65rem !important;
}

/* =========================================================================
   TOPBAR & BREADCRUMBS
   ========================================================================= */
.htd-breadcrumb {
    display: flex;
    align-items: center;
    gap: 0.45rem;
    font-size: 0.8rem;
    font-weight: 700;
    color: var(--htd-text-muted);
    text-transform: uppercase;
    letter-spacing: 0.05em;
    padding: 0.25rem 0;
    line-height: 1.4;
}

.htd-breadcrumb-module-tag {
    font-size: 0.72rem;
    font-weight: 800;
    padding: 0.15rem 0.5rem;
    border-radius: var(--htd-radius-sm);
    letter-spacing: 0.04em;
}

.htd-module-overview { background: var(--htd-blue-subtle); color: var(--htd-blue); border: 1px solid var(--htd-blue-border); }
.htd-module-content { background: var(--htd-violet-subtle); color: var(--htd-violet); border: 1px solid var(--htd-violet-border); }
.htd-module-analytics { background: var(--htd-teal-subtle); color: var(--htd-teal); border: 1px solid var(--htd-teal-border); }
.htd-module-system { background: var(--htd-amber-subtle); color: var(--htd-amber); border: 1px solid var(--htd-amber-border); }

.htd-breadcrumb-sep {
    color: var(--htd-border);
    font-weight: 800;
}

/* Quick Action Link / Button on Topbar (Gradient CTA) */
.htd-topbar-btn {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    gap: 0.4rem;
    background: linear-gradient(135deg, #2563EB 0%, #1D4ED8 100%) !important;
    color: #FFFFFF !important;
    font-weight: 700 !important;
    font-size: 0.825rem !important;
    padding: 0.48rem 1.05rem !important;
    border-radius: var(--htd-radius-md) !important;
    text-decoration: none !important;
    box-shadow: 0 2px 8px rgba(37, 99, 235, 0.3) !important;
    transition: all 0.2s ease !important;
}

.htd-topbar-btn:hover {
    background: linear-gradient(135deg, #1D4ED8 0%, #1E40AF 100%) !important;
    box-shadow: 0 4px 12px rgba(37, 99, 235, 0.4) !important;
    transform: translateY(-1px);
}

/* Streamlit native page_link inside topbar */
div[data-testid="stColumn"] div[data-testid="stPageLink"] a {
    background: linear-gradient(135deg, #2563EB 0%, #1D4ED8 100%) !important;
    color: #FFFFFF !important;
    font-weight: 700 !important;
    font-size: 0.825rem !important;
    padding: 0.45rem 0.95rem !important;
    border-radius: var(--htd-radius-md) !important;
    box-shadow: 0 2px 8px rgba(37, 99, 235, 0.28) !important;
    text-decoration: none !important;
    display: inline-flex !important;
    align-items: center !important;
    justify-content: center !important;
    transition: all 0.2s ease !important;
}

div[data-testid="stColumn"] div[data-testid="stPageLink"] a:hover {
    background: linear-gradient(135deg, #1D4ED8 0%, #1E40AF 100%) !important;
    box-shadow: 0 4px 12px rgba(37, 99, 235, 0.38) !important;
    transform: translateY(-1px);
}

/* =========================================================================
   LEVEL 2 — SIDEBAR COMPONENT (Distinct Tone #F7FAFC & Depth)
   ========================================================================= */
section[data-testid="stSidebar"] {
    background-color: var(--htd-sidebar-bg) !important;
    border-right: 1.5px solid var(--htd-border) !important;
    width: 255px !important;
}

section[data-testid="stSidebar"] > div:first-child {
    padding-top: 0.85rem !important;
    padding-left: 0.85rem !important;
    padding-right: 0.85rem !important;
}

.htd-sidebar-header {
    display: flex;
    align-items: center;
    gap: 0.65rem;
    padding: 0.45rem 0.25rem 0.65rem 0.25rem;
    border-bottom: 1.5px solid var(--htd-border);
    margin-bottom: 0.55rem;
}

.htd-brand-logo {
    display: flex;
    align-items: center;
    justify-content: center;
    width: 38px;
    height: 38px;
    border-radius: var(--htd-radius-md);
    background: linear-gradient(135deg, #2563EB 0%, #7C3AED 100%);
    color: #FFFFFF;
    box-shadow: 0 2px 6px rgba(37, 99, 235, 0.28);
    font-size: 1.25rem;
}

.htd-brand-name {
    font-size: 1.0rem;
    font-weight: 800;
    color: var(--htd-text-primary);
    line-height: 1.15;
    letter-spacing: -0.02em;
}

.htd-brand-sub {
    font-size: 0.75rem;
    font-weight: 700;
    color: var(--htd-accent);
    letter-spacing: 0.05em;
    text-transform: uppercase;
}

/* Group Headers with Module Colors */
.htd-sidebar-group-label {
    display: flex;
    align-items: center;
    gap: 0.4rem;
    font-size: 0.75rem !important; /* 12px */
    font-weight: 800 !important;
    text-transform: uppercase;
    letter-spacing: 0.08em;
    padding: 0.75rem 0.5rem 0.25rem 0.5rem;
    margin: 0;
}

.htd-sidebar-group-label.grp-overview { color: var(--htd-blue) !important; }
.htd-sidebar-group-label.grp-content { color: var(--htd-violet) !important; }
.htd-sidebar-group-label.grp-analytics { color: var(--htd-teal) !important; }
.htd-sidebar-group-label.grp-system { color: var(--htd-amber) !important; }

.htd-grp-dot {
    display: inline-block;
    width: 6px;
    height: 6px;
    border-radius: 50%;
}
.grp-overview .htd-grp-dot { background: var(--htd-blue); }
.grp-content .htd-grp-dot { background: var(--htd-violet); }
.grp-analytics .htd-grp-dot { background: var(--htd-teal); }
.grp-system .htd-grp-dot { background: var(--htd-amber); }

/* Nav Links Styling */
.htd-nav-item {
    display: flex;
    align-items: center;
    gap: 0.65rem;
    padding: 0.45rem 0.75rem;
    border-radius: var(--htd-radius-sm);
    font-size: 0.875rem !important; /* 14px */
    font-weight: 600;
    color: var(--htd-text-secondary) !important;
    text-decoration: none !important;
    transition: all 0.15s ease;
    margin-bottom: 0.15rem;
}

.htd-nav-item:hover {
    background-color: var(--htd-toolbar-bg) !important;
    color: var(--htd-text-primary) !important;
    transform: translateX(2px);
}

.htd-nav-item.active {
    background-color: var(--htd-accent-subtle) !important;
    color: var(--htd-accent) !important;
    font-weight: 700 !important;
    border-left: 3.5px solid var(--htd-accent) !important;
}

/* Streamlit native page_link inside sidebar */
section[data-testid="stSidebar"] div[data-testid="stPageLink"] a {
    color: var(--htd-text-secondary) !important;
    font-size: 0.875rem !important; /* 14px */
    font-weight: 600 !important;
    padding: 0.42rem 0.75rem !important;
    border-radius: var(--htd-radius-sm) !important;
    transition: all 0.15s ease !important;
    background: transparent !important;
}

section[data-testid="stSidebar"] div[data-testid="stPageLink"] a:hover {
    background-color: var(--htd-toolbar-bg) !important;
    color: var(--htd-text-primary) !important;
}

section[data-testid="stSidebar"] div[data-testid="stPageLink"] a[aria-current="page"] {
    background-color: var(--htd-accent-subtle) !important;
    color: var(--htd-accent) !important;
    font-weight: 700 !important;
    border-left: 3.5px solid var(--htd-accent) !important;
}

/* Sidebar Footer in Elevated Card */
.htd-sidebar-footer {
    background: #FFFFFF;
    border: 1.5px solid var(--htd-border);
    border-radius: var(--htd-radius-md);
    padding: 0.75rem 0.85rem;
    margin-top: 0.85rem;
    box-shadow: 0 1px 3px rgba(15, 23, 42, 0.04);
    font-size: 0.8rem;
    color: var(--htd-text-secondary);
    font-weight: 600;
}

/* Sidebar Utility Box for Theme Toggle */
.htd-sidebar-util {
    background: #FFFFFF;
    border: 1.5px solid var(--htd-border);
    border-radius: var(--htd-radius-md);
    padding: 0.5rem 0.75rem;
    margin-top: 0.5rem;
}

/* =========================================================================
   STATUS BADGES & DATA PROVENANCE
   ========================================================================= */
.htd-badge {
    display: inline-flex;
    align-items: center;
    gap: 0.35rem;
    font-size: 0.75rem;
    font-weight: 800;
    padding: 0.22rem 0.55rem;
    border-radius: var(--htd-radius-sm);
    text-transform: uppercase;
    letter-spacing: 0.04em;
    line-height: 1.2;
}

.htd-badge-live {
    background: var(--htd-emerald-subtle);
    color: var(--htd-emerald);
    border: 1.5px solid var(--htd-emerald-border);
}

.htd-badge-snapshot {
    background: var(--htd-indigo-subtle);
    color: var(--htd-indigo);
    border: 1.5px solid var(--htd-indigo-border);
}

.htd-badge-demo {
    background: var(--htd-amber-subtle);
    color: var(--htd-amber);
    border: 1.5px solid var(--htd-amber-border);
}

.htd-badge-not-connected {
    background: var(--htd-toolbar-bg);
    color: var(--htd-text-muted);
    border: 1.5px solid var(--htd-border);
}

.htd-badge-error {
    background: var(--htd-rose-subtle);
    color: var(--htd-rose);
    border: 1.5px solid var(--htd-rose-border);
}

/* Action Chips */
.htd-chip-new { background: var(--htd-emerald-subtle) !important; color: var(--htd-emerald) !important; border: 1.5px solid var(--htd-emerald-border) !important; }
.htd-chip-update { background: var(--htd-blue-subtle) !important; color: var(--htd-blue) !important; border: 1.5px solid var(--htd-blue-border) !important; }
.htd-chip-merge { background: var(--htd-violet-subtle) !important; color: var(--htd-violet) !important; border: 1.5px solid var(--htd-violet-border) !important; }
.htd-chip-hold { background: var(--htd-amber-subtle) !important; color: var(--htd-amber) !important; border: 1.5px solid var(--htd-amber-border) !important; }
.htd-chip-tech { background: var(--htd-teal-subtle) !important; color: var(--htd-teal) !important; border: 1.5px solid var(--htd-teal-border) !important; }
.htd-chip-p0 { background: var(--htd-rose-subtle) !important; color: var(--htd-rose) !important; border: 1.5px solid var(--htd-rose-border) !important; font-weight: 800 !important; }
.htd-chip-p1 { background: var(--htd-orange-subtle) !important; color: var(--htd-orange) !important; border: 1.5px solid var(--htd-orange-border) !important; }
.htd-chip-p2 { background: var(--htd-indigo-subtle) !important; color: var(--htd-indigo) !important; border: 1.5px solid var(--htd-indigo-border) !important; }

/* =========================================================================
   LEVEL 4 — TINTED KPI CARDS & SURFACE WIDGETS (NOT PLAIN WHITE!)
   ========================================================================= */
.htd-kpi-card-v2 {
    background-color: #F2F7FF;
    border: 1.5px solid #BFDBFE;
    border-radius: 16px;
    padding: 1.1rem 1.25rem;
    box-shadow: 0 1px 3px rgba(15, 23, 42, 0.04), 0 1px 2px rgba(15, 23, 42, 0.02);
    transition: transform 0.2s ease, box-shadow 0.2s ease, border-color 0.2s ease;
    display: flex;
    flex-direction: column;
    justify-content: space-between;
    min-height: 120px;
    position: relative;
    overflow: hidden;
}

.htd-kpi-card-v2:hover {
    transform: translateY(-2px);
    box-shadow: 0 6px 16px rgba(15, 23, 42, 0.08), 0 2px 4px rgba(15, 23, 42, 0.04);
}

/* Card Variant - Blue (bg: #F2F7FF, border: #BFDBFE, accent: #2563EB) */
.htd-kpi-blue, .htd-card-blue {
    background-color: #F2F7FF !important;
    border: 1.5px solid #BFDBFE !important;
    border-top: 3.5px solid #2563EB !important;
}
.htd-kpi-blue:hover, .htd-card-blue:hover {
    border-color: #93C5FD !important;
}

/* Card Variant - Violet (bg: #F7F3FF, border: #DDD6FE, accent: #7C3AED) */
.htd-kpi-violet, .htd-card-violet {
    background-color: #F7F3FF !important;
    border: 1.5px solid #DDD6FE !important;
    border-top: 3.5px solid #7C3AED !important;
}
.htd-kpi-violet:hover, .htd-card-violet:hover {
    border-color: #C4B5FD !important;
}

/* Card Variant - Teal (bg: #F0FDFA, border: #99F6E4, accent: #0D9488) */
.htd-kpi-teal, .htd-card-teal {
    background-color: #F0FDFA !important;
    border: 1.5px solid #99F6E4 !important;
    border-top: 3.5px solid #0D9488 !important;
}
.htd-kpi-teal:hover, .htd-card-teal:hover {
    border-color: #5EEAD4 !important;
}

/* Card Variant - Cyan (bg: #ECFEFF, border: #A5F3FC, accent: #0891B2) */
.htd-kpi-cyan, .htd-card-cyan {
    background-color: #ECFEFF !important;
    border: 1.5px solid #A5F3FC !important;
    border-top: 3.5px solid #0891B2 !important;
}
.htd-kpi-cyan:hover, .htd-card-cyan:hover {
    border-color: #67E8F9 !important;
}

/* Card Variant - Green / Emerald (bg: #F0FDF4, border: #BBF7D0, accent: #16A34A) */
.htd-kpi-green, .htd-kpi-emerald, .htd-card-green, .htd-card-emerald {
    background-color: #F0FDF4 !important;
    border: 1.5px solid #BBF7D0 !important;
    border-top: 3.5px solid #16A34A !important;
}
.htd-kpi-green:hover, .htd-card-green:hover, .htd-kpi-emerald:hover, .htd-card-emerald:hover {
    border-color: #86EFAC !important;
}

/* Card Variant - Amber / Orange (bg: #FFF7ED, border: #FED7AA, accent: #D97706) */
.htd-kpi-amber, .htd-kpi-orange, .htd-card-amber, .htd-card-orange {
    background-color: #FFF7ED !important;
    border: 1.5px solid #FED7AA !important;
    border-top: 3.5px solid #D97706 !important;
}
.htd-kpi-amber:hover, .htd-card-amber:hover, .htd-kpi-orange:hover, .htd-card-orange:hover {
    border-color: #FDBA74 !important;
}

/* Card Variant - Rose (bg: #FFF1F2, border: #FECDD3, accent: #E11D48) */
.htd-kpi-rose, .htd-card-rose {
    background-color: #FFF1F2 !important;
    border: 1.5px solid #FECDD3 !important;
    border-top: 3.5px solid #E11D48 !important;
}
.htd-kpi-rose:hover, .htd-card-rose:hover {
    border-color: #FDA4AF !important;
}

/* Card Variant - Indigo (bg: #EEF2FF, border: #C7D2FE, accent: #4F46E5) */
.htd-kpi-indigo, .htd-card-indigo {
    background-color: #EEF2FF !important;
    border: 1.5px solid #C7D2FE !important;
    border-top: 3.5px solid #4F46E5 !important;
}
.htd-kpi-indigo:hover, .htd-card-indigo:hover {
    border-color: #A5B4FC !important;
}

/* Card Variant - Slate Neutral (bg: #F1F5F9, border: #CBD5E1, accent: #475569) */
.htd-kpi-neutral, .htd-card-neutral {
    background-color: #F1F5F9 !important;
    border: 1.5px solid #CBD5E1 !important;
    border-top: 3.5px solid #475569 !important;
}
.htd-kpi-neutral:hover, .htd-card-neutral:hover {
    border-color: #94A3B8 !important;
}

/* Native Streamlit Metric Widgets (Tinted Surfaces inside Sections) */
div[data-testid="stMetric"] {
    background-color: #F2F7FF !important;
    border: 1.5px solid #BFDBFE !important;
    border-top: 3.5px solid #2563EB !important;
    border-radius: 16px !important;
    padding: 1.1rem 1.25rem !important;
    box-shadow: 0 1px 3px rgba(15, 23, 42, 0.04) !important;
    transition: transform 0.2s ease, box-shadow 0.2s ease !important;
}

div[data-testid="stMetric"]:hover {
    transform: translateY(-2px) !important;
    box-shadow: 0 6px 16px rgba(15, 23, 42, 0.08) !important;
}

/* Contextual Tints for Business Snapshot Metrics in 4-column row */
div[data-testid="stHorizontalBlock"]:has(div[data-testid="stMetric"]) > div:nth-child(1) div[data-testid="stMetric"] {
    background-color: #F2F7FF !important;
    border-color: #BFDBFE !important;
    border-top: 3.5px solid #2563EB !important;
}

div[data-testid="stHorizontalBlock"]:has(div[data-testid="stMetric"]) > div:nth-child(2) div[data-testid="stMetric"] {
    background-color: #F0FDFA !important;
    border-color: #99F6E4 !important;
    border-top: 3.5px solid #0D9488 !important;
}

div[data-testid="stHorizontalBlock"]:has(div[data-testid="stMetric"]) > div:nth-child(3) div[data-testid="stMetric"] {
    background-color: #F7F3FF !important;
    border-color: #DDD6FE !important;
    border-top: 3.5px solid #7C3AED !important;
}

div[data-testid="stHorizontalBlock"]:has(div[data-testid="stMetric"]) > div:nth-child(4) div[data-testid="stMetric"] {
    background-color: #FFF7ED !important;
    border-color: #FED7AA !important;
    border-top: 3.5px solid #D97706 !important;
}

div[data-testid="stMetricLabel"] > div,
div[data-testid="stMetricLabel"] p {
    font-size: 0.8125rem !important;
    font-weight: 700 !important;
    color: #334155 !important;
    text-transform: uppercase !important;
    letter-spacing: 0.04em !important;
}

div[data-testid="stMetricValue"] > div {
    font-size: 1.75rem !important;
    font-weight: 800 !important;
    color: #0F172A !important;
    line-height: 1.2 !important;
    letter-spacing: -0.03em !important;
}

div[data-testid="stMetricDelta"] > div {
    font-size: 0.8125rem !important;
    font-weight: 600 !important;
}

.htd-kpi-header {
    display: flex;
    align-items: center;
    justify-content: space-between;
    margin-bottom: 0.35rem;
}

.htd-kpi-header-left {
    display: flex;
    align-items: center;
    gap: 0.5rem;
}

.htd-kpi-icon-box {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 28px;
    height: 28px;
    border-radius: var(--htd-radius-sm);
    font-size: 0.9rem;
    font-weight: 700;
}
.htd-kpi-blue .htd-kpi-icon-box { background: #DBEAFE !important; color: #1D4ED8 !important; }
.htd-kpi-violet .htd-kpi-icon-box { background: #EDE9FE !important; color: #6D28D9 !important; }
.htd-kpi-green .htd-kpi-icon-box, .htd-kpi-emerald .htd-kpi-icon-box { background: #DCFCE7 !important; color: #15803D !important; }
.htd-kpi-orange .htd-kpi-icon-box, .htd-kpi-amber .htd-kpi-icon-box { background: #FFEDD5 !important; color: #B45309 !important; }
.htd-kpi-cyan .htd-kpi-icon-box { background: #CFFAFE !important; color: #0E7490 !important; }
.htd-kpi-rose .htd-kpi-icon-box { background: #FFE4E6 !important; color: #BE123C !important; }
.htd-kpi-indigo .htd-kpi-icon-box { background: #E0E7FF !important; color: #3730A3 !important; }
.htd-kpi-teal .htd-kpi-icon-box { background: #CCFBF1 !important; color: #0F766E !important; }
.htd-kpi-neutral .htd-kpi-icon-box { background: #E2E8F0 !important; color: #334155 !important; }

.htd-kpi-title {
    font-size: 0.8125rem; /* 13px */
    font-weight: 700;
    color: #334155;
    text-transform: uppercase;
    letter-spacing: 0.04em;
}

.htd-kpi-value-row {
    display: flex;
    align-items: baseline;
    gap: 0.45rem;
    margin-bottom: 0.2rem;
}

.htd-kpi-big-num {
    font-size: 1.875rem; /* 30px */
    font-weight: 800;
    color: var(--htd-text-primary);
    line-height: 1.15;
    letter-spacing: -0.03em;
}

.htd-kpi-unit {
    font-size: 0.8125rem; /* 13px */
    font-weight: 600;
    color: var(--htd-text-muted);
}

.htd-kpi-footer {
    display: flex;
    align-items: center;
    justify-content: space-between;
    font-size: 0.8125rem; /* 13px */
    color: var(--htd-text-muted);
    font-weight: 600;
    border-top: 1px solid var(--htd-border);
    padding-top: 0.4rem;
    margin-top: 0.35rem;
}

/* =========================================================================
   CALLOUT BANNERS
   ========================================================================= */
.htd-banner-v2 {
    display: flex;
    align-items: flex-start;
    gap: 0.75rem;
    padding: 0.85rem 1.15rem;
    border-radius: var(--htd-radius-md);
    font-size: 0.875rem;
    line-height: 1.6;
    margin-bottom: 1.15rem;
    font-weight: 500;
}

.htd-banner-info { background: var(--htd-blue-subtle); color: var(--htd-blue); border: 1.5px solid var(--htd-blue-border); }
.htd-banner-cyan { background: var(--htd-cyan-subtle); color: #0E7490; border: 1.5px solid var(--htd-cyan-border); }
.htd-banner-indigo { background: var(--htd-indigo-subtle); color: #3730A3; border: 1.5px solid var(--htd-indigo-border); }
.htd-banner-warning { background: var(--htd-amber-subtle); color: var(--htd-amber); border: 1.5px solid var(--htd-amber-border); }
.htd-banner-success { background: var(--htd-emerald-subtle); color: var(--htd-emerald); border: 1.5px solid var(--htd-emerald-border); }
.htd-banner-danger { background: var(--htd-rose-subtle); color: var(--htd-rose); border: 1.5px solid var(--htd-rose-border); }

/* =========================================================================
   EMPTY STATE COMPONENT
   ========================================================================= */
.htd-empty-box {
    text-align: center;
    padding: 2.5rem 1.5rem;
    background: var(--htd-surface);
    border: 2px dashed var(--htd-border);
    border-radius: var(--htd-radius-lg);
    margin: 0.5rem 0;
}

.htd-empty-icon {
    font-size: 2.5rem;
    margin-bottom: 0.75rem;
}

.htd-empty-heading {
    font-size: 1.125rem;
    font-weight: 800;
    color: var(--htd-text-primary);
    margin-bottom: 0.4rem;
}

.htd-empty-paragraph {
    font-size: 0.875rem;
    color: var(--htd-text-secondary);
    max-width: 460px;
    margin: 0 auto 1.25rem auto;
    line-height: 1.6;
}

/* =========================================================================
   STEP WIZARD (AI WRITER 7 STEPS)
   ========================================================================= */
.htd-wizard {
    display: flex;
    align-items: center;
    justify-content: space-between;
    background: var(--htd-surface);
    border: 1.5px solid var(--htd-border);
    border-radius: var(--htd-radius-md);
    padding: 0.75rem 1rem;
    margin-bottom: 0.5rem;
    overflow-x: auto;
}

.htd-wizard-step {
    display: flex;
    align-items: center;
    gap: 0.5rem;
    padding: 0.4rem 0.75rem;
    border-radius: var(--htd-radius-sm);
    font-size: 0.8125rem;
    font-weight: 600;
    color: var(--htd-text-secondary);
    white-space: nowrap;
}

.htd-wizard-step.active {
    background: linear-gradient(135deg, var(--htd-blue-subtle) 0%, var(--htd-violet-subtle) 100%);
    color: var(--htd-blue);
    font-weight: 700;
    border: 1px solid var(--htd-blue-border);
}

.htd-wizard-step.done {
    color: var(--htd-emerald);
    font-weight: 700;
}

.htd-wizard-circle {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 22px;
    height: 22px;
    border-radius: 50%;
    font-size: 0.75rem;
    font-weight: 800;
    background: #E2E8F0;
    color: var(--htd-text-secondary);
}

.htd-wizard-step.active .htd-wizard-circle {
    background: linear-gradient(135deg, #2563EB 0%, #7C3AED 100%);
    color: #FFFFFF;
}

.htd-wizard-step.done .htd-wizard-circle {
    background: var(--htd-emerald);
    color: #FFFFFF;
}

.htd-wizard-arrow {
    color: var(--htd-border);
    font-size: 0.875rem;
    font-weight: 700;
}

/* =========================================================================
   STREAMLIT FORM CONTROLS, BUTTONS & TABS
   ========================================================================= */
.stButton>button {
    border-radius: var(--htd-radius-md) !important;
    font-weight: 700 !important;
    font-size: 0.875rem !important;
    padding: 0.5rem 1.15rem !important;
    border: 1.5px solid var(--htd-border) !important;
    background: var(--htd-surface) !important;
    color: var(--htd-text-primary) !important;
    transition: all 0.15s ease !important;
}

.stButton>button:hover {
    border-color: var(--htd-accent) !important;
    background: var(--htd-surface-hover) !important;
    color: var(--htd-accent) !important;
    transform: translateY(-1px);
}

.stButton>button[kind="primary"] {
    background: linear-gradient(135deg, #2563EB 0%, #1D4ED8 100%) !important;
    color: #FFFFFF !important;
    border: 1px solid #2563EB !important;
    box-shadow: 0 2px 8px rgba(37, 99, 235, 0.28) !important;
}

.stButton>button[kind="primary"]:hover {
    background: linear-gradient(135deg, #1D4ED8 0%, #1E40AF 100%) !important;
    border-color: #1E40AF !important;
    color: #FFFFFF !important;
    box-shadow: 0 4px 12px rgba(37, 99, 235, 0.38) !important;
}

/* Inputs, Selectboxes, Textareas */
div[data-testid="stTextInput"] input,
div[data-testid="stTextArea"] textarea,
div[data-testid="stSelectbox"] div[data-baseweb="select"] > div {
    border: 1.5px solid var(--htd-border) !important;
    border-radius: var(--htd-radius-md) !important;
    background-color: var(--htd-surface) !important;
    color: var(--htd-text-primary) !important;
    font-size: 0.875rem !important;
    font-weight: 500 !important;
}

div[data-testid="stTextInput"] input:focus,
div[data-testid="stTextArea"] textarea:focus,
div[data-testid="stSelectbox"] div[data-baseweb="select"]:focus-within {
    border-color: var(--htd-accent) !important;
    box-shadow: 0 0 0 2.5px rgba(37, 99, 235, 0.2) !important;
}

div[data-testid="stWidgetLabel"] label,
div[data-testid="stWidgetLabel"] p {
    color: var(--htd-text-primary) !important;
    font-weight: 700 !important;
    font-size: 0.875rem !important;
}

/* Tabs */
button[data-baseweb="tab"] {
    font-weight: 600 !important;
    font-size: 0.875rem !important;
    color: var(--htd-text-secondary) !important;
    padding-top: 0.65rem !important;
    padding-bottom: 0.65rem !important;
}

button[data-baseweb="tab"][aria-selected="true"] {
    color: var(--htd-accent) !important;
    font-weight: 800 !important;
    border-bottom: 3px solid var(--htd-accent) !important;
}

/* DataFrames */
div[data-testid="stDataFrame"] {
    border: 1.5px solid var(--htd-border) !important;
    border-radius: var(--htd-radius-md) !important;
    background: var(--htd-surface) !important;
    box-shadow: var(--htd-shadow-card) !important;
}

/* Native Metrics Row (Level 4 Card inside Section Container) */
div[data-testid="stMetric"] {
    background: var(--htd-surface) !important;
    border: 1.5px solid var(--htd-border) !important;
    border-top: 3.5px solid var(--htd-blue) !important;
    border-radius: var(--htd-radius-md) !important;
    padding: 0.75rem 1rem !important;
    box-shadow: var(--htd-shadow-card) !important;
}

div[data-testid="stMetricValue"] {
    font-size: 1.85rem !important; /* ~30px */
    font-weight: 800 !important;
    color: var(--htd-text-primary) !important;
}

div[data-testid="stMetricLabel"] {
    font-size: 0.8125rem !important; /* 13px */
    font-weight: 700 !important;
    text-transform: uppercase !important;
    color: var(--htd-text-secondary) !important;
    letter-spacing: 0.04em !important;
}

div[data-testid="stMetricDelta"] {
    font-size: 0.8125rem !important;
    font-weight: 600 !important;
}
</style>
"""
