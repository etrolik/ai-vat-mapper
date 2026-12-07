"""Streamlit web demo of the AI-assisted VAT tax-code mapper.

The app opens on an EU-27 dashboard. Pick a country (map, card or select box)
to go to a short 3-step flow: add invoice lines, map tax codes, review results.

    streamlit run app.py

This is a DEMO for learning. It is not tax advice.
"""

from __future__ import annotations

import os
import re
import tempfile
from pathlib import Path

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st
from dotenv import load_dotenv

from vat_mapper.catalog import load_catalog
from vat_mapper.countries import GENERIC_SAMPLE, get_country, list_countries
from vat_mapper.llm import build_llm_client
from vat_mapper.pipeline import map_invoices
from vat_mapper.report import results_to_dataframe, write_report
from vat_mapper.validate import MIN_ACCEPT_CONFIDENCE, STATUS_OK

PROJECT_ROOT = Path(__file__).resolve().parent
load_dotenv(PROJECT_ROOT / ".env")

# ISO-3 codes for the Plotly Europe choropleth (module code GR = Greece).
ISO3 = {
    "AT": "AUT", "BE": "BEL", "BG": "BGR", "CY": "CYP", "CZ": "CZE", "DE": "DEU",
    "DK": "DNK", "EE": "EST", "ES": "ESP", "FI": "FIN", "FR": "FRA", "GR": "GRC",
    "HR": "HRV", "HU": "HUN", "IE": "IRL", "IT": "ITA", "LT": "LTU", "LU": "LUX",
    "LV": "LVA", "MT": "MLT", "NL": "NLD", "PL": "POL", "PT": "PRT", "RO": "ROU",
    "SE": "SWE", "SI": "SVN", "SK": "SVK",
}
ISO3_TO_CC = {v: k for k, v in ISO3.items()}
DATE_RE = re.compile(r"(\d{4}-\d{2}-\d{2})")

