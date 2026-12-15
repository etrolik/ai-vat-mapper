"""Streamlit web demo of the AI-assisted VAT tax-code mapper.

The app opens on an EU-27 dashboard. Pick a country (map, card or select box)
to go to a short 3-step flow: add invoice lines, map tax codes, review results.

    streamlit run app.py

This is a DEMO for learning. It is not tax advice.
"""

from __future__ import annotations

import hashlib
import io
import json
import os
import re
import tempfile
from pathlib import Path

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st
from dotenv import load_dotenv

from vat_mapper.automap import (
    confidence_label,
    load_mapping_file,
    mapping_to_excel,
    mapping_to_json,
    propose_mapping,
    suggest_with_llm,
)
from vat_mapper.catalog import load_catalog
from vat_mapper.erp_presets import (
    FOUND,
    FOUND_ALIAS,
    MAPPED,
    MISSING_OPTIONAL,
    MISSING_REQUIRED,
    OTHER_KEY,
    PRESET_KEYS,
    PRESET_LABELS,
    PRESET_LABELS_PL,
    PRESETS,
    SAMPLE_SUFFIX,
    describe,
    field_check,
    field_check_excel,
    input_template_excel,
    mapping_table,
    names_for,
    read_table,
)
from vat_mapper.countries import GENERIC_SAMPLE, get_country, list_countries
from vat_mapper.llm import build_llm_client
from vat_mapper import __version__
from vat_mapper.pipeline import map_invoices
from vat_mapper.regression import (
    FAIL,
    MISSING,
    PASS,
    cause_counts,
    compare_results,
    generate_pack,
    load_actual,
    rules_snapshot,
    actual_template,
    normalize_actual,
    sample_actual_results,
    scenario_pack_csv,
    scenario_pack_excel,
    short_cause,
    summarize,
    write_test_report,
)
from vat_mapper.report import results_to_dataframe, write_report
from vat_mapper.tabular import MAX_UPLOAD_MB, PROFILE_ROWS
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
            "description, net_amount – or the field names of the selected system (e.g. BELNR, MWSKZ in SAP). "
            "A row of readable descriptions above the header is skipped automatically."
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
            "description, net_amount – albo nazwy pól wybranego systemu (np. BELNR, MWSKZ w SAP). "
            "Wiersz opisów nad nagłówkiem jest pomijany automatycznie."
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


# Labels of the Tax Engine Regression Testing page (v3.4).
T["en"].update(
    {
        "rt_nav_title": "🧪 New: Tax Engine Regression Testing",
        "rt_nav_text": (
            "Connectors between SAP / Oracle and tax engines (Vertex, ONESOURCE, Avalara) are standard - proving "
            "that the engine still returns the right VAT after a configuration change, a rate update or an "
            "S/4HANA migration is not. Generate EU-27 test scenarios, compare the engine's answers and get a "
            "pass/fail report with likely causes."
        ),
        "rt_open": "Open regression testing",
        "rt_title": "Tax Engine Regression Testing",
        "rt_intro": (
            "Check that a tax engine or ERP still determines VAT correctly. Step 1 builds a scenario pack of key "
            "EU VAT cases with the expected tax code, rate, reverse-charge flag, return boxes and invoice wording "
            "from this app's country modules. Step 2 loads the engine's actual results. Step 3 compares them "
            "scenario by scenario and explains the likely cause of each failure."
        ),
        "rt_snapshot": "Rules snapshot",
        "rt_snapshot_text": (
            "expected outcomes come from the country modules (rates from EU TEDB, return boxes from official "
            "forms where verified). Rules change - check before use."
        ),
        "rt_step1": "Step 1 — Generate the scenario pack",
        "rt_scope": "Reporting country",
        "rt_all": "All EU-27 countries",
        "rt_k_scen": "Scenarios",
        "rt_k_countries": "Countries",
        "rt_k_types": "Scenario types",
        "rt_dl_pack_xlsx": "Download scenario pack (Excel)",
        "rt_dl_pack_csv": "Download scenario pack (CSV)",
        "rt_pack_caption": (
            "The Excel pack has a Scenarios sheet for your test harness, an empty Actual_results sheet to fill "
            "and an About sheet with the snapshot date."
        ),
        "rt_step2": "Step 2 — Load the tax engine's actual results",
        "rt_use_sample": "Use sample engine results (with deliberate errors)",
        "rt_upload": "Or upload a CSV / XLSX export from your tax engine or ERP",
        "rt_upload_help": (
            "Columns: scenario_id, actual_tax_code, actual_rate, actual_reverse_charge (Y/N). Common names such "
            "as tax_code, rate or rc_flag are accepted."
        ),
        "rt_sample_loaded": "Sample engine export loaded: mostly correct, with realistic mistakes (missed rate changes, missing reverse charge, wrong place of supply, wrong code mapping, a scenario not run).",
        "rt_file_loaded": "Actual results file loaded",
        "rt_step3": "Step 3 — Compare expected vs actual",
        "rt_run": "Run regression test",
        "rt_need": "Load actual results in step 2 first.",
        "rt_passed": "Passed",
        "rt_failed": "Failed",
        "rt_not_run": "Not run",
        "rt_pass_rate": "Pass rate",
        "rt_map_title": "Pass rate by country",
        "rt_causes": "Likely causes of failures",
        "rt_no_fail": "All scenarios passed.",
        "rt_show": "Show",
        "rt_show_fail": "Only failures",
        "rt_show_all": "All scenarios",
        "rt_download": "Download test report (Excel)",
        "rt_inspect": "Inspect a scenario",
        "rt_error": "Could not read the actual results",
    }
)
T["pl"].update(
    {
        "rt_nav_title": "🧪 Nowość: testy regresji tax engine'u",
        "rt_nav_text": (
            "Konektory SAP / Oracle do tax engine'ów (Vertex, ONESOURCE, Avalara) są standardem - sprawdzenie, "
            "czy po zmianie konfiguracji, aktualizacji stawek lub migracji do S/4HANA engine dalej zwraca "
            "właściwy VAT, już nie. Wygeneruj scenariusze testowe dla UE-27, porównaj odpowiedzi engine'u i "
            "pobierz raport z wynikiem i prawdopodobną przyczyną błędów."
        ),
        "rt_open": "Otwórz testy regresji",
        "rt_title": "Testy regresji tax engine'u",
        "rt_step1": "Krok 1 — Wygeneruj pakiet scenariuszy",
        "rt_scope": "Kraj podatnika",
        "rt_all": "Wszystkie kraje UE-27",
        "rt_step2": "Krok 2 — Wczytaj wyniki z tax engine'u",
        "rt_use_sample": "Użyj przykładowych wyników (z celowymi błędami)",
        "rt_step3": "Krok 3 — Porównaj oczekiwane i rzeczywiste",
        "rt_run": "Uruchom test regresji",
        "rt_passed": "Zgodne",
        "rt_failed": "Błędne",
        "rt_not_run": "Brak wyniku",
        "rt_pass_rate": "Zgodność",
        "rt_download": "Pobierz raport testów (Excel)",
    }
)


