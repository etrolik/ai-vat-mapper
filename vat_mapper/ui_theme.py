"""Enterprise Indirect Tax Technology UI theme and layout components."""

from __future__ import annotations

import html
import json
import streamlit as st
import streamlit.components.v1 as components

LINKEDIN_URL = "https://www.linkedin.com/in/arek-w-19761a96/"
GITHUB_URL = "https://github.com/etrolik/ai-vat-mapper"
AUTHOR_NAME = "Arek Wasik"

TONE_STYLES: dict[str, tuple[str, str, str]] = {
    # (background, text, border)
    "navy": ("#EFF6FF", "#1E40AF", "#BFDBFE"),
    "teal": ("#ECFDF5", "#047857", "#A7F3D0"),
    "indigo": ("#EEF2FF", "#3730A3", "#C7D2FE"),
    "amber": ("#FFFBEB", "#B45309", "#FDE68A"),
    "slate": ("#F1F5F9", "#334155", "#CBD5E1"),
}

_THEME_CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&display=swap');

html, body, [class*="css"], .stApp {
    font-family: 'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif !important;
    color: #0F172A;
}

.stApp {
    background-color: #F4F6F9;
}

/* Hide unwanted Streamlit chrome while keeping the sidebar expand/collapse control always accessible */
#MainMenu,
footer,
[data-testid="stDecoration"],
[data-testid="stAppDeployButton"],
[data-testid="stMainMenu"],
[data-testid="stToolbarActions"] {
    visibility: hidden;
    display: none;
}
[data-testid="stHeader"] {
    background: rgba(244, 246, 249, 0.85);
    backdrop-filter: blur(8px);
    height: 2.75rem;
}
[data-testid="stExpandSidebarButton"],
[data-testid="stSidebarCollapsedControl"],
[data-testid="collapsedControl"] {
    visibility: visible !important;
    display: flex !important;
    opacity: 1 !important;
}
[data-testid="stExpandSidebarButton"] button,
[data-testid="stSidebarCollapsedControl"] button,
[data-testid="collapsedControl"] button {
    background: #FFFFFF !important;
    border: 1px solid #CBD5E1 !important;
    border-radius: 8px !important;
    color: #0F3D6E !important;
    box-shadow: 0 1px 3px rgba(15, 23, 42, 0.10) !important;
}
[data-testid="stExpandSidebarButton"] button:hover,
[data-testid="stSidebarCollapsedControl"] button:hover,
[data-testid="collapsedControl"] button:hover {
    background: #EFF6FF !important;
    border-color: #0F3D6E !important;
}
[data-testid="stExpandSidebarButton"] svg,
[data-testid="stSidebarCollapsedControl"] svg,
[data-testid="collapsedControl"] svg {
    color: #0F3D6E !important;
    fill: #0F3D6E !important;
}

/* Main content container */
.block-container {
    padding-top: 1.75rem !important;
    padding-bottom: 2.5rem !important;
    max-width: 1380px !important;
}

/* Typography refinement */
h1, .stApp h1 {
    font-weight: 700 !important;
    letter-spacing: -0.025em !important;
    color: #0F172A !important;
    font-size: 1.85rem !important;
    margin-bottom: 0.35rem !important;
}
h2, h3, .stApp h2, .stApp h3 {
    font-weight: 600 !important;
    letter-spacing: -0.015em !important;
    color: #0F172A !important;
}

