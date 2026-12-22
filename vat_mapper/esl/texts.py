"""Bilingual (EN / PL) UI labels, category names, root-cause messages and Excel headers for ESL (v3.12.0)."""

from __future__ import annotations

L = lambda lang: "pl" if str(lang or "").lower().startswith("pl") else "en"

COLOUR = {
    "OK": "#D4EDDA",
    "MATCH": "#D4EDDA",
    "VIES_VALID": "#D4EDDA",
    "OFFLINE_OK": "#D1ECF1",
    "TOLERANCE": "#FFF3CD",
    "WARNING": "#FFF3CD",
    "VIES_ERROR": "#FFF3CD",
    "ERROR": "#F8D7DA",
    "MISMATCH": "#F8D7DA",
    "BLOCKER": "#F8D7DA",
    "MISSING_VAT_ID": "#F8D7DA",
    "DOMESTIC_VAT_ID": "#F8D7DA",
    "INVALID_FORMAT": "#F8D7DA",
    "INVALID_CHECKSUM": "#F8D7DA",
    "NON_EU_VAT_ID": "#F8D7DA",
    "COUNTRY_MISMATCH": "#FFF3CD",
    "VIES_INVALID": "#F8D7DA",
    "EXCLUDED": "#E2E8F0",
    "INFO": "#D1ECF1",
}