# Labels of the source-system / field-mapping features (v3.5).
T["en"].update(
    {
        "sys_select": "Source / target system",
        "sys_help": "Field names used to read your file and to write templates and reports. Generic = the app's own layout. Other = any file, matched by smart auto-mapping.",
        "sys_name": "System and version (optional)",
        "sys_name_ph": "e.g. Microsoft Dynamics 365 F&O, SAP Business One, NetSuite",
        "privacy": "🔒 Uploaded files are processed only in this session's memory and are not stored by the app. Use example or anonymised data.",
        "tpl_xlsx": "Download empty input template (Excel)",
        "tpl_own": "Download template in your column names (Excel)",
        "desc_row": "Readable description row above the field names in Excel exports",
        "sample_auto": "Sample data for {system} loaded automatically",
        "sample_auto_tail": "example data – upload your own file to replace it",
        "fc_title": "Field check",
        "fc_ok": "All required fields found – ready for analysis.",
        "fc_missing": "Missing required fields – add these columns to the file (or map them) to continue:",
        "fc_extra": "Columns not recognised (ignored)",
        "fc_context": "Known context fields (not used by the analysis)",
        "fc_detected": "The headers look like **{detected}**, not **{selected}**.",
        "fc_switch": "Switch to {detected}",
        "fc_download": "Download field check (Excel)",
        "colmap_title": "Proposed column mapping – change the 'File column' where needed",
        "map_help": "Matched by header synonyms (EN / PL / DE and SAP, Oracle, Dynamics, NetSuite, JDE-style names) and by the content of the first {n:,} rows (country codes, VAT number patterns, dates, amounts, rates, flags). Confidence: high ≥ 0.75, medium ≥ 0.5. Works without any API key.",
        "map_dl_json": "Download mapping (JSON)",
        "map_dl_xlsx": "Download mapping (Excel)",
        "map_upload": "Reuse a saved mapping file (JSON / Excel)",
        "map_loaded": "Saved mapping applied",
        "ai_button": "Ask AI for mapping suggestions",
        "ai_none": "No AI suggestion (no API key configured or no answer in time) – rules and data profiling are used.",
        "ai_ok": "AI suggestions added to the proposal",
        "sheet_pick": "Excel sheet",
        "file_info": "Read {rows:,} rows · {details}",
        "too_many": "This demo maps up to {n:,} lines at once ({rows:,} in the file). Split or filter the file.",
        "too_many_ai": "OpenAI mode is limited to {n:,} lines – switch to Mock mode or use a smaller file.",
        "read_error": "Could not read the file",
        "check_error": "Could not check the fields",
        "col_desc": "Description",
        "col_code": "Field code",
        "col_field": "App field",
        "col_req": "Required",
        "col_status": "Status",
        "col_file": "File column",
        "col_conf": "Confidence",
        "col_reason": "Why",
        "col_note": "Note",
        "map_table_title": "Field mapping of the presets",
        "rt_sys_caption": "The scenario pack, the actual-results template and the test report use the field names of the selected system.",
        "rt_tpl": "Download actual-results template (Excel)",
    }
)
T["pl"].update(
    {
        "sys_select": "System źródłowy / docelowy",
        "sys_help": "Nazwy pól używane przy wczytywaniu pliku oraz w szablonach i raportach. Ogólny = układ aplikacji. Inny = dowolny plik, dopasowany automatycznie.",
        "sys_name": "System i wersja (opcjonalnie)",
        "sys_name_ph": "np. Microsoft Dynamics 365 F&O, SAP Business One, NetSuite",
        "privacy": "🔒 Wgrane pliki są przetwarzane tylko w pamięci tej sesji i nie są zapisywane przez aplikację. Używaj danych przykładowych lub zanonimizowanych.",
        "tpl_xlsx": "Pobierz pusty szablon (Excel)",
        "tpl_own": "Pobierz szablon z Twoimi nazwami kolumn (Excel)",
        "desc_row": "Wiersz opisów nad nazwami pól w eksportach Excel",
        "sample_auto": "Automatycznie wczytano dane przykładowe dla {system}",
        "sample_auto_tail": "dane przykładowe – wgraj własny plik, aby je zastąpić",
        "fc_title": "Kontrola pól",
        "fc_ok": "Wszystkie wymagane pola są – można uruchomić analizę.",
        "fc_missing": "Brakuje wymaganych pól – dodaj te kolumny do pliku (lub je zmapuj):",
        "fc_extra": "Nierozpoznane kolumny (pomijane)",
        "fc_context": "Znane pola kontekstowe (nieużywane w analizie)",
        "fc_detected": "Nagłówki wyglądają na **{detected}**, a nie **{selected}**.",
        "fc_switch": "Przełącz na {detected}",
        "fc_download": "Pobierz kontrolę pól (Excel)",
        "colmap_title": "Proponowane mapowanie kolumn – zmień 'Kolumnę w pliku', jeśli trzeba",
        "map_help": "Dopasowanie po synonimach nagłówków (EN / PL / DE oraz nazwy w stylu SAP, Oracle, Dynamics, NetSuite, JDE) i po zawartości pierwszych {n:,} wierszy (kody krajów, wzorce numerów VAT, daty, kwoty, stawki, flagi). Pewność: wysoka ≥ 0,75, średnia ≥ 0,5. Działa bez klucza API.",
        "map_dl_json": "Pobierz mapowanie (JSON)",
        "map_dl_xlsx": "Pobierz mapowanie (Excel)",
        "map_upload": "Użyj zapisanego pliku mapowania (JSON / Excel)",
        "map_loaded": "Zastosowano zapisane mapowanie",
        "ai_button": "Poproś AI o propozycję mapowania",
        "ai_none": "Brak podpowiedzi AI (brak klucza API lub odpowiedzi na czas) – działają reguły i profilowanie danych.",
        "ai_ok": "Dodano podpowiedzi AI",
        "sheet_pick": "Arkusz Excela",
        "file_info": "Wczytano {rows:,} wierszy · {details}",
        "too_many": "To demo mapuje do {n:,} linii naraz (w pliku: {rows:,}). Podziel lub przefiltruj plik.",
        "too_many_ai": "Tryb OpenAI jest ograniczony do {n:,} linii – przełącz na Mock albo użyj mniejszego pliku.",
        "read_error": "Nie udało się wczytać pliku",
        "check_error": "Nie udało się sprawdzić pól",
        "col_desc": "Opis",
        "col_code": "Kod pola",
        "col_field": "Pole aplikacji",
        "col_req": "Wymagane",
        "col_status": "Status",
        "col_file": "Kolumna w pliku",
        "col_conf": "Pewność",
        "col_reason": "Dlaczego",
        "col_note": "Uwagi",
        "map_table_title": "Mapowanie pól w presetach",
        "rt_sys_caption": "Pakiet scenariuszy, szablon wyników i raport testów używają nazw pól wybranego systemu.",
        "rt_tpl": "Pobierz szablon wyników (Excel)",
    }
)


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


def go_regression() -> None:
    st.session_state.view = "regression"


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

    with st.container(border=True):
        text_col, button_col = st.columns([5, 1], vertical_alignment="center")
        with text_col:
            st.markdown(f"**{t('rt_nav_title')}**")
            st.caption(t("rt_nav_text"))
        with button_col:
            if st.button(t("rt_open"), type="primary", key="open_regression", width="stretch"):
                go_regression()
                st.rerun()

    with st.container(border=True):
        text_col, button_col = st.columns([5, 1], vertical_alignment="center")
        with text_col:
            st.markdown(f"**{t('is_nav_title')}**")
            st.caption(t("is_nav_text"))
        with button_col:
            if st.button(t("is_open"), type="primary", key="open_intrastat", width="stretch"):
                go_intrastat()
                st.rerun()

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

    st.caption(f"{t('footer')} · v{__version__}")


# ---------------------------------------------------------------------------
# Source / target system, field check and smart auto-mapping (v3.5) - shared by both flows
# ---------------------------------------------------------------------------
DATA_DIR = PROJECT_ROOT / "data"
MAPPER_MAX_LINES = 20_000  # mock mode; the rule engine is fast, the styled Excel report is the slow part
MAPPER_MAX_LINES_AI = 300  # OpenAI mode: one API call per line
STATUS_ICON = {FOUND: "✅", FOUND_ALIAS: "✅", MAPPED: "🔗", MISSING_REQUIRED: "❌", MISSING_OPTIONAL: "⚪"}


def preset_label(key: str) -> str:
    labels = PRESET_LABELS_PL if st.session_state.get("lang") == "pl" else PRESET_LABELS
    return labels.get(key, key)


def erp_sample_path(kind: str, preset: str) -> Path | None:
    suffix = SAMPLE_SUFFIX.get(preset)
    if not suffix:
        return None
    stem = "sample_invoices" if kind == "invoice" else "sample_tax_engine_results"
    path = DATA_DIR / f"{stem}_{suffix}.csv"
    return path if path.exists() else None


@st.cache_data(show_spinner=False, max_entries=8)
def parse_cached(digest: str, name: str, sheet, _data: bytes):
    return read_table(_data, name, sheet)


@st.cache_data(show_spinner=False, max_entries=8)
def proposals_cached(digest: str, sheet, kind: str, hints_key: str, _frame: pd.DataFrame, _hints: dict):
    return propose_mapping(_frame, kind, hints=_hints or None)


def system_selector(prefix: str, on_change) -> tuple[str, str]:
    """Source / target system select box + optional free-text system name."""
    c1, c2 = st.columns([3, 3])
    with c1:
        st.selectbox(t("sys_select"), PRESET_KEYS, format_func=preset_label, key=f"{prefix}_preset",
                     on_change=on_change, help=t("sys_help"))
    with c2:
        st.text_input(t("sys_name"), key=f"{prefix}_sysname", placeholder=t("sys_name_ph"))
    with st.expander(t("map_table_title")):
        table = mapping_table()
        table.columns = ["description", "generic"] + [PRESET_LABELS[k] for k in PRESETS if k != "generic"]
        st.dataframe(table, hide_index=True, width="stretch")
        st.caption("(field) = no standard field in that system - the generic column name is kept. "
                   + " · ".join(f"{p.label}: {p.tables}" for k, p in PRESETS.items() if k != "generic"))
    return st.session_state[f"{prefix}_preset"], st.session_state.get(f"{prefix}_sysname", "") or ""


def mapping_file_uploader(prefix: str) -> None:
    """Optional: reuse a mapping saved earlier (JSON / Excel)."""
    with st.expander(t("map_upload")):
        up = st.file_uploader(t("map_upload"), type=["json", "xlsx"], key=f"{prefix}_mapfile", label_visibility="collapsed")
        if up is not None:
            try:
                saved = load_mapping_file(up.getvalue(), up.name)
                st.session_state[f"{prefix}_saved_mapping"] = saved["fields"]
                st.success(f"{t('map_loaded')}: {len(saved['fields'])}" + (f" · {saved['system']}" if saved.get("system") else ""))
            except Exception as exc:  # friendly message instead of a stack trace
                st.error(str(exc))
        else:
            st.session_state.pop(f"{prefix}_saved_mapping", None)


def _switch_preset(prefix: str, key: str) -> None:
    st.session_state[f"{prefix}_preset"] = key


def _code(text: str) -> str:
    return f"\x60{text}\x60"