# ---------------------------------------------------------------------------
# Translations (UI labels only)
# ---------------------------------------------------------------------------
T = {
    "en": {
        "page_title": "AI-assisted VAT mapper (demo)",
        "app_name": "EU VAT tax-code mapper",
        "demo_banner": (
            "Demo for learning – not tax advice. Invoice lines and tax-code catalogs are fictional / "
            "indicative. Rates and return boxes must be checked against current law before any real use."
        ),
        "what_it_does": (
            "This tool helps you see which VAT tax code and return box an invoice line would map to "
            "in each EU country. You pick the country of the reporting business, add a few invoice "
            "lines (or use the built-in sample), and the app applies EU place-of-supply rules, suggests "
            "a code and rate, and checks the result against that country's catalog. Nothing is filed "
            "with a tax authority – it is a portfolio demonstration on example data."
        ),
        "kpi_countries": "Countries",
        "kpi_verified": "Verified return forms",
        "kpi_changes": "Rate-change dates (2025–2026)",
        "kpi_help_countries": "One module per EU Member State.",
        "kpi_help_verified": "Return boxes checked against the official national form or guidance.",
        "kpi_help_changes": "Distinct country-and-date events modelled in the modules.",
        "map_title": "Standard VAT rates across the EU",
        "color_by": "Colour the map by",
        "color_rate": "Standard VAT rate",
        "color_status": "Return-box status",
        "verified": "Verified",
        "indicative": "Indicative",
        "recent_title": "Recent rate changes",
        "recent_empty": "No dated rate changes are recorded in the modules.",
        "choose_country": "Choose a country",
        "jump_label": "Or jump to a country",
        "jump_placeholder": "Select a country…",
        "open": "Open",
        "card_open": "Open",
        "std_rate": "Standard rate",
        "back": "← Back to dashboard",
        "source": "Official source",
        "rates": "Current rates",
        "step1": "Step 1 — Add invoice lines",
        "step2": "Step 2 — Map tax codes",
        "step3": "Step 3 — Results",
        "use_sample": "Use sample data",
        "use_generic": "Use the generic EU sample",
        "upload": "Or upload your own CSV / XLSX",
        "upload_help": (
            "Required columns: invoice_id, line_no, transaction_type (sale/purchase), document_date, "
            "supplier_country, customer_country, b2b_b2c, goods_or_services (goods/services), "
            "description, net_amount."
        ),
        "sample_loaded": "Sample loaded",
        "file_loaded": "File loaded",
        "map_button": "Map tax codes",
        "need_data": "Add invoice lines in step 1 first.",
        "mock_info": "MOCK mode: no AI model was called. Suggestions come from rules plus a small keyword helper.",
        "kpi_ok": "Accepted (OK)",
        "kpi_review": "For review",
        "kpi_net": "Total net",
        "chart_title": "Status of mapped lines",
        "filter": "Show",
        "filter_all": "All",
        "filter_review": "Only for review",
        "filter_ok": "Only OK",
        "download": "Download Excel report",
        "inspect": "Inspect one line (justification and flags)",
        "invoice": "Invoice",
        "advanced": "Advanced",
        "llm_mode": "Suggestion mode",
        "mode_mock": "Mock (offline, no API)",
        "mode_openai": "OpenAI (real model)",
        "openai_warn": (
            "Invoice descriptions are sent to the OpenAI API. Use only example data or data you are "
            "allowed to share (GDPR / RODO)."
        ),
        "api_key": "OPENAI_API_KEY (optional if set in .env)",
        "key_ok": "An API key is available.",
        "key_missing": "No OPENAI_API_KEY found. Add it in .env or paste it above, or stay in Mock mode.",
        "min_conf": "Minimum confidence to auto-accept",
        "min_conf_help": "Lines below this are flagged for manual review.",
        "module_details": "Rates, catalog and sources",
        "not_verified": "Not verified in this module",
        "check_before": "Check before use",
        "footer": "Demo / educational project – not tax advice. Check rates and return boxes before any real use.",
        "lang": "Language",
        "map_caption": "Click a country on the map, or use a card or the list below. Cyprus and Malta are easier to pick from the cards.",
        "hover_rate": "Standard rate",
        "hover_status": "Return boxes",
    },
    "pl": {
        "page_title": "Asystent mapowania kodów VAT (demo)",
        "app_name": "Maper kodów VAT w UE",
        "demo_banner": (
            "Demo szkoleniowe – to nie jest porada podatkowa. Linie faktur i katalogi kodów są przykładowe / "
            "orientacyjne. Stawki i pola deklaracji trzeba sprawdzić z aktualnymi przepisami przed realnym użyciem."
        ),
        "what_it_does": (
            "To narzędzie pokazuje, jaki kod VAT i jakie pole deklaracji pasowałyby do linii faktury "
            "w wybranym kraju UE. Wybierasz kraj raportującej firmy, dodajesz kilka linii (albo korzystasz "
            "z gotowego przykładu), a aplikacja stosuje unijne zasady miejsca świadczenia, proponuje kod "
            "i stawkę oraz sprawdza wynik wobec katalogu tego kraju. Nic nie jest wysyłane do urzędu – "
            "to demonstracja portfolio na danych przykładowych."
        ),
        "kpi_countries": "Kraje",
        "kpi_verified": "Zweryfikowane formularze",
        "kpi_changes": "Daty zmian stawek (2025–2026)",
        "kpi_help_countries": "Jeden moduł na każde państwo członkowskie UE.",
        "kpi_help_verified": "Pola deklaracji sprawdzone z oficjalnym formularzem lub instrukcją.",
        "kpi_help_changes": "Odrębne zdarzenia kraj–data zapisane w modułach.",
        "map_title": "Stawki podstawowe VAT w UE",
        "color_by": "Kolor mapy według",
        "color_rate": "Stawka podstawowa VAT",
        "color_status": "Status pól deklaracji",
        "verified": "Zweryfikowane",
        "indicative": "Orientacyjne",
        "recent_title": "Ostatnie zmiany stawek",
        "recent_empty": "W modułach nie zapisano datowanych zmian stawek.",
        "choose_country": "Wybierz kraj",
        "jump_label": "Albo przejdź do kraju",
        "jump_placeholder": "Wybierz kraj…",
        "open": "Otwórz",
        "card_open": "Otwórz",
        "std_rate": "Stawka podstawowa",
        "back": "← Powrót do pulpitu",
        "source": "Źródło oficjalne",
        "rates": "Aktualne stawki",
        "step1": "Krok 1 — Dodaj linie faktur",
        "step2": "Krok 2 — Mapuj kody VAT",
        "step3": "Krok 3 — Wyniki",
        "use_sample": "Użyj danych przykładowych",
        "use_generic": "Użyj ogólnego przykładu UE",
        "upload": "Albo wczytaj własny plik CSV / XLSX",
        "upload_help": (
            "Wymagane kolumny: invoice_id, line_no, transaction_type (sale/purchase), document_date, "
            "supplier_country, customer_country, b2b_b2c, goods_or_services (goods/services), "
            "description, net_amount."
        ),
        "sample_loaded": "Wczytano przykład",
        "file_loaded": "Wczytano plik",
        "map_button": "Mapuj kody VAT",
        "need_data": "Najpierw dodaj linie faktur w kroku 1.",
        "mock_info": "Tryb MOCK: model AI nie był wywoływany. Propozycje pochodzą z reguł i prostej podpowiedzi słów kluczowych.",
        "kpi_ok": "Zaakceptowane (OK)",
        "kpi_review": "Do weryfikacji",
        "kpi_net": "Suma netto",
        "chart_title": "Status zmapowanych linii",
        "filter": "Pokaż",
        "filter_all": "Wszystkie",
        "filter_review": "Tylko do weryfikacji",
        "filter_ok": "Tylko OK",
        "download": "Pobierz raport Excel",
        "inspect": "Podgląd jednej linii (uzasadnienie i flagi)",
        "invoice": "Faktura",
        "advanced": "Zaawansowane",
        "llm_mode": "Tryb propozycji",
        "mode_mock": "Mock (offline, bez API)",
        "mode_openai": "OpenAI (prawdziwy model)",
        "openai_warn": (
            "Opisy faktur są wysyłane do API OpenAI. Używaj tylko danych przykładowych albo takich, "
            "którymi wolno się dzielić (RODO / GDPR)."
        ),
        "api_key": "OPENAI_API_KEY (opcjonalnie, jeśli jest w .env)",
        "key_ok": "Klucz API jest dostępny.",
        "key_missing": "Brak OPENAI_API_KEY. Dodaj go w .env lub wklej powyżej, albo zostań w trybie Mock.",
        "min_conf": "Minimalna pewność do automatycznej akceptacji",
        "min_conf_help": "Linie poniżej tego progu trafiają do weryfikacji ręcznej.",
        "module_details": "Stawki, katalog i źródła",
        "not_verified": "Niezweryfikowane w tym module",
        "check_before": "Sprawdź przed użyciem",
        "footer": "Projekt demo / edukacyjny – to nie jest porada podatkowa. Sprawdź stawki i pola deklaracji przed realnym użyciem.",
        "lang": "Język",
        "map_caption": "Kliknij kraj na mapie albo wybierz kartę lub listę poniżej. Cypr i Maltę łatwiej wybrać z kart.",
        "hover_rate": "Stawka podstawowa",
        "hover_status": "Pola deklaracji",
    },
}