UI: dict[str, dict[str, str]] = {
    "en": {
        "nav_title": "EC Sales List (ESL / VAT-UE) & 3-Way Check",
        "nav_text": (
            "Classify EU-27 B2B sales into Goods (G), Services (S) and Triangulation (T), "
            "aggregate the EC Sales List by customer VAT ID (with offline check digits and optional live VIES), "
            "and run a 3-way reconciliation: VAT Return ↔ EC Sales List ↔ Intrastat Dispatches."
        ),
        "open": "Open EC Sales List",
        "page_title": "EC Sales List (ESL / VAT-UE) & 3-Way Reconciliation",
        "intro": (
            "Prepare and validate an EU-27 EC Sales List (ESL / VAT-UE / Zusammenfassende Meldung) from ERP sales lines "
            "and reconcile it three ways against the **VAT Return** (ICS goods, B2B EU services, triangulation) and "
            "**Intrastat Dispatches** (physical goods only). Services and triangulation must tie between VAT Return and ESL "
            "and must stay out of Intrastat Dispatches."
        ),
        "controls_title": "Setup & data source",
        "reporting_country": "Reporting EU country",
        "form_label": "National ESL form",
        "data_source": "Data source",
        "src_demo": "Demo ERP dataset (DE01 · 2026-11)",
        "src_upload": "Upload CSV / Excel files",
        "upload_sales": "Sales register (ERP AR / VAT lines, CSV or Excel)",
        "upload_vat": "Optional: VAT Return totals (CSV or Excel)",
        "upload_intrastat": "Optional: Intrastat Dispatches (CSV or Excel)",
        "tol_abs": "Absolute tolerance (EUR)",
        "tol_pct": "Relative tolerance (%)",
        "live_vies": "Run live EC VIES check for customer VAT IDs",
        "live_vies_help": (
            "Offline format and national check-digit validation always runs. "
            "Enable this to call the official European Commission VIES REST API and capture consultation numbers."
        ),
        "requester_vat": "Optional: your requester VAT ID (for VIES consultation number)",
        "run_btn": "Run ESL & 3-Way Check",
        "k_esl_total": "ESL reportable total",
        "k_esl_lines": "ESL filing rows",
        "k_blockers": "VAT ID filing blockers",
        "k_findings": "3-way findings",
        "tab_3way": "1. 3-Way Reconciliation",
        "tab_esl": "2. EC Sales List (Ready to File)",
        "tab_lines": "3. Line Detail & VAT ID Check",
        "tab_findings": "4. Discrepancies & Root Causes",
        "sec_3way_title": "VAT Return ↔ EC Sales List ↔ Intrastat Dispatches",
        "sec_3way_help": (
            "Goods (G) must match across all three declarations within tolerance. "
            "Services (S) and Triangulation (T) must match between VAT Return and ESL, and must equal 0 in Intrastat Dispatches."
        ),
        "sec_esl_title": "Aggregated EC Sales List by customer VAT ID and category",
        "sec_lines_title": "All sales lines: classification, exclusions and VAT ID check",
        "sec_findings_title": "Diagnosed discrepancies and recommended ERP fixes",
        "no_findings": "All 3-way checks passed with no discrepancies or VAT ID filing blockers.",
        "dl_xlsx": "Download Excel report (.xlsx)",
        "vat_return_inputs": "VAT Return sales boxes (EUR)",
        "box_goods": "VAT Return — ICS Goods (G)",
        "box_services": "VAT Return — B2B EU Services (S)",
        "box_tri": "VAT Return — Triangulation (T)",
        "vies_running": "Checking customer VAT IDs in EC VIES…",
        "demo_note": (
            "Demo dataset for fictional German entity **DE01** (period 2026-11). It includes clean ICS goods, "
            "B2B EU services, simplified triangulation and domestic/non-EU exclusions — plus three deliberate real-world "
            "defects: an invalid customer VAT ID blocking ESL filing, a B2B service line leaked into Intrastat Dispatches, "
            "and a freight/timing variance on Goods between VAT/ESL and Intrastat."
        ),
        # Columns
        "c_category": "Category",
        "c_vat_return": "VAT Return",
        "c_esl": "EC Sales List",
        "c_intrastat": "Intrastat Dispatches",
        "c_diff_vat_esl": "VAT vs ESL",
        "c_diff_esl_int": "ESL vs Intrastat",
        "c_status": "Status",
        "c_expected_int": "Expected in Intrastat",
        "c_period": "Period",
        "c_form": "ESL Form",
        "c_vat_id": "Customer VAT ID",
        "c_country": "Country",
        "c_lines": "Lines",
        "c_amount": "Net Value",
        "c_vat_status": "VAT ID Check",
        "c_blocker": "Filing Blocker",
        "c_consult": "VIES Consultation No.",
        "c_doc": "Document No.",
        "c_customer": "Customer",
        "c_tx_type": "Transaction Type",
        "c_excl_reason": "Exclusion Reason",
        "c_severity": "Severity",
        "c_code": "Finding Code",
        "c_impact": "Amount Impact",
        "c_docs": "Documents",
        "c_cause": "Root Cause",
        "c_fix": "Recommended Fix",
        "yes": "Yes",
        "no": "No",
        "total_row": "Total ESL",
        # Excel sheet names
        "sheet_summary": "Summary & 3-Way",
        "sheet_esl": "EC Sales List",
        "sheet_lines": "Line Detail & VAT ID",
        "sheet_findings": "Discrepancies",
        "sheet_about": "About",
        "about_rows": "\n".join([
            "Tool|AI VAT mapper v{version} — EC Sales List (ESL) & 3-Way Reconciliation",
            "Purpose|Educational / portfolio demonstration of EU-27 ESL preparation and VAT ↔ ESL ↔ Intrastat reconciliation",
            "Scope|Goods (G, Art. 138), B2B EU Services (S, Art. 44/196), Simplified Triangulation (T, Art. 141)",
            "VAT ID check|Offline EU-27 + XI format and national check digits; optional live EC VIES lookup",
            "Disclaimer|Demo on fictional example data — not tax advice; nothing is filed with any tax authority",
        ]),
    },
    "pl": {
        "nav_title": "Informacja podsumowująca VAT-UE (ESL) i uzgodnienie 3-Way",
        "nav_text": (
            "Klasyfikuj sprzedaż B2B w UE-27 na towary (G / WDT), usługi (S) i transakcje trójstronne (T), "
            "agreguj deklarację VAT-UE (ESL) po numerze VAT kontrahenta (z walidacją cyfr kontrolnych i opcjonalnym VIES) "
            "oraz uruchom uzgodnienie 3-stronne: deklaracja VAT ↔ VAT-UE (ESL) ↔ Intrastat Wywóz."
        ),
        "open": "Otwórz VAT-UE (ESL)",
        "page_title": "Informacja podsumowująca VAT-UE (ESL) i uzgodnienie 3-Way",
        "intro": (
            "Przygotuj i zweryfikuj informację podsumowującą **VAT-UE / EC Sales List (ESL)** z rejestru sprzedaży ERP "
            "oraz uzgodnij ją 3-stronnie z **deklaracją VAT** (WDT, usługi B2B w UE, transakcje trójstronne) i "
            "**Intrastat Wywóz** (wyłącznie fizyczny przemieszczany towar). Usługi i transakcje trójstronne muszą się "
            "zgadzać między deklaracją VAT a VAT-UE, a w Intrastat Wywóz muszą wynosić 0."
        ),
        "controls_title": "Ustawienia i źródło danych",
        "reporting_country": "Kraj raportujący UE",
        "form_label": "Krajowy formularz ESL",
        "data_source": "Źródło danych",
        "src_demo": "Dane demo ERP (DE01 · 2026-11)",
        "src_upload": "Wgraj pliki CSV / Excel",
        "upload_sales": "Rejestr sprzedaży (linie AR / VAT z ERP, CSV lub Excel)",
        "upload_vat": "Opcjonalnie: sumy deklaracji VAT (CSV lub Excel)",
        "upload_intrastat": "Opcjonalnie: Intrastat Wywóz (CSV lub Excel)",
        "tol_abs": "Tolerancja kwotowa (EUR)",
        "tol_pct": "Tolerancja procentowa (%)",
        "live_vies": "Sprawdź numery VAT kontrahentów na żywo w EC VIES",
        "live_vies_help": (
            "Walidacja formatu i krajowych cyfr kontrolnych działa zawsze offline. "
            "Zaznacz tę opcję, aby odpytać oficjalne REST API VIES Komisji Europejskiej i zapisać numer konsultacji."
        ),
        "requester_vat": "Opcjonalnie: Twój numer VAT pytającego (dla numeru konsultacji VIES)",
        "run_btn": "Uruchom VAT-UE i 3-Way Check",
        "k_esl_total": "Suma raportowana w ESL",
        "k_esl_lines": "Pozycje VAT-UE (ESL)",
        "k_blockers": "Blokery VAT ID",
        "k_findings": "Rozbieżności 3-Way",
        "tab_3way": "1. Uzgodnienie 3-Way",
        "tab_esl": "2. Informacja VAT-UE (ESL)",
        "tab_lines": "3. Szczegóły linii i VAT ID",
        "tab_findings": "4. Rozbieżności i przyczyny",
        "sec_3way_title": "Deklaracja VAT ↔ Informacja VAT-UE (ESL) ↔ Intrastat Wywóz",
        "sec_3way_help": (
            "Towary (G / WDT) muszą zgadzać się we wszystkich trzech raportach w ramach tolerancji. "
            "Usługi (S) i transakcje trójstronne (T) muszą zgadzać się między VAT a VAT-UE i wynosić 0 w Intrastat Wywóz."
        ),
        "sec_esl_title": "Zagregowana informacja podsumowująca VAT-UE (ESL) wg numeru VAT i kategorii",
        "sec_lines_title": "Wszystkie linie sprzedaży: klasyfikacja, wyłączenia i kontrola VAT ID",
        "sec_findings_title": "Zdiagnozowane rozbieżności i rekomendowane poprawki w ERP",
        "no_findings": "Wszystkie kontrole 3-Way przeszły pomyślnie — brak rozbieżności i blokerów VAT ID.",
        "dl_xlsx": "Pobierz raport Excel (.xlsx)",
        "vat_return_inputs": "Pola sprzedaży w deklaracji VAT (EUR)",
        "box_goods": "Deklaracja VAT — WDT / Towary (G)",
        "box_services": "Deklaracja VAT — Usługi B2B UE (S)",
        "box_tri": "Deklaracja VAT — Trójstronne (T)",
        "vies_running": "Sprawdzanie numerów VAT w EC VIES…",
        "demo_note": (
            "Zestaw demo dla fikcyjnej niemieckiej spółki **DE01** (okres 2026-11). Zawiera poprawne WDT towarów, "
            "usługi B2B w UE, uproszczoną transakcję trójstronną oraz wyłączenia (sprzedaż krajowa, eksport poza UE, B2C) "
            "— a także trzy celowe typowe błędy: błędny numer VAT kontrahenta blokujący złożenie ESL, usługę B2B "
            "omyłkowo włączoną do Intrastat Wywóz oraz różnicę frachtu/okresu na towarach między VAT/ESL a Intrastat."
        ),
        # Columns
        "c_category": "Kategoria",
        "c_vat_return": "Deklaracja VAT",
        "c_esl": "VAT-UE (ESL)",
        "c_intrastat": "Intrastat Wywóz",
        "c_diff_vat_esl": "VAT vs ESL",
        "c_diff_esl_int": "ESL vs Intrastat",
        "c_status": "Status",
        "c_expected_int": "Oczekiwane w Intrastat",
        "c_period": "Okres",
        "c_form": "Formularz ESL",
        "c_vat_id": "VAT ID kontrahenta",
        "c_country": "Kraj",
        "c_lines": "Linie",
        "c_amount": "Wartość netto",
        "c_vat_status": "Kontrola VAT ID",
        "c_blocker": "Bloker złożenia",
        "c_consult": "Nr konsultacji VIES",
        "c_doc": "Nr dokumentu",
        "c_customer": "Kontrahent",
        "c_tx_type": "Typ transakcji",
        "c_excl_reason": "Powód wyłączenia",
        "c_severity": "Waga",
        "c_code": "Kod niezgodności",
        "c_impact": "Kwota różnicy",
        "c_docs": "Dokumenty",
        "c_cause": "Przyczyna źródłowa",
        "c_fix": "Rekomendowana poprawka",
        "yes": "Tak",
        "no": "Nie",
        "total_row": "Razem ESL",
        # Excel sheet names
        "sheet_summary": "Podsumowanie 3-Way",
        "sheet_esl": "Informacja VAT-UE",
        "sheet_lines": "Linie i VAT ID",
        "sheet_findings": "Rozbieżności",
        "sheet_about": "Informacje",
        "about_rows": "\n".join([
            "Narzędzie|AI VAT mapper v{version} — Informacja VAT-UE (ESL) i uzgodnienie 3-Way",
            "Cel|Demonstracja edukacyjna / portfolio przygotowania ESL w UE-27 i uzgodnienia VAT ↔ ESL ↔ Intrastat",
            "Zakres|Towary (G / WDT, art. 138), Usługi B2B UE (S, art. 44/196), Transakcje trójstronne (T, art. 141)",
            "Kontrola VAT ID|Walidacja formatu i cyfr kontrolnych UE-27 + XI offline; opcjonalne sprawdzenie na żywo w EC VIES",
            "Zastrzeżenie|Demo na fikcyjnych danych przykładowych — to nie jest porada podatkowa; nic nie jest wysyłane do urzędu",
        ]),
    },
}