/* Enterprise Dark Navy Sidebar */
section[data-testid="stSidebar"] {
    background: linear-gradient(180deg, #0B1F3A 0%, #0F294A 100%) !important;
    border-right: 1px solid rgba(255, 255, 255, 0.08) !important;
}
section[data-testid="stSidebar"] > div:first-child {
    padding-top: 1.15rem !important;
    padding-left: 1rem !important;
    padding-right: 1rem !important;
}
section[data-testid="stSidebar"] * {
    color: #E2E8F0;
}
section[data-testid="stSidebar"] [data-testid="stSidebarCollapseButton"] svg {
    fill: #CBD5E1 !important;
    color: #CBD5E1 !important;
}

/* Sidebar language toggle */
section[data-testid="stSidebar"] div[role="radiogroup"] {
    display: flex;
    gap: 0.35rem;
    background: rgba(255, 255, 255, 0.06);
    padding: 0.25rem;
    border-radius: 8px;
    border: 1px solid rgba(255, 255, 255, 0.10);
}
section[data-testid="stSidebar"] div[role="radiogroup"] label {
    flex: 1;
    justify-content: center;
    padding: 0.25rem 0.6rem !important;
    border-radius: 6px !important;
    margin: 0 !important;
    color: #E2E8F0 !important;
    font-size: 0.8rem !important;
    font-weight: 600 !important;
}
section[data-testid="stSidebar"] div[role="radiogroup"] label p {
    color: #F8FAFC !important;
    font-size: 0.8rem !important;
    font-weight: 600 !important;
}

/* Sidebar nav buttons */
section[data-testid="stSidebar"] .stButton > button {
    width: 100%;
    justify-content: flex-start !important;
    text-align: left !important;
    border-radius: 8px !important;
    padding: 0.48rem 0.75rem !important;
    font-size: 0.86rem !important;
    font-weight: 500 !important;
    transition: all 0.15s ease !important;
    margin-bottom: 0.15rem !important;
}
section[data-testid="stSidebar"] .stButton > button[kind="secondary"] {
    background: transparent !important;
    border: 1px solid transparent !important;
    color: #CBD5E1 !important;
}
section[data-testid="stSidebar"] .stButton > button[kind="secondary"]:hover {
    background: rgba(255, 255, 255, 0.08) !important;
    color: #FFFFFF !important;
}
section[data-testid="stSidebar"] .stButton > button[kind="primary"] {
    background: rgba(56, 189, 248, 0.16) !important;
    border: 1px solid rgba(56, 189, 248, 0.35) !important;
    border-left: 3px solid #38BDF8 !important;
    color: #FFFFFF !important;
    font-weight: 600 !important;
}
section[data-testid="stSidebar"] .stButton > button[kind="primary"]:hover {
    background: rgba(56, 189, 248, 0.22) !important;
}
section[data-testid="stSidebar"] .stButton > button > div {
    justify-content: flex-start !important;
    width: 100% !important;
    text-align: left !important;
}
section[data-testid="stSidebar"] .stButton > button p {
    color: inherit !important;
    font-size: 0.86rem !important;
    text-align: left !important;
}

/* Sidebar brand & footer */
.sb-brand {
    padding: 0.2rem 0.15rem 0.9rem 0.15rem;
    border-bottom: 1px solid rgba(255, 255, 255, 0.10);
    margin-bottom: 0.85rem;
}
.sb-brand-row {
    display: flex;
    align-items: center;
    gap: 0.6rem;
}
.sb-monogram {
    width: 34px;
    height: 34px;
    border-radius: 8px;
    background: linear-gradient(135deg, #0284C7 0%, #1D4ED8 100%);
    color: #FFFFFF !important;
    font-weight: 700;
    font-size: 0.85rem;
    letter-spacing: 0.04em;
    display: flex;
    align-items: center;
    justify-content: center;
    flex-shrink: 0;
    box-shadow: 0 2px 6px rgba(2, 132, 199, 0.35);
}
.sb-title {
    font-size: 0.96rem;
    font-weight: 700;
    color: #FFFFFF !important;
    line-height: 1.2;
}
.sb-sub {
    font-size: 0.72rem;
    color: #94A3B8 !important;
    margin-top: 0.1rem;
    display: flex;
    align-items: center;
    gap: 0.4rem;
}
.sb-ver {
    background: rgba(56, 189, 248, 0.16);
    color: #7DD3FC !important;
    padding: 0.06rem 0.38rem;
    border-radius: 999px;
    font-size: 0.68rem;
    font-weight: 600;
}
.sb-section {
    font-size: 0.68rem;
    font-weight: 700;
    letter-spacing: 0.09em;
    text-transform: uppercase;
    color: #64748B !important;
    margin: 0.85rem 0 0.35rem 0.25rem;
}
.sb-footer {
    margin-top: 1.4rem;
    padding-top: 0.9rem;
    border-top: 1px solid rgba(255, 255, 255, 0.10);
    font-size: 0.76rem;
    line-height: 1.5;
    color: #94A3B8 !important;
}
.sb-footer-author {
    color: #F1F5F9 !important;
    font-weight: 600;
    margin-bottom: 0.15rem;
}
.sb-footer a {
    color: #7DD3FC !important;
    text-decoration: none !important;
    font-weight: 500;
}
.sb-footer a:hover {
    text-decoration: underline !important;
    color: #BAE6FD !important;
}
.sb-footer-note {
    margin-top: 0.45rem;
    font-size: 0.69rem;
    color: #64748B !important;
    line-height: 1.35;
}

/* Hero Banner */
.etx-hero {
    background: linear-gradient(135deg, #0B1F3A 0%, #12345B 55%, #19477A 100%);
    border-radius: 14px;
    padding: 1.75rem 2rem 1.55rem 2rem;
    color: #FFFFFF;
    margin-bottom: 1.1rem;
    border: 1px solid rgba(255, 255, 255, 0.08);
    box-shadow: 0 8px 24px rgba(11, 31, 58, 0.14);
}
.etx-hero-top {
    display: flex;
    align-items: center;
    justify-content: space-between;
    flex-wrap: wrap;
    gap: 0.5rem;
    margin-bottom: 0.6rem;
}
.etx-eyebrow {
    font-size: 0.72rem;
    font-weight: 700;
    letter-spacing: 0.1em;
    text-transform: uppercase;
    color: #7DD3FC;
}
.etx-pills {
    display: flex;
    gap: 0.45rem;
    align-items: center;
}
.etx-pill {
    background: rgba(255, 255, 255, 0.12);
    border: 1px solid rgba(255, 255, 255, 0.18);
    color: #F8FAFC;
    padding: 0.16rem 0.6rem;
    border-radius: 999px;
    font-size: 0.73rem;
    font-weight: 600;
}
.etx-pill-accent {
    background: rgba(56, 189, 248, 0.18);
    border: 1px solid rgba(56, 189, 248, 0.35);
    color: #BAE6FD;
}
.etx-hero-title {
    font-size: 1.95rem;
    font-weight: 700;
    letter-spacing: -0.025em;
    color: #FFFFFF;
    margin: 0 0 0.45rem 0;
    line-height: 1.18;
}
.etx-hero-sub {
    font-size: 0.94rem;
    color: #CBD5E1;
    line-height: 1.55;
    max-width: 920px;
    margin: 0 0 1.25rem 0;
}
.etx-kpi-strip {
    display: grid;
    grid-template-columns: repeat(4, minmax(0, 1fr));
    gap: 0.75rem;
}
@media (max-width: 900px) {
    .etx-kpi-strip {
        grid-template-columns: repeat(2, minmax(0, 1fr));
    }
}
.etx-kpi-cell {
    background: rgba(255, 255, 255, 0.07);
    border: 1px solid rgba(255, 255, 255, 0.11);
    border-radius: 10px;
    padding: 0.75rem 0.95rem;
}
.etx-kpi-val {
    font-size: 1.22rem;
    font-weight: 700;
    color: #FFFFFF;
    letter-spacing: -0.015em;
    line-height: 1.25;
}
.etx-kpi-lbl {
    font-size: 0.74rem;
    color: #94A3B8;
    margin-top: 0.18rem;
}

/* Section headers */
.etx-sec-head {
    display: flex;
    align-items: baseline;
    justify-content: space-between;
    margin: 1.35rem 0 0.65rem 0;
}
.etx-sec-title {
    font-size: 1.08rem;
    font-weight: 700;
    color: #0F172A;
    letter-spacing: -0.01em;
}
.etx-sec-sub {
    font-size: 0.82rem;
    color: #64748B;
}

/* Bordered containers as crisp white enterprise cards */
[data-testid="stVerticalBlockBorderWrapper"] {
    background: #FFFFFF !important;
    border: 1px solid #E2E8F0 !important;
    border-radius: 10px !important;
    box-shadow: 0 1px 2px rgba(15, 23, 42, 0.04) !important;
    transition: border-color 0.15s ease, box-shadow 0.15s ease;
}
[data-testid="stVerticalBlockBorderWrapper"]:hover {
    border-color: #CBD5E1 !important;
    box-shadow: 0 4px 12px rgba(15, 23, 42, 0.06) !important;
}

/* Module card content */
.etx-cat-pill {
    display: inline-block;
    font-size: 0.66rem;
    font-weight: 700;
    letter-spacing: 0.08em;
    text-transform: uppercase;
    padding: 0.16rem 0.5rem;
    border-radius: 999px;
    margin-bottom: 0.5rem;
}
/* Equal-height module card rows */
[data-testid="stHorizontalBlock"]:has(.etx-card-title) {
    align-items: stretch !important;
}
[data-testid="stColumn"]:has(.etx-card-title) {
    display: flex !important;
    flex-direction: column !important;
}
[data-testid="stColumn"]:has(.etx-card-title) > [data-testid="stVerticalBlock"] {
    flex: 1 1 auto !important;
    height: 100% !important;
}
[data-testid="stColumn"]:has(.etx-card-title) [data-testid="stVerticalBlockBorderWrapper"] {
    height: 100% !important;
    display: flex !important;
    flex-direction: column !important;
}
[data-testid="stColumn"]:has(.etx-card-title) [data-testid="stVerticalBlockBorderWrapper"] > div {
    flex: 1 1 auto !important;
    display: flex !important;
    flex-direction: column !important;
}
[data-testid="stColumn"]:has(.etx-card-title) [data-testid="stVerticalBlockBorderWrapper"] [data-testid="stVerticalBlock"] {
    flex: 1 1 auto !important;
    height: 100% !important;
    justify-content: space-between !important;
}

.etx-card-title {
    font-size: 0.96rem;
    font-weight: 700;
    color: #0F172A;
    line-height: 1.32;
    margin-bottom: 0.4rem;
}
.etx-card-desc {
    font-size: 0.81rem;
    color: #475569;
    line-height: 1.48;
    margin-bottom: 0.75rem;
}
.etx-card-desc-wide {
    font-size: 0.84rem;
    color: #475569;
    line-height: 1.5;
    margin-bottom: 0.25rem;
}

/* Metric cards */
[data-testid="stMetric"] {
    background: #FFFFFF;
    border: 1px solid #E2E8F0;
    border-radius: 10px;
    padding: 0.85rem 1.05rem;
    box-shadow: 0 1px 2px rgba(15, 23, 42, 0.04);
}
[data-testid="stMetricLabel"] p {
    font-size: 0.78rem !important;
    font-weight: 600 !important;
    color: #64748B !important;
    text-transform: uppercase;
    letter-spacing: 0.03em;
}
[data-testid="stMetricValue"] {
    font-size: 1.55rem !important;
    font-weight: 700 !important;
    color: #0F172A !important;
}

/* Main area buttons */
.stMain .stButton > button[kind="primary"] {
    background-color: #0F3D6E !important;
    border: 1px solid #0F3D6E !important;
    color: #FFFFFF !important;
    border-radius: 8px !important;
    font-weight: 600 !important;
    font-size: 0.84rem !important;
    transition: background-color 0.15s ease, transform 0.08s ease;
}
.stMain .stButton > button[kind="primary"]:hover {
    background-color: #0B2E54 !important;
    border-color: #0B2E54 !important;
}
.stMain .stButton > button[kind="secondary"] {
    background-color: #FFFFFF !important;
    border: 1px solid #CBD5E1 !important;
    color: #0F172A !important;
    border-radius: 8px !important;
    font-weight: 500 !important;
    font-size: 0.83rem !important;
}
.stMain .stButton > button[kind="secondary"]:hover {
    border-color: #0F3D6E !important;
    color: #0F3D6E !important;
    background-color: #F8FAFC !important;
}

/* Country mini-cards */
.etx-cc-tile {
    background: #FFFFFF;
    border: 1px solid #E2E8F0;
    border-radius: 10px 10px 0 0;
    border-bottom: none;
    padding: 0.65rem 0.7rem 0.45rem 0.7rem;
}
.etx-cc-top {
    display: flex;
    align-items: center;
    justify-content: space-between;
}
.etx-cc-flag {
    font-size: 1.35rem;
    line-height: 1;
}
.etx-cc-rate {
    background: #EFF6FF;
    color: #1E40AF;
    font-size: 0.72rem;
    font-weight: 700;
    padding: 0.1rem 0.42rem;
    border-radius: 999px;
}
.etx-cc-name {
    font-weight: 600;
    font-size: 0.86rem;
    color: #0F172A;
    margin-top: 0.35rem;
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
}
.etx-cc-badge-ok {
    font-size: 0.72rem;
    color: #047857;
    font-weight: 500;
    margin-top: 0.1rem;
}
.etx-cc-badge-ind {
    font-size: 0.72rem;
    color: #B45309;
    font-weight: 500;
    margin-top: 0.1rem;
}

/* Alert / disclaimer polish */
[data-testid="stAlert"] {
    border-radius: 9px !important;
    font-size: 0.84rem !important;
}

/* Tabs polish */
.stTabs [data-baseweb="tab-list"] {
    gap: 0.35rem;
    border-bottom: 1px solid #E2E8F0;
}
.stTabs [data-baseweb="tab"] {
    font-weight: 600 !important;
    font-size: 0.86rem !important;
    border-radius: 8px 8px 0 0 !important;
    padding: 0.5rem 0.9rem !important;
}

/* Top-right language pill in main area */
.etx-topbar-label {
    font-size: 0.78rem;
    color: #64748B;
    font-weight: 500;
    padding-top: 0.35rem;
}
.stMain div[role="radiogroup"] {
    gap: 0.25rem;
}

/* Main Footer */
.etx-footer {
    margin-top: 2.25rem;
    padding-top: 1rem;
    border-top: 1px solid #E2E8F0;
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: 0.5rem;
    font-size: 0.8rem;
    color: #64748B;
}
.etx-footer strong {
    color: #0F172A;
    font-weight: 600;
}
.etx-footer a {
    color: #0F3D6E !important;
    text-decoration: none !important;
    font-weight: 600;
}
.etx-footer a:hover {
    text-decoration: underline !important;
}
.etx-footer-note {
    font-size: 0.76rem;
    color: #64748B;
}

/* Zero-layout footprint for hidden 0px scroll-manager iframe */
[data-testid="stElementContainer"]:has(iframe[height="0"]),
.element-container:has(iframe[height="0"]) {
    height: 0 !important;
    min-height: 0 !important;
    margin: 0 !important;
    padding: 0 !important;
    overflow: hidden !important;
    position: absolute !important;
    pointer-events: none !important;
}
</style>
"""


def inject_enterprise_css() -> None:
    """Inject global enterprise tax-tech CSS."""
    st.markdown(_THEME_CSS, unsafe_allow_html=True)


def _pill_html(label: str, tone: str = "navy") -> str:
    bg, fg, bd = TONE_STYLES.get(tone, TONE_STYLES["navy"])
    return (
        f"<span class='etx-cat-pill' "
        f"style='background:{bg};color:{fg};border:1px solid {bd};'>"
        f"{html.escape(label)}</span>"
    )


def render_hero(lang: str, version: str, n_tests: str = "1,102") -> None:
    """Render the dark navy enterprise hero banner + 4-KPI strip on the Overview page."""
    if lang == "pl":
        eyebrow = "PLATFORMA INDIRECT TAX TECHNOLOGY"
        badge = "PORTFOLIO · DANE TESTOWE"
        title = "EU Indirect Tax Engine"
        subtitle = (
            "Zintegrowana konsola podatków pośrednich dla 27 państw UE: mapowanie kodów VAT i pól deklaracji, "
            "testy regresji tax engine'ów, walidacja Intrastat, uzgodnienie VAT ↔ ESL ↔ Intrastat (3-Way), "
            "ocena gotowości spółek SAP oraz kontrola VIES i kodów CN8 – połączone w asystencie zamknięcia miesiąca "
            "z uzgodnieniem konta VAT w SQL, zatwierdzaniem i ścieżką audytu."
        )
        kpis = [
            ("EU-27", "Moduły VAT państw UE"),
            ("8", "Zintegrowanych modułów"),
            ("SAP · Oracle · SFTP", "Gotowe pod ERP i Tax Engines"),
            (n_tests.replace(",", " "), "Testów automatycznych"),
        ]
    else:
        eyebrow = "INDIRECT TAX TECHNOLOGY PLATFORM"
        badge = "PORTFOLIO DEMO"
        title = "EU Indirect Tax Engine"
        subtitle = (
            "Integrated indirect-tax technology console covering all 27 EU Member States: VAT tax-code mapping "
            "and return boxes, tax engine regression testing, Intrastat quality review, 3-way VAT ↔ ESL ↔ Intrastat "
            "reconciliation, SAP company-code readiness, live EC VIES validation, and CN8 nomenclature lookup – brought "
            "together in a month-end close assistant with SQL-based VAT GL reconciliation, approvals and an audit trail."
        )
        kpis = [
            ("EU-27", "Member State VAT Modules"),
            ("8", "Integrated Tax Modules"),
            ("SAP · Oracle · SFTP", "ERP & Tax Engine Ready"),
            (n_tests, "Automated Tests"),
        ]

    kpi_html = "".join(
        f"<div class='etx-kpi-cell'>"
        f"<div class='etx-kpi-val'>{html.escape(val)}</div>"
        f"<div class='etx-kpi-lbl'>{html.escape(lbl)}</div>"
        f"</div>"
        for val, lbl in kpis
    )

    st.markdown(
        f"<div class='etx-hero'>"
        f"  <div class='etx-hero-top'>"
        f"    <span class='etx-eyebrow'>{html.escape(eyebrow)}</span>"
        f"    <div class='etx-pills'>"
        f"      <span class='etx-pill etx-pill-accent'>v{html.escape(version)}</span>"
        f"      <span class='etx-pill'>{html.escape(badge)}</span>"
        f"    </div>"
        f"  </div>"
        f"  <div class='etx-hero-title'>{html.escape(title)}</div>"
        f"  <div class='etx-hero-sub'>{html.escape(subtitle)}</div>"
        f"  <div class='etx-kpi-strip'>{kpi_html}</div>"
        f"</div>",
        unsafe_allow_html=True,
    )


def render_section_header(title: str, subtitle: str = "") -> None:
    sub_html = f"<span class='etx-sec-sub'>{html.escape(subtitle)}</span>" if subtitle else ""
    st.markdown(
        f"<div class='etx-sec-head'>"
        f"  <span class='etx-sec-title'>{html.escape(title)}</span>"
        f"  {sub_html}"
        f"</div>",
        unsafe_allow_html=True,
    )


def render_module_card_body(category: str, tone: str, title: str, description: str, wide: bool = False) -> None:
    desc_cls = "etx-card-desc-wide" if wide else "etx-card-desc"
    st.markdown(
        f"{_pill_html(category, tone)}"
        f"<div class='etx-card-title'>{html.escape(title)}</div>"
        f"<div class='{desc_cls}'>{html.escape(description)}</div>",
        unsafe_allow_html=True,
    )


def render_subpage_eyebrow(category: str, tone: str = "navy") -> None:
    st.markdown(_pill_html(category, tone), unsafe_allow_html=True)


def render_sidebar(lang: str, current_view: str, version: str) -> str | None:
    """Render the persistent enterprise sidebar. Returns the newly selected view name or None."""
    target_view: str | None = None
    with st.sidebar:
        st.markdown(
            f"<div class='sb-brand'>"
            f"  <div class='sb-brand-row'>"
            f"    <div class='sb-monogram'>EU</div>"
            f"    <div>"
            f"      <div class='sb-title'>EU Tax Engine</div>"
            f"      <div class='sb-sub'>"
            f"        <span>Indirect Tax Console</span>"
            f"        <span class='sb-ver'>v{html.escape(version)}</span>"
            f"      </div>"
            f"    </div>"
            f"  </div>"
            f"</div>",
            unsafe_allow_html=True,
        )



        sec_work = "WORKSPACE" if lang == "en" else "PRZESTRZEŃ ROBOCZA"
        sec_mod = "TAX MODULES" if lang == "en" else "MODUŁY PODATKOWE"

        st.markdown(f"<div class='sb-section'>{sec_work}</div>", unsafe_allow_html=True)
        ov_label = "Overview & EU-27 Map" if lang == "en" else "Przegląd i mapa UE-27"
        if st.button(
            ov_label,
            key="nav_dashboard",
            type="primary" if current_view in ("dashboard", "country") else "secondary",
            width="stretch",
        ):
            target_view = "dashboard"
        as_label = "Month-End Close Assistant" if lang == "en" else "Asystent zamknięcia miesiąca"
        if st.button(
            as_label,
            key="nav_assistant",
            type="primary" if current_view == "assistant" else "secondary",
            width="stretch",
        ):
            target_view = "assistant"

        st.markdown(f"<div class='sb-section'>{sec_mod}</div>", unsafe_allow_html=True)
        nav_items = [
            ("regression", "Tax Engine Regression", "Testy regresji Tax Engine"),
            ("intrastat", "Intrastat Review", "Kontrola Intrastat"),
            ("sync", "VAT ↔ Intrastat Sync", "Synchronizacja VAT ↔ Intrastat"),
            ("assess", "Company-Code Readiness", "Ocena spółki SAP"),
            ("esl", "EC Sales List (ESL)", "Informacja VAT-UE (ESL)"),
            ("vies", "VIES VAT-ID Check", "Weryfikacja VAT (VIES)"),
            ("cn", "CN8 Commodity Lookup", "Kody towarowe CN8"),
        ]
        for view_id, lbl_en, lbl_pl in nav_items:
            lbl = lbl_en if lang == "en" else lbl_pl
            if st.button(
                lbl,
                key=f"nav_{view_id}",
                type="primary" if current_view == view_id else "secondary",
                width="stretch",
            ):
                target_view = view_id

        # Sidebar Footer Attribution
        if lang == "pl":
            built_by = f"Autor: {AUTHOR_NAME}"
            disclaimer = "Projekt portfolio · Dane testowe, nie stanowi porady podatkowej"
        else:
            built_by = f"Built by {AUTHOR_NAME}"
            disclaimer = "Personal portfolio project · Demo data, not tax advice"

        st.markdown(
            f"<div class='sb-footer'>"
            f"  <div class='sb-footer-author'>{html.escape(built_by)}</div>"
            f"  <div>"
            f"    <a href='{LINKEDIN_URL}' target='_blank' rel='noopener noreferrer'>LinkedIn</a>"
            f"    &nbsp;&middot;&nbsp;"
            f"    <a href='{GITHUB_URL}' target='_blank' rel='noopener noreferrer'>GitHub</a>"
            f"  </div>"
            f"  <div class='sb-footer-note'>{html.escape(disclaimer)}</div>"
            f"</div>",
            unsafe_allow_html=True,
        )

    return target_view


def render_footer(lang: str, version: str) -> None:
    """Render the subtle main-area footer with author attribution and disclaimer."""
    if lang == "pl":
        prefix = "Autor:"
        disclaimer = "Projekt portfolio · Dane testowe, nie stanowi porady podatkowej"
    else:
        prefix = "Built by"
        disclaimer = "Personal portfolio project · Demo data, not tax advice"

    st.markdown(
        f"<div class='etx-footer'>"
        f"  <div>"
        f"    {html.escape(prefix)} <strong>{html.escape(AUTHOR_NAME)}</strong>"
        f"    &nbsp;&middot;&nbsp;"
        f"    <a href='{LINKEDIN_URL}' target='_blank' rel='noopener noreferrer'>LinkedIn</a>"
        f"    &nbsp;&middot;&nbsp;"
        f"    <a href='{GITHUB_URL}' target='_blank' rel='noopener noreferrer'>GitHub</a>"
        f"    &nbsp;&middot;&nbsp;"
        f"    v{html.escape(version)}"
        f"  </div>"
        f"  <div class='etx-footer-note'>{html.escape(disclaimer)}</div>"
        f"</div>",
        unsafe_allow_html=True,
    )


def manage_view_scroll(view_key: str) -> None:
    """Keep per-view scroll positions in browser memory and start new views at top.

    - Fresh browser load: every view starts at scrollTop = 0.
    - Switching views: saves the outgoing view's scroll position in
      window.parent.__etxScrollByView (in-memory only), opens unvisited views at 0,
      and restores previously visited views to where the user scrolled.
    - Widget reruns within the same view: do not touch scroll position.
    - Full browser reload: clears window.parent.__etxScrollByView so all views reset to 0.
    """
    st.markdown(
        f"<div id='etx-view-marker' data-view='{html.escape(view_key)}' style='display:none'></div>",
        unsafe_allow_html=True,
    )

    prev_view = st.session_state.get("_etx_last_view")
    view_changed = prev_view != view_key
    if view_changed:
        st.session_state._etx_last_view = view_key
        st.session_state._etx_scroll_nonce = st.session_state.get("_etx_scroll_nonce", 0) + 1

    if not view_changed:
        return

    nonce = st.session_state._etx_scroll_nonce
    view_json = json.dumps(view_key)
    components.html(
        f"""
        <script>
        (function() {{
            const win = window.parent;
            const doc = win.document;

            // Install controller once in the parent window's own JS realm so it
            // survives Streamlit iframe unmounts across reruns, and resets on reload.
            if (!doc.getElementById('etx-scroll-controller')) {{
                const s = doc.createElement('script');
                s.id = 'etx-scroll-controller';
                s.textContent = `
                    (function() {{
                        const win = window;
                        const doc = document;
                        win.__etxScrollByView = win.__etxScrollByView || {{}};
                        win.__etxRestoring = false;
                        win.__etxCurrentView = null;
                        win.__etxLastNonce = -1;

                        function getScroller() {{
                            const candidates = [
                                doc.querySelector('[data-testid="stMain"]'),
                                doc.querySelector('section.main'),
                                doc.querySelector('div[data-testid="stAppViewContainer"]'),
                                doc.scrollingElement || doc.documentElement
                            ].filter(Boolean);
                            for (const el of candidates) {{
                                const cs = win.getComputedStyle(el);
                                const oy = cs && cs.overflowY;
                                if ((oy === 'auto' || oy === 'scroll') && el.scrollHeight >= el.clientHeight) {{
                                    return el;
                                }}
                            }}
                            return candidates[0] || doc.scrollingElement || doc.documentElement;
                        }}

                        win.__etxNavLockUntil = 0;

                        function saveScroll() {{
                            if (win.__etxRestoring || !win.__etxCurrentView) return;
                            if (Date.now() < win.__etxNavLockUntil) return;
                            const marker = doc.getElementById('etx-view-marker');
                            const domView = marker ? marker.getAttribute('data-view') : null;
                            if (domView !== win.__etxCurrentView) return;
                            const sc = getScroller();
                            if (sc) {{
                                win.__etxScrollByView[win.__etxCurrentView] = sc.scrollTop;
                            }}
                        }}

                        // Snapshot current scroll before a button click triggers a Streamlit rerun
                        // so DOM shrink/clamping during view tear-down cannot corrupt the saved value.
                        function lockBeforeAction(ev) {{
                            const target = ev.target;
                            if (target && target.closest && target.closest('button')) {{
                                if (!win.__etxRestoring && win.__etxCurrentView) {{
                                    const sc = getScroller();
                                    if (sc) win.__etxScrollByView[win.__etxCurrentView] = sc.scrollTop;
                                }}
                                win.__etxNavLockUntil = Date.now() + 800;
                            }}
                        }}
                        function unlockOnUserScroll() {{
                            win.__etxNavLockUntil = 0;
                        }}

                        doc.addEventListener('pointerdown', lockBeforeAction, {{ passive: true, capture: true }});
                        doc.addEventListener('click', lockBeforeAction, {{ passive: true, capture: true }});
                        doc.addEventListener('wheel', unlockOnUserScroll, {{ passive: true, capture: true }});
                        doc.addEventListener('touchmove', unlockOnUserScroll, {{ passive: true, capture: true }});
                        doc.addEventListener('scroll', saveScroll, {{ passive: true, capture: true }});
                        win.addEventListener('scroll', saveScroll, {{ passive: true }});

                        win.__etxOnViewChange = function(nextView, nonce) {{
                            if (win.__etxLastNonce === nonce && win.__etxCurrentView === nextView) {{
                                return;
                            }}
                            win.__etxLastNonce = nonce;
                            const saved = win.__etxScrollByView[nextView];
                            const targetTop = typeof saved === 'number' ? saved : 0;

                            win.__etxRestoring = true;
                            win.__etxCurrentView = nextView;

                            function applyScroll() {{
                                const sc = getScroller();
                                if (sc) sc.scrollTop = targetTop;
                                if (win.scrollTo) win.scrollTo(0, targetTop);
                            }}

                            applyScroll();
                            win.requestAnimationFrame(applyScroll);
                            win.setTimeout(applyScroll, 60);
                            win.setTimeout(applyScroll, 180);
                            win.setTimeout(function() {{
                                win.__etxRestoring = false;
                            }}, 260);
                        }};
                    }})();
                `;
                doc.head.appendChild(s);
            }}

            if (typeof win.__etxOnViewChange === 'function') {{
                win.__etxOnViewChange({view_json}, {nonce});
            }}
        }})();
        </script>
        """,
        height=0,
    )