def t(key: str) -> str:
    lang = st.session_state.get("lang", "en")
    return T.get(lang, T["en"]).get(key, T["en"][key])


def flag(cc: str) -> str:
    return "".join(chr(0x1F1E6 + ord(ch) - ord("A")) for ch in cc.upper())


def rates_label(country) -> str:
    rates = sorted((r for r in country.rates_on("2026-12-06") if r > 0), reverse=True)
    return " / ".join(f"{r:g}%" for r in rates)


def form_short(country) -> str:
    name = country.return_name or country.code
    return name.split(" – ")[0]


def source_url(country) -> str:
    src = country.return_boxes_source or {}
    return src.get("url") or ""


def country_label(country, lang: str | None = None) -> str:
    lang = lang or st.session_state.get("lang", "en")
    name = country.name_pl if lang == "pl" else country.name_en
    return f"{flag(country.code)}  {name}"


# ---------------------------------------------------------------------------
# Rate-change digest (from each module; DE/IE come from date-dependent rules)
# ---------------------------------------------------------------------------
def _de_ie_changes() -> list[tuple[str, str, str]]:
    return [
        ("2026-01-01", "DE", "Restaurant and catering food is 7% (drinks stay 19%)."),
        ("2026-07-01", "IE", "Restaurant, catering, hot takeaway and hairdressing 13.5% → 9%."),
    ]


