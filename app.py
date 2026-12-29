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
from vat_mapper.llm import FallbackLlmClient, build_llm_client
from vat_mapper import __version__
from vat_mapper.ui_theme import (
    inject_enterprise_css,
    manage_view_scroll,
    render_footer,
    render_hero,
    render_module_card_body,
    render_section_header,
    render_sidebar,
    render_subpage_eyebrow,
)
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
from vat_mapper.i18n import tr, tr_reasons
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
            "This tool shows how indirect-tax data can be mapped and checked across the EU. It maps "
            "invoice lines to a VAT tax code and return box for each of the 27 EU Member States and "
            "runs regression tests that compare a tax engine's results with the expected VAT treatment. "
            "Its Intrastat module validates declaration lines, reconciles them with the VAT register "
            "and assesses a company code against a reference one. The EC Sales List (ESL / VAT-UE) "
            "module classifies EU-27 B2B sales into Goods, Services and Triangulation and runs a "
            "3-way reconciliation (VAT Return ↔ EC Sales List ↔ Intrastat Dispatches). It also checks "
            "VAT IDs offline and in the official EC VIES service, and CN8 commodity codes against the "
            "Combined Nomenclature 2026 and 2027. Nothing is filed with a tax authority – it is a "
            "portfolio demonstration on example data."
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
        "api_key": "Your own OPENAI_API_KEY (kept only in this browser session)",
        "api_key_help": "Used only in this browser session and never stored. The key configured on the server is used only by the Month-End Close Assistant.",
        "key_ok": "Your API key will be used for this session.",
        "key_missing": "Paste your own OpenAI API key above, or stay in Mock mode. Without a key the run uses Mock mode.",
        "ai_fallback": "The OpenAI request failed (invalid key, missing permission or service unavailable). The result below comes from Mock mode (rules).",
        "ai_no_key_run": "OpenAI mode needs your own API key, pasted in Advanced. This run used Mock mode (rules).",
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
            "To narzędzie pokazuje, jak w UE można mapować i sprawdzać dane dotyczące podatków pośrednich. "
            "Przypisuje linie faktur do kodu VAT i pola deklaracji w każdym z 27 państw członkowskich UE "
            "oraz przeprowadza testy regresyjne, które porównują wyniki silnika podatkowego z oczekiwanym "
            "traktowaniem VAT. Moduł Intrastat sprawdza pozycje deklaracji, uzgadnia je z rejestrem VAT "
            "i ocenia kod spółki na tle kodu referencyjnego. Moduł VAT-UE (EC Sales List / ESL) "
            "klasyfikuje unijną sprzedaż B2B na towary, usługi i transakcje trójstronne oraz wykonuje "
            "uzgodnienie 3-stronne (deklaracja VAT ↔ VAT-UE ↔ Intrastat Wywóz). Aplikacja sprawdza też "
            "numery VAT offline i w oficjalnej usłudze VIES Komisji Europejskiej oraz kody towarów CN8 "
            "według Nomenklatury Scalonej 2026 i 2027. Nic nie jest wysyłane do urzędu – to demonstracja "
            "portfolio na danych przykładowych."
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
        "api_key": "Twój własny OPENAI_API_KEY (tylko w tej sesji przeglądarki)",
        "api_key_help": "Używany tylko w tej sesji przeglądarki i nigdzie niezapisywany. Klucz skonfigurowany na serwerze służy wyłącznie asystentowi zamknięcia miesiąca.",
        "key_ok": "Twój klucz API będzie używany w tej sesji.",
        "key_missing": "Wklej powyżej własny klucz API OpenAI albo zostań w trybie Mock. Bez klucza uruchomienie użyje trybu Mock.",
        "ai_fallback": "Zapytanie do OpenAI nie powiodło się (nieprawidłowy klucz, brak uprawnień lub usługa niedostępna). Wynik poniżej pochodzi z trybu Mock (reguły).",
        "ai_no_key_run": "Tryb OpenAI wymaga własnego klucza API wklejonego w sekcji Zaawansowane. To uruchomienie użyło trybu Mock (reguły).",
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
        "rt_nav_title": "Tax Engine Regression Testing",
        "rt_nav_text": (
            "Connectors between SAP / Oracle / ERP systems and indirect tax engines are standard – proving "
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
        "rt_nav_title": "Testy regresji Tax Engine",
        "rt_nav_text": (
            "Konektory SAP / Oracle / ERP do silników podatkowych (tax engines) są standardem – sprawdzenie, "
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


# v3.8.1: labels that used to be hard-coded in English (i18n audit)
T["en"].update({
    "kpi_lines": "Lines", "run_error": "Could not run the mapping",
    "lbl_desc": "Description", "lbl_treat": "Rule engine treatment", "lbl_code": "Suggested code", "lbl_boxes": "boxes",
    "lbl_just": "Justification", "lbl_flags": "Flags", "lbl_rule_notes": "Rule notes",
    "rates_src": "Rates source", "checked_on": "Checked on", "catalog_title": "Tax-code catalog ({n} codes)",
    "col_code": "code", "col_rate": "rate %", "col_label": "label", "col_side": "side", "col_treatment": "treatment",
    "col_boxes": "return boxes", "col_valid": "valid", "col_description": "description",
    "field_note": "(field) = no standard field in that system - the generic column name is kept.",
    "field_note_is": "(field) = no standard field in that system - the generic column name is kept. Simplified, documented subset.",
    "ai_lang_note": "The AI justifications were written while {lang} was selected – run the mapping again to get them in the selected language.",
    "lang_en": "English", "lang_pl": "Polish",
    "rt_scenario": "Scenario", "rt_inputs": "Inputs", "rt_supplier": "supplier", "rt_customer": "customer", "rt_ship": "ship",
    "rt_product": "product", "rt_expected": "Expected", "rt_actual": "Actual", "rt_code": "code", "rt_rc": "reverse charge",
    "rt_boxes": "boxes", "rt_likely": "Likely cause", "rt_wording": "Invoice wording",
})
T["pl"].update({
    "kpi_lines": "Linie", "run_error": "Nie udało się uruchomić mapowania",
    "lbl_desc": "Opis", "lbl_treat": "Traktowanie wg reguł", "lbl_code": "Proponowany kod", "lbl_boxes": "pola",
    "lbl_just": "Uzasadnienie", "lbl_flags": "Flagi", "lbl_rule_notes": "Uwagi reguł",
    "rates_src": "Źródło stawek", "checked_on": "Sprawdzono", "catalog_title": "Katalog kodów VAT ({n} kodów)",
    "col_code": "kod", "col_rate": "stawka %", "col_label": "opis stawki", "col_side": "strona", "col_treatment": "traktowanie",
    "col_boxes": "pola deklaracji", "col_valid": "okres ważności", "col_description": "opis",
    "field_note": "(pole) = brak standardowego pola w tym systemie – zostaje ogólna nazwa kolumny.",
    "field_note_is": "(pole) = brak standardowego pola w tym systemie – zostaje ogólna nazwa kolumny. Uproszczony, udokumentowany zakres.",
    "ai_lang_note": "Uzasadnienia AI powstały przy wybranym języku: {lang} – uruchom mapowanie ponownie, aby dostać je w wybranym języku.",
    "lang_en": "angielski", "lang_pl": "polski",
    "rt_scenario": "Scenariusz", "rt_inputs": "Dane wejściowe", "rt_supplier": "dostawca", "rt_customer": "nabywca", "rt_ship": "wysyłka",
    "rt_product": "produkt", "rt_expected": "Oczekiwane", "rt_actual": "Rzeczywiste", "rt_code": "kod", "rt_rc": "odwrotne obciążenie",
    "rt_boxes": "pola", "rt_likely": "Prawdopodobna przyczyna", "rt_wording": "Adnotacja na fakturze",
})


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


def localize_mapper_frame(df: pd.DataFrame, lang: str) -> pd.DataFrame:
    """v3.8.1: flags, justification, status and notes in the selected language, resolved at render time."""
    out = df.copy()
    for col in ("flags", "justification", "status", "return_boxes_status", "rule_notes"):
        if col in out.columns:
            out[col] = [tr(v, lang) for v in out[col]]
    return out


def mapper_excel(run: dict, lang: str) -> bytes:
    """Excel report of a mapping run in the selected language (built once per language)."""
    vies_map = run.get("vies_map") if run.get("vies_on") else None
    key = "excel_" + lang + ("_vies" if vies_map else "")
    if key not in run:
        if "results" not in run:
            return run.get("excel", b"")
        with tempfile.TemporaryDirectory() as tmp:
            path = write_report(run["results"], Path(tmp) / "vat_mapping_report.xlsx", lang=lang, **run["excel_args"],
                                vat_ids=vid_lines.mapper_checks(run["results"], vies_map, lang))
            run[key] = path.read_bytes()
    return run[key]


def status_style(value: str) -> str:
    if value == STATUS_OK:
        return "background-color: #C6EFCE"
    return "background-color: #FFC7CE"


# ---------------------------------------------------------------------------
# Page chrome
# ---------------------------------------------------------------------------
st.set_page_config(page_title="EU Indirect Tax Engine | Arek Wasik", page_icon="🇪🇺", layout="wide", initial_sidebar_state="expanded")
inject_enterprise_css()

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


def _lang_changed() -> None:
    st.session_state.lang = "en" if st.session_state.get("lang_radio") == "EN" else "pl"


def language_bar() -> None:
    # Rendered globally in the top utility bar before routing.
    return None


def render_top_utility_bar() -> None:
    left, right = st.columns([6, 1], vertical_alignment="center")
    with left:
        lbl = "EU Indirect Tax Technology Console" if st.session_state.lang == "en" else "Konsola Indirect Tax Technology UE"
        st.markdown(f"<div class='etx-topbar-label'>{lbl}</div>", unsafe_allow_html=True)
    with right:
        current = 0 if st.session_state.lang == "en" else 1
        choice = st.radio(
            t("lang"),
            ["EN", "PL"],
            index=current,
            horizontal=True,
            label_visibility="collapsed",
            key="lang_radio",
            on_change=_lang_changed,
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
    lang = st.session_state.lang
    render_hero(lang, __version__)
    from vat_mapper.close.ui import render_entry_card
    render_entry_card()
    render_disclaimer()

    k1, k2, k3 = st.columns(3)
    k1.metric(t("kpi_countries"), "27", help=t("kpi_help_countries"))
    k2.metric(t("kpi_verified"), str(N_VERIFIED), help=t("kpi_help_verified"))
    k3.metric(t("kpi_changes"), str(len(CHANGES)), help=t("kpi_help_changes"))

    from vat_mapper.cn import texts as _cn_texts
    from vat_mapper.esl import texts as _esl_texts
    from vat_mapper.vatid import texts as _vi_texts

    render_section_header(
        "Platform Modules" if lang == "en" else "Moduły platformy",
        "Select a workflow below or switch directly from the left console" if lang == "en"
        else "Wybierz moduł poniżej lub przełącz bezpośrednio z panelu bocznego",
    )

    # Row 1: 3 core tax-tech modules
    r1c1, r1c2, r1c3 = st.columns(3, gap="medium")
    with r1c1:
        with st.container(border=True, height="stretch", vertical_alignment="distribute"):
            render_module_card_body(
                "REGRESSION TESTING" if lang == "en" else "TESTY REGRESJI",
                "navy",
                t("rt_nav_title"),
                t("rt_nav_text"),
            )
            if st.button(t("rt_open"), type="primary", key="open_regression", width="stretch"):
                go_regression()
                st.rerun()

    with r1c2:
        with st.container(border=True, height="stretch", vertical_alignment="distribute"):
            render_module_card_body(
                "INTRASTAT COMPLIANCE" if lang == "en" else "COMPLIANCE INTRASTAT",
                "teal",
                t("is_nav_title"),
                t("is_nav_text"),
            )
            if st.button(t("is_open"), type="primary", key="open_intrastat", width="stretch"):
                go_intrastat()
                st.rerun()

    with r1c3:
        with st.container(border=True, height="stretch", vertical_alignment="distribute"):
            render_module_card_body(
                "RECONCILIATION" if lang == "en" else "UZGODNIENIE",
                "indigo",
                t("sy_nav_title"),
                t("sy_nav_text"),
            )
            if st.button(t("sy_open"), type="primary", key="open_sync", width="stretch"):
                go_sync()
                st.rerun()

    # Row 2: 3 compliance, readiness & master-data modules
    r2c1, r2c2, r2c3 = st.columns(3, gap="medium")
    with r2c1:
        with st.container(border=True, height="stretch", vertical_alignment="distribute"):
            render_module_card_body(
                "ERP READINESS" if lang == "en" else "GOTOWOŚĆ ERP",
                "amber",
                as_texts.ui("nav_title", lang),
                as_texts.ui("nav_text", lang),
            )
            if st.button(as_texts.ui("open", lang), type="primary", key="open_assess", width="stretch"):
                st.session_state.view = "assess"
                st.rerun()

    with r2c2:
        with st.container(border=True, height="stretch", vertical_alignment="distribute"):
            render_module_card_body(
                "EC SALES LIST · 3-WAY" if lang == "en" else "VAT-UE · 3-WAY",
                "indigo",
                _esl_texts.ui("nav_title", lang),
                _esl_texts.ui("nav_text", lang),
            )
            if st.button(_esl_texts.ui("open", lang), type="primary", key="open_esl", width="stretch"):
                st.session_state.view = "esl"
                st.rerun()

    with r2c3:
        with st.container(border=True, height="stretch", vertical_alignment="distribute"):
            render_module_card_body(
                "MASTER DATA · VIES" if lang == "en" else "DANE PODSTAWOWE · VIES",
                "slate",
                _vi_texts.ui("nav_title", lang),
                _vi_texts.ui("nav_text", lang),
            )
            if st.button(_vi_texts.ui("open", lang), type="primary", key="open_vies", width="stretch"):
                st.session_state.view = "vies"
                st.rerun()

    # Row 3: CN8 Commodity Code Lookup (full-width enterprise card)
    with st.container(border=True):
        cn_text_col, cn_btn_col = st.columns([4, 1], vertical_alignment="center")
        with cn_text_col:
            render_module_card_body(
                "MASTER DATA · CN8" if lang == "en" else "DANE PODSTAWOWE · CN8",
                "slate",
                _cn_texts.ui("nav_title", lang),
                _cn_texts.ui("nav_text", lang),
                wide=True,
            )
        with cn_btn_col:
            if st.button(_cn_texts.ui("open", lang), type="primary", key="open_cn", width="stretch"):
                st.session_state.view = "cn"
                st.rerun()

    render_section_header(
        "EU-27 VAT Determination & Rate Coverage" if lang == "en" else "Mapowanie VAT i stawki w UE-27",
        "Click any Member State on the map or pick a country below to run invoice VAT mapping" if lang == "en"
        else "Kliknij państwo na mapie lub wybierz kraj poniżej, aby uruchomić mapowanie kodów VAT",
    )

    map_col, list_col = st.columns([3, 2], vertical_alignment="top", gap="medium")
    with map_col:
        with st.container(border=True):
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
        with st.container(border=True):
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
            badge_cls = "etx-cc-badge-ok" if cfg.return_boxes_verified else "etx-cc-badge-ind"
            badge = "✓ " + t("verified") if cfg.return_boxes_verified else "• " + t("indicative")
            name = cfg.name_pl if st.session_state.lang == "pl" else cfg.name_en
            st.markdown(
                f"<div class='etx-cc-tile'>"
                f"  <div class='etx-cc-top'>"
                f"    <span class='etx-cc-flag'>{flag(cc)}</span>"
                f"    <span class='etx-cc-rate'>{cfg.standard_rate:g}%</span>"
                f"  </div>"
                f"  <div class='etx-cc-name'>{name}</div>"
                f"  <div class='{badge_cls}'>{badge}</div>"
                f"</div>",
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


def preset_label(key: str, lang: str | None = None) -> str:
    lang = lang or st.session_state.get("lang")
    labels = PRESET_LABELS_PL if lang == "pl" else PRESET_LABELS
    return labels.get(key, key)


def lang_sticky(key: str) -> None:
    """v3.8.1: a selectbox keeps its selection by the displayed label - re-apply the selection after a language switch."""
    ss = st.session_state
    lang = ss.get("lang", "en")
    shadow, mark = f"_keep_{key}", f"_keep_lang_{key}"
    if ss.get(mark) not in (None, lang) and shadow in ss:
        ss[key] = ss[shadow]
    ss[mark] = lang


def lang_keep(key: str) -> None:
    if key in st.session_state:
        st.session_state[f"_keep_{key}"] = st.session_state[key]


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
        lang_sticky(f"{prefix}_preset")
        st.selectbox(t("sys_select"), PRESET_KEYS, format_func=lambda k, lg=st.session_state.get("lang", "en"): preset_label(k, lg), key=f"{prefix}_preset",
                     on_change=on_change, help=t("sys_help"))
    with c2:
        st.text_input(t("sys_name"), key=f"{prefix}_sysname", placeholder=t("sys_name_ph"))
    with st.expander(t("map_table_title")):
        lg = st.session_state.get("lang", "en")
        table = mapping_table(lang=lg)
        table.columns = [t("col_description"), preset_label("generic", lg)] + [PRESET_LABELS[k] for k in PRESETS if k != "generic"]
        st.dataframe(table, hide_index=True, width="stretch")
        st.caption(t("field_note") + " "
                   + " · ".join(f"{p.label}: {p.tables}" for k, p in PRESETS.items() if k != "generic"))
    lang_keep(f"{prefix}_preset")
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
            visitor_key = (st.session_state.get("_session_api_key") or "").strip()
            if visitor_key:  # only a key the visitor entered; the server key is reserved for the Close Assistant
                if st.button(t("ai_button") + (f" ({system_name})" if system_name else ""), key=f"{prefix}_ai_btn"):
                    with st.spinner("…"):
                        got = suggest_with_llm(columns, kind, system_name, frame.head(5), timeout=8.0,
                                         api_key=visitor_key, allow_env_key=False)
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
                    "reason": tr_reasons(p["reason"], st.session_state.get("lang", "en")),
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
    rows["status"] = rows["status"].map(lambda s: f"{STATUS_ICON.get(s, '')} {tr(s, st.session_state.get('lang', 'en'))}")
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
    render_subpage_eyebrow("EU-27 VAT DETERMINATION" if st.session_state.lang == "en" else "MAPOWANIE VAT UE-27", "navy")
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
            pd.DataFrame(country.rates).rename(columns={"rate": t("col_rate"), "label": t("col_label")}),
            hide_index=True,
            width="stretch",
        )
        source = country.rates_source
        st.markdown(f"**{t('rates_src')}:** {source.get('url', 'n/a')}  \n**{t('checked_on')}:** {source.get('checked_on', 'n/a')}")
        if country.unverified:
            st.markdown("**" + t("not_verified") + ":**  \n" + "  \n".join(f"- {u}" for u in country.unverified))
        st.warning(f"{t('check_before')}: {country.check_before_use}")
        catalog = load_catalog(country.catalog_path)
        st.markdown(f"**{t('catalog_title').format(n=len(catalog))}:**")
        st.dataframe(
            pd.DataFrame(
                [
                    {
                        t("col_code"): c.code,
                        t("col_rate"): c.rate,
                        t("col_side"): c.side,
                        t("col_treatment"): c.treatment,
                        t("col_boxes"): c.return_boxes,
                        t("col_valid"): f"{c.valid_from or ''} – {c.valid_to or ''}" if (c.valid_from or c.valid_to) else "",
                        t("col_description"): c.description_pl if st.session_state.lang == "pl" else c.description_en,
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
                help=t("api_key_help"),
                key="api_key_input",
            )
            if typed_key:
                st.session_state["_session_api_key"] = typed_key  # this browser session only
            if (st.session_state.get("_session_api_key") or "").strip():
                st.success(t("key_ok"))
                st.caption(t("api_key_help"))
            else:
                st.warning(t("key_missing"))
                st.caption(t("api_key_help"))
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
    vc1, vc2 = st.columns([2, 3])
    map_vies_on = vc1.checkbox(vid_ui("map_vies_on", lang), value=False, help=vid_ui("map_vies_help", lang), key="map_vies_on")
    map_vies_req = vc2.text_input(vi_texts.ui("requester", lang), value="", max_chars=20, key="map_vies_req",
                                  help=vi_texts.ui("requester_help", lang)) if map_vies_on else ""
    run_clicked = st.button(t("map_button"), type="primary", disabled=not ready, key="map_codes")

    if run_clicked and ready:
        try:
            visitor_key = (st.session_state.get("_session_api_key") or "").strip()
            client = build_llm_client(mode, language=st.session_state.get("lang", "en"),
                                      api_key=visitor_key or None, allow_env_key=False)
            if client.mode == "OPENAI":
                client = FallbackLlmClient(client)
            no_key_run = mode == "openai" and not visitor_key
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
            st.session_state["run"] = {
                "country": country.code,
                "mode": client.mode,
                "frame": results_to_dataframe(results, country),
                "boxes_verified": country.return_boxes_verified,
                "results": results,
                "excel_args": dict(llm_mode=client.mode, country=country, preset=preset,
                                   mapping=fc["mapping"] if preset == OTHER_KEY else None,
                                   descriptions=bool(st.session_state.get("map_desc_row", True)), system_label=system_name),
                "lang": st.session_state.get("lang", "en"),
                "preset": preset,
                "mapping": fc["mapping"],
                "ai_fallback": bool(getattr(client, "fell_back", False) or getattr(client, "failed", False)),
                "ai_no_key": no_key_run,
            }
        except Exception as exc:  # show a friendly message instead of a stack trace
            st.session_state.pop("run", None)
            st.error(f"{t('run_error')}: {exc}")

    # Step 3
    run = st.session_state.get("run")
    if run and run.get("country") == country.code:
        frame: pd.DataFrame = run["frame"]
        st.subheader(t("step3"))
        lang = st.session_state.get("lang", "en")
        if run.get("ai_fallback"):
            st.warning(t("ai_fallback"))
        elif run.get("ai_no_key"):
            st.warning(t("ai_no_key_run"))
        if run["mode"] == "MOCK":
            st.info(t("mock_info"))
        elif run.get("lang", lang) != lang:
            st.caption(t("ai_lang_note").format(lang=t("lang_" + run.get("lang", "en"))))
        ok_count = int((frame["status"] == STATUS_OK).sum())
        review_count = len(frame) - ok_count
        total_net = float(frame["net_amount"].sum())
        currency = frame["currency"].iloc[0] if "currency" in frame.columns and len(frame) else ""
        c1, c2, c3, c4 = st.columns(4)
        c1.metric(t("kpi_lines"), len(frame))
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
        shown, config, names = labelled_table(localize_mapper_frame(view[columns].head(2000), lang),
                                              run.get("preset", "generic"), run.get("mapping"))
        fmt = {"net_amount": "{:,.2f}", "suggested_rate": "{:g}", "confidence": "{:.2f}"}
        st.dataframe(
            shown.style.map(status_style, subset=[names.get("status", "status")])
            .format({names.get(k, k): v for k, v in fmt.items()}, na_rep=""),
            column_config=config,
            hide_index=True,
            width="stretch",
        )

        # v3.11.0: VAT ID check on the lines where the counterparty VAT ID matters
        if bool(map_vies_on) != bool(run.get("vies_on")) or (map_vies_on and map_vies_req.strip() != run.get("vies_req", "")):
            run["vies_on"] = bool(map_vies_on)
            run["vies_req"] = map_vies_req.strip()
            run["vies_map"] = None
            if map_vies_on:
                ids = vid_lines.mapper_vies_candidates(run["results"])
                res_v = run_vies_batch(ids, map_vies_req.strip(), True) if ids else []
                run["vies_map"] = {r.vat_id: r.to_dict() for r in res_v}
        vid_show_mapper(run, lang)

        st.download_button(
            t("download"),
            data=mapper_excel(run, lang),
            file_name=f"vat_mapping_report_{run['country'].lower()}_{run.get('preset', 'generic')}.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            type="primary",
        )

        with st.expander(t("inspect")):
            choice = st.selectbox(t("invoice"), list(frame["invoice_id"]), key="inspect_inv")
            row = localize_mapper_frame(frame[frame["invoice_id"] == choice], lang).iloc[0]
            st.markdown(f"**{t('lbl_desc')}:** {row['description']}")
            st.markdown(f"**{t('lbl_treat')}:** `{row['rule_treatment']}`")
            st.markdown(
                f"**{t('lbl_code')}:** `{row['suggested_tax_code']}` ({row['suggested_rate']}%) – {t('lbl_boxes')}: {row['return_boxes']}"
            )
            st.markdown(f"**{t('lbl_just')}:** {row['justification']}")
            st.markdown(f"**{t('lbl_flags')}:** {row['flags'] or '—'}")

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

    render_subpage_eyebrow("REGRESSION TESTING" if st.session_state.lang == "en" else "TESTY REGRESJI", "navy")
    st.title(t("rt_title"))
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
        lang_sticky("rt_scope")
        st.selectbox(
            t("rt_scope"),
            ["ALL"] + CODES,
            format_func=lambda cc, lg=st.session_state.get("lang", "en"): "🇪🇺  " + T[lg]["rt_all"] if cc == "ALL" else country_label(CONFIGS[cc], lg),
            key="rt_scope",
        )
        lang_keep("rt_scope")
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
        choice = st.selectbox(t("rt_scenario"), failing, key="rt_inspect_id")
        pack = cached_pack(tuple(rt_scope_codes()))
        scen = pack[pack["scenario_id"] == choice].iloc[0]
        res = results[results["scenario_id"] == choice].iloc[0]
        st.markdown(f"**{scen['title']}**  \n{scen['category']} · {scen['transaction_type']} · {scen['goods_or_services']}")
        st.markdown(
            f"**{t('rt_inputs')}:** {t('rt_supplier')} {scen['supplier_country']} → {t('rt_customer')} {scen['customer_country']} · {t('rt_ship')} "
            f"{scen['ship_from_country']} → {scen['ship_to_country']} · {scen['customer_type']} · VAT ID: "
            f"{scen['customer_vat_id']} · {t('rt_product')}: {scen['product_category']}"
        )
        st.markdown(
            f"**{t('rt_expected')}:** {t('rt_code')} `{scen['expected_tax_code'] or '—'}` · {scen['expected_rate']:g}% · {t('rt_rc')} "
            f"{'Y' if scen['expected_reverse_charge'] else 'N'} · {t('rt_boxes')}: {scen['expected_return_boxes'] or '—'}"
        )
        actual_rate = "—" if pd.isna(res["actual_rate"]) else f"{res['actual_rate']:g}%"
        actual_rc = "—" if res["actual_reverse_charge"] is None or pd.isna(res["actual_reverse_charge"]) else (
            "Y" if res["actual_reverse_charge"] else "N"
        )
        st.markdown(
            f"**{t('rt_actual')}:** {t('rt_code')} `{res['actual_tax_code'] or '—'}` · {actual_rate} · {t('rt_rc')} {actual_rc} → "
            f"**{res['status']}**"
        )
        if res["likely_cause"]:
            st.markdown(f"**{t('rt_likely')}:** {res['likely_cause']}")
        if scen["expected_invoice_wording"]:
            st.markdown(f"**{t('rt_wording')}:** {scen['expected_invoice_wording']}")
        if scen["notes"]:
            st.caption(scen["notes"])


# ---------------------------------------------------------------------------
# Intrastat page (v3.6) - data quality, root causes, thresholds, reconciliation, declaration
# ---------------------------------------------------------------------------
T["en"].update(
    {
        "is_nav_title": "Intrastat Data Quality & Declaration (EU-27)",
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
        "is_nav_title": "Intrastat – jakość danych i deklaracja (UE-27)",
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
from vat_mapper.intrastat.pipeline import SAMPLE_REPORTED  # noqa: E402
from vat_mapper.intrastat import completeness as is_cmp  # noqa: E402
from vat_mapper.intrastat import decision as is_dec  # noqa: E402
from vat_mapper.intrastat import mass as is_mass  # noqa: E402
from vat_mapper.intrastat.checks import CHECK_TEXT_PL as IS_CHECK_TEXT_PL  # noqa: E402


# --- v3.6.1: per-line decision, net mass, completeness and invoice kg reconciliation (unique keys: isd_*) ---
T["en"].update({
    "isd_step3_rep": "Reported Intrastat lines (optional) – CSV/Excel with document keys (document / invoice number / accounting document / delivery), CN8, value, net mass",
    "isd_rep_tpl": "Download template for reported lines (description row above field names)",
    "isd_tol": "Tolerances",
    "isd_tol_mass_abs": "Net mass per line: tolerance in kg", "isd_tol_mass_pct": "Net mass per line: tolerance in %",
    "isd_tol_inv_abs": "Invoice total kg: tolerance in kg", "isd_tol_inv_pct": "Invoice total kg: tolerance in %",
    "isd_k_required": "Lines requiring Intrastat", "isd_k_coverage": "Coverage of required value", "isd_k_kgdiff": "Invoices with kg difference",
    "isd_tab_decision": "Decision per line", "isd_tab_mass": "Net mass (kg)", "isd_tab_completeness": "Completeness",
    "isd_tab_kg": "Invoice kg reconciliation",
    "isd_dec_intro": "For every line: must it be declared in Intrastat, in which flow, and why. The flow is derived from the document type, process or ship-from / ship-to when the file has no flow.",
    "isd_dec_summary": "Lines per country, flow and decision", "isd_dec_filter": "Show decisions",
    "isd_col_decision": "Intrastat decision", "isd_col_reason": "Why", "isd_col_flow_source": "Flow from",
    "isd_mass_intro": "Expected net kg = quantity → base unit (UoM conversion) × net weight per unit → kg. Compared with the reported net mass; the likely cause is named.",
    "isd_mass_summary": "Over / under-reported kg per country and flow", "isd_mass_none": "No quantity / unit / weight columns in the file – the expected net mass cannot be computed.",
    "isd_mass_only_diff": "Show only lines with a difference",
    "isd_cmp_intro": "Every line that requires Intrastat is matched with the reported Intrastat lines – most precise key first: billing document + item → accounting document + CN8 → invoice number + CN8 → delivery + item / CN8 → material document + CN8 → document + CN8.",
    "isd_cmp_none": "No reported Intrastat lines – upload them in step 3 to check completeness. The per-line decision above shows what should be reported.",
    "isd_cmp_invoices": "Status per invoice (all document numbers side by side)", "isd_cmp_coverage": "Coverage by country and flow",
    "isd_cmp_lines": "Line matching", "isd_cmp_hide_nr": "Hide invoices that do not require Intrastat",
    "isd_kg_intro": "Total net kg per invoice: invoice lines (expected kg where computable) and delivery net weight vs the reported kg. Drill down from the invoice to CN8 and line; the line-level cause is attributed.",
    "isd_kg_pick": "Invoice to drill down", "isd_kg_only_diff": "Only invoices with a difference",
    "isd_kg_how": "How the difference is detected: for each invoice the net kg of the invoice lines (quantity × unit conversion × net weight per unit, converted to kg) is added up and compared with the kg reported in Intrastat for the same invoice (multi-key matching). Each line is then explained: missing line, gross instead of net, wrong weight unit, missing unit conversion or rounding.",
})
T["pl"].update({
    "isd_step3_rep": "Wykazane pozycje Intrastat (opcjonalnie) – CSV/Excel z numerami dokumentów (dokument / numer faktury / dokument księgowy / dostawa), CN8, wartością i masą netto",
    "isd_rep_tpl": "Pobierz szablon wykazanych pozycji (wiersz opisu nad nazwami pól)",
    "isd_tol": "Tolerancje",
    "isd_tol_mass_abs": "Masa netto pozycji: tolerancja w kg", "isd_tol_mass_pct": "Masa netto pozycji: tolerancja w %",
    "isd_tol_inv_abs": "Suma kg faktury: tolerancja w kg", "isd_tol_inv_pct": "Suma kg faktury: tolerancja w %",
    "isd_k_required": "Pozycje wymagające Intrastat", "isd_k_coverage": "Pokrycie wymaganej wartości", "isd_k_kgdiff": "Faktury z różnicą kg",
    "isd_tab_decision": "Decyzja dla pozycji", "isd_tab_mass": "Masa netto (kg)", "isd_tab_completeness": "Kompletność",
    "isd_tab_kg": "Uzgodnienie kg faktur",
    "isd_dec_intro": "Dla każdej pozycji: czy trzeba ją zgłosić w Intrastat, w jakim kierunku i dlaczego. Gdy w pliku nie ma kierunku, ustalany jest z typu dokumentu, procesu lub krajów nadania / przeznaczenia.",
    "isd_dec_summary": "Liczba pozycji wg kraju, kierunku i decyzji", "isd_dec_filter": "Pokaż decyzje",
    "isd_col_decision": "Decyzja Intrastat", "isd_col_reason": "Dlaczego", "isd_col_flow_source": "Kierunek z",
    "isd_mass_intro": "Oczekiwana masa netto = ilość → jednostka bazowa (przeliczenie JM) × masa netto na jednostkę → kg. Porównanie z wykazaną masą netto i wskazanie prawdopodobnej przyczyny.",
    "isd_mass_summary": "Kg wykazane w nadmiarze / za mało wg kraju i kierunku", "isd_mass_none": "W pliku brak kolumn ilości / jednostki / wagi – nie można wyliczyć oczekiwanej masy netto.",
    "isd_mass_only_diff": "Pokaż tylko pozycje z różnicą",
    "isd_cmp_intro": "Każda pozycja wymagająca Intrastat jest dopasowywana do wykazanych pozycji Intrastat – od najdokładniejszego klucza: dokument fakturowania + pozycja → dokument księgowy + CN8 → numer faktury + CN8 → dostawa + pozycja / CN8 → dokument materiałowy + CN8 → dokument + CN8.",
    "isd_cmp_none": "Brak wykazanych pozycji Intrastat – wczytaj je w kroku 3, aby sprawdzić kompletność. Decyzja dla pozycji pokazuje, co powinno zostać wykazane.",
    "isd_cmp_invoices": "Status faktur (wszystkie numery dokumentów obok siebie)", "isd_cmp_coverage": "Pokrycie wg kraju i kierunku",
    "isd_cmp_lines": "Dopasowanie pozycji", "isd_cmp_hide_nr": "Ukryj faktury niewymagające Intrastat",
    "isd_kg_intro": "Suma kg netto na fakturę: pozycje faktury (oczekiwane kg, gdy da się wyliczyć) i masa netto dostawy vs kg wykazane. Szczegóły od faktury przez CN8 do pozycji, z przypisaną przyczyną.",
    "isd_kg_pick": "Faktura do szczegółów", "isd_kg_only_diff": "Tylko faktury z różnicą",
    "isd_kg_how": "Jak wykrywana jest różnica: dla każdej faktury sumowane są kg netto pozycji (ilość × przeliczenie jednostki × masa netto na jednostkę, w kg) i porównywane z kg wykazanymi w Intrastat dla tej samej faktury (dopasowanie po wielu numerach). Następnie każda pozycja jest wyjaśniana: brak pozycji, brutto zamiast netto, zła jednostka wagi, brak przeliczenia jednostki lub zaokrąglenie.",
})

# decision / net-mass / completeness texts live in their modules (single source for app, Excel and tests);
# they are added to the translation dict under unique prefixes.
for _lang in ("en", "pl"):
    T[_lang].update({f"isx_{k}": v for k, v in is_dec.TEXTS[_lang].items()})
    T[_lang].update({f"ism_{k}": v for k, v in is_mass.TEXTS[_lang].items()})
    T[_lang].update({f"isc_{k}": v for k, v in is_cmp.TEXTS[_lang].items()})
    for _cid, _spec in {**is_mass.MASS_CHECKS, **is_cmp.CMP_CHECKS}.items():
        T[_lang][f"isk_{_cid}"] = _spec[0] if _lang == "en" else _spec[1]
        T[_lang][f"isf_{_cid}"] = _spec[4] if _lang == "en" else _spec[5]
    for _cid, (_title_pl, _fix_pl) in IS_CHECK_TEXT_PL.items():
        from vat_mapper.intrastat.checks import CHECKS as _IS_CHECKS  # noqa: E402
        T[_lang][f"isk_{_cid}"] = _IS_CHECKS[_cid][0] if _lang == "en" else _title_pl
        T[_lang][f"isf_{_cid}"] = _IS_CHECKS[_cid][3] if _lang == "en" else _fix_pl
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
    render_subpage_eyebrow("INTRASTAT COMPLIANCE" if st.session_state.lang == "en" else "COMPLIANCE INTRASTAT", "teal")
    st.title(t("is_title"))
    render_disclaimer()
    st.write(t("is_intro"))
    st.button(t("sy_open_is"), key="open_sync_is", on_click=go_sync)

    # Step 1 - system
    st.subheader(t("is_step1"))
    c1, c2 = st.columns([3, 3])
    with c1:
        lang_sticky("is_preset")
        st.selectbox(t("sys_select"), PRESET_KEYS, format_func=lambda k, lg=st.session_state.get("lang", "en"): preset_label(k, lg),
                     key="is_preset", on_change=_is_reset,
                     help=t("sys_help"))
    with c2:
        st.text_input(t("sys_name"), key="is_sysname", placeholder=t("sys_name_ph"))
    lang_keep("is_preset")
    preset = st.session_state.get("is_preset", "generic")
    system_name = st.session_state.get("is_sysname", "") or ""
    with st.expander(t("is_fields_title")):
        st.dataframe(is_field_table(), hide_index=True, width="stretch")
        st.caption(t("field_note_is"))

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
                 "reason": tr_reasons(p["reason"], st.session_state.get("lang", "en"))}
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
    rows["status"] = rows["status"].map(lambda s: f"{STATUS_ICON.get(s, '')} {tr(s, st.session_state.get('lang', 'en'))}")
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
    rep_up = st.file_uploader(t("isd_step3_rep"), type=["csv", "txt", "xlsx", "xls"], key="is_rep_up", on_change=_is_reset)
    reported = _is_read_upload(rep_up, "Reported")
    if reported is not None and len(reported) > INTRASTAT_MAX_LINES:
        st.warning(t("is_too_many").format(n=len(reported), limit=INTRASTAT_MAX_LINES))
        reported = reported.head(INTRASTAT_MAX_LINES)
    if use_sample_recon:
        esl = esl if esl is not None else pd.read_csv(SAMPLE_ESL, dtype=str, comment="#")
        vat = vat if vat is not None else pd.read_csv(SAMPLE_VAT, dtype=str, comment="#")
        reported = reported if reported is not None else pd.read_csv(SAMPLE_REPORTED, dtype=str, comment="#")
    st.download_button(t("isd_rep_tpl"), data=is_cmp.reported_template_excel(st.session_state.get("lang", "en"),
                       pd.read_csv(SAMPLE_REPORTED, dtype=str, comment="#")), file_name="intrastat_reported_lines_template.xlsx",
                       mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", key="is_rep_tpl")
    with st.expander(t("isd_tol")):
        tc1, tc2, tc3, tc4 = st.columns(4)
        tol_m_abs = tc1.number_input(t("isd_tol_mass_abs"), min_value=0.0, value=is_mass.DEFAULT_ABS_KG, step=0.5, key="is_tol_m_abs")
        tol_m_pct = tc2.number_input(t("isd_tol_mass_pct"), min_value=0.0, value=is_mass.DEFAULT_PCT, step=0.5, key="is_tol_m_pct")
        tol_i_abs = tc3.number_input(t("isd_tol_inv_abs"), min_value=0.0, value=1.0, step=0.5, key="is_tol_i_abs")
        tol_i_pct = tc4.number_input(t("isd_tol_inv_pct"), min_value=0.0, value=2.0, step=0.5, key="is_tol_i_pct")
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

    # v3.10.0: optional live VIES check of the partner VAT IDs
    from vat_mapper.vatid import texts as _vi_texts
    vc1, vc2 = st.columns([2, 1])
    vies_on = vc1.checkbox(_vi_texts.ui("is_vies_on", lang), value=False, help=_vi_texts.ui("is_vies_help", lang), key="is_vies_on")
    vies_req = vc2.text_input(_vi_texts.ui("requester", lang), value="", max_chars=20, key="is_vies_req",
                              help=_vi_texts.ui("requester_help", lang)) if vies_on else ""

    # Run
    run_key = hashlib.md5(json.dumps([digest, preset, check["mapping"], sorted(map(str, prior.items())),
                                      None if esl is None else len(esl), None if vat is None else len(vat),
                                      bool(use_sample_recon), None if reported is None else len(reported),
                                      tol_m_abs, tol_m_pct, tol_i_abs, tol_i_pct, vies_on, vies_req], default=str).encode()).hexdigest()
    if st.button(t("is_run"), type="primary", key="is_run_btn"):
        vies_map = None
        if vies_on:
            vat_ids = [v for v in internal.get("partner_vat_id", pd.Series(dtype=str)).fillna("").astype(str) if v.strip()]
            vies_res = run_vies_batch(list(dict.fromkeys(vat_ids)), vies_req.strip(), True)
            vies_map = {r.vat_id: r.to_dict() for r in vies_res}
            cnt = {s_: sum(1 for r in vies_res if r.status == s_) for s_ in ("VALID", "INVALID", "ERROR", "SKIPPED")}
            st.session_state.is_vies_summary = {"valid": cnt["VALID"], "invalid": cnt["INVALID"], "error": cnt["ERROR"],
                                                "skipped": cnt["SKIPPED"]}
        else:
            st.session_state.pop("is_vies_summary", None)
        with st.spinner(t("is_running")):
            try:
                result = run_intrastat(internal, esl, vat, prior_year=prior or None, reported=reported,
                                       mass_abs_kg=tol_m_abs, mass_pct=tol_m_pct, invoice_abs_kg=tol_i_abs, invoice_pct=tol_i_pct,
                                       vies=vies_map)
                st.session_state.is_result = {"key": run_key, "result": result, "files": {}}
            except Exception as exc:  # friendly message instead of a stack trace
                st.error(f"{t('is_error')}: {exc}")
                return
    stored = st.session_state.get("is_result")
    if not stored or stored.get("key") != run_key:
        return
    if vies_on and st.session_state.get("is_vies_summary"):
        st.info(_vi_texts.ui("is_vies_done", lang, **st.session_state.is_vies_summary))
    render_intrastat_results(stored, system_name or preset_label(preset))


IS_DEC_COLOUR = {"ARRIVAL_REQUIRED": "#C6EFCE", "DISPATCH_REQUIRED": "#C6EFCE", "BELOW_THRESHOLD": "#DDEBF7",
                 "NOT_APPLICABLE": "#EDEDED", "CHECK_MANUALLY": "#FFEB9C"}


def render_is_decisions(result, lang: str) -> None:
    lines = result.lines
    if "intrastat_decision" not in lines or lines.empty:
        return
    st.caption(t("isd_dec_intro"))
    st.markdown(f"**{t('isd_dec_summary')}**")
    st.dataframe(is_dec.decision_summary(lines, lang), hide_index=True, width="stretch")
    loc = is_dec.localize(lines, lang)
    options = is_dec.DECISIONS
    chosen = st.multiselect(t("isd_dec_filter"), options, default=options, key="is_dec_filter",
                            format_func=lambda c: t(f"isx_short_{c}"))
    shown = loc[loc["intrastat_decision"].isin(chosen or options)].head(5000)
    src = shown["flow_source"].map(lambda s: t(f"isx_src_{s}") if s else "")
    view = pd.DataFrame({
        "document_id": shown["document_id"], "line_no": shown["line_no"],
        "invoice_number": shown.get("invoice_number", ""), "reporting_country": shown["reporting_country"],
        "partner_country": shown["partner_country"],
        "flow": shown["flow"].map(lambda f: t(f"isx_{f}") if f in ("arrival", "dispatch") else f), t("isd_col_flow_source"): src,
        "cn8": shown["cn8"], t("isd_col_decision"): shown["decision_text"], t("isd_col_reason"): shown["decision_reason_text"],
        "code": shown["intrastat_decision"],
    })
    st.dataframe(view.style.map(lambda v: f"background-color: {IS_DEC_COLOUR.get(v, '')}" if v in IS_DEC_COLOUR else "",
                                subset=["code"]), hide_index=True, width="stretch", height=420)


def render_is_mass(result, lang: str) -> None:
    lines = result.lines
    st.caption(t("isd_mass_intro"))
    if "expected_net_kg" not in lines or not lines["expected_net_kg"].notna().any() and not (lines.get("mass_cause", pd.Series(dtype=str)) == "UOM_CONVERSION").any():
        st.info(t("isd_mass_none"))
        return
    st.markdown(f"**{t('isd_mass_summary')}**")
    st.dataframe(result.mass, hide_index=True, width="stretch")
    only = st.toggle(t("isd_mass_only_diff"), value=True, key="is_mass_only")
    m = lines[lines["mass_cause"] != "NOT_COMPUTABLE"]
    if only:
        m = m[~m["mass_cause"].isin(["OK"])]
    view = m[["document_id", "line_no", "cn8", "material_id", "quantity", "quantity_uom", "base_uom", "uom_numerator",
              "net_weight_per_unit", "gross_weight_per_unit", "weight_unit", "expected_net_kg", "net_mass_kg", "mass_diff_kg",
              "mass_diff_pct"]].copy()
    view[t("isd_col_reason")] = m["mass_cause"].map(lambda c: t(f"ism_cause_{c}"))
    st.dataframe(view.head(5000), hide_index=True, width="stretch", height=380)


def render_is_completeness(result, lang: str) -> None:
    comp = result.completeness or {}
    st.caption(t("isd_cmp_intro"))
    if not comp.get("have_reported"):
        st.info(t("isd_cmp_none"))
        return
    st.markdown(f"**{t('isd_cmp_coverage')}**")
    cov = comp["coverage"].copy()
    cov["flow"] = cov["flow"].map(lambda f: t(f"isx_{f}") if f in ("arrival", "dispatch") else f)
    st.dataframe(cov.style.format(precision=1, thousands=" ", na_rep=""), hide_index=True, width="stretch")
    st.markdown(f"**{t('isd_cmp_invoices')}**")
    inv = comp["invoices"].copy()
    if st.toggle(t("isd_cmp_hide_nr"), value=True, key="is_cmp_hide"):
        inv = inv[inv["status"] != "NOT_REQUIRED"]
    colours = {"COMPLETE": "#C6EFCE", "PARTIAL": "#FFEB9C", "NOT_REPORTED": "#FFC7CE", "OVER": "#F8CBAD", "NO_SOURCE": "#FFC7CE"}
    inv.insert(0, "status_text", inv["status"].map(lambda s: t(f"isc_st_{s}")))
    inv["matched_by"] = inv["matched_by"].map(lambda ks: ", ".join(t(f"isc_key_{k.strip()}") for k in str(ks).split(",") if k.strip()))
    st.dataframe(inv.style.map(lambda v: f"background-color: {colours.get(v, '')}" if v in colours else "", subset=["status"])
                 .format(precision=2, thousands=" ", na_rep=""), hide_index=True, width="stretch", height=320)
    st.markdown(f"**{t('isd_cmp_lines')}**")
    lines = result.lines
    cl = lines[lines["line_status"].fillna("") != "NOT_REQUIRED"][[c for c in ("document_id", "line_no", "invoice_number", "fi_document",
             "delivery_id", "cn8", "reported_cn8", "invoice_value", "reported_value", "line_status", "matched_key") if c in lines]].copy()
    cl["line_status"] = cl["line_status"].map(lambda s: t(f"isc_ln_{s}") if s else "")
    cl["matched_key"] = cl["matched_key"].map(lambda k: t(f"isc_key_{k}") if k else t("isc_key_none"))
    st.dataframe(cl.head(5000), hide_index=True, width="stretch", height=300)


def render_is_kg(result, lang: str) -> None:
    comp = result.completeness or {}
    st.caption(t("isd_kg_intro"))
    kgi = comp.get("kg_invoices")
    if kgi is None or kgi.empty:
        st.info(t("isd_mass_none"))
        return
    with st.expander("ℹ️ " + t("isd_kg_how").split(":")[0]):
        st.write(t("isd_kg_how"))
    only = st.toggle(t("isd_kg_only_diff"), value=False, key="is_kg_only")
    inv = kgi[kgi["status"] == "DIFFERENCE"] if only else kgi
    view = inv.copy()
    view["status"] = view["status"].map(lambda s: t(f"isc_kg_{s}"))
    view["causes"] = view["causes"].map(lambda cs: "; ".join(t(f"ism_cause_{c.strip()}") for c in str(cs).split(",") if c.strip()))
    match_txt = t("isc_kg_MATCH")
    st.dataframe(view.style.map(lambda v: "background-color: #C6EFCE" if v == match_txt else ("background-color: #FFC7CE" if v == t("isc_kg_DIFFERENCE") else ""),
                                subset=["status"]).format(precision=3, na_rep=""), hide_index=True, width="stretch", height=260)
    keys = list(inv.sort_values(["status", "cn8_codes"], ascending=[True, False])["invoice_key"])
    if not keys:
        return
    pick = st.selectbox(t("isd_kg_pick"), keys, key="is_kg_pick")
    drill = is_cmp.kg_drilldown(comp, lang)
    drill = drill[drill["invoice_key"] == pick]
    st.dataframe(drill, hide_index=True, width="stretch")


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
    lang = st.session_state.get("lang", "en")
    comp = result.completeness or {}
    lines = result.lines
    k5, k6, k7, _k8 = st.columns(4)
    if "intrastat_decision" in lines:
        k5.metric(t("isd_k_required"), f"{int(lines['intrastat_decision'].isin(is_cmp.REQUIRED).sum()):,}")
    cov = comp.get("coverage")
    if cov is not None and not cov.empty and cov["required_value_nat"].sum():
        k6.metric(t("isd_k_coverage"), f"{cov['reported_value_nat'].sum() / cov['required_value_nat'].sum() * 100:.1f} %")
    kgi = comp.get("kg_invoices")
    if kgi is not None and not kgi.empty:
        k7.metric(t("isd_k_kgdiff"), f"{int((kgi['status'] == 'DIFFERENCE').sum())} / {len(kgi)}")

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

    tabs = st.tabs([t("isd_tab_decision"), t("is_tab_findings"), t("isd_tab_mass"), t("isd_tab_completeness"), t("isd_tab_kg"),
                    t("is_tab_thresholds"), t("is_tab_esl"), t("is_tab_vat"), t("is_tab_decl"), t("is_tab_rules")])
    with tabs[0]:
        render_is_decisions(result, lang)
    with tabs[2]:
        render_is_mass(result, lang)
    with tabs[3]:
        render_is_completeness(result, lang)
    with tabs[4]:
        render_is_kg(result, lang)
    with tabs[1]:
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
        view = shown.head(5000)[["severity", "root_cause", "check_id", "title", "document_id", "line_no", "reporting_country", "flow",
                                 "field", "value", "message", "where_to_fix", "row_id"]].copy()
        if "decision_text" in lines:
            dec_map = is_dec.localize(lines, lang).set_index("row_id")["decision_text"]
            view.insert(4, t("isd_col_decision"), view["row_id"].map(dec_map).fillna(""))
        if lang == "pl":  # checks with a Polish title (v3.6.1 checks)
            pl_title = view["check_id"].map(lambda c: T["pl"].get(f"isk_{c}"))
            pl_fix = view["check_id"].map(lambda c: T["pl"].get(f"isf_{c}"))
            view["title"] = pl_title.fillna(view["title"])
            view["where_to_fix"] = pl_fix.fillna(view["where_to_fix"])
        view = view.drop(columns=["row_id"])
        view["root_cause"] = view["root_cause"].map(is_cause_label)
        st.dataframe(view.style.map(lambda v: f"background-color: {IS_SEV_COLOUR.get(v, '')}" if v in IS_SEV_COLOUR else "",
                                    subset=["severity"]), hide_index=True, width="stretch", height=380)
    with tabs[5]:
        st.dataframe(result.thresholds, hide_index=True, width="stretch")
    for tab, frame in ((tabs[6], result.esl_recon), (tabs[7], result.vat_recon)):
        with tab:
            if frame is None:
                st.info(t("is_no_recon"))
            else:
                st.dataframe(frame.style.map(lambda v: "background-color: #C6EFCE" if v == "Match" else
                                             ("background-color: #FFC7CE" if v == "Difference" else ""), subset=["status"])
                             .format(precision=2, thousands=" "),
                             hide_index=True, width="stretch")
    with tabs[8]:
        exclude = st.toggle(t("is_excl"), value=False, key="is_excl")
        decl = result.declaration if not exclude else is_build_declaration(result.lines, result.findings, exclude_errors=True)
        st.caption(t("is_decl_note"))
        st.dataframe(decl, hide_index=True, width="stretch", height=320)
    with tabs[9]:
        st.caption(t("is_rules_note").format(date=is_rules_doc()["snapshot_date"]))
        rules = is_rules_frame()
        st.dataframe(rules.style.map(lambda v: "background-color: #FFEB9C" if str(v).startswith("to_verify") else
                                     ("background-color: #C6EFCE" if str(v).startswith("verified") else ""),
                                     subset=["threshold_data_status"]), hide_index=True, width="stretch", height=320)

    files = stored.setdefault("files", {})
    fkey = ("excl" if st.session_state.get("is_excl") else "all") + "_" + st.session_state.get("lang", "en")
    if fkey not in files and len(result.lines) > IS_EAGER_REPORT_LINES:
        # Large files: building the formatted Excel takes a while, so only on request.
        st.caption(t("is_big_report").format(n=len(result.lines)))
        if not st.button(t("is_prep_report"), key=f"is_prep_{fkey}"):
            st.caption(f"{system_label} · {t('footer')} · v{__version__}")
            return
    if fkey not in files:
        from dataclasses import replace

        res = result if fkey.startswith("all") else replace(result, declaration=is_build_declaration(result.lines, result.findings, exclude_errors=True))
        try:
            with st.spinner(t("is_building_report")):
                files[fkey] = (write_intrastat_report(res, lang=st.session_state.get("lang", "en")), is_declaration_csv(res.declaration))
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
# VAT <-> Intrastat sync dashboard and simulation (v3.7.0)
# ---------------------------------------------------------------------------
from vat_mapper.sync import diagnose as sy_diag  # noqa: E402
from vat_mapper.sync import engine as sy_engine  # noqa: E402
from vat_mapper.sync import resolution as sy_log  # noqa: E402
from vat_mapper.sync import sample as sy_sample  # noqa: E402
from vat_mapper.sync import schema as sy_schema  # noqa: E402
from vat_mapper.sync.report import localize as sy_localize  # noqa: E402
from vat_mapper.sync.report import write_sync_report  # noqa: E402
from vat_mapper.sync.texts import BRIDGE_ORDER as SY_ORDER  # noqa: E402
from vat_mapper.sync.texts import CLASS_TEXT as SY_CLASS_TEXT  # noqa: E402
from vat_mapper.sync.texts import FLOW_TEXT as SY_FLOW_TEXT  # noqa: E402
from vat_mapper.sync.texts import LINK_TEXT as SY_LINK_TEXT  # noqa: E402
from vat_mapper.sync.texts import UI as SY_UI  # noqa: E402
from vat_mapper.sync.texts import cat_class as sy_cat_class  # noqa: E402
from vat_mapper.sync.texts import cat_label as sy_cat_label  # noqa: E402

for _lang in ("en", "pl"):
    T[_lang].update({f"sy_{k}": v for k, v in SY_UI[_lang].items()})

SY_COLOURS = {"explained": "#70AD47", "check": "#FFC000", "unexplained": "#C00000"}
SY_VAT_COLOUR, SY_INT_COLOUR = "#1F4E79", "#ED7D31"
SY_MAX_LINES = 200_000
SY_MAX_PICK = 1_500  # drill-down options per kind (non-matched groups first)
SY_EAGER_EXCEL = 20_000  # above this many lines the Excel export is built on request
SY_STEPS = ["extract", "match", "diff", "explain", "result"]


def go_sync() -> None:
    st.session_state.view = "sync"


def sy_lang() -> str:
    return "pl" if st.session_state.get("lang") == "pl" else "en"


def sy_eur(x: float) -> str:
    return f"{x:,.0f}".replace(",", " ") + " EUR"


@st.cache_data(show_spinner=False)
def sy_sample_raw(source: str = "invoice"):
    return sy_sample.load(source)


@st.cache_data(show_spinner=False)
def sy_template(kind: str, lang: str, source: str = "invoice") -> bytes:
    ex = dict(zip(("vat", "intrastat", "docflow"), sy_sample.load(source)))[kind]
    return sy_schema.template_excel(kind, lang, ex)


@st.cache_data(show_spinner=False, max_entries=4)
def sy_read(digest: str, name: str, _data: bytes) -> pd.DataFrame:
    buf = io.BytesIO(_data)
    if name.lower().endswith((".xlsx", ".xls")):
        raw = pd.read_excel(buf, dtype=str, header=None).fillna("")
        head = 1 if len(raw) > 1 and any("*" in str(x) or "[" in str(x) for x in raw.iloc[0]) else 0  # template description row
        frame = raw.iloc[head + 1:].reset_index(drop=True)
        frame.columns = [str(c) for c in raw.iloc[head]]
        return frame
    text = _data.decode("utf-8-sig", errors="replace")
    sep = ";" if text.split("\n", 1)[0].count(";") > text.split("\n", 1)[0].count(",") else ","
    return pd.read_csv(io.StringIO(text), dtype=str, keep_default_na=False, sep=sep)


@st.cache_data(show_spinner=False, max_entries=6)
def sy_compute(vat_raw, int_raw, flow_raw, maps_json: str, period: tuple, tax_json: str, exempt: tuple, abs_tol: float, pct_tol: float,
               source: str = "invoice"):
    maps = json.loads(maps_json)
    vat = sy_schema.apply(vat_raw, maps["vat"], "vat")
    intr = sy_schema.apply(int_raw, maps["intrastat"], "intrastat")
    flow = sy_schema.apply(flow_raw, maps["docflow"], "docflow") if flow_raw is not None and maps.get("docflow") else None
    return sy_engine.reconcile(vat, intr, flow, period=period, tax_codes=json.loads(tax_json), exempt=set(exempt),
                               abs_tol=abs_tol, pct_tol=pct_tol, source=source)


@st.cache_data(show_spinner=False, max_entries=4)
def sy_excel(_res, key: str, lang: str, _log=None, _vies=None) -> bytes:
    return write_sync_report(_res, lang, log=_log, vies=_vies)


@st.cache_data(show_spinner=False, max_entries=12)
def sy_diagnose(_res, key: str, months: tuple) -> pd.DataFrame:
    return sy_diag.diagnose(_res, list(months) or None)


def sy_diag_for(res, months=None, flows=None, company=None) -> pd.DataFrame:
    """Diagnosis of the open items (cached per result and months), filtered by flow / company code."""
    full = not months or tuple(months) == tuple(res.months)
    d = sy_diagnose(res, st.session_state.get("sy_res_key", ""), () if full else tuple(months))
    if flows:
        d = d[d["flow"].map(lambda f: any(x in f.split(", ") for x in flows))]
    if company:
        d = d[d["company_code"].isin(company)]
    return d


def sy_wrap(text: str, width: int = 18) -> str:
    out, line = [], ""
    for w in text.split():
        if line and len(line) + len(w) + 1 > width:
            out.append(line)
            line = w
        else:
            line = (line + " " + w).strip()
    out.append(line)
    return "<br>".join(out)


def sy_diag_waterfall_fig(res, d, months, height=440):
    lang = sy_lang()
    wf = sy_diag.waterfall(res, d, months)
    labels = []
    for s_, k_ in zip(wf["step"], wf["kind"]):
        if s_ == "VAT":
            labels.append(t("sy_vat_total"))
        elif s_ == "INTRASTAT":
            labels.append(t("sy_int_total"))
        elif k_ == "diagnosis":
            labels.append(sy_wrap("🩺 " + sy_diag.diag_label(s_, lang)))
        else:
            labels.append(sy_wrap(sy_cat_label(s_, lang)))
    measure = ["absolute" if k == "total" and s == "VAT" else ("total" if k == "total" else "relative") for s, k in zip(wf["step"], wf["kind"])]
    hover = [sy_diag.decision_label(x, lang) if x in sy_diag.DECISIONS else "" for x in wf["decision"]]
    fig = go.Figure(go.Waterfall(x=labels, y=wf["amount"], measure=measure, connector={"line": {"color": "#A0AEC0"}}, hovertext=hover,
                                 increasing={"marker": {"color": "#5B9BD5"}}, decreasing={"marker": {"color": "#F4B183"}},
                                 totals={"marker": {"color": SY_INT_COLOUR}}, text=[sy_eur(a) for a in wf["amount"]], textposition="outside"))
    levels, run = [], 0.0
    for k, amt in zip(wf["kind"], wf["amount"]):
        run = amt if k == "total" else run + amt
        levels.append(run)
    steps = [abs(a) for k, a in zip(wf["kind"], wf["amount"]) if k != "total"] or [1.0]
    pad = max(max(steps) * 1.2, 0.02 * max(abs(x) for x in levels) if levels else 1.0)
    fig.update_layout(height=height, margin=dict(l=10, r=10, t=40, b=10), showlegend=False, yaxis_title="EUR", title=t("sy_ch_diag_wf"),
                      yaxis=dict(range=[min(levels) - pad, max(levels) + pad]))
    return fig


SY_DEC_BAR = {"CORRECT": "#70AD47", "VAT_CORRECTION": "#5B9BD5", "INTRASTAT_CORRECTION": "#ED7D31", "MASTER_DATA_FIX": "#FFC000", "MANUAL": "#C00000"}


def sy_decision_fig(d, height=440):
    lang = sy_lang()
    if d.empty:
        return None
    g = d.groupby("decision")["abs_amount"].sum().reindex(sy_diag.DECISIONS).dropna()
    fig = go.Figure(go.Bar(x=g.values, y=[sy_diag.decision_label(x, lang) for x in g.index], orientation="h", marker_color=[SY_DEC_BAR[x] for x in g.index],
                           text=[sy_eur(v) for v in g.values], textposition="auto"))
    fig.update_layout(height=height, margin=dict(l=10, r=10, t=40, b=10), title=t("sy_ch_decisions"), xaxis_title=t("sy_abs_eur"),
                      yaxis=dict(autorange="reversed"))
    return fig


SY_DEC_CSS = {k: f"background-color: #{v}" for k, v in sy_diag.DECISION_COLOUR.items()}


def sy_diag_table(d, height: int = 420, compact: bool = False):
    lang = sy_lang()
    if d.empty:
        st.success(t("sy_no_items"))
        return
    f = sy_diag.localize(d, lang).reset_index(drop=True)
    cols = {"month": t("sy_col_month"), "document": t("sy_col_doc"), "category_text": t("sy_col_cat"), "amount": t("sy_col_amount"),
            "diagnosis_text": t("sy_col_diag"), "decision_text": t("sy_col_decision"), "confidence_text": t("sy_col_conf"), "owner_text": t("sy_col_owner"),
            "reason": t("sy_col_reason"), "actions": t("sy_col_steps"), "deadline": t("sy_col_deadline"), "evidence": t("sy_col_evidence")}
    keep = ["document", "category_text", "amount", "diagnosis_text", "decision_text", "confidence_text", "owner_text", "actions"] if compact else list(cols)
    view = f[keep].rename(columns=cols)
    dec = list(f["decision"])
    sty = view.style.apply(lambda col: [SY_DEC_CSS.get(x, "") for x in dec], subset=[cols["decision_text"]]).format(
        {cols["amount"]: lambda x: f"{x:,.0f}".replace(",", " ")})
    st.dataframe(sty, hide_index=True, width="stretch", height=height,
                 column_config={cols["actions"]: st.column_config.TextColumn(width="large"), cols["reason"]: st.column_config.TextColumn(width="large")})


def sy_diag_detail(d, key: str):
    lang = sy_lang()
    if d.empty:
        return
    f = sy_diag.localize(d, lang).reset_index(drop=True)
    pick = st.selectbox(t("sy_diag_pick"), list(range(len(f))), key=key,
                        format_func=lambda n: f"{f.loc[n, 'document']} · {f.loc[n, 'diagnosis_text']} · {sy_eur(f.loc[n, 'abs_amount'])}")
    r = f.loc[pick]
    box = {"CORRECT": st.success, "MANUAL": st.error}.get(r["decision"], st.warning)
    box(f"**{r['diagnosis_text']}** · {t('sy_col_decision')}: **{r['decision_text']}** · {t('sy_col_owner')}: {r['owner_text']} · "
        f"{t('sy_col_conf')}: {r['confidence_text']}  \n{r['reason']}")
    st.markdown(f"**{t('sy_col_steps')}:** {r['actions']}  \n**{t('sy_col_deadline')}:** {r['deadline']}")
    st.caption(f"{t('sy_col_evidence')}: {r['evidence']}")


def sy_diag_kpis(d) -> None:
    sm = sy_diag.summary(d)
    c = st.columns(4)
    c[0].metric(t("sy_k_unexpl_diag"), sy_eur(sm["unexplained_diagnosed"]))
    c[1].metric(t("sy_k_unexpl_nodiag"), sy_eur(sm["unexplained_no_diagnosis"]))
    c[2].metric(t("sy_k_correct"), sy_eur(sm["correct_abs"]))
    goal = float(d.loc[(d["class"] == "unexplained") & (d["diagnosis"] == "MANUAL"), "abs_amount"].sum()) if len(d) else 0.0
    log = st.session_state.get("sy_log_current")
    if log is not None and len(log) and len(d) and str(st.session_state.get("sy_log_sig", "")).startswith(st.session_state.get("sy_res_key", "")):
        goal = sy_log.kpis(log[log["item_key"].isin(set(d["item_key"]))])["without_action"]
    c[3].metric(t("sy_k_goal"), sy_eur(goal), help=t("sy_k_goal_help"))


def sy_log_ui(res) -> pd.DataFrame:
    """Resolution log of the whole analysis period: proposals prefilled, decision / comment / status editable, CSV round trip."""
    lang = sy_lang()
    ss = st.session_state
    diag = sy_diag_for(res)
    st.caption(t("sy_log_note"))
    c1, c2 = st.columns([3, 1])
    up = c1.file_uploader(t("sy_log_upload"), type=["csv", "txt"], key="sy_log_up")
    if up is not None:
        data = up.getvalue()
        dig = hashlib.sha1(data).hexdigest()
        if ss.get("sy_log_prev_dig") != dig and ss.get("sy_log_ignore") != dig:
            try:
                ss.sy_log_prev = sy_log.from_csv(data)
                ss.sy_log_prev_dig = dig
            except Exception as exc:  # friendly message
                st.error(f"{t('sy_log_bad')}: {exc}")
    if c2.button(t("sy_log_reset"), key="sy_log_reset", width="stretch"):
        ss.sy_log_prev, ss.sy_log_ignore = None, ss.get("sy_log_prev_dig")
        ss.sy_log_prev_dig = None
        ss.sy_log_n = ss.get("sy_log_n", 0) + 1
    # v3.8.1: the log is language-neutral (codes); switching the language keeps the edits and only re-renders the texts
    sig = f"{ss.get('sy_res_key', '')}|{ss.get('sy_log_prev_dig')}|{ss.get('sy_log_n', 0)}"
    if ss.get("sy_log_sig") != sig:
        ss.sy_log_base = sy_log.build(diag, ss.get("sy_log_prev"), lang)
        ss.sy_log_sig = sig
        ss.sy_log_ver = ss.get("sy_log_ver", 0) + 1
    elif ss.get("sy_log_lang") != lang and ss.get("sy_log_current") is not None:
        ss.sy_log_base = ss.sy_log_current.copy()  # carry the edits made in the other language
        ss.sy_log_ver = ss.get("sy_log_ver", 0) + 1
    ss.sy_log_lang = lang
    base = sy_log.localize(ss.sy_log_base, lang)
    if ss.get("sy_log_prev") is not None:
        st.success(t("sy_log_loaded").format(n=len(base), c=int(base["carried"].sum())))
    dec_lbl = {c: sy_diag.decision_label(c, lang) for c in sy_diag.DECISIONS}
    st_lbl = sy_log.STATUS_TEXT[lang]
    disp = pd.DataFrame({
        t("sy_col_doc"): base["document"], t("sy_col_month"): base["month"], t("sy_col_amount"): base["amount"],
        t("sy_col_diag"): base["diagnosis"].map(lambda c: sy_diag.diag_label(c, lang)), t("sy_col_proposed"): base["proposed_decision"].map(dec_lbl),
        t("sy_col_decision"): base["decision"].map(dec_lbl), t("sy_col_status"): base["status"].map(st_lbl), t("sy_col_comment"): base["comment"],
        t("sy_col_owner"): base["owner"].map(lambda c: sy_diag.owner_label(c, lang)), t("sy_col_cat"): base["category"].map(lambda c: sy_cat_label(c, lang)),
        t("sy_col_deadline"): base["deadline"], t("sy_k_carried"): base["carried"]})
    edited = st.data_editor(
        disp, hide_index=True, width="stretch", height=min(520, 70 + 36 * len(disp)), key=f"sy_log_ed_{ss.get('sy_log_ver', 0)}",
        disabled=[c for c in disp.columns if c not in (t("sy_col_decision"), t("sy_col_status"), t("sy_col_comment"))],
        column_config={t("sy_col_decision"): st.column_config.SelectboxColumn(options=list(dec_lbl.values()), required=True, width="medium"),
                       t("sy_col_status"): st.column_config.SelectboxColumn(options=list(st_lbl.values()), required=True),
                       t("sy_col_comment"): st.column_config.TextColumn(width="medium"),
                       t("sy_col_amount"): st.column_config.NumberColumn(format="%.2f")})
    inv_dec = {v: k for k, v in dec_lbl.items()}
    inv_st = {v: k for k, v in st_lbl.items()}
    log = base.copy()
    log["decision"] = edited[t("sy_col_decision")].map(inv_dec).fillna(log["decision"]).values
    log["status"] = edited[t("sy_col_status")].map(inv_st).fillna(log["status"]).values
    log["comment"] = edited[t("sy_col_comment")].fillna("").astype(str).values
    changed = (log["decision"] != base["decision"]) | (log["status"] != base["status"]) | (log["comment"] != base["comment"])
    log.loc[changed, "updated"] = pd.Timestamp.today().strftime("%Y-%m-%d")
    log = sy_log.localize(log, lang)  # deadline follows a changed decision
    ss.sy_log_current = log
    k = sy_log.kpis(log)
    c = st.columns(4)
    c[0].metric(t("sy_k_goal"), sy_eur(k["without_action"]), help=t("sy_k_goal_help"))
    c[1].metric(t("sy_k_resolved"), sy_eur(k["resolved_abs"]))
    c[2].metric(t("sy_k_open"), sy_eur(k["open_abs"]))
    c[3].metric(t("sy_k_carried"), sy_eur(k["carried_abs"]))
    st.caption(t("sy_log_counts").format(r=k["resolved_items"], n=k["items"], o=k["open_items"], c=k["carried_items"]))
    st.download_button(t("sy_log_dl"), data=sy_log.to_csv(log, lang), file_name=f"resolution_log_{res.period[1]}.csv", mime="text/csv", key="sy_log_dl")
    return log


def sy_inputs():
    """Data source, column mapping and settings -> (raw frames, maps, settings) or None."""
    lang = sy_lang()
    c_src, c_mode = st.columns([2, 3])
    src = c_src.radio(t("sy_src"), ["sample", "upload"], format_func=lambda s, lg=lang: T[lg][f"sy_src_{s}"], horizontal=True, key="sy_src")
    source = c_mode.radio(t("sy_source"), list(sy_engine.SOURCES), format_func=lambda s, lg=lang: T[lg][f"sy_source_{s}"],
                          horizontal=True, key="sy_source", help=t("sy_source_help"))
    vs, is_, fs = sy_sample_raw(source)
    if src == "sample":
        st.info(t(f"sy_sample_info_{source}"))
        frames = [vs, is_, fs]
    else:
        st.caption(t("sy_upload_help"))
        frames = []
        cols = st.columns(3)
        for col, kind in zip(cols, ("vat", "intrastat", "docflow")):
            with col:
                up = st.file_uploader(t(f"sy_up_{kind}"), type=["csv", "txt", "xlsx", "xls"], key=f"sy_up_{kind}")
                st.download_button(t("sy_tpl"), data=sy_template(kind, lang, source), file_name=f"template_{kind}.xlsx", key=f"sy_tpl_{kind}",
                                   mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", width="stretch")
                frame = None
                if up is not None:
                    data = up.getvalue()
                    try:
                        frame = sy_read(hashlib.sha1(data).hexdigest(), up.name, data)
                    except Exception as exc:  # friendly message
                        st.error(f"{t('read_error')}: {exc}")
                    if frame is not None and len(frame) > SY_MAX_LINES:
                        st.error(t("sy_too_many").format(n=SY_MAX_LINES, rows=len(frame)))
                        frame = None
                    if frame is not None:
                        st.caption(t("sy_rows").format(n=len(frame)))
                frames.append(frame)
        if frames[0] is None or frames[1] is None:
            st.warning(t("sy_need_files"))
            return None
    maps: dict = {}
    ok = True
    with st.expander(t("sy_map_title"), expanded=(src == "upload")):
        st.caption(t("sy_map_help"))
        cols = st.columns(3)
        for col, kind, frame in zip(cols, ("vat", "intrastat", "docflow"), frames):
            with col:
                st.markdown(f"**{t('sy_file_' + kind)}**")
                if frame is None:
                    st.caption(t("sy_no_flow"))
                    maps[kind] = {}
                    continue
                prop = sy_schema.propose(list(frame.columns), kind)
                opts = ["-"] + list(frame.columns)
                digest = hashlib.sha1("|".join(frame.columns).encode()).hexdigest()[:8]
                m = {}
                for f, (en, pl, _al, req) in sy_schema.SCHEMAS[kind].items():
                    default = prop.get(f)
                    sel = st.selectbox(("* " if req else "") + f, opts, index=opts.index(default) if default in opts else 0,
                                       key=f"sy_map_{kind}_{f}_{digest}", help=pl if lang == "pl" else en)
                    if sel != "-":
                        m[f] = sel
                miss = sy_schema.missing(m, kind)
                if miss:
                    st.error(t("sy_missing").format(fields=", ".join(miss)))
                    ok = ok and kind == "docflow"
                    if kind == "docflow":
                        m = {}
                else:
                    st.success(t("sy_map_ok").format(n=len(m)))
                maps[kind] = m
    if not ok:
        return None
    vat_months = sorted(set(sy_schema.to_date(frames[0][maps["vat"]["posting_date"]]).dt.strftime("%Y-%m").dropna()))
    int_months = sorted(set(sy_schema.to_date(frames[1][maps["intrastat"]["movement_date"]]).dt.strftime("%Y-%m").dropna()))
    all_months = sorted(set(vat_months) | set(int_months))
    if not all_months:
        st.error(t("sy_no_dates"))
        return None
    with st.expander(t("sy_settings"), expanded=False):
        c1, c2, c3, c4 = st.columns(4)
        if src == "sample":
            d_start, d_end = sy_sample.PERIOD
        else:
            d_start, d_end = (vat_months or all_months)[0], (vat_months or all_months)[-1]
        start = c1.selectbox(t("sy_from"), all_months, index=all_months.index(d_start) if d_start in all_months else 0, key=f"sy_from_{src}")
        end = c2.selectbox(t("sy_to"), all_months, index=all_months.index(d_end) if d_end in all_months else len(all_months) - 1, key=f"sy_to_{src}")
        if end < start:
            start, end = end, start
        abs_tol = c3.number_input(t("sy_tol_abs"), min_value=0.0, value=float(sy_engine.DEFAULT_ABS), step=1.0, key="sy_tol_abs")
        pct_tol = c4.number_input(t("sy_tol_pct"), min_value=0.0, value=float(sy_engine.DEFAULT_PCT), step=0.1, key="sy_tol_pct")
        bukrs_col = maps["vat"].get("company_code")
        ccs = sorted(set(frames[0][bukrs_col].astype(str))) if bukrs_col else [""]
        ex_opts = [f"{c}|{f}" for c in ccs for f in ("A", "D")]
        ex_default = ["CZ01|A"] if src == "sample" and "CZ01|A" in ex_opts else []
        exempt = st.multiselect(t("sy_exempt"), ex_opts, default=ex_default, key=f"sy_exempt_{src}", help=t("sy_exempt_help"),
                                format_func=lambda o, lg=lang: f"{o.split('|')[0] or '-'} · {SY_FLOW_TEXT[lg][o.split('|')[1]]}")
        st.markdown(f"**{t('sy_taxmap')}**")
        st.caption(t("sy_taxmap_help"))
        tcol = maps["vat"].get("tax_code")
        codes = sorted(set(frames[0][tcol].astype(str).str.strip().str.upper())) if tcol else []
        tm = pd.DataFrame({"tax_code": codes, "kind": [sy_schema.DEFAULT_TAX_CODES.get(c, "unknown") for c in codes]})
        edited = st.data_editor(tm, hide_index=True, key=f"sy_taxmap_{src}_{len(codes)}", width="stretch", disabled=["tax_code"],
                                column_config={"kind": st.column_config.SelectboxColumn(t("sy_kind_col"), options=sy_schema.KINDS + ["unknown"], required=True),
                                               "tax_code": st.column_config.TextColumn(t("sy_code_col"))})
        tax_codes = {r["tax_code"]: r["kind"] for r in edited.to_dict("records") if r["kind"] != "unknown"}
    settings = dict(period=(start, end), tax=tax_codes, exempt=tuple(sorted(tuple(e.split("|")) for e in exempt)), abs_tol=abs_tol, pct_tol=pct_tol, source=source)
    return frames, maps, settings


def sy_filters(res, prefix: str):
    lang = sy_lang()
    c1, c2, c3 = st.columns([3, 2, 2])
    months = c1.multiselect(t("sy_f_months"), res.months, default=res.months, key=f"{prefix}_months")
    flow_opt = c2.radio(t("sy_f_flow"), ["ALL", "D", "A"], horizontal=True, key=f"{prefix}_flow",
                        format_func=lambda f, lg=lang: T[lg]["sy_f_all"] if f == "ALL" else SY_FLOW_TEXT[lg][f])
    ccs = sorted(set(res.values["company_code"]))
    company = c3.multiselect(t("sy_f_company"), ccs, default=[], key=f"{prefix}_company")
    return (months or res.months), ([] if flow_opt == "ALL" else [flow_opt]), company


def sy_waterfall_fig(res, months, flows, company, height=420):
    lang = sy_lang()
    wf = sy_engine.waterfall(res, months, flows, company)
    labels = [t("sy_vat_total") if s == "VAT" else (t("sy_int_total") if s == "INTRASTAT" else sy_cat_label(s, lang)) for s in wf["step"]]
    measure = ["absolute" if k == "total" and s == "VAT" else ("total" if k == "total" else "relative") for s, k in zip(wf["step"], wf["kind"])]
    fig = go.Figure(go.Waterfall(x=labels, y=wf["amount"], measure=measure, connector={"line": {"color": "#A0AEC0"}},
                                 increasing={"marker": {"color": "#5B9BD5"}}, decreasing={"marker": {"color": "#F4B183"}},
                                 totals={"marker": {"color": SY_INT_COLOUR}}, text=[sy_eur(a) for a in wf["amount"]], textposition="outside"))
    levels, run = [], 0.0
    for s, k, amt in zip(wf["step"], wf["kind"], wf["amount"]):
        run = amt if k == "total" else run + amt
        levels.append(run)
    steps = [abs(a) for k, a in zip(wf["kind"], wf["amount"]) if k == "step"] or [1.0]
    pad = max(max(steps) * 1.2, 0.02 * max(abs(x) for x in levels) if levels else 1.0)
    lo, hi = min(levels) - pad, max(levels) + pad
    fig.update_layout(height=height, margin=dict(l=10, r=10, t=40, b=10), showlegend=False, yaxis_title="EUR",
                      title=t("sy_ch_waterfall"), yaxis=dict(range=[lo, hi]))
    fig.add_annotation(text=t("sy_wf_zoom"), xref="paper", yref="paper", x=0, y=1.0, showarrow=False, font=dict(size=10, color="#718096"),
                       xanchor="left", yanchor="bottom")
    return fig


def sy_bar_fig(res, months, flows, company, by: str, height=360):
    s = sy_engine.summary(res, months, flows, company, by=(by,))
    fig = go.Figure([go.Bar(name=t("sy_vat"), x=s[by], y=s["vat_value"], marker_color=SY_VAT_COLOUR),
                     go.Bar(name="Intrastat", x=s[by], y=s["int_value"], marker_color=SY_INT_COLOUR)])
    fig.update_layout(barmode="group", height=height, margin=dict(l=10, r=10, t=40, b=10), yaxis_title="EUR",
                      title=t("sy_ch_by_country") if by == "country" else t("sy_ch_by_month"),
                      legend=dict(orientation="h", y=1.02, x=1, xanchor="right", yanchor="bottom"), xaxis=dict(type="category"))
    return fig


def sy_heatmap_fig(res, months, flows, company, only_unexplained: bool, height=360):
    s = sy_engine.summary(res, months, flows, company, by=("country", "month"))
    col = "unexplained" if only_unexplained else "difference"
    piv = s.pivot_table(index="country", columns="month", values=col, aggfunc="sum", fill_value=0.0)
    if piv.empty:
        return None
    lim = max(1.0, float(piv.abs().max().max()))
    fig = go.Figure(go.Heatmap(z=piv.values, x=list(piv.columns), y=list(piv.index), colorscale="RdBu", zmid=0, zmin=-lim, zmax=lim,
                               text=[[sy_eur(v) if abs(v) > 0.5 else "" for v in row] for row in piv.values], texttemplate="%{text}",
                               colorbar=dict(title="EUR")))
    fig.update_layout(height=height, margin=dict(l=10, r=10, t=40, b=10), title=t("sy_ch_heat_unexpl") if only_unexplained else t("sy_ch_heat"),
                      xaxis=dict(type="category"), yaxis=dict(type="category"))
    return fig


def sy_causes_fig(res, months, flows, company, height=360):
    lang = sy_lang()
    c = sy_engine.causes(res, months, flows, company)
    if c.empty:
        return None
    c = c.iloc[::-1]
    fig = go.Figure(go.Bar(x=c["abs_amount"], y=[sy_cat_label(x, lang) for x in c["category"]], orientation="h",
                           marker_color=[SY_COLOURS.get(x, "#999") for x in c["class"]], text=[sy_eur(a) for a in c["abs_amount"]],
                           textposition="auto", customdata=[SY_CLASS_TEXT[lang].get(x, x) for x in c["class"]],
                           hovertemplate="%{y}<br>%{customdata}<br>%{x:,.0f} EUR<extra></extra>"))
    fig.update_layout(height=height, margin=dict(l=10, r=10, t=40, b=10), title=t("sy_ch_causes"), xaxis_title=t("sy_abs_eur"))
    return fig


def sy_sankey_fig(res, months, height=380):
    lang = sy_lang()
    v = res.vat[res.vat["in_period"] & res.vat["month"].isin(months) & (res.vat["category"] != "EXCLUDED")]
    if v.empty:
        return None
    v = v.assign(src=v["kind"].map(lambda k: t(f"sy_kind_{k}") if f"sy_kind_{k}" in T["en"] else k),
                 mid=v["match_key"].map(lambda k: t(f"sy_key_{k or 'none'}")),
                 dst=v["category"].map(lambda c: sy_cat_label(c, lang)), val=v["net_value"].abs())
    nodes = list(dict.fromkeys(list(v["src"]) + list(v["mid"]) + list(v["dst"])))
    idx = {n: k for k, n in enumerate(nodes)}
    a = v.groupby(["src", "mid"])["val"].sum().reset_index()
    b = v.groupby(["mid", "dst"])["val"].sum().reset_index()
    colour = {sy_cat_label(c, lang): SY_COLOURS[sy_cat_class(c)] for c in set(v["category"])}
    fig = go.Figure(go.Sankey(node=dict(label=nodes, pad=14, thickness=16, color=[colour.get(n, "#5B9BD5") for n in nodes]),
                              link=dict(source=[idx[x] for x in a["src"]] + [idx[x] for x in b["mid"]],
                                        target=[idx[x] for x in a["mid"]] + [idx[x] for x in b["dst"]],
                                        value=list(a["val"]) + list(b["val"]), color="rgba(160,174,192,0.35)")))
    fig.update_layout(height=height, margin=dict(l=10, r=10, t=40, b=10), title=t("sy_ch_sankey"))
    return fig


def sy_table(frame: pd.DataFrame, height: int = 320):
    lang = sy_lang()
    f = sy_localize(frame, lang)
    f = f.drop(columns=[c for c in ("category", "class", "reason") if c in f.columns])
    f = f.rename(columns={"category_text": t("sy_col_cat"), "match_key_text": t("sy_col_link"), "class_text": t("sy_col_class"),
                          "action": t("sy_action")})
    for c in f.columns:
        if pd.api.types.is_datetime64_any_dtype(f[c]):
            f[c] = f[c].dt.strftime("%Y-%m-%d")
    if "flow" in f:
        f["flow"] = f["flow"].map(lambda x: SY_FLOW_TEXT[lang].get(x, x))
    st.dataframe(f, hide_index=True, width="stretch", height=height)


def sy_drilldown(res, key: str):
    lang = sy_lang()
    g = res.groups
    opts, labels = [], {}
    if len(g):
        order = g.assign(o=(g["category"] == "MATCHED").astype(int)).sort_values(["o", "group_id"]).head(SY_MAX_PICK)
        for r in order.to_dict("records"):
            k = "G:" + r["group_id"]
            opts.append(k)
            labels[k] = f"{r['group_id']} · {r['vat_docs'][:40]} → {r['deliveries'][:30]} · {sy_cat_label(r['category'], lang)}"
    for r in res.vat[(res.vat["group_id"] == "") & res.vat["in_period"]].head(SY_MAX_PICK).to_dict("records"):
        k = f"V:{r['row_id']}"
        opts.append(k)
        labels[k] = f"VAT {r['reference'] or r['fi_document']} · {r['partner_country']} · {sy_cat_label(r['category'], lang)}"
    for r in res.intrastat[(res.intrastat["group_id"] == "") & res.intrastat["in_period"]].head(SY_MAX_PICK).to_dict("records"):
        k = f"I:{r['line_key']}"
        opts.append(k)
        labels[k] = f"Intrastat {r['billing_ref'] or r['delivery'] or r['material_doc'] if res.settings.get('source') != 'goods' else r['delivery'] or r['material_doc']} · {r['partner_country']} · CN8 {r['cn8']} · {sy_cat_label(r['category'], lang)}"
    if not opts:
        st.info(t("sy_no_docs"))
        return
    pick = st.selectbox(t("sy_pick_doc"), opts, format_func=lambda k: labels[k], key=key)
    kind, ident = pick.split(":", 1)
    if kind == "G":
        dot = sy_engine.doc_flow_dot(res, group_id=ident, lang=lang)
        a, b = res.vat[res.vat["group_id"] == ident], res.intrastat[res.intrastat["group_id"] == ident]
        cat = g.loc[g["group_id"] == ident, "category"].iloc[0]
    elif kind == "V":
        dot = sy_engine.doc_flow_dot(res, vat_row=int(ident), lang=lang)
        a, b = res.vat[res.vat["row_id"] == int(ident)], res.intrastat.iloc[0:0]
        cat = a["category"].iloc[0]
    else:
        dot = sy_engine.doc_flow_dot(res, int_key=ident, lang=lang)
        a, b = res.vat.iloc[0:0], res.intrastat[res.intrastat["line_key"] == ident]
        cat = b["category"].iloc[0]
    from vat_mapper.sync.texts import cat_action, cat_reason

    box = {"explained": st.success, "check": st.warning, "unexplained": st.error}[sy_cat_class(cat)]
    box(f"**{sy_cat_label(cat, lang)}** – {cat_reason(cat, lang)}  \n{t('sy_action')}: {cat_action(cat, lang)}")
    src = ident if kind == "G" else (f"V{ident}" if kind == "V" else ident)
    dd = sy_diag_for(res)
    dd = dd[dd["source"] == src]
    if len(dd):
        r = sy_diag.localize(dd, lang).iloc[0]
        st.info(f"🩺 **{r['diagnosis_text']}** → **{r['decision_text']}** ({r['owner_text']}, {t('sy_col_conf')}: {r['confidence_text']})  \n"
                f"{r['reason']}  \n{t('sy_col_steps')}: {r['actions']}")
    st.graphviz_chart(dot, width="stretch")
    if len(a):
        st.caption(t("sy_vat_side"))
        sy_table(a[sy_engine.VAT_VIEW], height=min(220, 60 + 35 * len(a)))
    if len(b):
        st.caption(t("sy_int_side"))
        sy_table(b[sy_engine.INT_VIEW], height=min(260, 60 + 35 * len(b)))


def vid_show_sync(res, lang: str) -> None:
    """v3.11.0: VAT ID check on the VAT register side (STCEG) of the VAT-Intrastat sync."""
    lg = "pl" if lang == "pl" else "en"
    with st.expander(vid_ui("sy_title", lg), expanded=False):
        st.caption(vid_ui("sy_intro", lg))
        c1, c2 = st.columns([2, 3])
        on = c1.checkbox(vid_ui("sy_vies_on", lg), value=False, key="sy_vid_vies")
        req = c2.text_input(vi_texts.ui("requester", lg), value="", max_chars=20, key="sy_vid_req",
                            help=vi_texts.ui("requester_help", lg)) if on else ""
        vies_map = None
        if on:
            sig = (id(res), req.strip())
            if st.session_state.get("sy_vid_sig") != sig:
                ids = vid_lines.sync_vies_candidates(res.vat)
                st.session_state.sy_vid_map = {r.vat_id: r.to_dict() for r in (run_vies_batch(ids, req.strip(), True) if ids else [])}
                st.session_state.sy_vid_sig = sig
            vies_map = st.session_state.get("sy_vid_map")
        frame = vid_lines.sync_checks(res.vat, vies_map, lg)
        st.session_state.sy_vid_frame_vies = vies_map
        c = vid_lines.counts(frame)
        if not c["relevant"]:
            st.info(vid_ui("sy_none", lg))
            return
        k = st.columns(4)
        k[0].metric(vid_ui("k_rel", lg), c["relevant"])
        k[1].metric(vid_ui("k_err", lg), c["errors"])
        k[2].metric(vid_ui("k_warn", lg), c["warnings"])
        k[3].metric(vid_ui("k_ok", lg), c["ok"])
        rel = frame[frame["_relevant"]]
        if st.checkbox(vid_ui("only_bad", lg), value=True, key="sy_vid_bad"):
            rel = rel[rel["_severity"].isin(["ERROR", "WARNING", "INFO"])]
        cols = ["company_code", "fi_document", "reference", "month", "tax_code", "kind", "partner_country", "vat_id",
                "vat_id_offline", "vat_id_vies", "vat_id_consultation", "vat_id_severity", "vat_id_explanation",
                "vat_id_root_cause", "vat_id_fix"]
        view = rel[cols].rename(columns=VID_COLS[lg])
        st.dataframe(view.style.map(_vid_style, subset=[VID_COLS[lg]["vat_id_severity"]]), hide_index=True, width="stretch")


def sy_dashboard(res) -> None:
    lang = sy_lang()
    vid_show_sync(res, lang)
    months, flows, company = sy_filters(res, "sy_d")
    k = sy_engine.kpis(res, months, flows, company)
    c = st.columns(4)
    c[0].metric(t("sy_k_docs"), f"{k['vat_docs']:,}", help=t("sy_k_docs_help"))
    c[1].metric(t("sy_k_lines"), f"{k['vat_lines']:,} · {k['int_lines']:,}")
    c[2].metric(t("sy_k_matched"), f"{k['matched_pct']:.1f} %", help=t("sy_k_matched_help").format(v=k["matched_value_pct"]))
    c[3].metric(t("sy_k_int_linked"), f"{k['int_linked_pct']:.1f} %")
    c = st.columns(4)
    c[0].metric(t("sy_k_vat"), sy_eur(k["vat_value"]))
    c[1].metric(t("sy_k_int"), sy_eur(k["int_value"]), delta=sy_eur(k["difference"]), delta_color="off")
    c[2].metric(t("sy_k_check"), sy_eur(k["to_check_abs"]), help=t("sy_k_check_help"))
    c[3].metric(t("sy_k_unexpl"), sy_eur(k["unexplained_abs"]), help=t("sy_k_unexpl_help"))
    dgf = sy_diag_for(res, months, flows, company)
    sy_diag_kpis(dgf)
    if k.get("master_data"):
        st.caption("⚠️ " + t("sy_k_master").format(n=k["master_data"]))
    for w in res.warnings:
        if w.startswith("unknown_tax_codes:"):
            st.warning(t("sy_unknown_codes").format(codes=w.split(":", 1)[1]))
    left, right = st.columns(2)
    left.plotly_chart(sy_bar_fig(res, months, flows, company, "country"), width="stretch", key="sy_ch_country")
    right.plotly_chart(sy_bar_fig(res, months, flows, company, "month"), width="stretch", key="sy_ch_month")
    left, right = st.columns([3, 2])
    left.plotly_chart(sy_waterfall_fig(res, months, flows, company), width="stretch", key="sy_ch_wf")
    fig = sy_causes_fig(res, months, flows, company, height=420)
    if fig is not None:
        right.plotly_chart(fig, width="stretch", key="sy_ch_causes")
    only_u = st.toggle(t("sy_heat_toggle"), value=False, key="sy_heat_u")
    fig = sy_heatmap_fig(res, months, flows, company, only_u)
    if fig is not None:
        st.plotly_chart(fig, width="stretch", key="sy_ch_heat")
    tabs = st.tabs([t("sy_tab_diag"), t("sy_tab_log"), t("sy_tab_cmf"), t("sy_tab_only_vat"), t("sy_tab_only_int"), t("sy_tab_timing"),
                    t("sy_tab_groups"), t("sy_tab_drill")])
    with tabs[0]:
        st.caption(t("sy_dg_note"))
        sy_diag_table(dgf)
        sy_diag_detail(dgf, "sy_dg_pick")
    with tabs[1]:
        sy_log_ui(res)
    tabs = tabs[2:]
    with tabs[0]:
        s = sy_engine.summary(res, months, flows, company)
        s["flow"] = s["flow"].map(lambda f: SY_FLOW_TEXT[lang].get(f, f))
        st.dataframe(s.style.format(precision=2, thousands=" ").map(
            lambda x: "background-color: #FFC7CE" if isinstance(x, float) and abs(x) > 0.5 else "", subset=["unexplained"]),
            hide_index=True, width="stretch", height=360)
    with tabs[1]:
        ov = sy_engine.only_in_vat(res, months)
        st.caption(t("sy_only_vat_note").format(n=len(ov)))
        sy_table(ov)
    with tabs[2]:
        oi = sy_engine.only_in_intrastat(res, months)
        st.caption(t("sy_only_int_note").format(n=len(oi)))
        sy_table(oi)
    with tabs[3]:
        tm = sy_engine.timing(res)
        st.caption(t("sy_timing_note"))
        if len(tm):
            sy_table(tm[["group_id", "category", "relation", "link_key", "vat_docs", "deliveries", "vat_months", "int_months",
                         "vat_value", "int_value", "difference", "difference_period"]])
    with tabs[4]:
        if len(res.groups):
            sy_table(res.groups.drop(columns=["has_timing"]))
    with tabs[5]:
        sy_drilldown(res, "sy_drill_pick")


def sy_step_bar(step: int) -> None:
    chips = []
    for n, s in enumerate(SY_STEPS):
        colour = "#1F4E79" if n == step else ("#70AD47" if n < step else "#CBD5E0")
        text = "#FFFFFF" if n <= step else "#4A5568"
        chips.append(f"<span style='background:{colour};color:{text};padding:0.35rem 0.8rem;border-radius:1rem;margin-right:0.4rem;"
                     f"font-weight:600;font-size:0.9rem;display:inline-block;margin-bottom:0.3rem'>{n + 1}. {t('sy_step_' + s)}</span>")
    st.markdown("".join(chips), unsafe_allow_html=True)
    st.progress((step + 1) / len(SY_STEPS))


def _sy_set_step(n: int) -> None:
    st.session_state.sy_step = max(0, min(len(SY_STEPS) - 1, n))


def sy_simulation(res, frames) -> None:
    lang = sy_lang()
    months = res.months
    default = sy_sample.SIM_MONTH if sy_sample.SIM_MONTH in months else months[-1]
    m = st.selectbox(t("sy_sim_month"), months, index=months.index(default), key="sy_sim_month")
    step = int(st.session_state.get("sy_step", 0))
    sy_step_bar(step)
    b1, b2, b3, _ = st.columns([1, 1, 1, 4])
    b1.button("◀ " + t("sy_prev"), key="sy_prev", on_click=_sy_set_step, args=(step - 1,), disabled=step == 0, width="stretch")
    b2.button(t("sy_next") + " ▶", key="sy_next", on_click=_sy_set_step, args=(step + 1,), disabled=step == len(SY_STEPS) - 1,
              type="primary", width="stretch")
    b3.button("↺ " + t("sy_restart"), key="sy_restart", on_click=_sy_set_step, args=(0,), width="stretch")
    name = SY_STEPS[step]
    st.subheader(f"{step + 1}. {t('sy_step_' + name)}")
    goods = res.settings.get("source") == "goods"
    st.write(t(f"sy_sim_{name}_text" + ("_goods" if goods and name in ("extract", "match") else "")))
    v = res.vat[res.vat["month"] == m]
    i = res.intrastat[res.intrastat["month"] == m]
    k = sy_engine.kpis(res, [m])
    if name == "extract":
        c = st.columns(4)
        c[0].metric(t("sy_sim_vat_lines"), len(v))
        c[1].metric(t("sy_k_vat"), sy_eur(k["vat_value"]))
        c[2].metric(t("sy_sim_int_lines"), len(i))
        c[3].metric(t("sy_k_int"), sy_eur(k["int_value"]))
        left, right = st.columns(2)
        with left:
            st.markdown(f"**{t('sy_sim_vat_src')}**")
            raw = frames[0].iloc[(v["row_id"] - 1).tolist()]
            st.dataframe(raw.drop(columns=[c for c in ("SCENARIO",) if c in raw.columns]), hide_index=True, width="stretch", height=360)
        with right:
            st.markdown(f"**{t('sy_sim_int_src' + ('_goods' if goods else ''))}**")
            raw = frames[1].iloc[(i["row_id"] - 1).tolist()]
            st.dataframe(raw.drop(columns=[c for c in ("SCENARIO",) if c in raw.columns]), hide_index=True, width="stretch", height=360)
    elif name == "match":
        fig = sy_sankey_fig(res, [m])
        left, right = st.columns([3, 2])
        if fig is not None:
            left.plotly_chart(fig, width="stretch", key="sy_sim_sankey")
        with right:
            keys = v[v["in_period"]]["match_key"].replace("", "none").value_counts()
            tbl = pd.DataFrame({t("sy_col_key"): [t(f"sy_key_{x}") for x in keys.index], t("sy_col_lines"): keys.values})
            st.markdown(f"**{t('sy_sim_cascade')}**")
            st.dataframe(tbl, hide_index=True, width="stretch")
            st.caption(t("sy_sim_cascade_note"))
        g = res.groups
        gm = g[g["vat_months"].str.contains(m) | g["int_months"].str.contains(m)] if len(g) else g
        if len(gm):
            pick = gm.assign(o=(gm["relation"] == "1:1").astype(int) + (gm["category"] == "MATCHED").astype(int)).sort_values(["o", "group_id"]).iloc[0]
            st.markdown(f"**{t('sy_sim_example')}** – {pick['group_id']} ({pick['relation']})")
            st.graphviz_chart(sy_engine.doc_flow_dot(res, group_id=pick["group_id"], lang=lang), width="stretch")
    elif name == "diff":
        left, right = st.columns([3, 2])
        left.plotly_chart(sy_bar_fig(res, [m], [], [], "country"), width="stretch", key="sy_sim_bar")
        s = sy_engine.summary(res, [m], by=("country", "flow"))
        s["flow"] = s["flow"].map(lambda f: SY_FLOW_TEXT[lang].get(f, f))
        right.dataframe(s[["country", "flow", "vat_value", "int_value", "difference"]].style.format(precision=0, thousands=" ").map(
            lambda x: "color: #C00000" if isinstance(x, float) and abs(x) > 0.5 else "", subset=["difference"]),
            hide_index=True, width="stretch", height=380)
        st.info(t("sy_sim_diff_total").format(diff=sy_eur(k["difference"])))
    elif name == "explain":
        left, right = st.columns([3, 2])
        left.plotly_chart(sy_waterfall_fig(res, [m], [], []), width="stretch", key="sy_sim_wf")
        cs = sy_localize(sy_engine.causes(res, [m]), lang)
        cs = cs[["category_text", "class_text", "items", "amount", "reason"]].rename(columns={
            "category_text": t("sy_col_cat"), "class_text": t("sy_col_class"), "items": t("sy_col_items"), "amount": "Δ EUR",
            "reason": t("sy_col_reason")})
        right.dataframe(cs.style.format(precision=0, thousands=" "), hide_index=True, width="stretch", height=420)
    else:
        c = st.columns(3)
        c[0].metric(t("sy_k_matched"), f"{k['matched_pct']:.1f} %")
        c[1].metric(t("sy_k_check"), sy_eur(k["to_check_abs"]))
        c[2].metric(t("sy_k_unexpl"), sy_eur(k["unexplained_abs"]))
        d = sy_diag_for(res, [m])
        sy_diag_kpis(d)
        left, right = st.columns([3, 2])
        left.plotly_chart(sy_diag_waterfall_fig(res, d, [m]), width="stretch", key="sy_sim_dwf")
        fig = sy_decision_fig(d)
        if fig is not None:
            right.plotly_chart(fig, width="stretch", key="sy_sim_dec")
        sy_diag_table(d, height=min(420, 40 + 36 * (len(d) + 1)), compact=True)
        manual = int((d["diagnosis"] == "MANUAL").sum()) if len(d) else 0
        if len(d) and not manual:
            st.success(t("sy_sim_diag_done").format(m=m, x=sy_eur(0)))
        elif manual:
            st.warning(t("sy_sim_diag_missing").format(n=manual, m=m))
        sy_diag_detail(d, "sy_sim_pick")
        st.success(t("sy_sim_done"))

def render_sync() -> None:
    language_bar()
    top, _ = st.columns([2, 5])
    with top:
        if st.button(t("back"), key="back_dash_sy"):
            go_dashboard()
            st.rerun()
    render_subpage_eyebrow("RECONCILIATION" if st.session_state.lang == "en" else "UZGODNIENIE", "indigo")
    st.title(t("sy_title"))
    render_disclaimer()
    st.write(t("sy_intro"))
    got = sy_inputs()
    if got is None:
        st.caption(f"{t('footer')} · v{__version__}")
        return
    frames, maps, s = got
    try:
        res = sy_compute(frames[0], frames[1], frames[2] if maps.get("docflow") else None, json.dumps(maps, sort_keys=True),
                         tuple(s["period"]), json.dumps(s["tax"], sort_keys=True), s["exempt"], float(s["abs_tol"]), float(s["pct_tol"]), s["source"])
    except Exception as exc:  # friendly message instead of a stack trace
        st.error(f"{t('sy_error')}: {exc}")
        st.caption(f"{t('footer')} · v{__version__}")
        return
    lang = sy_lang()
    fp = "".join(str(int(pd.util.hash_pandas_object(f, index=False).sum())) for f in frames if f is not None)
    key = hashlib.sha1((json.dumps(maps, sort_keys=True) + str(s) + fp).encode()).hexdigest()
    st.session_state.sy_res_key = key
    st.session_state.sy_last_res = res  # v3.9.0: the assessment page can add this diagnosis to its gap list
    mode = st.segmented_control(t("sy_mode"), ["dashboard", "simulation"], format_func=lambda x, lg=lang: T[lg][f"sy_mode_{x}"],
                                default="dashboard", key="sy_mode", selection_mode="single") or "dashboard"
    if mode == "simulation":
        sy_simulation(res, frames)
    else:
        sy_dashboard(res)
    big = len(res.vat) + len(res.intrastat) > SY_EAGER_EXCEL
    if big and st.session_state.get("sy_xl_ready") != key:
        if st.button(t("sy_prep_xl"), key="sy_prep_xl"):
            st.session_state.sy_xl_ready = key
            st.rerun()
    else:
        with st.spinner(t("is_building_report")):
            log = st.session_state.get("sy_log_current")
            log = log if log is not None and st.session_state.get("sy_log_sig", "").startswith(key) else None
            lkey = key + (hashlib.sha1(sy_log.to_csv(log)).hexdigest() if log is not None else "")
            vid_vies = st.session_state.get("sy_vid_frame_vies") if st.session_state.get("sy_vid_vies") else None
            lkey += "_vies" if vid_vies else ""
            data = sy_excel(res, lkey, sy_lang(), log, vid_vies)
        st.download_button(t("sy_dl"), data=data, file_name="vat_intrastat_sync.xlsx",
                           mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", key="sy_dl", type="primary")
    st.caption(f"{t('footer')} · v{__version__}")


# ---------------------------------------------------------------------------
# v3.9.0: Intrastat assessment - company-code comparison, gap list, effort and plan
# ---------------------------------------------------------------------------
from datetime import date as _date, timedelta as _timedelta  # noqa: E402

from vat_mapper.assess import engine as as_engine  # noqa: E402
from vat_mapper.assess import report as as_report  # noqa: E402
from vat_mapper.assess import sample as as_sample  # noqa: E402
from vat_mapper.assess import schema as as_schema  # noqa: E402
from vat_mapper.assess import texts as as_texts  # noqa: E402

AS_CAT_COLOUR = {k: "#" + v for k, v in as_report.CAT_COLOUR.items()}
AS_FINDING_COLOUR = {k: "#" + v for k, v in as_report.FINDING_COLOUR.items()}


def go_assess() -> None:
    st.session_state.view = "assess"


def as_lang() -> str:
    return st.session_state.get("lang", "en")


def as_t(key: str, **kw) -> str:
    return as_texts.ui(key, as_lang(), **kw)


@st.cache_data(show_spinner=False)
def as_sample_raw() -> dict:
    return as_sample.load()


@st.cache_data(show_spinner=False, max_entries=6)
def as_compute(key: str, _frames: dict, ref: str, prob: str, home_json: str):
    return as_engine.assess(_frames, ref, prob, json.loads(home_json))


@st.cache_data(show_spinner=False, max_entries=4)
def as_sync_diag(key: str, _res) -> pd.DataFrame:
    return sy_diag.diagnose(_res)


@st.cache_resource(show_spinner=False)
def as_sync_sample_res():
    """The VAT <-> Intrastat sync on its own sample (used when the sync page has not been run in this session)."""
    v, i, f = sy_sample.load("invoice")
    V = sy_schema.apply(v, sy_schema.propose(list(v.columns), "vat"), "vat")
    I = sy_schema.apply(i, sy_schema.propose(list(i.columns), "intrastat"), "intrastat")
    F = sy_schema.apply(f, sy_schema.propose(list(f.columns), "docflow"), "docflow")
    return sy_engine.reconcile(V, I, F, period=sy_sample.PERIOD, exempt={("CZ01", "A")}, source="invoice")


def as_inputs():
    """Data source and column mapping -> (canonical frames, cache key) or None."""
    lang = as_lang()
    src = st.radio(as_t("data"), ["sample", "upload"], format_func=lambda s, lg=lang: as_texts.ui("src_" + s, lg), horizontal=True, key="as_src")
    if src == "sample":
        st.info(as_t("sample_info"))
        raw = as_sample_raw()
    else:
        st.caption(as_t("upload_help"))
        raw = {}
        cols = st.columns(5)
        for col, kind in zip(cols, as_schema.KINDS):
            with col:
                up = st.file_uploader(as_t("kind_" + kind), type=["csv", "txt", "xlsx", "xls"], key=f"as_up_{kind}")
                if up is not None:
                    data = up.getvalue()
                    try:
                        raw[kind] = sy_read(hashlib.sha1(data).hexdigest(), up.name, data)
                        st.caption(t("sy_rows").format(n=len(raw[kind])))
                    except Exception as exc:  # friendly message
                        st.error(f"{t('read_error')}: {exc}")
        if "intrastat" not in raw or not ({"otc", "stp"} & set(raw)):
            st.warning(as_t("upload_missing"))
            return None
    frames, maps, blocked = {}, {}, False
    for kind in as_schema.KINDS:
        df = raw.get(kind)
        if df is None:
            frames[kind] = as_schema.apply(pd.DataFrame(), {}, kind)
            continue
        cols = [str(c) for c in df.columns]
        mapping = as_schema.propose(cols, kind)
        if src == "upload":
            with st.expander(as_t("mapping", kind=as_t("kind_" + kind)), expanded=bool(as_schema.missing(mapping, kind))):
                grid = st.columns(3)
                for n, (f, spec) in enumerate(as_schema.SCHEMAS[kind].items()):
                    opts = [""] + cols
                    cur = mapping.get(f, "")
                    mapping[f] = grid[n % 3].selectbox(as_schema.field_label(kind, f, lang) + (" *" if spec[3] else ""), opts,
                                                       index=opts.index(cur) if cur in opts else 0, key=f"as_map_{kind}_{f}",
                                                       format_func=lambda c: c or "—")
                miss = as_schema.missing(mapping, kind)
                if miss:
                    st.error(as_t("missing_fields", fields=", ".join(as_schema.field_label(kind, m, lang) for m in miss)))
                    blocked = True
        frames[kind] = as_schema.apply(df, mapping, kind)
        maps[kind] = mapping
    if blocked:
        return None
    fp = "".join(str(int(pd.util.hash_pandas_object(f, index=False).sum())) for f in frames.values() if len(f))
    return frames, hashlib.sha1((src + json.dumps(maps, sort_keys=True) + fp).encode()).hexdigest()


def as_select(label: str, codes: list, labels: list, key: str, multi: bool = False):
    """Selectbox / multiselect over display labels that keeps the selection (by code) across a language switch."""
    ss, shadow = st.session_state, f"_as_code_{key}"
    cur = ss.get(key)
    if multi:
        if cur is None or not all(c in labels for c in cur):
            ss[key] = [labels[codes.index(c)] for c in ss.get(shadow, codes) if c in codes]
        v = st.multiselect(label, labels, key=key)
        out = [codes[labels.index(x)] for x in v]
    else:
        if cur not in labels:
            if ss.get(shadow) in codes:
                ss[key] = labels[codes.index(ss[shadow])]
            else:
                ss.pop(key, None)
        v = st.selectbox(label, labels, key=key)
        out = codes[labels.index(v)]
    ss[shadow] = out
    return out


def as_cov_style(df: pd.DataFrame, col: str):
    inv = {as_texts.finding_text(k, as_lang()): v for k, v in AS_FINDING_COLOUR.items()}
    fmt = {c: (lambda v: f"{v:,.1f}") for c in df.columns if str(c).endswith("%")}
    fmt.update({c: (lambda v: f"{v:,.0f}") for c in df.columns if str(c).endswith("EUR")})
    return df.style.map(lambda v: f"background-color: {inv.get(v, '')}" if v in inv else "", subset=[col]).format(fmt)


def as_comparison(a) -> None:
    lang = as_lang()
    st.subheader(as_t("cmp_head", ref=a.ref, prob=a.prob))
    st.caption(as_t("cmp_caption"))
    k = a.kpis.set_index("company_code")
    for cc in (a.ref, a.prob):
        if cc not in k.index:
            continue
        r = k.loc[cc]
        tag = as_t("ref") if cc == a.ref else as_t("prob")
        st.markdown(f"**{cc}** · {tag} · {r['home']}")
        c = st.columns(5)
        c[0].metric(as_t("kpi_cand"), f"{int(r['lines'])}")
        c[1].metric(as_t("kpi_value"), as_texts.eur(r["value"], lang))
        c[2].metric(as_t("kpi_cov"), f"{as_texts.days(r['value_cov'], lang)} %",
                    delta=None if cc == a.ref else f"{as_texts.days(round(r['value_cov'] - k.loc[a.ref, 'value_cov'], 1), lang)} pp")
        c[3].metric(as_t("kpi_otc_stp"), f"{as_texts.days(r['otc_cov'], lang)} % / {as_texts.days(r['stp_cov'], lang)} %")
        c[4].metric(as_t("kpi_complete"), f"{as_texts.days(r['complete_pct'], lang)} %")
    st.info("🔎 " + as_t("inferred_note"))
    dims = as_engine.DIMENSIONS
    dim = as_select(as_t("dim"), dims, [as_texts.DIM_TEXT[lang][d] for d in dims], "as_dim")
    cf = as_report.coverage_frame(a, dim, lang)
    st.dataframe(as_cov_style(cf, as_t("col_finding")), hide_index=True, width="stretch")
    c = a.coverage[dim]
    if len(c):
        lab = c["side"] + " · " + c["value"].replace("", "-")
        fig = go.Figure()
        fig.add_bar(x=lab, y=c["ref_cov"].where(c["ref_lines"] > 0), name=f"{a.ref} ({as_t('lbl_ref')})", marker_color="#5B9BD5")
        fig.add_bar(x=lab, y=c["prob_cov"].where(c["prob_lines"] > 0), name=f"{a.prob} ({as_t('lbl_prob')})", marker_color="#ED7D31")
        fig.update_layout(barmode="group", height=330, margin=dict(l=10, r=10, t=40, b=10), title=as_t("cov_chart", dim=as_texts.DIM_TEXT[lang][dim]),
                          yaxis_title="%", yaxis_range=[0, 105], legend=dict(orientation="h", y=-0.2))
        st.plotly_chart(fig, width="stretch", key="as_cov_chart")
    st.markdown(f"**{as_t('fields_head')}**")
    st.dataframe(as_report.fields_frame(a, lang), hide_index=True, width="stretch")
    st.markdown(f"**{as_t('nature_head')}**")
    st.dataframe(as_report.nature_frame(a, lang), hide_index=True, width="stretch")


def as_gap_list(a, gaps, effort) -> None:
    lang = as_lang()
    st.subheader(as_t("gaps_head", prob=a.prob))
    st.caption(as_t("gaps_caption"))
    cols = st.columns(len(as_engine.CATEGORIES))
    for col, c in zip(cols, as_engine.CATEGORIES):
        n = sum(1 for g in gaps if g["category"] == c)
        d = float(effort.loc[effort["category"] == c, "days"].sum())
        col.metric(as_texts.CAT_TEXT[lang][c], str(n))
        col.caption(f"{as_texts.days(d, lang)} {as_t('days_unit')}")
    cc = as_engine.CATEGORIES
    cats = as_select(as_t("filter_cat"), cc, [as_texts.CAT_TEXT[lang][c] for c in cc], "as_cat_filter", multi=True)
    shown = [g for g in gaps if g["category"] in cats]
    gf = as_texts.gaps_frame(shown, effort, lang, a.ref, a.prob, with_text=False)
    if len(gf):
        inv = {as_texts.CAT_TEXT[lang][k]: v for k, v in AS_CAT_COLOUR.items()}
        sty = gf.style.map(lambda v: f"background-color: {inv.get(v, '')}" if v in inv else "", subset=[as_t("col_category")]).format(
            {as_t("col_amount"): lambda v: f"{v:,.0f}", as_t("col_effort"): lambda v: f"{v:g}"})
        st.dataframe(sty, hide_index=True, width="stretch", height=min(40 + 35 * len(gf), 600))
    if not shown:
        return
    ids = [g["id"] for g in shown]
    titles = {g["id"]: as_texts.render_gap(g, lang, a.ref, a.prob)["title"] for g in shown}
    gid = as_select(as_t("gap_pick"), ids, [f"{i} · {titles[i]}" for i in ids], "as_gap_pick")
    g = next(x for x in shown if x["id"] == gid)
    r = as_texts.render_gap(g, lang, a.ref, a.prob)
    eff = dict(zip(effort["id"], effort["days"]))
    head = (f"**{as_texts.CAT_TEXT[lang][g['category']]}** · {as_texts.SIDE_TEXT[lang].get(g['side'], g['side'])} · {as_t('col_priority')}: "
            f"{as_texts.PRIORITY_TEXT[lang][g['priority']]} · {as_t('col_effort')}: {as_texts.days(eff.get(gid, 0), lang)} · "
            f"{as_t('col_owner')}: {as_texts.OWNER_TEXT[lang].get(g['owner'], g['owner'])}")
    box = st.warning if g["inferred"] else st.info
    box(head + (f" · ⚠️ {as_t('inferred_flag')}" if g["inferred"] else ""))
    st.markdown(f"**{as_t('evidence')}:** {r['evidence']}")
    st.markdown(f"**{as_t('root_cause')}:** {r['root_cause']}")
    st.markdown(f"**{as_t('recommendation')}:** {r['recommendation']}")
    if g["docs"]:
        st.caption(f"{as_t('documents')} ({len(g['docs'])}): " + ", ".join(g["docs"][:30]) + (" …" if len(g["docs"]) > 30 else ""))


def as_effort_inputs():
    lang = as_lang()
    with st.expander(as_t("base_edit") + " · " + as_t("vol_edit") + " · " + as_t("plan_params"), expanded=False):
        c1, c2 = st.columns([3, 2])
        with c1:
            bdf = pd.DataFrame({"rule": list(as_engine.RULES), "label": [as_texts.rule_label(r, lang) for r in as_engine.RULES],
                                "category": [as_texts.CAT_TEXT[lang][as_engine.RULES[r][0]] for r in as_engine.RULES],
                                "base": [as_engine.RULES[r][1] for r in as_engine.RULES]})
            ed = st.data_editor(bdf, hide_index=True, key="as_base_ed", width="stretch", disabled=["rule", "label", "category"],
                                column_config={"rule": None, "label": st.column_config.TextColumn(as_t("col_rule")),
                                               "category": st.column_config.TextColumn(as_t("col_category")),
                                               "base": st.column_config.NumberColumn(as_t("col_base"), min_value=0.0, max_value=50.0, step=0.5)})
            base = {r: float(b) for r, b in zip(ed["rule"], ed["base"]) if pd.notna(b)}
        with c2:
            vdf = pd.DataFrame({"up_to": [u if not pd.isna(u) and u != float("inf") else 999999 for u, _ in as_engine.DEFAULT_VOLUME],
                                "factor": [f for _, f in as_engine.DEFAULT_VOLUME]})
            ved = st.data_editor(vdf, hide_index=True, key="as_vol_ed", width="stretch",
                                 column_config={"up_to": st.column_config.NumberColumn(as_t("col_up_to"), min_value=1, step=1),
                                                "factor": st.column_config.NumberColumn(as_t("col_factor"), min_value=0.1, max_value=10.0, step=0.25)})
            vol = sorted((float(u), float(f)) for u, f in zip(ved["up_to"], ved["factor"]) if pd.notna(u) and pd.notna(f))
            vol = vol[:-1] + [(float("inf"), vol[-1][1])] if vol else None
            p = as_engine.DEFAULT_PLAN
            g1, g2 = st.columns(2)
            params = dict(
                assess_days=g1.number_input(as_t("assess_days"), 0.0, 60.0, float(p["assess_days"]), 0.5, key="as_p_assess"),
                fte=g2.number_input(as_t("fte"), 0.5, 10.0, float(p["fte"]), 0.5, key="as_p_fte"),
                sit_pct=g1.number_input(as_t("sit_pct"), 0.0, 200.0, float(p["sit_pct"]), 5.0, key="as_p_sit"),
                sit_min=g2.number_input(as_t("sit_min"), 0.0, 60.0, float(p["sit_min"]), 0.5, key="as_p_sitmin"),
                uat_pct=g1.number_input(as_t("uat_pct"), 0.0, 200.0, float(p["uat_pct"]), 5.0, key="as_p_uat"),
                uat_min=g2.number_input(as_t("uat_min"), 0.0, 60.0, float(p["uat_min"]), 0.5, key="as_p_uatmin"),
                golive_days=g1.number_input(as_t("golive_days"), 0.0, 30.0, float(p["golive_days"]), 0.5, key="as_p_golive"),
                correction_days_per_month=g2.number_input(as_t("corr_days"), 0.0, 10.0, float(p["correction_days_per_month"]), 0.5, key="as_p_corr"))
            nxt_monday = _date.today() + _timedelta(days=(7 - _date.today().weekday()) % 7 or 7)
            start = st.date_input(as_t("start"), value=nxt_monday, key="as_p_start")
    return base, vol, params, start


def as_effort_plan(a, gaps, effort, plan) -> None:
    lang = as_lang()
    st.subheader(as_t("effort_head"))
    st.caption(as_t("effort_caption"))
    tt = as_report.totals(plan)
    c = st.columns(4)
    c[0].metric(as_t("total_effort"), f"{as_texts.days(tt['total'], lang)} {as_t('days_unit')}")
    c[1].metric(as_t("fixes_label"), f"{as_texts.days(tt['fixes'], lang)} {as_t('days_unit')}")
    c[2].metric("SIT + UAT", f"{as_texts.days(tt['testing'], lang)} {as_t('days_unit')}")
    c[3].metric(as_t("duration"), as_t("weeks", n=tt["weeks"]))
    left, right = st.columns([2, 3])
    with left:
        cat = as_report.by_category(gaps, effort, lang)
        fig = px.bar(cat, x=as_t("col_effort_days"), y=as_t("col_category"), orientation="h", text=as_t("col_effort_days"),
                     color=as_t("col_category"), color_discrete_sequence=[AS_CAT_COLOUR[k] for k in as_engine.CATEGORIES])
        fig.update_traces(marker_line_color="#555", marker_line_width=0.5)
        fig.update_layout(height=320, showlegend=False, margin=dict(l=10, r=10, t=40, b=10), title=as_t("by_cat"))
        st.plotly_chart(fig, width="stretch", key="as_cat_chart")
    with right:
        pf = plan.copy()
        pf["label"] = pf["phase"].map(lambda p: as_texts.PHASE_TEXT[lang][p])
        pf["finish"] = pd.to_datetime(pf["end"]) + pd.Timedelta(days=1)
        pf["start_dt"] = pd.to_datetime(pf["start"])
        pf["days_txt"] = pf["effort_days"].map(lambda d: f"{as_texts.days(d, lang)} {as_t('days_unit')}")
        fig = px.timeline(pf, x_start="start_dt", x_end="finish", y="label", text="days_txt", color="phase",
                          color_discrete_map={"ASSESS": "#7F7F7F", "FIX_CUST": "#ED7D31", "FIX_MD": "#5B9BD5", "FIX_DATA": "#70AD47",
                                              "SIT": "#FFC000", "UAT": "#A5A5A5", "GOLIVE": "#1F4E78"})
        fig.update_yaxes(autorange="reversed", title=None)
        fig.update_layout(height=320, showlegend=False, margin=dict(l=10, r=10, t=40, b=10), title=as_t("timeline"), xaxis_title=None)
        st.plotly_chart(fig, width="stretch", key="as_gantt")
    st.markdown(f"**{as_t('by_phase')}**")
    st.dataframe(as_report.plan_frame(plan, lang), hide_index=True, width="stretch")
    with st.expander(as_t("effort_per_gap")):
        st.dataframe(as_report.effort_frame(gaps, effort, lang, a.ref, a.prob), hide_index=True, width="stretch")


def render_assess() -> None:
    language_bar()
    top, _ = st.columns([2, 5])
    with top:
        if st.button(t("back"), key="back_dash_as"):
            go_dashboard()
            st.rerun()
    lang = as_lang()
    render_subpage_eyebrow("ERP READINESS" if st.session_state.lang == "en" else "GOTOWOŚĆ ERP", "amber")
    st.title(as_t("title"))
    render_disclaimer()
    st.write(as_t("intro"))
    got = as_inputs()
    if got is None:
        st.caption(f"{t('footer')} · v{__version__}")
        return
    frames, key = got
    codes = as_engine.company_codes(frames)
    if len(codes) < 2:
        st.warning(as_t("same_cc"))
        st.caption(f"{t('footer')} · v{__version__}")
        return
    c1, c2, c3, c4 = st.columns(4)
    ref = c1.selectbox(as_t("ref"), codes, index=codes.index(as_sample.REFERENCE) if as_sample.REFERENCE in codes else 0, key="as_ref")
    prob = c2.selectbox(as_t("prob"), codes, index=codes.index(as_sample.PROBLEM) if as_sample.PROBLEM in codes else min(1, len(codes) - 1), key="as_prob")
    home = {ref: c3.text_input(as_t("home", cc=ref), value=as_engine.home_country(ref), max_chars=2, key=f"as_home_{ref}").upper(),
            prob: c4.text_input(as_t("home", cc=prob), value=as_engine.home_country(prob), max_chars=2, key=f"as_home_{prob}").upper()}
    if ref == prob:
        st.warning(as_t("same_cc"))
        st.caption(f"{t('footer')} · v{__version__}")
        return
    try:
        a = as_compute(key, frames, ref, prob, json.dumps(home, sort_keys=True))
    except Exception as exc:  # friendly message instead of a stack trace
        st.error(f"{as_t('error')}: {exc}")
        st.caption(f"{t('footer')} · v{__version__}")
        return
    gaps = [dict(g) for g in a.gaps]
    with st.container(border=True):
        sc1, sc2 = st.columns([2, 3])
        use_sync = sc1.checkbox(as_t("sync_add"), key="as_sync", help=as_t("sync_help"))
        if use_sync:
            res = st.session_state.get("sy_last_res")
            skey = st.session_state.get("sy_res_key", "") if res is not None else "sample"
            if res is None:
                res = as_sync_sample_res()
            d = as_sync_diag(skey, res)
            sccs = sorted(set(d["company_code"].astype(str))) if len(d) else []
            if sccs:
                scc = sc2.selectbox(as_t("sync_cc"), sccs, index=sccs.index(prob) if prob in sccs else 0, key="as_sync_cc")
                extra = as_engine.gaps_from_sync(d, scc)
                if extra:
                    gaps = as_engine.sort_gaps(gaps + extra)
                    sc2.caption(as_t("sync_added", n=len(extra), cc=scc))
                else:
                    sc2.caption(as_t("sync_none"))
    tabs = st.tabs([as_t("tab_cmp"), as_t("tab_gaps"), as_t("tab_effort"), as_t("tab_auth"), as_t("tab_export")])
    with tabs[2]:
        base, vol, params, start = as_effort_inputs()
    effort = as_engine.estimate(gaps, base, vol)
    plan = as_engine.plan(effort, len(a.months), start, params)
    with tabs[0]:
        as_comparison(a)
    with tabs[1]:
        as_gap_list(a, gaps, effort)
    with tabs[2]:
        as_effort_plan(a, gaps, effort, plan)
    with tabs[3]:
        st.subheader(as_t("auth_head"))
        st.caption(as_t("auth_caption"))
        st.dataframe(as_texts.checklist_frame(lang, ref, prob), hide_index=True, width="stretch")
    with tabs[4]:
        st.subheader(as_t("export_head"))
        st.caption(as_t("export_caption"))
        for line in as_report.recommendation(a, gaps, effort, plan, lang):
            st.markdown(f"- {line}")
        xl = as_report.write_assessment_report(a, gaps, effort, plan, lang, base, vol, params)
        e1, e2, e3 = st.columns(3)
        e1.download_button(as_t("dl_xlsx"), data=xl, file_name=f"intrastat_assessment_{prob}.xlsx", key="as_dl_xlsx", type="primary",
                           mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", width="stretch")
        e2.download_button(as_t("dl_html"), data=as_report.summary_html(a, gaps, effort, plan, lang).encode("utf-8"),
                           file_name=f"intrastat_assessment_{prob}.html", mime="text/html", key="as_dl_html", width="stretch")
        e3.download_button(as_t("dl_md"), data=as_report.summary_markdown(a, gaps, effort, plan, lang).encode("utf-8"),
                           file_name=f"intrastat_assessment_{prob}.md", mime="text/markdown", key="as_dl_md", width="stretch")
    st.caption(f"{t('footer')} · v{__version__}")


# ---------------------------------------------------------------------------
# VAT ID check (VIES) and CN8 check (v3.10.0)
# ---------------------------------------------------------------------------
from vat_mapper.cn import nomenclature as cn_nom  # noqa: E402
from vat_mapper.cn import report as cn_report  # noqa: E402
from vat_mapper.cn import texts as cn_texts  # noqa: E402
from vat_mapper.vatid import report as vi_report  # noqa: E402
from vat_mapper.vatid import texts as vi_texts  # noqa: E402
from vat_mapper.vatid.vies import MAX_BATCH as VI_MAX, ViesClient, offline_only  # noqa: E402

VI_PASTE_DEFAULT = "PL5260250995\nIE6388047V\nLU26375245\nPL5260250996\nDE123456788\nFR123"
CN_PASTE_DEFAULT = "84713000;25\n8471 30 00\n85171300\n28419085\n02013010\n73181599\n847130\n72083900;5"


def vi_t(key: str, **kw) -> str:
    return vi_texts.ui(key, st.session_state.get("lang", "en"), **kw)


def cn_t(key: str, **kw) -> str:
    return cn_texts.ui(key, st.session_state.get("lang", "en"), **kw)


@st.cache_resource(show_spinner=False)
def vies_client() -> ViesClient:
    """One client per server process: its cache and throttle are shared by all sessions."""
    return ViesClient()


def go_vies() -> None:
    st.session_state.view = "vies"


def go_cn() -> None:
    st.session_state.view = "cn"


def _table_upload(label: str, key: str) -> pd.DataFrame | None:
    up = st.file_uploader(label, type=["csv", "txt", "xlsx", "xls"], key=key)
    if up is None:
        return None
    try:
        if up.name.lower().endswith((".xlsx", ".xls")):
            return pd.read_excel(up, dtype=str).fillna("")
        return is_read_any(io.BytesIO(up.getvalue())).astype(str).replace("nan", "")
    except Exception as exc:  # friendly message instead of a stack trace
        st.error(f"{vi_t('error')}: {exc}")
        return None


def _intrastat_lines_for_tools() -> tuple[pd.DataFrame, bool]:
    """Lines of the Intrastat run on the Intrastat page, else the normalised example extract. -> (frame, from_run)."""
    stored = st.session_state.get("is_result")
    if stored and stored.get("result") is not None and not stored["result"].lines.empty:
        return stored["result"].lines, True
    from vat_mapper.intrastat.schema import normalize_lines
    return normalize_lines(is_sample_raw()).frame, False


def run_vies_batch(ids: list[str], requester: str, live: bool) -> list:
    """Live VIES check with a progress bar; offline result only when live is off. Never raises."""
    if not live:
        return offline_only(ids)
    bar = st.progress(0.0, text=vi_t("running", done=0, total=len(ids)))

    def progress(done: int, total: int) -> None:
        bar.progress(done / max(total, 1), text=vi_t("running", done=done, total=total))

    try:
        out = vies_client().check_many(ids, requester=requester, progress=progress, limit=VI_MAX)
    except Exception:  # noqa: BLE001 - the client never raises; this is a last safety net
        out = offline_only(ids)
    bar.empty()
    return out


# ---------------------------------------------------------------------------
# VAT ID check on VAT report lines (v3.11.0)
# ---------------------------------------------------------------------------
from vat_mapper.vatid import lines as vid_lines  # noqa: E402

VID_UI = {
    "en": {
        "map_vies_on": "Check partner VAT IDs in VIES (live)",
        "map_vies_help": "The format and national check digits of the counterparty VAT ID are always checked on lines where it matters (intra-EU supply / acquisition, EU B2B services, triangulation, domestic reverse charge). Tick to also check those VAT IDs in the official EC VIES service.",
        "title": "VAT ID check on the mapped lines",
        "intro": "For every line where the customer / vendor VAT ID matters, the format and national check digits are checked (offline). An invalid or missing VAT ID is an error on a zero-rated intra-EU supply and a warning on acquisitions, services and domestic reverse charge. Root cause: customer / vendor master VAT registration number (SAP KNA1/LFA1-STCEG; Oracle tax registration).",
        "k_rel": "Lines where the VAT ID matters", "k_err": "Errors", "k_warn": "Warnings", "k_ok": "OK",
        "none": "No line in this run needs a counterparty VAT ID.",
        "only_bad": "Show only flagged lines",
        "vies_note": "Live VIES check included.",
        "offline_note": "Offline check only – tick 'Check partner VAT IDs in VIES (live)' above to query VIES.",
        "sy_title": "VAT ID check on the VAT register (STCEG)",
        "sy_intro": "Partner VAT IDs in the VAT register are checked for format and national check digits on lines where the VAT ID matters (intra-EU supplies of goods, call-off stock, triangulation: error; intra-EU acquisitions and EU services: warning). Optional live check in the official EC VIES service. Root cause: customer / vendor master VAT registration number (SAP KNA1/LFA1-STCEG; Oracle tax registration).",
        "sy_vies_on": "Check VAT register VAT IDs in VIES (live)",
        "sy_none": "No VAT register line needs a partner VAT ID.",
    },
    "pl": {
        "map_vies_on": "Sprawdź numery VAT kontrahentów w VIES (na żywo)",
        "map_vies_help": "Format i krajowe cyfry kontrolne numeru VAT kontrahenta są zawsze sprawdzane na liniach, na których numer ma znaczenie (WDT / WNT, usługi B2B w UE, transakcje trójstronne, krajowe odwrotne obciążenie). Zaznacz, aby sprawdzić te numery także w oficjalnej usłudze VIES Komisji Europejskiej.",
        "title": "Kontrola numerów VAT na zmapowanych liniach",
        "intro": "Dla każdej linii, na której numer VAT klienta / dostawcy ma znaczenie, sprawdzany jest format i krajowa cyfra kontrolna (offline). Nieprawidłowy lub brakujący numer VAT to błąd przy WDT ze stawką 0%, a ostrzeżenie przy WNT, usługach i krajowym odwrotnym obciążeniu. Przyczyna: numer rejestracji VAT w kartotece klienta / dostawcy (SAP KNA1/LFA1-STCEG; rejestracja podatkowa w Oracle).",
        "k_rel": "Linie, na których numer VAT ma znaczenie", "k_err": "Błędy", "k_warn": "Ostrzeżenia", "k_ok": "OK",
        "none": "Żadna linia w tym przebiegu nie wymaga numeru VAT kontrahenta.",
        "only_bad": "Pokaż tylko linie z flagą",
        "vies_note": "Uwzględniono sprawdzenie w VIES na żywo.",
        "offline_note": "Tylko kontrola offline – zaznacz powyżej 'Sprawdź numery VAT kontrahentów w VIES (na żywo)', aby odpytać VIES.",
        "sy_title": "Kontrola numerów VAT w rejestrze VAT (STCEG)",
        "sy_intro": "Numery VAT kontrahentów w rejestrze VAT są sprawdzane pod kątem formatu i krajowej cyfry kontrolnej na liniach, na których numer ma znaczenie (WDT, skład konsygnacyjny / call-off, transakcje trójstronne: błąd; WNT i usługi w UE: ostrzeżenie). Opcjonalnie sprawdzenie na żywo w oficjalnej usłudze VIES Komisji Europejskiej. Przyczyna: numer rejestracji VAT w kartotece klienta / dostawcy (SAP KNA1/LFA1-STCEG; rejestracja podatkowa w Oracle).",
        "sy_vies_on": "Sprawdź numery VAT z rejestru VAT w VIES (na żywo)",
        "sy_none": "Żadna linia rejestru VAT nie wymaga numeru VAT kontrahenta.",
    },
}
VID_COLS = {
    "en": {"invoice_id": "Invoice", "line_no": "Line", "counterparty_vat_id": "Counterparty VAT ID", "rule_treatment": "Treatment",
           "vat_id_relevant": "VAT ID matters", "vat_id_offline": "Offline check", "vat_id_vies": "VIES", "vat_id_vies_date": "VIES date",
           "vat_id_consultation": "Consultation number", "vat_id_severity": "Flag", "vat_id_explanation": "Explanation",
           "vat_id_root_cause": "Root cause", "vat_id_fix": "Fix", "company_code": "Company code", "fi_document": "Accounting document",
           "reference": "Reference", "month": "Month", "tax_code": "Tax code", "kind": "Kind", "partner_country": "Partner country",
           "vat_id": "Partner VAT ID (STCEG)", "net_value": "Net value"},
    "pl": {"invoice_id": "Faktura", "line_no": "Linia", "counterparty_vat_id": "Numer VAT kontrahenta", "rule_treatment": "Traktowanie",
           "vat_id_relevant": "Numer VAT istotny", "vat_id_offline": "Kontrola offline", "vat_id_vies": "VIES", "vat_id_vies_date": "Data VIES",
           "vat_id_consultation": "Numer potwierdzenia", "vat_id_severity": "Flaga", "vat_id_explanation": "Wyjaśnienie",
           "vat_id_root_cause": "Przyczyna", "vat_id_fix": "Poprawka", "company_code": "Spółka", "fi_document": "Dokument księgowy",
           "reference": "Referencja", "month": "Miesiąc", "tax_code": "Kod VAT", "kind": "Rodzaj", "partner_country": "Kraj kontrahenta",
           "vat_id": "Numer VAT kontrahenta (STCEG)", "net_value": "Wartość netto"},
}


def vid_ui(key: str, lang: str) -> str:
    return VID_UI["pl" if lang == "pl" else "en"][key]


def _vid_style(v):
    return {"Error": "background-color: #FFC7CE", "Błąd": "background-color: #FFC7CE",
            "Warning": "background-color: #FFEB9C", "Ostrzeżenie": "background-color: #FFEB9C",
            "OK": "background-color: #C6EFCE"}.get(v, "")


def vid_show_mapper(run: dict, lang: str) -> None:
    lg = "pl" if lang == "pl" else "en"
    vies_map = run.get("vies_map") if run.get("vies_on") else None
    frame = vid_lines.mapper_checks(run["results"], vies_map, lg)
    c = vid_lines.counts(frame)
    with st.expander(vid_ui("title", lg), expanded=bool(c["errors"] or c["warnings"])):
        st.caption(vid_ui("intro", lg))
        if not c["relevant"]:
            st.info(vid_ui("none", lg))
            return
        k = st.columns(4)
        k[0].metric(vid_ui("k_rel", lg), c["relevant"])
        k[1].metric(vid_ui("k_err", lg), c["errors"])
        k[2].metric(vid_ui("k_warn", lg), c["warnings"])
        k[3].metric(vid_ui("k_ok", lg), c["ok"])
        st.caption(vid_ui("vies_note" if vies_map else "offline_note", lg))
        rel = frame[frame["_relevant"]]
        if st.checkbox(vid_ui("only_bad", lg), value=True, key="map_vid_bad"):
            rel = rel[rel["_severity"].isin(["ERROR", "WARNING", "INFO"])]
        cols = ["invoice_id", "line_no", "counterparty_vat_id", "rule_treatment", "vat_id_offline", "vat_id_vies",
                "vat_id_consultation", "vat_id_severity", "vat_id_explanation", "vat_id_root_cause", "vat_id_fix"]
        view = rel[cols].rename(columns=VID_COLS[lg])
        st.dataframe(view.style.map(_vid_style, subset=[VID_COLS[lg]["vat_id_severity"]]), hide_index=True, width="stretch")


def render_vies() -> None:
    language_bar()
    top, _ = st.columns([2, 5])
    with top:
        if st.button(t("back"), key="back_dash_vi"):
            go_dashboard()
            st.rerun()
    lang = st.session_state.get("lang", "en")
    render_subpage_eyebrow("MASTER DATA · VIES" if st.session_state.lang == "en" else "DANE PODSTAWOWE · VIES", "slate")
    st.title(vi_t("title"))
    render_disclaimer()
    st.write(vi_t("intro"))
    src = st.radio(vi_t("src"), ["paste", "upload", "intrastat", "sync"], horizontal=True, key="vi_src",
                   format_func=lambda s, lg=lang: vi_texts.ui("src_" + s, lg))
    ids: list[str] = []
    if src == "paste":
        text = st.text_area(vi_t("paste_label"), value=VI_PASTE_DEFAULT, height=150, key="vi_paste")
        ids = [x.strip() for x in re.split(r"[\n;,\t]+", text or "") if x.strip()]
    elif src == "upload":
        frame = _table_upload(vi_t("upload_label"), "vi_upload")
        st.caption(t("privacy"))
        if frame is not None and not frame.empty:
            cols = list(frame.columns)
            score = {c: frame[c].astype(str).str.replace(r"[\s.\-]", "", regex=True).str.match(r"^[A-Z]{2}[0-9A-Z+*]{2,12}$").mean() for c in cols}
            best = max(cols, key=lambda c: score[c])
            col = st.selectbox(vi_t("col_pick"), cols, index=cols.index(best), key="vi_col")
            ids = [v for v in frame[col].astype(str) if v.strip()]
    elif src == "intrastat":
        lines, from_run = _intrastat_lines_for_tools()
        ids = [v for v in lines.get("partner_vat_id", pd.Series(dtype=str)).fillna("").astype(str) if v.strip()]
        st.info(vi_t("from_intrastat_run" if from_run else "from_intrastat_sample", n=len(set(ids))))
        if not from_run:
            st.caption(vi_t("sample_note"))
    else:
        vat_reg = sy_sample_raw("invoice")[0]
        ids = [v for v in vat_reg.get("STCEG", pd.Series(dtype=str)).fillna("").astype(str) if v.strip()]
        st.info(vi_t("from_sync", n=len(set(ids))))
        st.caption(vi_t("sample_note"))
    unique = list(dict.fromkeys(ids))
    st.caption(vi_t("n_ids", n=len(unique)) if unique else vi_t("none"))
    c1, c2 = st.columns([1, 2])
    live = c1.toggle(vi_t("live"), value=True, help=vi_t("live_help"), key="vi_live")
    requester = c2.text_input(vi_t("requester"), value="", max_chars=20, help=vi_t("requester_help"), key="vi_req")
    st.caption(vi_t("limit", n=VI_MAX))
    b1, b2 = st.columns([1, 1])
    run = b1.button(vi_t("run"), type="primary", key="vi_run", disabled=not unique)
    if b2.button(vi_t("status_btn"), key="vi_status"):
        stat = vies_client().status()
        if stat.get("error"):
            st.warning(vi_t("status_down", err=stat["error"]))
        else:
            st.success(vi_t("status_ok"))
            st.dataframe(pd.DataFrame(sorted(stat["countries"].items()), columns=[vi_t("c_country"), "VIES"]), hide_index=True)
    key = hashlib.md5(json.dumps([unique[:VI_MAX], requester.strip().upper(), live]).encode()).hexdigest()
    if run and unique:
        results = run_vies_batch(unique[:VI_MAX], requester.strip(), live)
        st.session_state.vi_result = {"key": key, "results": [r.to_dict() for r in results]}
    stored = st.session_state.get("vi_result")
    if not stored or stored.get("key") != key:
        st.caption(f"{t('footer')} · v{__version__}")
        return
    results = stored["results"]
    st.subheader(vi_t("results"))
    k = vi_report.kpis(results)
    m = st.columns(6)
    for col, (kk, label) in zip(m, (("total", "k_total"), ("valid", "k_valid"), ("invalid", "k_invalid"), ("typo", "k_typo"),
                                    ("format", "k_format"), ("error", "k_error"))):
        col.metric(vi_t(label), k[kk])
    if k["error"] and live:
        st.warning(vi_t("offline_fallback", n=k["error"]))
    view = vi_report.localized_frame(results, lang)
    statuses = view.pop("_status")
    status_col = vi_t("c_status")
    colours = {label: vi_texts.COLOUR[code] for code, label in vi_texts.STATUS[vi_texts.L(lang)].items()}
    st.dataframe(view.style.map(lambda v: f"background-color: {colours[v]}" if v in colours else "", subset=[status_col]),
                 hide_index=True, width="stretch", height=min(420, 40 + 35 * len(view)))
    del statuses
    st.download_button(vi_t("dl_xlsx"), data=vi_report.write_excel(results, lang), file_name="vat_id_check_vies.xlsx",
                       mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", key="vi_dl", type="primary")
    st.caption(vi_t("evidence_note"))
    st.caption(vi_t("disclaimer"))
    st.caption(f"{t('footer')} · v{__version__}")


def _cn_status_box(res, lang: str) -> None:
    label = cn_texts.STATUS[cn_texts.L(lang)][res.status]
    (st.success if res.status == "VALID" else st.warning if res.status == "YEAR_NOT_BUNDLED" else st.error)(f"**{res.code}** · CN {res.year}: {label}")
    desc = res.desc(cn_texts.L(lang))
    if desc:
        st.markdown(f"**{cn_t('desc')}:** {desc}")
    if res.status in ("VALID", "NOT_YET_VALID", "EXPIRED"):
        st.markdown(f"**{cn_t('su')}:** {cn_nom.unit_label(res.su, cn_texts.L(lang)) if res.su else cn_t('su_none')}")
    fmt = lambda pairs: ", ".join(c + (" (ex)" if p else "") for c, p in pairs)  # noqa: E731
    if res.successors:
        st.markdown(f"**{cn_t('successors')}:** {fmt(res.successors)}")
    if res.predecessors:
        st.markdown(f"**{cn_t('predecessors', year=res.year)}:** {fmt(res.predecessors)}")
    if res.next_year_successors:
        st.info(f"{cn_t('next_year', year=res.year + 1)}: {fmt(res.next_year_successors)}")
    if res.similar:
        st.markdown(f"**{cn_t('similar')}:** {', '.join(res.similar)}")


def render_cn() -> None:
    language_bar()
    top, _ = st.columns([2, 5])
    with top:
        if st.button(t("back"), key="back_dash_cn"):
            go_dashboard()
            st.rerun()
    lang = st.session_state.get("lang", "en")
    lg = cn_texts.L(lang)
    render_subpage_eyebrow("MASTER DATA · CN8" if st.session_state.lang == "en" else "DANE PODSTAWOWE · CN8", "slate")
    st.title(cn_t("title"))
    render_disclaimer()
    st.write(cn_t("intro", n26=f"{len(cn_nom.codes(2026)):,}".replace(",", " "), n27=f"{len(cn_nom.codes(2027)):,}".replace(",", " ")))
    tab_lookup, tab_bulk = st.tabs([cn_t("tab_lookup"), cn_t("tab_bulk")])
    with tab_lookup:
        c1, c2 = st.columns([1, 3])
        year = c1.selectbox(cn_t("year"), list(cn_nom.BUNDLED_YEARS), index=0, key="cn_year")
        query = c2.text_input(cn_t("query"), value="8471 30 00", help=cn_t("query_help"), key="cn_query")
        code = cn_nom.normalize_code(query)
        if len(code) == 8 and code.isdigit():
            _cn_status_box(cn_nom.check_code(code, year), lg)
        elif query.strip():
            hits = cn_nom.find(query, year, lg)
            if hits.empty:
                st.info(cn_t("no_match"))
            else:
                st.caption(cn_t("matches", n=len(hits)))
                st.dataframe(hits.rename(columns={"cn8": cn_t("c_cn8"), "su": cn_t("c_su"), "desc": cn_t("c_desc")}),
                             hide_index=True, width="stretch")
    with tab_bulk:
        src = st.radio(cn_t("src"), ["paste", "upload", "intrastat"], horizontal=True, key="cn_src",
                       format_func=lambda s, lg=lg: cn_texts.ui("src_" + s, lg))
        year_b = st.selectbox(cn_t("year"), list(cn_nom.BUNDLED_YEARS), index=0, key="cn_year_b")
        frame, kw = None, {}
        if src == "paste":
            text = st.text_area(cn_t("paste_label"), value=CN_PASTE_DEFAULT, height=170, key="cn_paste")
            rows = [ln.split(";", 1) for ln in (text or "").splitlines() if ln.strip()]
            frame = pd.DataFrame({"cn8": [r[0].strip() for r in rows], "qty": [r[1].strip() if len(r) > 1 else "" for r in rows]})
            kw = {"qty_col": "qty"} if (frame["qty"] != "").any() else {}
        elif src == "upload":
            up = _table_upload(cn_t("upload_label"), "cn_upload")
            st.caption(t("privacy"))
            if up is not None and not up.empty:
                cols = list(up.columns)
                guess = next((c for c in cols if str(c).lower() in ("cn8", "stawn", "commodity_code", "cn", "kod_cn")), cols[0])
                cc1, cc2, cc3 = st.columns(3)
                code_col = cc1.selectbox(cn_t("col_code"), cols, index=cols.index(guess), key="cn_col_code")
                none = cn_t("none_col")
                qty_col = cc2.selectbox(cn_t("col_qty"), [none] + cols, key="cn_col_qty")
                date_col = cc3.selectbox(cn_t("col_date"), [none] + cols, key="cn_col_date")
                frame = up.rename(columns={code_col: "cn8"}) if code_col != "cn8" else up
                kw = {k: v for k, v in (("qty_col", qty_col), ("date_col", date_col)) if v != none}
        else:
            lines, from_run = _intrastat_lines_for_tools()
            frame = pd.DataFrame({"cn8": lines["cn8"].fillna("").astype(str),
                                  "qty": lines["supplementary_qty"].map(lambda v: "" if v is None or pd.isna(v) else f"{v:g}"),
                                  "date": lines["document_date"].astype(str)})
            kw = {"qty_col": "qty", "date_col": "date"}
            st.info(cn_t("from_intrastat_run" if from_run else "from_intrastat_sample", n=len(frame)))
        key = None if frame is None else hashlib.md5((frame.to_csv(index=False) + json.dumps([kw, year_b])).encode()).hexdigest()
        if st.button(cn_t("run"), type="primary", key="cn_run", disabled=frame is None or frame.empty):
            try:
                st.session_state.cn_result = {"key": key, "checked": cn_nom.check_frame(frame, "cn8", year=year_b, **kw)}
            except Exception as exc:  # friendly message instead of a stack trace
                st.error(f"{cn_t('error')}: {exc}")
        stored = st.session_state.get("cn_result")
        if stored and stored.get("key") == key:
            checked = stored["checked"]
            st.subheader(cn_t("results"))
            k = cn_report.kpis(checked)
            m = st.columns(4)
            for col, (kk, label) in zip(m, (("total", "k_total"), ("valid", "k_valid"), ("problem", "k_problem"), ("supp", "k_supp"))):
                col.metric(cn_t(label), k[kk])
            view = cn_report.localized_frame(checked, lg)
            view.pop("_status")
            colours = {label: cn_texts.COLOUR[code] for code, label in cn_texts.STATUS[lg].items()}
            st.dataframe(view.style.map(lambda v: f"background-color: {colours[v]}" if v in colours else "", subset=[cn_t("c_status")]),
                         hide_index=True, width="stretch", height=min(460, 40 + 35 * len(view)))
            st.download_button(cn_t("dl_xlsx"), data=cn_report.write_excel(checked, lg), file_name="cn8_check.xlsx",
                               mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", key="cn_dl", type="primary")
            st.caption(cn_t("cause_note"))
    st.caption(cn_t("source_note"))
    st.caption(f"{t('footer')} · v{__version__}")


# ---------------------------------------------------------------------------
# EC Sales List (ESL / VAT-UE) & 3-Way Reconciliation view (v3.12.0)
# ---------------------------------------------------------------------------
def esl_t(key: str, **kw) -> str:
    from vat_mapper.esl import texts as esl_texts
    return esl_texts.ui(key, st.session_state.lang, **kw)


def go_esl() -> None:
    st.session_state.view = "esl"


def render_esl() -> None:
    from vat_mapper.esl import engine as esl_engine, report as esl_report, rules as esl_rules, sample as esl_sample, texts as esl_texts

    lg = st.session_state.lang
    language_bar()
    top_l, _ = st.columns([2, 6])
    with top_l:
        if st.button(t("back"), key="esl_back"):
            go_dashboard()
            st.rerun()

    render_subpage_eyebrow("EC SALES LIST · 3-WAY" if st.session_state.lang == "en" else "VAT-UE · 3-WAY", "indigo")
    st.title(esl_t("page_title"))
    render_disclaimer()
    st.markdown(esl_t("intro"))

    # Setup & data source controls
    with st.container(border=True):
        st.subheader(esl_t("controls_title"))
        c1, c2, c3 = st.columns([2, 2, 3])
        eu_codes = sorted(esl_rules.EU27_COUNTRIES)
        with c1:
            rep_cc = st.selectbox(
                esl_t("reporting_country"),
                eu_codes,
                index=eu_codes.index("DE"),
                format_func=lambda cc: f"{flag(cc)} {cc} — {esl_rules.form_name_for(cc)}",
                key="esl_rep_cc",
            )
        with c2:
            src_choice = st.radio(
                esl_t("data_source"),
                ["demo", "upload"],
                format_func=lambda v: esl_t("src_demo") if v == "demo" else esl_t("src_upload"),
                horizontal=True,
                key="esl_src",
            )
        with c3:
            st.text_input(esl_t("form_label"), value=esl_rules.form_name_for(rep_cc), disabled=True, key="esl_form_disp")

        if src_choice == "demo":
            st.info(esl_t("demo_note"))
            sales_df = esl_sample.sample_sales_lines()
            vat_defaults = esl_sample.sample_vat_return_totals()
            intrastat_df = esl_sample.sample_intrastat_dispatches()
        else:
            u1, u2, u3 = st.columns(3)
            with u1:
                sales_df = _table_upload(esl_t("upload_sales"), "esl_up_sales")
            with u2:
                vat_up = _table_upload(esl_t("upload_vat"), "esl_up_vat")
            with u3:
                intrastat_df = _table_upload(esl_t("upload_intrastat"), "esl_up_int")
            if sales_df is None:
                st.caption(f"{t('footer')} · v{__version__}")
                return
            vat_defaults = vat_up if vat_up is not None else None

        # Optional VAT Return box overrides + tolerances + live VIES toggle
        b1, b2, b3, t1, t2 = st.columns(5)
        if isinstance(vat_defaults, dict):
            with b1:
                v_g = st.number_input(esl_t("box_goods"), value=float(vat_defaults["G"]), step=100.0, key="esl_vat_g")
            with b2:
                v_s = st.number_input(esl_t("box_services"), value=float(vat_defaults["S"]), step=100.0, key="esl_vat_s")
            with b3:
                v_t = st.number_input(esl_t("box_tri"), value=float(vat_defaults["T"]), step=100.0, key="esl_vat_t")
            vat_return_arg: dict[str, float] | pd.DataFrame | None = {"G": v_g, "S": v_s, "T": v_t}
        else:
            vat_return_arg = vat_defaults
        with t1:
            tol_abs = st.number_input(esl_t("tol_abs"), min_value=0.0, value=1.0, step=1.0, key="esl_tol_abs")
        with t2:
            tol_pct = st.number_input(esl_t("tol_pct"), min_value=0.0, max_value=50.0, value=0.5, step=0.1, key="esl_tol_pct") / 100.0

        v1, v2 = st.columns([3, 3])
        with v1:
            live_vies = st.checkbox(esl_t("live_vies"), value=False, help=esl_t("live_vies_help"), key="esl_live_vies")
        with v2:
            req_vat = st.text_input(esl_t("requester_vat"), value="", placeholder="DE123456788", disabled=not live_vies, key="esl_req_vat")

    if live_vies:
        with st.spinner(esl_t("vies_running")):
            res = esl_engine.run_esl_check(
                sales_df=sales_df,
                reporting_country=rep_cc,
                vat_return=vat_return_arg,
                intrastat_df=intrastat_df,
                tolerance_abs=tol_abs,
                tolerance_pct=tol_pct,
                live_vies=True,
                requester_vat_id=req_vat,
                vies_client=vies_client(),
            )
    else:
        res = esl_engine.run_esl_check(
            sales_df=sales_df,
            reporting_country=rep_cc,
            vat_return=vat_return_arg,
            intrastat_df=intrastat_df,
            tolerance_abs=tol_abs,
            tolerance_pct=tol_pct,
            live_vies=False,
        )

    # KPI strip
    k = res.kpis
    m1, m2, m3, m4 = st.columns(4)
    m1.metric(esl_t("k_esl_total"), f"{k['esl_total']:,.2f} EUR")
    m2.metric(esl_t("k_esl_lines"), str(k["esl_filing_rows"]))
    m3.metric(esl_t("k_blockers"), str(k["blocker_lines"]))
    m4.metric(esl_t("k_findings"), str(k["findings_total"]))

    def _colour_map(labels_dict: dict[str, str]) -> dict[str, str]:
        return {label: esl_texts.COLOUR[code] for code, label in labels_dict.items() if code in esl_texts.COLOUR}

    tab1, tab2, tab3, tab4 = st.tabs([esl_t("tab_3way"), esl_t("tab_esl"), esl_t("tab_lines"), esl_t("tab_findings")])

    with tab1:
        st.subheader(esl_t("sec_3way_title"))
        st.caption(esl_t("sec_3way_help"))
        recon_view = esl_report.localized_recon_frame(res, lg)
        recon_view.pop("_status")
        rc_colours = _colour_map(esl_texts.RECON_STATUS_LABELS[lg])
        st.dataframe(
            recon_view.style.map(lambda v: f"background-color: {rc_colours[v]}" if v in rc_colours else "", subset=[esl_t("c_status")]),
            hide_index=True,
            width="stretch",
        )

    with tab2:
        st.subheader(esl_t("sec_esl_title"))
        esl_view = esl_report.localized_esl_frame(res, lg)
        esl_view.pop("_status")
        vs_colours = _colour_map(esl_texts.VAT_STATUS_LABELS[lg])
        st.dataframe(
            esl_view.style.map(lambda v: f"background-color: {vs_colours[v]}" if v in vs_colours else "", subset=[esl_t("c_vat_status")]),
            hide_index=True,
            width="stretch",
        )

    with tab3:
        st.subheader(esl_t("sec_lines_title"))
        lines_view = esl_report.localized_lines_frame(res, lg)
        lines_view.pop("_status")
        vs_colours = _colour_map(esl_texts.VAT_STATUS_LABELS[lg])
        st.dataframe(
            lines_view.style.map(lambda v: f"background-color: {vs_colours[v]}" if v in vs_colours else "", subset=[esl_t("c_vat_status")]),
            hide_index=True,
            width="stretch",
        )

    with tab4:
        st.subheader(esl_t("sec_findings_title"))
        if not res.findings:
            st.success(esl_t("no_findings"))
        else:
            find_view = esl_report.localized_findings_frame(res, lg)
            find_view.pop("_status")
            sv_colours = _colour_map(esl_texts.SEVERITY_LABELS[lg])
            st.dataframe(
                find_view.style.map(lambda v: f"background-color: {sv_colours[v]}" if v in sv_colours else "", subset=[esl_t("c_severity")]),
                hide_index=True,
                width="stretch",
            )

    st.download_button(
        esl_t("dl_xlsx"),
        data=esl_report.write_excel(res, lg),
        file_name=f"esl_3way_reconciliation_{rep_cc}.xlsx",
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        key="esl_dl",
        type="primary",
    )
    st.caption(f"{t('footer')} · v{__version__}")


# ---------------------------------------------------------------------------
# Sidebar & Router
# ---------------------------------------------------------------------------
render_top_utility_bar()
_nav_choice = render_sidebar(st.session_state.lang, st.session_state.view, __version__)
if _nav_choice is not None:
    if _nav_choice == "dashboard":
        go_dashboard()
    else:
        st.session_state.view = _nav_choice
    st.rerun()

if st.session_state.view == "country" and st.session_state.country_code:
    render_country()
elif st.session_state.view == "regression":
    render_regression()
elif st.session_state.view == "intrastat":
    render_intrastat()
elif st.session_state.view == "sync":
    render_sync()
elif st.session_state.view == "assess":
    render_assess()
elif st.session_state.view == "vies":
    render_vies()
elif st.session_state.view == "cn":
    render_cn()
elif st.session_state.view == "esl":
    render_esl()
elif st.session_state.view == "assistant":
    from vat_mapper.close.ui import render as render_assistant

    def _assistant_nav(view: str) -> None:
        if view == "dashboard":
            go_dashboard()
        elif view == "country":
            go_to("DE")
        else:
            st.session_state.view = view

    render_assistant(_assistant_nav)
else:
    render_dashboard()

render_footer(st.session_state.lang, __version__)
_scroll_view_key = (
    f"country:{st.session_state.country_code}"
    if st.session_state.view == "country" and st.session_state.country_code
    else st.session_state.view
)
manage_view_scroll(_scroll_view_key)