CATEGORY_LABELS: dict[str, dict[str, str]] = {
    "en": {
        "G": "G — Goods (ICS, Art. 138)",
        "S": "S — B2B Services (Reverse Charge, Art. 44/196)",
        "T": "T — Simplified Triangulation (Art. 141)",
        "EXCLUDED": "Excluded from ESL",
    },
    "pl": {
        "G": "G — Towary (WDT, art. 138)",
        "S": "S — Usługi B2B (Odwrotne obciążenie, art. 44/196)",
        "T": "T — Transakcja trójstronna (art. 141)",
        "EXCLUDED": "Wyłączone z VAT-UE",
    },
}

EXCLUSION_LABELS: dict[str, dict[str, str]] = {
    "en": {
        "": "",
        "DOMESTIC_SUPPLY": "Domestic sale (same country as reporting entity)",
        "NON_EU_EXPORT": "Non-EU export (outside EU-27)",
        "B2C_SUPPLY": "B2C sale (private consumer)",
        "NON_SALES_FLOW": "Non-sales / purchase flow",
        "OUT_OF_SCOPE": "Out of scope for ESL",
    },
    "pl": {
        "": "",
        "DOMESTIC_SUPPLY": "Sprzedaż krajowa (ten sam kraj co spółka raportująca)",
        "NON_EU_EXPORT": "Eksport poza UE-27",
        "B2C_SUPPLY": "Sprzedaż B2C (konsument indywidualny)",
        "NON_SALES_FLOW": "Przepływ niesprzedażowy / zakupowy",
        "OUT_OF_SCOPE": "Poza zakresem VAT-UE",
    },
}