def collect_rate_changes(configs: dict) -> list[tuple[str, str, str]]:
    """Unique (date, country, text) events, newest first."""
    grouped: dict[tuple[str, str], list[str]] = {}
    for cc, cfg in configs.items():
        for text in cfg.rates_source.get("changes_2025_2026") or []:
            found = re.search(r"from (\d{4}-\d{2}-\d{2})", text) or DATE_RE.search(text)
            if found:
                grouped.setdefault((found.group(1), cc), []).append(text.rstrip("."))
    for date, cc, text in _de_ie_changes():
        grouped.setdefault((date, cc), []).append(text)
    rows = []
    for (date, cc), texts in grouped.items():
        if len(texts) == 1:
            summary = texts[0]
        else:
            summary = texts[0] + f" (+{len(texts) - 1} more)"
        rows.append((date, cc, summary))
    rows.sort(key=lambda r: (r[0], r[1]), reverse=True)
    return rows


def status_style(value: str) -> str:
    if value == STATUS_OK:
        return "background-color: #C6EFCE"
    return "background-color: #FFC7CE"


# ---------------------------------------------------------------------------
# Page chrome
# ---------------------------------------------------------------------------
st.set_page_config(page_title="AI-assisted VAT mapper (demo)", page_icon="🧾", layout="wide")

if "lang" not in st.session_state:
    st.session_state.lang = "en"
if "view" not in st.session_state:
    st.session_state.view = "dashboard"
if "country_code" not in st.session_state:
    st.session_state.country_code = None

CODES = list_countries()
CONFIGS = {cc: get_country(cc) for cc in CODES}
CHANGES = collect_rate_changes(CONFIGS)
N_VERIFIED = sum(1 for c in CONFIGS.values() if c.return_boxes_verified)


def go_to(cc: str) -> None:
    st.session_state.view = "country"
    st.session_state.country_code = cc
    st.session_state.pop("run", None)
    st.session_state.pop("input_kind", None)
    st.session_state.pop("upload_path", None)


def go_dashboard() -> None:
    st.session_state.view = "dashboard"
    st.session_state.pop("jump_cc", None)
    st.session_state.pop("_auto_open", None)


def language_bar() -> None:
    left, right = st.columns([5, 1])
    with right:
        current = 0 if st.session_state.lang == "en" else 1
        choice = st.radio(
            t("lang"),
            ["EN", "PL"],
            index=current,
            horizontal=True,
            label_visibility="collapsed",
            key="lang_radio",
        )
        st.session_state.lang = "en" if choice == "EN" else "pl"


def render_disclaimer() -> None:
    st.warning(t("demo_banner"))