def field_check_panel(prefix: str, kind: str, data: bytes, name: str, system_name: str) -> dict | None:
    """Parse the file, (auto-)map its columns, show the field check. Returns the result or None on errors."""
    preset = st.session_state.get(f"{prefix}_preset", "generic")
    lang = st.session_state.get("lang", "en")
    digest = hashlib.md5(data).hexdigest()
    try:
        frame, info = parse_cached(digest, name, None, data)
        sheet = None
        if len(info.get("sheets") or []) > 1:
            sheet = st.selectbox(t("sheet_pick"), info["sheets"], index=info["sheets"].index(info["sheet"]),
                                 key=f"{prefix}_sheet_{digest[:8]}")
            if sheet != info["sheet"]:
                frame, info = parse_cached(digest, name, sheet, data)
    except Exception as exc:  # friendly message instead of a stack trace
        st.error(f"{t('read_error')}: {exc}")
        return None

    details = [f"{k}: {info[k]}" for k in ("delimiter", "encoding", "sheet") if info.get(k)]
    if info.get("title_rows"):
        details.append(f"title rows skipped: {info['title_rows']}")
    details.append("description row above the header: " + ("skipped" if info.get("description_row") else "none"))
    st.caption(t("file_info").format(rows=len(frame), details=" · ".join(details)))

    try:
        columns = list(frame.columns)
        saved = st.session_state.get(f"{prefix}_saved_mapping") or {}
        mapping: dict[str, str] | None = {k: v for k, v in saved.items() if v in columns} or None
        confidences = None
        if preset == OTHER_KEY:
            hints = {**saved, **st.session_state.get(f"{prefix}_ai_{digest[:8]}", {})}
            hints = {k: v for k, v in hints.items() if v in columns}
            hints_key = json.dumps(hints, sort_keys=True)
            proposals = proposals_cached(digest, str(sheet), kind, hints_key, frame, hints)
            st.markdown(f"**{t('colmap_title')}**")
            st.caption(t("map_help").format(n=PROFILE_ROWS))
            if os.getenv("OPENAI_API_KEY"):
                if st.button(t("ai_button") + (f" ({system_name})" if system_name else ""), key=f"{prefix}_ai_btn"):
                    with st.spinner("…"):
                        got = suggest_with_llm(columns, kind, system_name, frame.head(5), timeout=8.0)
                    st.session_state[f"{prefix}_ai_{digest[:8]}"] = got
                    if not got:
                        st.info(t("ai_none"))
            editor = pd.DataFrame([
                {
                    "description": p["description"],
                    "internal_field": p["internal_field"],
                    "required": p["required"],
                    "file_column": p["file_column"],
                    "confidence": f"{p['confidence']:.2f} ({confidence_label(p['confidence'])})" if p["file_column"] else "–",
                    "reason": p["reason"],
                }
                for p in proposals
            ])
            edited = st.data_editor(
                editor,
                column_config={
                    "description": st.column_config.TextColumn(t("col_desc")),
                    "internal_field": st.column_config.TextColumn(t("col_field")),
                    "required": st.column_config.CheckboxColumn(t("col_req")),
                    "file_column": st.column_config.SelectboxColumn(t("col_file"), options=[""] + columns, required=False),
                    "confidence": st.column_config.TextColumn(t("col_conf")),
                    "reason": st.column_config.TextColumn(t("col_reason"), width="large"),
                },
                disabled=["description", "internal_field", "required", "confidence", "reason"],
                hide_index=True,
                width="stretch",
                key=f"{prefix}_editor_{digest[:8]}_{hashlib.md5(hints_key.encode()).hexdigest()[:6]}",
            )
            mapping = {r["internal_field"]: (r["file_column"] or "") for r in edited.to_dict("records")}
            confidences = {p["internal_field"]: p["confidence"] for p in proposals
                           if mapping.get(p["internal_field"]) == p["file_column"]}
            confidences.update({k: 1.0 for k, v in mapping.items() if v and k not in confidences})
        check = field_check(columns, preset, kind, mapping, lang=lang, confidences=confidences)
    except Exception as exc:  # friendly message instead of a stack trace
        st.error(f"{t('check_error')}: {exc}")
        return None

    st.markdown(f"**{t('fc_title')}**")
    detected = check["detected_preset"]
    if detected != preset and not (detected == "generic" and preset == OTHER_KEY):
        st.warning(t("fc_detected").format(detected=preset_label(detected), selected=preset_label(preset)))
        st.button(t("fc_switch").format(detected=preset_label(detected)), key=f"{prefix}_switch",
                  on_click=_switch_preset, args=(prefix, detected))
    rows = check["rows"].copy()
    rows["status"] = rows["status"].map(lambda s: f"{STATUS_ICON.get(s, '')} {s}")
    column_config = {
        "description": st.column_config.TextColumn(t("col_desc")),
        "field_code": st.column_config.TextColumn(t("col_code")),
        "internal_field": st.column_config.TextColumn(t("col_field")),
        "required": st.column_config.CheckboxColumn(t("col_req")),
        "status": st.column_config.TextColumn(t("col_status")),
        "file_column": st.column_config.TextColumn(t("col_file")),
        "note": st.column_config.TextColumn(t("col_note"), width="large"),
    }
    if "confidence" in rows.columns:
        column_config["confidence"] = st.column_config.NumberColumn(t("col_conf"), format="%.2f")
    st.dataframe(rows, column_config=column_config, hide_index=True, width="stretch")
    if check["ok"]:
        st.success(t("fc_ok"))
    else:
        missing_rows = [r for r in check["rows"].to_dict("records") if r["status"] == MISSING_REQUIRED]
        st.error(t("fc_missing") + "\n\n" + "\n".join(
            f"- **{r['description']} ({r['field_code']})** – {check['missing_why'].get(r['internal_field'], '')}"
            for r in missing_rows
        ))
    if check["extra_columns"]:
        st.caption(f"{t('fc_extra')}: " + ", ".join(_code(c) for c in check["extra_columns"][:40]))
    if check["context_columns"]:
        st.caption(f"{t('fc_context')}: " + ", ".join(_code(c) for c in check["context_columns"][:40]))

    label = system_name or preset_label(preset)
    d1, d2, d3, d4 = st.columns(4)
    with d1:
        st.download_button(t("fc_download"), data=field_check_excel(check, label), file_name="field_check.xlsx",
                           mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                           key=f"{prefix}_dl_fc", width="stretch")
    with d2:
        st.download_button(t("map_dl_json"), data=mapping_to_json(check["mapping"], kind, system_name, preset),
                           file_name="column_mapping.json", mime="application/json", key=f"{prefix}_dl_mapjson",
                           width="stretch")
    with d3:
        st.download_button(t("map_dl_xlsx"), data=mapping_to_excel(check["mapping"], kind, system_name, preset),
                           file_name="column_mapping.xlsx",
                           mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                           key=f"{prefix}_dl_mapxlsx", width="stretch")
    if preset == OTHER_KEY:
        with d4:
            st.download_button(t("tpl_own"), data=input_template_excel(kind, OTHER_KEY, check["mapping"], lang=lang,
                                                                         system_label=label),
                               file_name="input_template_own_columns.xlsx",
                               mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                               key=f"{prefix}_dl_own", width="stretch")
    return {"check": check, "mapping": check["mapping"], "preset": preset, "sheet": sheet, "rows": len(frame),
            "frame": frame, "label": label}


def labelled_table(frame: pd.DataFrame, preset: str, mapping: dict[str, str] | None = None):
    """Rename internal columns to the system's field codes; descriptions become labels / tooltips."""
    lang = st.session_state.get("lang", "en")
    names = names_for(preset, mapping if preset == OTHER_KEY else None)
    renamed = frame.rename(columns={c: names[c] for c in frame.columns if c in names})
    config = {}
    for internal, shown in zip(frame.columns, renamed.columns):
        desc = describe(internal, lang)
        label = f"{shown} · {desc}" if shown != internal else None
        config[shown] = st.column_config.Column(label=label, help=desc)
    return renamed, config, names


# ---------------------------------------------------------------------------
# Country view
# ---------------------------------------------------------------------------
def current_input_path(country):
    kind = st.session_state.get("input_kind")
    preset = st.session_state.get("map_preset", "generic")
    if kind == "upload":
        path = st.session_state.get("upload_path")
        return Path(path) if path else None
    if preset != "generic":
        # ERP presets and "Other system": the bundled sample for that system is loaded automatically
        return erp_sample_path("invoice", preset)
    if kind == "sample_country":
        return country.sample_invoices_path
    if kind == "sample_generic":
        return PROJECT_ROOT / GENERIC_SAMPLE
    return None