VAT_STATUS_LABELS: dict[str, dict[str, str]] = {
    "en": {
        "VIES_VALID": "Valid (EC VIES)",
        "OFFLINE_OK": "Format & check digit OK (offline)",
        "MISSING_VAT_ID": "Missing VAT ID (blocker)",
        "DOMESTIC_VAT_ID": "Domestic VAT ID on EU supply (blocker)",
        "INVALID_FORMAT": "Invalid VAT ID format (blocker)",
        "INVALID_CHECKSUM": "Invalid check digit (blocker)",
        "NON_EU_VAT_ID": "Non-EU VAT ID prefix (blocker)",
        "COUNTRY_MISMATCH": "VAT prefix differs from customer country",
        "VIES_INVALID": "Not valid in EC VIES (blocker)",
        "VIES_ERROR": "EC VIES unavailable (offline OK)",
        "EXCLUDED": "Not required (excluded)",
    },
    "pl": {
        "VIES_VALID": "Aktywny (EC VIES)",
        "OFFLINE_OK": "Format i cyfra kontrolna OK (offline)",
        "MISSING_VAT_ID": "Brak numeru VAT ID (bloker)",
        "DOMESTIC_VAT_ID": "Krajowy VAT ID na dostawie UE (bloker)",
        "INVALID_FORMAT": "Błędny format VAT ID (bloker)",
        "INVALID_CHECKSUM": "Błędna cyfra kontrolna (bloker)",
        "NON_EU_VAT_ID": "Prefiks VAT spoza UE (bloker)",
        "COUNTRY_MISMATCH": "Prefiks VAT inny niż kraj kontrahenta",
        "VIES_INVALID": "Nieaktywny w EC VIES (bloker)",
        "VIES_ERROR": "EC VIES niedostępny (offline OK)",
        "EXCLUDED": "Niewymagane (wyłączone)",
    },
}