# ---------------------------------------------------------------------------
# Dashboard
# ---------------------------------------------------------------------------
def build_map(color_by: str):
    rows = []
    for cc, cfg in CONFIGS.items():
        status = t("verified") if cfg.return_boxes_verified else t("indicative")
        rows.append(
            {
                "cc": cc,
                "iso3": ISO3[cc],
                "name": cfg.name_pl if st.session_state.lang == "pl" else cfg.name_en,
                "standard_rate": cfg.standard_rate,
                "status": status,
                "verified_num": 1 if cfg.return_boxes_verified else 0,
            }
        )
    frame = pd.DataFrame(rows)
    if color_by == t("color_status"):
        fig = px.choropleth(
            frame,
            locations="iso3",
            color="status",
            hover_name="name",
            hover_data={"iso3": False, "standard_rate": True, "status": True, "verified_num": False, "cc": False, "name": False},
            color_discrete_map={t("verified"): "#1F4E79", t("indicative"): "#C47B17"},
        )
        fig.update_layout(legend_title_text="")
    else:
        fig = px.choropleth(
            frame,
            locations="iso3",
            color="standard_rate",
            hover_name="name",
            hover_data={"iso3": False, "standard_rate": True, "status": True, "verified_num": False, "cc": False, "name": False},
            color_continuous_scale="Blues",
            range_color=(17, 27),
        )
        fig.update_coloraxes(colorbar_title=t("hover_rate") + " %")
    fig.update_geos(
        visible=False,
        showframe=False,
        showcoastlines=False,
        showland=True,
        landcolor="#E6EBF1",
        bgcolor="rgba(0,0,0,0)",
        lataxis_range=[34, 72],
        lonaxis_range=[-12, 36],
        fitbounds="locations",
    )
    fig.update_layout(
        margin=dict(l=0, r=0, t=0, b=0),
        height=460,
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        font=dict(color="#1B2430"),
    )
    fig.update_traces(
        hovertemplate="<b>%{hovertext}</b><br>"
        + t("hover_rate")
        + ": %{customdata[0]:g}%<br>"
        + t("hover_status")
        + ": %{customdata[1]}<extra></extra>"
    )
    return fig


def render_dashboard() -> None:
    language_bar()
    st.title(t("app_name"))
    render_disclaimer()
    st.write(t("what_it_does"))

    k1, k2, k3 = st.columns(3)
    k1.metric(t("kpi_countries"), "27", help=t("kpi_help_countries"))
    k2.metric(t("kpi_verified"), str(N_VERIFIED), help=t("kpi_help_verified"))
    k3.metric(t("kpi_changes"), str(len(CHANGES)), help=t("kpi_help_changes"))

    map_col, list_col = st.columns([3, 2], vertical_alignment="top")
    with map_col:
        st.subheader(t("map_title"))
        color_by = st.radio(
            t("color_by"),
            [t("color_rate"), t("color_status")],
            horizontal=True,
            key="map_color",
        )
        event = st.plotly_chart(
            build_map(color_by),
            width="stretch",
            on_select="rerun",
            selection_mode="points",
            key="eu_map",
            config={"displayModeBar": False},
        )
        st.caption(t("map_caption"))
        points = getattr(getattr(event, "selection", None), "points", None) or []
        if points:
            loc = points[0].get("location")
            cc = ISO3_TO_CC.get(loc)
            if cc:
                go_to(cc)
                st.rerun()

    with list_col:
        st.subheader(t("recent_title"))
        if not CHANGES:
            st.caption(t("recent_empty"))
        else:
            lines = []
            for date, cc, text in CHANGES:
                cfg = CONFIGS[cc]
                name = cfg.name_pl if st.session_state.lang == "pl" else cfg.name_en
                lines.append(f"**{date}** · {flag(cc)} {name} ({cc})  \n{text}")
            st.markdown("\n\n".join(lines))

    st.subheader(t("choose_country"))
    jump_col, btn_col = st.columns([4, 1], vertical_alignment="bottom")
    with jump_col:
        picked = st.selectbox(
            t("jump_label"),
            CODES,
            index=None,
            placeholder=t("jump_placeholder"),
            format_func=lambda cc: f"{flag(cc)}  {CONFIGS[cc].name_pl if st.session_state.lang == 'pl' else CONFIGS[cc].name_en}  ·  {CONFIGS[cc].standard_rate:g}%",
            key="jump_cc",
        )
    with btn_col:
        if st.button(t("open"), type="primary", disabled=not picked, width="stretch"):
            go_to(picked)
            st.rerun()
    if picked and st.session_state.get("_auto_open") != picked:
        # Selecting a country in the list is enough – the Open button is a fallback.
        st.session_state._auto_open = picked
        go_to(picked)
        st.rerun()

    cols = st.columns(6)
    for i, cc in enumerate(CODES):
        cfg = CONFIGS[cc]
        with cols[i % 6]:
            badge = "✓ " + t("verified") if cfg.return_boxes_verified else "• " + t("indicative")
            name = cfg.name_pl if st.session_state.lang == "pl" else cfg.name_en
            st.markdown(
                f"<div style='font-size:1.6rem;line-height:1'>{flag(cc)}</div>"
                f"<div style='font-weight:600;margin-top:0.2rem'>{name}</div>"
                f"<div style='color:#4A5568;font-size:0.85rem'>{t('std_rate')} {cfg.standard_rate:g}%</div>"
                f"<div style='color:#4A5568;font-size:0.8rem'>{badge}</div>",
                unsafe_allow_html=True,
            )
            if st.button(f"{t('card_open')} {cc}", key=f"card_{cc}", width="stretch"):
                go_to(cc)
                st.rerun()

    st.caption(t("footer"))