def _reset_map_run() -> None:
    st.session_state.pop("run", None)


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
    preset, system_name = system_selector("map", _reset_map_run)
    lang = st.session_state.get("lang", "en")
    tpl_col, desc_col = st.columns([2, 3])
    with tpl_col:
        st.download_button(
            t("tpl_xlsx"),
            data=input_template_excel("invoice", preset if preset != OTHER_KEY else "generic", lang=lang,
                                      system_label=system_name),
            file_name=f"invoice_template_{preset}.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            key="map_tpl",
            width="stretch",
        )
    with desc_col:
        st.checkbox(t("desc_row"), value=True, key="map_desc_row")
    has_own = country.sample_invoices_file != GENERIC_SAMPLE
    b1, b2, _ = st.columns([2, 2, 3])
    with b1:
        if st.button(t("use_sample"), type="secondary", width="stretch", key="use_sample"):
            st.session_state.input_kind = "sample_country" if has_own else "sample_generic"
            st.session_state.pop("run", None)
    with b2:
        if has_own and preset == "generic" and st.button(t("use_generic"), width="stretch", key="use_generic"):
            st.session_state.input_kind = "sample_generic"
            st.session_state.pop("run", None)
    st.caption(t("upload"))
    st.caption(t("upload_help"))
    uploaded = st.file_uploader("Invoice file", type=["csv", "txt", "xlsx", "xls"], label_visibility="collapsed")
    st.caption(t("privacy") + f" (max {MAX_UPLOAD_MB} MB)")
    if uploaded is not None:
        if st.session_state.get("upload_name") != uploaded.name + str(uploaded.size):
            suffix = Path(uploaded.name).suffix.lower()
            with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as handle:
                handle.write(uploaded.getvalue())
            st.session_state.upload_path = handle.name
            st.session_state.upload_name = uploaded.name + str(uploaded.size)
            st.session_state.pop("run", None)
        st.session_state.input_kind = "upload"
    elif st.session_state.get("input_kind") == "upload":
        st.session_state.pop("input_kind", None)
        st.session_state.pop("upload_name", None)
    mapping_file_uploader("map")

    input_path = current_input_path(country)
    fc = None
    if input_path is not None:
        kind = st.session_state.get("input_kind")
        if kind == "upload":
            st.success(t("file_loaded"))
        elif preset != "generic":
            st.success(f"{t('sample_auto').format(system=preset_label(preset))}: "
                       f"{_code(str(input_path.relative_to(PROJECT_ROOT)))} – {t('sample_auto_tail')}")
        elif kind == "sample_generic":
            st.success(
                f"{t('sample_loaded')}: {_code(GENERIC_SAMPLE)} — 'HOME' → {country.code}."
            )
        elif kind == "sample_country":
            st.success(f"{t('sample_loaded')}: {_code(str(input_path.relative_to(PROJECT_ROOT)))}")
        try:
            data = input_path.read_bytes()
        except OSError as exc:
            st.error(f"{t('read_error')}: {exc}")
            data = None
        if data is not None:
            fname = uploaded.name if kind == "upload" and uploaded is not None else input_path.name
            fc = field_check_panel("map", "invoice", data, fname, system_name)

    # Step 2
    st.subheader(t("step2"))
    if input_path is None:
        st.caption(t("need_data"))
    limit = MAPPER_MAX_LINES_AI if mode == "openai" else MAPPER_MAX_LINES
    too_many = fc is not None and fc["rows"] > limit
    if too_many:
        st.error((t("too_many_ai") if mode == "openai" else t("too_many")).format(n=limit, rows=fc["rows"]))
    ready = input_path is not None and fc is not None and fc["check"]["ok"] and not too_many
    run_clicked = st.button(t("map_button"), type="primary", disabled=not ready, key="map_codes")

    if run_clicked and ready:
        try:
            client = build_llm_client(mode)
            with st.spinner("…"):
                results, _, client = map_invoices(
                    invoices_path=input_path,
                    country=country,
                    llm_client=client,
                    min_confidence=min_conf,
                    write=False,
                    preset=preset,
                    mapping=fc["mapping"],
                    sheet=fc["sheet"],
                )
                with tempfile.TemporaryDirectory() as tmp:
                    report_file = write_report(
                        results, Path(tmp) / "vat_mapping_report.xlsx", llm_mode=client.mode, country=country,
                        preset=preset, mapping=fc["mapping"] if preset == OTHER_KEY else None,
                        descriptions=bool(st.session_state.get("map_desc_row", True)), system_label=system_name,
                    )
                    report_bytes = report_file.read_bytes()
            st.session_state["run"] = {
                "country": country.code,
                "mode": client.mode,
                "frame": results_to_dataframe(results, country),
                "boxes_verified": country.return_boxes_verified,
                "excel": report_bytes,
                "preset": preset,
                "mapping": fc["mapping"],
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
        shown, config, names = labelled_table(view[columns].head(2000), run.get("preset", "generic"), run.get("mapping"))
        fmt = {"net_amount": "{:,.2f}", "suggested_rate": "{:g}", "confidence": "{:.2f}"}
        st.dataframe(
            shown.style.map(status_style, subset=[names.get("status", "status")])
            .format({names.get(k, k): v for k, v in fmt.items()}, na_rep=""),
            column_config=config,
            hide_index=True,
            width="stretch",
        )

        st.download_button(
            t("download"),
            data=run["excel"],
            file_name=f"vat_mapping_report_{run['country'].lower()}_{run.get('preset', 'generic')}.xlsx",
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
# Tax Engine Regression Testing view (v3.4)
# ---------------------------------------------------------------------------
@st.cache_data(show_spinner=False)
def cached_pack(codes: tuple[str, ...]) -> pd.DataFrame:
    return generate_pack(list(codes))


def rt_status_style(value: str) -> str:
    if value == PASS:
        return "background-color: #C6EFCE"
    if value == MISSING:
        return "background-color: #FFEB9C"
    return "background-color: #FFC7CE"


def rt_rate_style(value) -> str:
    try:
        value = float(value)
    except (TypeError, ValueError):
        return ""
    if value >= 100:
        return "background-color: #C6EFCE"
    if value >= 90:
        return "background-color: #FFEB9C"
    return "background-color: #FFC7CE"


def rt_rate_colour(value: float) -> str:
    if value >= 100:
        return "#2E7D4F"
    if value >= 90:
        return "#B7791F"
    return "#C4473A"


def build_pass_map(summary: pd.DataFrame):
    frame = summary.copy()
    frame["iso3"] = frame["reporting_country"].map(ISO3)
    frame["name"] = frame["reporting_country"].map(
        lambda cc: CONFIGS[cc].name_pl if st.session_state.lang == "pl" else CONFIGS[cc].name_en
    )
    fig = px.choropleth(
        frame,
        locations="iso3",
        color="pass_rate",
        hover_name="name",
        custom_data=["pass_rate", "passed", "scenarios"],
        color_continuous_scale=[(0, "#C4473A"), (0.5, "#F2C14E"), (1, "#2E7D4F")],
        range_color=(70, 100),
    )
    fig.update_coloraxes(colorbar_title=t("rt_pass_rate") + " %")
    fig.update_geos(
        visible=False, showframe=False, showcoastlines=False, showland=True, landcolor="#E6EBF1",
        bgcolor="rgba(0,0,0,0)", lataxis_range=[34, 72], lonaxis_range=[-12, 36], fitbounds="locations",
    )
    fig.update_layout(
        margin=dict(l=0, r=0, t=0, b=0), height=420, paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)", font=dict(color="#1B2430"),
    )
    fig.update_traces(
        hovertemplate="<b>%{hovertext}</b><br>" + t("rt_pass_rate")
        + ": %{customdata[0]:.1f}%<br>%{customdata[1]} / %{customdata[2]}<extra></extra>"
    )
    return fig


def rt_scope_codes() -> list[str]:
    scope = st.session_state.get("rt_scope", "ALL")
    return list(CODES) if scope in (None, "ALL") else [scope]


def _reset_rt_result() -> None:
    st.session_state.pop("rt_result", None)


def render_regression() -> None:
    language_bar()
    top, _ = st.columns([2, 5])
    with top:
        if st.button(t("back"), key="back_dash_rt"):
            go_dashboard()
            st.rerun()

    st.title("🧪 " + t("rt_title"))
    render_disclaimer()
    st.write(t("rt_intro"))

    preset, system_name = system_selector("rt", _reset_rt_result)
    export_preset = preset if preset in PRESETS else "generic"
    lang = st.session_state.get("lang", "en")
    st.checkbox(t("desc_row"), value=True, key="rt_desc_row")
    with_desc = bool(st.session_state.get("rt_desc_row", True))
    st.caption(t("rt_sys_caption"))

    # Step 1 - scenario pack
    st.subheader(t("rt_step1"))
    scope_col, _ = st.columns([2, 3])
    with scope_col:
        st.selectbox(
            t("rt_scope"),
            ["ALL"] + CODES,
            format_func=lambda cc: "🇪🇺  " + t("rt_all") if cc == "ALL" else country_label(CONFIGS[cc]),
            key="rt_scope",
        )
    codes = rt_scope_codes()
    scope_key = ",".join(codes) + "|" + preset
    pack = cached_pack(tuple(codes))
    snap = rules_snapshot(codes)
    st.info(f"**{t('rt_snapshot')}: {snap['date']}** – {t('rt_snapshot_text')}")

    m1, m2, m3 = st.columns(3)
    m1.metric(t("rt_k_scen"), len(pack))
    m2.metric(t("rt_k_countries"), pack["reporting_country"].nunique())
    m3.metric(t("rt_k_types"), pack["category"].nunique())
    pack_cols = [
        "scenario_id", "category", "title", "customer_type", "customer_vat_id", "expected_tax_code",
        "expected_rate", "expected_reverse_charge", "expected_return_boxes", "expected_invoice_wording",
    ]
    shown, config, names = labelled_table(pack[pack_cols], export_preset)
    st.dataframe(
        shown.style.format({names.get("expected_rate", "expected_rate"): "{:g}"}),
        column_config=config,
        hide_index=True,
        width="stretch",
        height=300,
    )
    suffix = ("eu27" if len(codes) > 1 else codes[0].lower()) + ("" if export_preset == "generic" else f"_{export_preset}")
    d1, d2, _ = st.columns([2, 2, 3])
    try:
        pack_xlsx = scenario_pack_excel(pack, export_preset, descriptions=with_desc, lang=lang)
        pack_csv = scenario_pack_csv(pack, export_preset)
    except Exception as exc:  # friendly message instead of a stack trace
        st.error(f"{t('rt_error')}: {exc}")
        pack_xlsx, pack_csv = b"", b""
    with d1:
        st.download_button(
            t("rt_dl_pack_xlsx"),
            data=pack_xlsx,
            file_name=f"vat_regression_scenarios_{suffix}.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            width="stretch",
            key="rt_dl_xlsx",
        )
    with d2:
        st.download_button(
            t("rt_dl_pack_csv"),
            data=pack_csv,
            file_name=f"vat_regression_scenarios_{suffix}.csv",
            mime="text/csv",
            width="stretch",
            key="rt_dl_csv",
        )
    st.caption(t("rt_pack_caption"))

    # Step 2 - actual results
    st.subheader(t("rt_step2"))
    s1, s2, _ = st.columns([3, 3, 1])
    with s1:
        if st.button(t("rt_use_sample"), width="stretch", key="rt_use_sample"):
            st.session_state.rt_actual_kind = "sample"
            st.session_state.pop("rt_result", None)
    with s2:
        st.download_button(
            t("rt_tpl"),
            data=input_template_excel("actual", export_preset, rows=actual_template(pack), lang=lang,
                                      system_label=system_name),
            file_name=f"actual_results_template_{suffix}.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            width="stretch",
            key="rt_tpl",
        )
    st.caption(t("rt_upload"))
    st.caption(t("rt_upload_help"))
    uploaded = st.file_uploader(
        "Actual results file", type=["csv", "txt", "xlsx", "xls"], label_visibility="collapsed", key="rt_upload"
    )
    st.caption(t("privacy") + f" (max {MAX_UPLOAD_MB} MB)")
    if uploaded is not None:
        if st.session_state.get("rt_upload_name") != uploaded.name + str(uploaded.size):
            suffix_up = Path(uploaded.name).suffix.lower()
            with tempfile.NamedTemporaryFile(delete=False, suffix=suffix_up) as handle:
                handle.write(uploaded.getvalue())
            st.session_state.rt_upload_path = handle.name
            st.session_state.rt_upload_name = uploaded.name + str(uploaded.size)
            st.session_state.pop("rt_result", None)
        st.session_state.rt_actual_kind = "upload"
    elif st.session_state.get("rt_actual_kind") == "upload":
        st.session_state.pop("rt_actual_kind", None)
        st.session_state.pop("rt_upload_name", None)
    mapping_file_uploader("rt")

    kind = st.session_state.get("rt_actual_kind")
    source_path: Path | None = None
    if kind == "upload":
        source_path = Path(st.session_state.rt_upload_path)
        st.success(t("rt_file_loaded"))
    elif preset != "generic":
        source_path = erp_sample_path("actual", preset)
        kind = "erp_sample" if source_path else kind
        if source_path:
            st.success(f"{t('sample_auto').format(system=preset_label(preset))}: "
                       f"{_code(str(source_path.relative_to(PROJECT_ROOT)))} – {t('sample_auto_tail')}")
    elif kind == "sample":
        st.success(t("rt_sample_loaded"))
    fc = None
    if source_path is not None:
        try:
            data = source_path.read_bytes()
            fname = uploaded.name if kind == "upload" and uploaded is not None else source_path.name
            fc = field_check_panel("rt", "actual", data, fname, system_name)
        except OSError as exc:
            st.error(f"{t('read_error')}: {exc}")

    # Step 3 - compare
    st.subheader(t("rt_step3"))
    ready = (kind == "sample" and source_path is None) or (fc is not None and fc["check"]["ok"])
    if kind is None:
        st.caption(t("rt_need"))
    if st.button(t("rt_run"), type="primary", disabled=not ready, key="rt_run"):
        try:
            if fc is None:
                actual = sample_actual_results(pack)
            else:
                actual = normalize_actual(fc["frame"], preset, fc["mapping"])
            results = compare_results(pack, actual)
            st.session_state.rt_result = {
                "scope": scope_key,
                "results": results,
                "excel": write_test_report(
                    results, None, export_preset if preset != OTHER_KEY else OTHER_KEY,
                    descriptions=with_desc, mapping=fc["mapping"] if fc and preset == OTHER_KEY else None,
                    system_label=system_name, lang=lang,
                ),
                "preset": export_preset,
            }
        except Exception as exc:  # friendly message instead of a stack trace
            st.session_state.pop("rt_result", None)
            st.error(f"{t('rt_error')}: {exc}")

    result = st.session_state.get("rt_result")
    if result and result.get("scope") == scope_key:
        render_regression_results(result, multi=len(codes) > 1)

    st.caption(f"{t('footer')} · v{__version__}")


def render_regression_results(result: dict, multi: bool) -> None:
    results: pd.DataFrame = result["results"]
    summary = summarize(results)
    total = len(results)
    passed = int((results["status"] == PASS).sum())
    failed = int((results["status"] == FAIL).sum())
    not_run = int((results["status"] == MISSING).sum())
    rate = passed / total * 100 if total else 0.0

    c1, c2, c3, c4, c5 = st.columns(5)
    c1.metric(t("rt_k_scen"), total)
    c2.metric(t("rt_passed"), passed)
    c3.metric(t("rt_failed"), failed)
    c4.metric(t("rt_not_run"), not_run)
    c5.metric(t("rt_pass_rate"), f"{rate:.1f}%")

    causes = cause_counts(results)
    if multi:
        map_col, cause_col = st.columns([3, 2], vertical_alignment="top")
        with map_col:
            st.markdown(f"**{t('rt_map_title')}**")
            st.plotly_chart(build_pass_map(summary), width="stretch", config={"displayModeBar": False}, key="rt_map")
    else:
        cause_col = st.container()
    with cause_col:
        st.markdown(f"**{t('rt_causes')}**")
        if causes.empty:
            st.success(t("rt_no_fail"))
        else:
            chart = go.Figure(
                go.Bar(
                    x=causes["count"][::-1],
                    y=causes["likely_cause"][::-1],
                    orientation="h",
                    marker_color="#C4473A",
                    text=causes["count"][::-1],
                    textposition="outside",
                )
            )
            chart.update_layout(
                height=max(220, 48 * len(causes) + 60),
                margin=dict(l=10, r=30, t=10, b=10),
                paper_bgcolor="rgba(0,0,0,0)",
                plot_bgcolor="rgba(0,0,0,0)",
                xaxis=dict(visible=False, range=[0, causes["count"].max() * 1.25]),
                yaxis=dict(automargin=True),
            )
            st.plotly_chart(chart, width="stretch", config={"displayModeBar": False}, key="rt_causes")

    if multi:
        cols = st.columns(9)
        for i, row in enumerate(summary.itertuples(index=False)):
            with cols[i % 9]:
                colour = rt_rate_colour(row.pass_rate)
                st.markdown(
                    f"<div style='border:1px solid #D9E0E8;border-radius:8px;padding:6px 8px;margin-bottom:8px;"
                    f"background:#FFFFFF'><div style='font-size:1.2rem;line-height:1'>{flag(row.reporting_country)}"
                    f" <b style='font-size:0.9rem'>{row.reporting_country}</b></div>"
                    f"<div style='color:{colour};font-weight:700;font-size:1.05rem'>{row.pass_rate:g}%</div>"
                    f"<div style='color:#4A5568;font-size:0.75rem'>{row.passed}/{row.scenarios}</div></div>",
                    unsafe_allow_html=True,
                )

    show = st.radio(t("rt_show"), [t("rt_show_fail"), t("rt_show_all")], horizontal=True, key="rt_filter")
    view = results if show == t("rt_show_all") else results[results["status"] != PASS]
    columns = [
        "scenario_id", "status", "likely_cause", "expected_tax_code", "actual_tax_code", "expected_rate",
        "actual_rate", "expected_reverse_charge", "actual_reverse_charge", "category",
    ]
    view = view.assign(actual_rate=pd.to_numeric(view["actual_rate"], errors="coerce"))
    shown, config, names = labelled_table(view[columns], result.get("preset", "generic"))
    st.dataframe(
        shown.style.map(rt_status_style, subset=["status"]).format(
            {names.get("expected_rate", "expected_rate"): "{:g}", names.get("actual_rate", "actual_rate"): "{:g}"},
            na_rep="—",
        ),
        column_config=config,
        hide_index=True,
        width="stretch",
    )
    if multi:
        st.dataframe(
            summary.style.map(rt_rate_style, subset=["pass_rate"]).format({"pass_rate": "{:.1f}"}),
            hide_index=True,
            width="stretch",
            height=260,
        )

    st.download_button(
        t("rt_download"),
        data=result["excel"],
        file_name="vat_engine_regression_report.xlsx",
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        type="primary",
        key="rt_dl_report",
    )

    with st.expander(t("rt_inspect")):
        failing = list(results.loc[results["status"] != PASS, "scenario_id"]) or list(results["scenario_id"])
        choice = st.selectbox("Scenario", failing, key="rt_inspect_id")
        pack = cached_pack(tuple(rt_scope_codes()))
        scen = pack[pack["scenario_id"] == choice].iloc[0]
        res = results[results["scenario_id"] == choice].iloc[0]
        st.markdown(f"**{scen['title']}**  \n{scen['category']} · {scen['transaction_type']} · {scen['goods_or_services']}")
        st.markdown(
            f"**Inputs:** supplier {scen['supplier_country']} → customer {scen['customer_country']} · ship "
            f"{scen['ship_from_country']} → {scen['ship_to_country']} · {scen['customer_type']} · VAT ID: "
            f"{scen['customer_vat_id']} · product: {scen['product_category']}"
        )
        st.markdown(
            f"**Expected:** code `{scen['expected_tax_code'] or '—'}` · {scen['expected_rate']:g}% · reverse charge "
            f"{'Y' if scen['expected_reverse_charge'] else 'N'} · boxes: {scen['expected_return_boxes'] or '—'}"
        )
        actual_rate = "—" if pd.isna(res["actual_rate"]) else f"{res['actual_rate']:g}%"
        actual_rc = "—" if res["actual_reverse_charge"] is None or pd.isna(res["actual_reverse_charge"]) else (
            "Y" if res["actual_reverse_charge"] else "N"
        )
        st.markdown(
            f"**Actual:** code `{res['actual_tax_code'] or '—'}` · {actual_rate} · reverse charge {actual_rc} → "
            f"**{res['status']}**"
        )
        if res["likely_cause"]:
            st.markdown(f"**Likely cause:** {res['likely_cause']}")
        if scen["expected_invoice_wording"]:
            st.markdown(f"**Invoice wording:** {scen['expected_invoice_wording']}")
        if scen["notes"]:
            st.caption(scen["notes"])


# ---------------------------------------------------------------------------
# Intrastat page (v3.6) - data quality, root causes, thresholds, reconciliation, declaration
# ---------------------------------------------------------------------------
T["en"].update(
    {
        "is_nav_title": "📦 New: Intrastat data quality & declaration (EU-27)",
        "is_nav_text": "Check an Intrastat extract from SAP, Oracle or any system: root causes (material master, business partner, document, customizing, OTC vs STP process), thresholds, reconciliation with the EC Sales List and VAT return, and the aggregated declaration.",
        "is_open": "Open Intrastat",
        "is_title": "Intrastat – data quality, root causes and declaration (EU-27)",
        "is_intro": "Upload an Intrastat line extract (or use the example data for company codes DE01 and PL01). The app maps your columns, checks every line against EU-27 rules (Reg. (EU) 2019/2152 and 2020/1197), names the root cause of each problem and where to fix it, checks the threshold obligation, reconciles with the EC Sales List and the VAT return, and builds the declaration lines.",
        "is_step1": "1 · Source system",
        "is_step2": "2 · Intrastat lines",
        "is_step3": "3 · Optional: EC Sales List, VAT return, prior-year values",
        "is_step4": "4 · Results",
        "is_fields_title": "Intrastat field names per system (SAP: VBRK/VBRP, EIKP/EIPO, MARC · Oracle: MTL_MOVEMENT_STATISTICS)",
        "is_upload": "Upload Intrastat lines (CSV or Excel)",
        "is_sample_used": "No file uploaded – using the example data (fictional DE01 / PL01 extract with deliberate errors) in the field names of the selected system.",
        "is_tpl": "Download input template (Excel, description row above field names)",
        "is_too_many": "The file has {n:,} rows – the limit for one Intrastat run is {limit:,}. Split the file by month or company code.",
        "is_too_big": "The file is larger than {mb} MB. Split it by month or company code.",
        "is_fix_first": "Fix the missing required columns above (or map them) before the analysis can run.",
        "is_esl": "EC Sales List (VIES recapitulative statement) – CSV/Excel with reporting_country, period, partner_vat_id, goods_value (services_value, triangulation_value optional)",
        "is_vat": "VAT return – CSV/Excel with reporting_country, period, intra_eu_supplies_goods, intra_eu_acquisitions_goods",
        "is_use_sample_recon": "Use the example ESL and VAT return",
        "is_prior": "Prior-year values per reporting country and flow (national currency; leave empty if unknown)",
        "is_run": "Run Intrastat analysis",
        "is_running": "Checking lines, thresholds and reconciliations…",
        "is_k_lines": "Lines",
        "is_k_err": "ERROR",
        "is_k_warn": "WARNING",
        "is_k_decl": "Declaration lines",
        "is_rc_title": "Root causes",
        "is_tab_findings": "Findings",
        "is_tab_thresholds": "Thresholds",
        "is_tab_esl": "ESL reconciliation",
        "is_tab_vat": "VAT return reconciliation",
        "is_tab_decl": "Declaration",
        "is_tab_rules": "Country rules",
        "is_f_sev": "Severity",
        "is_f_cause": "Root cause",
        "is_f_country": "Reporting country",
        "is_f_shown": "{n:,} of {total:,} findings shown",
        "is_no_recon": "Upload an EC Sales List / VAT return in step 3 (or tick the example) to reconcile.",
        "is_excl": "Exclude lines with ERROR findings from the declaration",
        "is_decl_note": "Generic layout. National portal formats (IDEP/INSTAT XML, PUESC XML …) differ and are not produced here.",
        "is_dl_report": "Download Excel report",
        "is_big_report": "{n:,} lines – the formatted Excel report can take up to a minute to build.",
        "is_prep_report": "Prepare Excel report and CSV",
        "is_building_report": "Building the Excel report…",
        "is_dl_csv": "Download declaration (CSV)",
        "is_rules_note": "Thresholds 2026 in national currency. Status: verified on the authority's own page, selection by notification, or to verify (secondary sources only). Snapshot {date}.",
        "is_error": "The analysis stopped with an error",
        "is_msg_lang": "Finding texts are in English (standard Intrastat terminology).",
    }
)
T["pl"].update(
    {
        "is_nav_title": "📦 Nowość: Intrastat – jakość danych i deklaracja (UE-27)",
        "is_nav_text": "Sprawdź wyciąg Intrastat z SAP, Oracle lub dowolnego systemu: przyczyny błędów (kartoteka materiałowa, kontrahent, dokument, customizing, proces OTC vs STP), progi, uzgodnienie z informacją podsumowującą VIES i deklaracją VAT oraz zagregowana deklaracja.",
        "is_open": "Otwórz Intrastat",
        "is_title": "Intrastat – jakość danych, przyczyny błędów i deklaracja (UE-27)",
        "is_intro": "Wgraj wyciąg pozycji Intrastat (albo użyj danych przykładowych dla spółek DE01 i PL01). Aplikacja dopasuje kolumny, sprawdzi każdą pozycję według zasad UE-27 (rozporządzenia (UE) 2019/2152 i 2020/1197), wskaże przyczynę każdego problemu i miejsce poprawki, sprawdzi obowiązek wg progów, uzgodni dane z VIES i deklaracją VAT oraz zbuduje pozycje deklaracji.",
        "is_step1": "1 · System źródłowy",
        "is_step2": "2 · Pozycje Intrastat",
        "is_step3": "3 · Opcjonalnie: VIES, deklaracja VAT, wartości z poprzedniego roku",
        "is_step4": "4 · Wyniki",
        "is_fields_title": "Nazwy pól Intrastat w systemach (SAP: VBRK/VBRP, EIKP/EIPO, MARC · Oracle: MTL_MOVEMENT_STATISTICS)",
        "is_upload": "Wgraj pozycje Intrastat (CSV lub Excel)",
        "is_sample_used": "Nie wgrano pliku – używam danych przykładowych (fikcyjny wyciąg DE01 / PL01 z celowymi błędami) w nazwach pól wybranego systemu.",
        "is_tpl": "Pobierz szablon danych (Excel, opisy nad nazwami pól)",
        "is_too_many": "Plik ma {n:,} wierszy – limit dla jednej analizy Intrastat to {limit:,}. Podziel plik wg miesiąca lub spółki.",
        "is_too_big": "Plik jest większy niż {mb} MB. Podziel go wg miesiąca lub spółki.",
        "is_fix_first": "Uzupełnij (lub zmapuj) brakujące wymagane kolumny powyżej – dopiero wtedy można uruchomić analizę.",
        "is_esl": "Informacja podsumowująca VIES – CSV/Excel z kolumnami reporting_country, period, partner_vat_id, goods_value (opcjonalnie services_value, triangulation_value)",
        "is_vat": "Deklaracja VAT – CSV/Excel z kolumnami reporting_country, period, intra_eu_supplies_goods, intra_eu_acquisitions_goods",
        "is_use_sample_recon": "Użyj przykładowej informacji VIES i deklaracji VAT",
        "is_prior": "Wartości z poprzedniego roku wg kraju i kierunku (waluta krajowa; zostaw puste, jeśli nieznane)",
        "is_run": "Uruchom analizę Intrastat",
        "is_running": "Sprawdzam pozycje, progi i uzgodnienia…",
        "is_k_lines": "Pozycje",
        "is_k_err": "BŁĘDY",
        "is_k_warn": "OSTRZEŻENIA",
        "is_k_decl": "Pozycje deklaracji",
        "is_rc_title": "Przyczyny błędów",
        "is_tab_findings": "Ustalenia",
        "is_tab_thresholds": "Progi",
        "is_tab_esl": "Uzgodnienie z VIES",
        "is_tab_vat": "Uzgodnienie z deklaracją VAT",
        "is_tab_decl": "Deklaracja",
        "is_tab_rules": "Zasady krajów",
        "is_f_sev": "Waga",
        "is_f_cause": "Przyczyna",
        "is_f_country": "Kraj raportujący",
        "is_f_shown": "Pokazano {n:,} z {total:,} ustaleń",
        "is_no_recon": "Wgraj informację VIES / deklarację VAT w kroku 3 (albo zaznacz dane przykładowe), aby uzgodnić dane.",
        "is_excl": "Pomiń w deklaracji pozycje z BŁĘDAMI",
        "is_decl_note": "Układ ogólny. Formaty portali krajowych (IDEP/INSTAT XML, PUESC XML …) są różne i nie są tu generowane.",
        "is_dl_report": "Pobierz raport Excel",
        "is_big_report": "{n:,} pozycji – przygotowanie sformatowanego raportu Excel może potrwać do minuty.",
        "is_prep_report": "Przygotuj raport Excel i CSV",
        "is_building_report": "Tworzę raport Excel…",
        "is_dl_csv": "Pobierz deklarację (CSV)",
        "is_rules_note": "Progi 2026 w walucie krajowej. Status: potwierdzony na stronie urzędu, wybór przez zawiadomienie albo do weryfikacji (tylko źródła wtórne). Stan na {date}.",
        "is_error": "Analiza zatrzymała się z błędem",
        "is_msg_lang": "Teksty ustaleń są po angielsku (standardowa terminologia Intrastat).",
    }
)

from vat_mapper.intrastat import (  # noqa: E402
    ROOT_CAUSES as IS_ROOT_CAUSES,
    build_declaration as is_build_declaration,
    declaration_csv as is_declaration_csv,
    run_intrastat,
    write_intrastat_report,
)
from vat_mapper.intrastat import erp_fields as is_fields  # noqa: E402
from vat_mapper.intrastat.pipeline import SAMPLE_ESL, SAMPLE_LINES, SAMPLE_PRIOR_YEAR, SAMPLE_VAT  # noqa: E402
from vat_mapper.intrastat.reference import country_rules_doc as is_rules_doc  # noqa: E402
from vat_mapper.intrastat.report import country_rules_frame as is_rules_frame  # noqa: E402
from vat_mapper.intrastat.schema import read_any as is_read_any  # noqa: E402

INTRASTAT_MAX_LINES = 50_000
IS_EAGER_REPORT_LINES = 5_000  # above this the Excel report is built on request
IS_CAUSE_PL = {
    "Material master": "Kartoteka materiałowa", "Business partner master": "Kartoteka kontrahenta",
    "Transactional document": "Dokument transakcyjny", "Customizing / mapping": "Customizing / mapowanie",
    "Process (OTC vs STP)": "Proces (OTC vs STP)", "Threshold & obligation": "Próg i obowiązek",
}
IS_SEV_COLOUR = {"ERROR": "#FFC7CE", "WARNING": "#FFEB9C", "INFO": "#DDEBF7"}


def go_intrastat() -> None:
    st.session_state.view = "intrastat"


def _is_reset() -> None:
    st.session_state.pop("is_result", None)


def is_cause_label(cause: str) -> str:
    return IS_CAUSE_PL.get(cause, cause) if st.session_state.get("lang") == "pl" else cause


class _NamedBytes(io.BytesIO):
    def __init__(self, data: bytes, name: str):
        super().__init__(data)
        self.name = name


@st.cache_data(show_spinner=False, max_entries=8)
def is_parse_cached(digest: str, name: str, _data: bytes) -> pd.DataFrame:
    return is_read_any(_NamedBytes(_data, name))


@st.cache_data(show_spinner=False, max_entries=4)
def is_sample_raw() -> pd.DataFrame:
    return is_read_any(SAMPLE_LINES)


@st.cache_data(show_spinner=False, max_entries=8)
def is_proposals_cached(digest: str, _frame: pd.DataFrame, hints_key: str, _hints: dict):
    return is_fields.propose_mapping(_frame, hints=_hints or None)


def _is_read_upload(up, label: str) -> pd.DataFrame | None:
    """Read an optional side file (ESL / VAT return); errors become a message."""
    if up is None:
        return None
    data = up.getvalue()
    if len(data) > MAX_UPLOAD_MB * 1024 * 1024:
        st.error(t("is_too_big").format(mb=MAX_UPLOAD_MB))
        return None
    try:
        return is_parse_cached(hashlib.md5(data).hexdigest(), up.name, data)
    except Exception as exc:  # friendly message instead of a stack trace
        st.error(f"{t('read_error')} ({label}): {exc}")
        return None


def is_field_table() -> pd.DataFrame:
    rows = []
    lang = st.session_state.get("lang", "en")
    for internal in is_fields.FIELDS:
        if internal == "is_example_data":
            continue
        row = {"description": is_fields.describe(internal, lang), "generic": internal}
        for key in ("sap_ecc", "sap_s4", "oracle_11i", "oracle_r12"):
            f = is_fields.INTRASTAT_PRESETS[key].get(internal)
            row[PRESET_LABELS[key]] = f"{f.code} ({f.source})" if f else "(" + internal + ")"
        rows.append(row)
    return pd.DataFrame(rows)


def render_intrastat() -> None:
    language_bar()
    top, _ = st.columns([2, 5])
    with top:
        if st.button(t("back"), key="back_dash_is"):
            go_dashboard()
            st.rerun()
    lang = st.session_state.get("lang", "en")
    st.title("📦 " + t("is_title"))
    render_disclaimer()
    st.write(t("is_intro"))

    # Step 1 - system
    st.subheader(t("is_step1"))
    c1, c2 = st.columns([3, 3])
    with c1:
        st.selectbox(t("sys_select"), PRESET_KEYS, format_func=preset_label, key="is_preset", on_change=_is_reset,
                     help=t("sys_help"))
    with c2:
        st.text_input(t("sys_name"), key="is_sysname", placeholder=t("sys_name_ph"))
    preset = st.session_state.get("is_preset", "generic")
    system_name = st.session_state.get("is_sysname", "") or ""
    with st.expander(t("is_fields_title")):
        st.dataframe(is_field_table(), hide_index=True, width="stretch")
        st.caption("(field) = no standard field in that system - the generic column name is kept. Simplified, documented subset.")

    # Step 2 - lines
    st.subheader(t("is_step2"))
    sample_raw = is_sample_raw()
    up = st.file_uploader(t("is_upload"), type=["csv", "txt", "xlsx", "xls"], key="is_upload", on_change=_is_reset)
    st.caption(t("privacy") + f" (max {MAX_UPLOAD_MB} MB, {INTRASTAT_MAX_LINES:,} lines)")
    tpl_preset = preset if preset in is_fields.INTRASTAT_PRESETS else "generic"
    st.download_button(t("is_tpl"), data=is_fields.template_excel(tpl_preset, lang, example=is_fields.sample_for(tpl_preset, sample_raw)),
                       file_name=f"intrastat_input_template_{tpl_preset}.xlsx",
                       mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", key="is_dl_tpl")
    using_sample = up is None
    if using_sample:
        st.info(t("is_sample_used"))
        frame = is_fields.sample_for(tpl_preset, sample_raw)
        digest = f"sample-{tpl_preset}"
    else:
        data = up.getvalue()
        if len(data) > MAX_UPLOAD_MB * 1024 * 1024:
            st.error(t("is_too_big").format(mb=MAX_UPLOAD_MB))
            return
        digest = hashlib.md5(data).hexdigest()
        try:
            frame = is_parse_cached(digest, up.name, data)
        except Exception as exc:  # friendly message instead of a stack trace
            st.error(f"{t('read_error')}: {exc}")
            return
    if len(frame) > INTRASTAT_MAX_LINES:
        st.error(t("is_too_many").format(n=len(frame), limit=INTRASTAT_MAX_LINES))
        return
    if frame.empty or not len(frame.columns):
        st.error(f"{t('read_error')}: 0 rows")
        return
    st.caption(t("file_info").format(rows=len(frame), details=f"{len(frame.columns)} columns"))

    columns = [str(c) for c in frame.columns]
    frame.columns = columns
    mapping = None
    confidences = None
    try:
        if preset == OTHER_KEY:
            proposals = is_proposals_cached(digest, frame, "", {})
            st.markdown(f"**{t('colmap_title')}**")
            st.caption(t("map_help").format(n=PROFILE_ROWS))
            editor = pd.DataFrame([
                {"description": is_fields.describe(p["internal_field"], lang), "internal_field": p["internal_field"],
                 "required": p["required"], "file_column": p["file_column"],
                 "confidence": f"{p['confidence']:.2f} ({confidence_label(p['confidence'])})" if p["file_column"] else "–",
                 "reason": p["reason"]}
                for p in proposals
            ])
            edited = st.data_editor(
                editor,
                column_config={
                    "description": st.column_config.TextColumn(t("col_desc")),
                    "internal_field": st.column_config.TextColumn(t("col_field")),
                    "required": st.column_config.CheckboxColumn(t("col_req")),
                    "file_column": st.column_config.SelectboxColumn(t("col_file"), options=[""] + columns, required=False),
                    "confidence": st.column_config.TextColumn(t("col_conf")),
                    "reason": st.column_config.TextColumn(t("col_reason"), width="large"),
                },
                disabled=["description", "internal_field", "required", "confidence", "reason"],
                hide_index=True, width="stretch", key=f"is_editor_{digest[:12]}",
            )
            mapping = {r["internal_field"]: (r["file_column"] or "") for r in edited.to_dict("records")}
            confidences = {p["internal_field"]: p["confidence"] for p in proposals if mapping.get(p["internal_field"]) == p["file_column"]}
            confidences.update({k: 1.0 for k, v in mapping.items() if v and k not in confidences})
        check = is_fields.field_check(columns, preset, mapping, lang=lang, confidences=confidences)
    except Exception as exc:  # friendly message instead of a stack trace
        st.error(f"{t('check_error')}: {exc}")
        return

    st.markdown(f"**{t('fc_title')}**")
    detected = check["detected_preset"]
    if preset != OTHER_KEY and detected != preset and not (preset == "oracle_r12" and detected == "oracle_11i") \
            and not (preset == "sap_s4" and detected == "sap_ecc"):
        st.warning(t("fc_detected").format(detected=preset_label(detected), selected=preset_label(preset)))
        st.button(t("fc_switch").format(detected=preset_label(detected)), key="is_switch",
                  on_click=_switch_preset, args=("is", detected))
    rows = check["rows"].copy()
    rows["status"] = rows["status"].map(lambda s: f"{STATUS_ICON.get(s, '')} {s}")
    with st.expander(t("fc_title") + f" · {int((check['rows']['file_column'] != '').sum())}/{len(rows)}", expanded=not check["ok"]):
        st.dataframe(rows, hide_index=True, width="stretch", column_config={
            "description": st.column_config.TextColumn(t("col_desc")), "field_code": st.column_config.TextColumn(t("col_code")),
            "internal_field": st.column_config.TextColumn(t("col_field")), "required": st.column_config.CheckboxColumn(t("col_req")),
            "status": st.column_config.TextColumn(t("col_status")), "file_column": st.column_config.TextColumn(t("col_file")),
            "note": st.column_config.TextColumn(t("col_note"), width="large"),
        })
        if check["extra_columns"]:
            st.caption(f"{t('fc_extra')}: " + ", ".join(_code(c) for c in check["extra_columns"][:40]))
    if not check["ok"]:
        missing_rows = [r for r in check["rows"].to_dict("records") if r["status"] == MISSING_REQUIRED]
        st.error(t("fc_missing") + "\n\n" + "\n".join(
            f"- **{r['description']} ({r['field_code']})** – {check['missing_why'].get(r['internal_field'], '')}" for r in missing_rows))
        st.info(t("is_fix_first"))
        return
    st.success(t("fc_ok"))

    # Step 3 - optional side files and prior-year values
    st.subheader(t("is_step3"))
    use_sample_recon = st.checkbox(t("is_use_sample_recon"), value=using_sample, key=f"is_sample_recon_{using_sample}")
    esl_up = st.file_uploader(t("is_esl"), type=["csv", "txt", "xlsx", "xls"], key="is_esl_up", on_change=_is_reset)
    vat_up = st.file_uploader(t("is_vat"), type=["csv", "txt", "xlsx", "xls"], key="is_vat_up", on_change=_is_reset)
    esl = _is_read_upload(esl_up, "ESL")
    vat = _is_read_upload(vat_up, "VAT")
    if use_sample_recon:
        esl = esl if esl is not None else pd.read_csv(SAMPLE_ESL, dtype=str, comment="#")
        vat = vat if vat is not None else pd.read_csv(SAMPLE_VAT, dtype=str, comment="#")
    internal = is_fields.apply_mapping(frame, check["mapping"])
    countries = sorted({str(c).strip().upper() for c in internal.get("reporting_country", pd.Series(dtype=str)).dropna()} - {""})[:27]
    prior_default = pd.DataFrame([
        {"reporting_country": c, "flow": f, "value": SAMPLE_PRIOR_YEAR.get((c, f)) if using_sample else None}
        for c in countries for f in ("arrival", "dispatch")
    ])
    st.caption(t("is_prior"))
    prior_edit = st.data_editor(prior_default, disabled=["reporting_country", "flow"], hide_index=True,
                                key=f"is_prior_{digest[:12]}_{len(countries)}",
                                column_config={"value": st.column_config.NumberColumn(min_value=0.0, format="%.0f")})
    prior = {(r["reporting_country"], r["flow"]): float(r["value"]) for r in prior_edit.to_dict("records")
             if r.get("value") is not None and not pd.isna(r["value"])}

    # Run
    run_key = hashlib.md5(json.dumps([digest, preset, check["mapping"], sorted(map(str, prior.items())),
                                      None if esl is None else len(esl), None if vat is None else len(vat),
                                      bool(use_sample_recon)], default=str).encode()).hexdigest()
    if st.button(t("is_run"), type="primary", key="is_run_btn"):
        with st.spinner(t("is_running")):
            try:
                result = run_intrastat(internal, esl, vat, prior_year=prior or None)
                st.session_state.is_result = {"key": run_key, "result": result, "files": {}}
            except Exception as exc:  # friendly message instead of a stack trace
                st.error(f"{t('is_error')}: {exc}")
                return
    stored = st.session_state.get("is_result")
    if not stored or stored.get("key") != run_key:
        return
    render_intrastat_results(stored, system_name or preset_label(preset))


def render_intrastat_results(stored: dict, system_label: str) -> None:
    result = stored["result"]
    st.subheader(t("is_step4"))
    for err in result.input_errors:
        st.error(err)
    for warn in result.input_warnings:
        st.warning(warn)
    if not result.ok and result.lines.empty:
        return
    f = result.findings
    k1, k2, k3, k4 = st.columns(4)
    k1.metric(t("is_k_lines"), f"{len(result.lines):,}")
    k2.metric(t("is_k_err"), int((f["severity"] == "ERROR").sum()))
    k3.metric(t("is_k_warn"), int((f["severity"] == "WARNING").sum()))
    k4.metric(t("is_k_decl"), f"{len(result.declaration):,}")

    st.markdown(f"**{t('is_rc_title')}**")
    summary = result.root_cause_summary
    cols = st.columns(len(summary))
    for col, rec in zip(cols, summary.to_dict("records")):
        with col:
            with st.container(border=True):
                st.markdown(f"**{is_cause_label(rec['root_cause'])}**")
                if rec["root_cause"] == "Threshold & obligation":
                    st.caption(rec["top_checks"])
                else:
                    st.markdown(f"<span style='color:#C00000;font-size:1.4rem;font-weight:600'>{rec['errors']}</span> "
                                f"<span style='color:#7F6000'>· {rec['warnings']} ⚠</span>", unsafe_allow_html=True)
                    st.caption(rec["top_checks"] or "–")

    tabs = st.tabs([t("is_tab_findings"), t("is_tab_thresholds"), t("is_tab_esl"), t("is_tab_vat"), t("is_tab_decl"), t("is_tab_rules")])
    with tabs[0]:
        a, b, c = st.columns(3)
        sev = a.multiselect(t("is_f_sev"), ["ERROR", "WARNING", "INFO"], default=["ERROR", "WARNING"], key="is_f_sev")
        causes = b.multiselect(t("is_f_cause"), IS_ROOT_CAUSES, default=[], format_func=is_cause_label, key="is_f_cause")
        ccs = c.multiselect(t("is_f_country"), sorted(set(f["reporting_country"]) - {""}), default=[], key="is_f_cc")
        shown = f[f["severity"].isin(sev or ["ERROR", "WARNING", "INFO"])]
        if causes:
            shown = shown[shown["root_cause"].isin(causes)]
        if ccs:
            shown = shown[shown["reporting_country"].isin(ccs)]
        st.caption(t("is_f_shown").format(n=min(len(shown), 5000), total=len(f)) + " · " + t("is_msg_lang"))
        view = shown.head(5000)[["severity", "root_cause", "check_id", "document_id", "line_no", "reporting_country", "flow",
                                 "field", "value", "message", "where_to_fix"]].copy()
        view["root_cause"] = view["root_cause"].map(is_cause_label)
        st.dataframe(view.style.map(lambda v: f"background-color: {IS_SEV_COLOUR.get(v, '')}" if v in IS_SEV_COLOUR else "",
                                    subset=["severity"]), hide_index=True, width="stretch", height=380)
    with tabs[1]:
        st.dataframe(result.thresholds, hide_index=True, width="stretch")
    for tab, frame in ((tabs[2], result.esl_recon), (tabs[3], result.vat_recon)):
        with tab:
            if frame is None:
                st.info(t("is_no_recon"))
            else:
                st.dataframe(frame.style.map(lambda v: "background-color: #C6EFCE" if v == "Match" else
                                             ("background-color: #FFC7CE" if v == "Difference" else ""), subset=["status"])
                             .format(precision=2, thousands=" "),
                             hide_index=True, width="stretch")
    with tabs[4]:
        exclude = st.toggle(t("is_excl"), value=False, key="is_excl")
        decl = result.declaration if not exclude else is_build_declaration(result.lines, result.findings, exclude_errors=True)
        st.caption(t("is_decl_note"))
        st.dataframe(decl, hide_index=True, width="stretch", height=320)
    with tabs[5]:
        st.caption(t("is_rules_note").format(date=is_rules_doc()["snapshot_date"]))
        rules = is_rules_frame()
        st.dataframe(rules.style.map(lambda v: "background-color: #FFEB9C" if str(v).startswith("to_verify") else
                                     ("background-color: #C6EFCE" if str(v).startswith("verified") else ""),
                                     subset=["threshold_data_status"]), hide_index=True, width="stretch", height=320)

    files = stored.setdefault("files", {})
    fkey = "excl" if st.session_state.get("is_excl") else "all"
    if fkey not in files and len(result.lines) > IS_EAGER_REPORT_LINES:
        # Large files: building the formatted Excel takes a while, so only on request.
        st.caption(t("is_big_report").format(n=len(result.lines)))
        if not st.button(t("is_prep_report"), key=f"is_prep_{fkey}"):
            st.caption(f"{system_label} · {t('footer')} · v{__version__}")
            return
    if fkey not in files:
        from dataclasses import replace

        res = result if fkey == "all" else replace(result, declaration=is_build_declaration(result.lines, result.findings, exclude_errors=True))
        try:
            with st.spinner(t("is_building_report")):
                files[fkey] = (write_intrastat_report(res), is_declaration_csv(res.declaration))
        except Exception as exc:  # friendly message instead of a stack trace
            st.error(f"{t('is_error')}: {exc}")
            return
    xlsx, csv_bytes = files[fkey]
    d1, d2, _ = st.columns([2, 2, 3])
    with d1:
        st.download_button(t("is_dl_report"), data=xlsx, file_name="intrastat_report.xlsx",
                           mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", key="is_dl_xlsx",
                           width="stretch", type="primary")
    with d2:
        st.download_button(t("is_dl_csv"), data=csv_bytes, file_name="intrastat_declaration.csv", mime="text/csv",
                           key="is_dl_csv", width="stretch")
    st.caption(f"{system_label} · {t('footer')} · v{__version__}")


# ---------------------------------------------------------------------------
# Router
# ---------------------------------------------------------------------------
if st.session_state.view == "country" and st.session_state.country_code:
    render_country()
elif st.session_state.view == "regression":
    render_regression()
elif st.session_state.view == "intrastat":
    render_intrastat()
else:
    render_dashboard()