RECON_STATUS_LABELS: dict[str, dict[str, str]] = {
    "en": {
        "MATCH": "Match",
        "TOLERANCE": "Within tolerance",
        "MISMATCH": "Mismatch",
    },
    "pl": {
        "MATCH": "Zgodne",
        "TOLERANCE": "W tolerancji",
        "MISMATCH": "Niezgodność",
    },
}

SEVERITY_LABELS: dict[str, dict[str, str]] = {
    "en": {"ERROR": "Error", "WARNING": "Warning", "INFO": "Info"},
    "pl": {"ERROR": "Błąd", "WARNING": "Ostrzeżenie", "INFO": "Informacja"},
}


def ui(key: str, lang: str = "en", **kw) -> str:
    text = UI[L(lang)][key]
    return text.format(**kw) if kw else text


def cat_label(code: str, lang: str = "en") -> str:
    return CATEGORY_LABELS[L(lang)].get(code, code)


def excl_label(code: str, lang: str = "en") -> str:
    return EXCLUSION_LABELS[L(lang)].get(code, code)


def vat_status_label(code: str, lang: str = "en") -> str:
    return VAT_STATUS_LABELS[L(lang)].get(code, code)


def recon_status_label(code: str, lang: str = "en") -> str:
    return RECON_STATUS_LABELS[L(lang)].get(code, code)


def severity_label(code: str, lang: str = "en") -> str:
    return SEVERITY_LABELS[L(lang)].get(code, code)