# ---------------------------------------------------------------------------
# Country view
# ---------------------------------------------------------------------------
def current_input_path(country):
    kind = st.session_state.get("input_kind")
    if kind == "sample_country":
        return country.sample_invoices_path
    if kind == "sample_generic":
        return PROJECT_ROOT / GENERIC_SAMPLE
    if kind == "upload":
        path = st.session_state.get("upload_path")
        return Path(path) if path else None
    return None


def render_country() -> None:
    language_bar()
    cc = st.session_state.country_code or "PL"
    country = CONFIGS[cc]

    top, _ = st.columns([2, 5])
    with top:
        if st.button(t("back"), key="back_dash"):
            go_dashboard()
            st.rerun()

    badge = f"✅ {t('verified')}" if country.return_boxes_verified else f"⚠️ {t('indicative')}"
    st.title(f"{flag(cc)}  {country.name_pl if st.session_state.lang == 'pl' else country.name_en}")
    meta_l, meta_r = st.columns([3, 2])
    with meta_l:
        st.markdown(f"**{t('rates')}:** {rates_label(country)}")
        st.markdown(f"**{form_short(country)}** · {badge}")
    with meta_r:
        url = source_url(country)
        if url:
            st.markdown(f"[{t('source')}]({url})")
        st.caption(country.return_boxes_note or "")

    with st.expander(t("module_details")):
        st.markdown(f"**{form_short(country)}** — {country.return_name}")
        st.dataframe(
            pd.DataFrame(country.rates).rename(columns={"rate": "rate %", "label": "label"}),
            hide_index=True,
            width="stretch",
        )
        source = country.rates_source
        st.markdown(f"**Rates source:** {source.get('url', 'n/a')}  \n**Checked on:** {source.get('checked_on', 'n/a')}")
        if country.unverified:
            st.markdown("**" + t("not_verified") + ":**  \n" + "  \n".join(f"- {u}" for u in country.unverified))
        st.warning(f"{t('check_before')}: {country.check_before_use}")
        catalog = load_catalog(country.catalog_path)
        st.markdown(f"**Tax-code catalog ({len(catalog)} codes):**")
        st.dataframe(
            pd.DataFrame(
                [
                    {
                        "code": c.code,
                        "rate %": c.rate,
                        "side": c.side,
                        "treatment": c.treatment,
                        "return boxes": c.return_boxes,
                        "valid": f"{c.valid_from or ''} – {c.valid_to or ''}" if (c.valid_from or c.valid_to) else "",
                        "description": c.description_pl if st.session_state.lang == "pl" else c.description_en,
                    }
                    for c in catalog.values()
                ]
            ),
            hide_index=True,
            width="stretch",
        )

    with st.expander(t("advanced")):
        mode_label = st.radio(
            t("llm_mode"),
            [t("mode_mock"), t("mode_openai")],
            help=t("openai_warn"),
            key="llm_mode_radio",
        )
        mode = "openai" if mode_label == t("mode_openai") else "mock"
        if mode == "openai":
            st.caption("⚠️ " + t("openai_warn"))
            typed_key = st.text_input(
                t("api_key"),
                type="password",
                help="Kept only in this running process; never written to disk by this app.",
                key="api_key_input",
            )
            if typed_key:
                os.environ["OPENAI_API_KEY"] = typed_key
            if os.getenv("OPENAI_API_KEY"):
                st.success(t("key_ok"))
            else:
                st.error(t("key_missing"))
        else:
            st.session_state["llm_mode_value"] = "mock"
        min_conf = st.slider(
            t("min_conf"),
            min_value=0.0,
            max_value=1.0,
            value=float(MIN_ACCEPT_CONFIDENCE),
            step=0.05,
            help=t("min_conf_help"),
            key="min_conf",
        )
    mode = "openai" if st.session_state.get("llm_mode_radio") == t("mode_openai") else "mock"
    min_conf = float(st.session_state.get("min_conf", MIN_ACCEPT_CONFIDENCE))

    render_disclaimer()

    # Step 1
    st.subheader(t("step1"))
    has_own = country.sample_invoices_file != GENERIC_SAMPLE
    b1, b2, _ = st.columns([2, 2, 3])
    with b1:
        if st.button(t("use_sample"), type="secondary", width="stretch", key="use_sample"):
            st.session_state.input_kind = "sample_country" if has_own else "sample_generic"
            st.session_state.pop("run", None)
    with b2:
        if has_own and st.button(t("use_generic"), width="stretch", key="use_generic"):
            st.session_state.input_kind = "sample_generic"
            st.session_state.pop("run", None)
    st.caption(t("upload"))
    st.caption(t("upload_help"))
    uploaded = st.file_uploader("Invoice file", type=["csv", "xlsx", "xls"], label_visibility="collapsed")
    if uploaded is not None:
        suffix = Path(uploaded.name).suffix.lower()
        with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as handle:
            handle.write(uploaded.getvalue())
            st.session_state.upload_path = handle.name
            st.session_state.input_kind = "upload"
            st.session_state.pop("run", None)

    input_path = current_input_path(country)
    if input_path is not None:
        kind = st.session_state.get("input_kind")
        if kind == "sample_generic":
            st.success(
                f"{t('sample_loaded')}: `{GENERIC_SAMPLE}` — 'HOME' → {country.code}."
            )
        elif kind == "sample_country":
            st.success(f"{t('sample_loaded')}: `{input_path.relative_to(PROJECT_ROOT)}`")
        else:
            st.success(t("file_loaded"))

    # Step 2
    st.subheader(t("step2"))
    if input_path is None:
        st.caption(t("need_data"))
    run_clicked = st.button(t("map_button"), type="primary", disabled=input_path is None, key="map_codes")

    if run_clicked and input_path is not None:
        try:
            client = build_llm_client(mode)
            with st.spinner("…"):
                results, _, client = map_invoices(
                    invoices_path=input_path,
                    country=country,
                    llm_client=client,
                    min_confidence=min_conf,
                    write=False,
                )
                with tempfile.TemporaryDirectory() as tmp:
                    report_file = write_report(
                        results, Path(tmp) / "vat_mapping_report.xlsx", llm_mode=client.mode, country=country
                    )
                    report_bytes = report_file.read_bytes()
            st.session_state["run"] = {
                "country": country.code,
                "mode": client.mode,
                "frame": results_to_dataframe(results, country),
                "boxes_verified": country.return_boxes_verified,
                "excel": report_bytes,
            }
        except Exception as exc:  # show a friendly message instead of a stack trace
            st.session_state.pop("run", None)
            st.error(f"Could not run the mapping: {exc}")

    # Step 3
    run = st.session_state.get("run")
    if run and run.get("country") == country.code:
        frame: pd.DataFrame = run["frame"]
        st.subheader(t("step3"))
        if run["mode"] == "MOCK":
            st.info(t("mock_info"))
        ok_count = int((frame["status"] == STATUS_OK).sum())
        review_count = len(frame) - ok_count
        total_net = float(frame["net_amount"].sum())
        currency = frame["currency"].iloc[0] if "currency" in frame.columns and len(frame) else ""
        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Lines", len(frame))
        c2.metric(t("kpi_ok"), ok_count)
        c3.metric(t("kpi_review"), review_count)
        c4.metric(t("kpi_net"), f"{total_net:,.2f} {currency}".strip())

        chart_col, _ = st.columns([2, 3])
        with chart_col:
            chart = go.Figure(
                go.Bar(
                    x=[t("kpi_ok"), t("kpi_review")],
                    y=[ok_count, review_count],
                    marker_color=["#2E7D4F", "#C4473A"],
                    text=[ok_count, review_count],
                    textposition="outside",
                )
            )
            chart.update_layout(
                title=t("chart_title"),
                height=260,
                margin=dict(l=10, r=10, t=40, b=10),
                yaxis_title=None,
                xaxis_title=None,
                paper_bgcolor="rgba(0,0,0,0)",
                plot_bgcolor="rgba(0,0,0,0)",
                showlegend=False,
                yaxis=dict(range=[0, max(ok_count, review_count, 1) * 1.25]),
            )
            st.plotly_chart(chart, width="stretch", config={"displayModeBar": False})

        show = st.radio(
            t("filter"),
            [t("filter_all"), t("filter_review"), t("filter_ok")],
            horizontal=True,
            key="result_filter",
        )
        view = frame
        if show == t("filter_review"):
            view = frame[frame["status"] != STATUS_OK]
        elif show == t("filter_ok"):
            view = frame[frame["status"] == STATUS_OK]

        columns = [
            "invoice_id", "description", "net_amount", "rule_treatment", "suggested_tax_code",
            "suggested_rate", "return_boxes", "return_boxes_status", "confidence", "status", "flags",
        ]
        st.dataframe(
            view[columns]
            .style.map(status_style, subset=["status"])
            .format({"net_amount": "{:,.2f}", "suggested_rate": "{:g}", "confidence": "{:.2f}"}, na_rep=""),
            hide_index=True,
            width="stretch",
        )

        st.download_button(
            t("download"),
            data=run["excel"],
            file_name=f"vat_mapping_report_{run['country'].lower()}.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            type="primary",
        )

        with st.expander(t("inspect")):
            choice = st.selectbox(t("invoice"), list(frame["invoice_id"]), key="inspect_inv")
            row = frame[frame["invoice_id"] == choice].iloc[0]
            st.markdown(f"**Description:** {row['description']}")
            st.markdown(f"**Rule engine treatment:** `{row['rule_treatment']}`")
            st.markdown(
                f"**Suggested code:** `{row['suggested_tax_code']}` ({row['suggested_rate']}%) – boxes: {row['return_boxes']}"
            )
            st.markdown(f"**Justification:** {row['justification']}")
            st.markdown(f"**Flags:** {row['flags'] or '—'}")

    st.caption(t("footer"))


# ---------------------------------------------------------------------------
# Router
# ---------------------------------------------------------------------------
if st.session_state.view == "country" and st.session_state.country_code:
    render_country()
else:
    render_dashboard()
