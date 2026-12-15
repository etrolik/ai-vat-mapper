"""ERP field-mapping presets: SAP ECC, SAP S/4HANA, Oracle EBS 11i, Oracle EBS R12 / Fusion Cloud.

One readable table (PRESETS below) maps the app's internal field names to the
standard field names of each system, in both directions:

* import - a file that uses a system's field names (BELNR, MWSKZ, TRX_NUMBER,
  TAX_RATE_CODE ...) is renamed to the internal model before the analysis;
* export - templates and reports can be written in the same field names.

Excel exports can carry a row of plain-English descriptions ABOVE the technical
field-name row ("Tax code" above MWSKZ), so a reader who does not know the
system codes can still follow the file. Imports detect and skip that row
automatically (CSV and Excel). Files from any other system go through
vat_mapper.automap (header synonyms + data profiling) and the same field check.

Only real, well-known table fields are used. Where a system has no standard
field for an internal concept (e.g. B2B/B2C, or the reverse-charge flag in SAP,
where it is a property of the tax code) the generic column name is kept and the
reason is documented in Preset.no_standard_field. Context fields (company code,
fiscal year, internal IDs ...) are recognised on import and ignored.

Portfolio demo - a simplified, documented subset, not a full data dictionary.
"""

from __future__ import annotations

import io
import re
from dataclasses import dataclass, field

import pandas as pd

from vat_mapper.tabular import FileProblem, fold, parse_date, parse_number, read_raw

# ---------------------------------------------------------------------------
# Internal fields and their human-readable descriptions (EN, PL)
# ---------------------------------------------------------------------------
DESCRIPTIONS: dict[str, tuple[str, str]] = {
    "invoice_id": ("Document number", "Numer dokumentu"),
    "line_no": ("Line item", "Pozycja dokumentu"),
    "transaction_type": ("Sale or purchase", "Sprzedaż czy zakup"),
    "document_date": ("Document date", "Data dokumentu"),
    "supplier_country": ("Supplier country", "Kraj dostawcy"),
    "customer_country": ("Customer country", "Kraj nabywcy"),
    "ship_from_country": ("Ship-from country", "Kraj wysyłki"),
    "ship_to_country": ("Ship-to country", "Kraj dostawy"),
    "b2b_b2c": ("Customer type (B2B / B2C)", "Typ klienta (B2B / B2C)"),
    "goods_or_services": ("Goods or services", "Towar czy usługa"),
    "description": ("Line description", "Opis pozycji"),
    "net_amount": ("Net amount", "Kwota netto"),
    "currency": ("Currency", "Waluta"),
    "counterparty_vat_id": ("Counterparty VAT number", "NIP / VAT ID kontrahenta"),
    "is_example_data": ("Example data flag", "Dane przykładowe"),
    "rule_treatment": ("VAT treatment (rule engine)", "Traktowanie VAT (reguły)"),
    "rule_notes": ("Rule notes", "Uwagi reguł"),
    "suggested_tax_code": ("Tax code", "Kod podatkowy"),
    "suggested_rate": ("Tax rate %", "Stawka VAT %"),
    "catalog_description": ("Tax code description", "Opis kodu podatkowego"),
    "return_boxes": ("VAT return boxes", "Pola deklaracji VAT"),
    "return_boxes_status": ("Return boxes status", "Status pól deklaracji"),
    "justification": ("Justification", "Uzasadnienie"),
    "confidence": ("Confidence (0-1)", "Pewność (0-1)"),
    "llm_mode": ("Suggestion mode", "Tryb podpowiedzi"),
    "status": ("Status", "Status"),
    "flags": ("Review flags", "Uwagi do weryfikacji"),
    "scenario_id": ("Scenario ID (test reference)", "ID scenariusza (referencja testu)"),
    "reporting_country": ("Reporting country", "Kraj raportujący"),
    "category": ("Scenario category", "Kategoria scenariusza"),
    "title": ("Scenario title", "Tytuł scenariusza"),
    "customer_type": ("Customer type B2B / B2C", "Typ klienta B2B / B2C"),
    "customer_vat_id": ("Customer VAT number status", "Status numeru VAT nabywcy"),
    "product_category": ("Product category", "Kategoria produktu"),
    "expected_treatment": ("Expected VAT treatment", "Oczekiwane traktowanie VAT"),
    "expected_tax_code": ("Expected tax code", "Oczekiwany kod podatkowy"),
    "expected_rate": ("Expected tax rate %", "Oczekiwana stawka %"),
    "expected_reverse_charge": ("Expected reverse charge", "Oczekiwane odwrotne obciążenie"),
    "expected_return_boxes": ("Expected VAT return boxes", "Oczekiwane pola deklaracji"),
    "expected_invoice_wording": ("Expected invoice wording", "Wymagana adnotacja na fakturze"),
    "notes": ("Notes", "Uwagi"),
    "actual_tax_code": ("Tax code returned", "Zwrócony kod podatkowy"),
    "actual_rate": ("Tax rate returned %", "Zwrócona stawka %"),
    "actual_reverse_charge": ("Reverse charge returned (Y/N)", "Zwrócone odwrotne obciążenie (T/N)"),
    "code_ok": ("Tax code correct", "Kod poprawny"),
    "rate_ok": ("Rate correct", "Stawka poprawna"),
    "rc_ok": ("Reverse charge correct", "Odwrotne obciążenie poprawne"),
    "likely_cause": ("Likely cause", "Prawdopodobna przyczyna"),
    "engine": ("Source engine / system", "Silnik / system źródłowy"),
    "scenarios": ("Scenarios", "Scenariusze"),
    "passed": ("Passed", "Zgodne"),
    "failed": ("Failed", "Błędne"),
    "not_run": ("Not run", "Brak wyniku"),
    "pass_rate": ("Pass rate %", "Zgodność %"),
    "count": ("Count", "Liczba"),
}


def describe(internal: str, lang: str = "en") -> str:
    """Plain-language description of an internal field (falls back to the name itself)."""
    pair = DESCRIPTIONS.get(internal)
    if not pair:
        return internal.replace("_", " ").capitalize()
    return pair[1] if lang == "pl" else pair[0]


INVOICE_REQUIRED = [
    "invoice_id", "line_no", "transaction_type", "document_date", "supplier_country",
    "customer_country", "b2b_b2c", "goods_or_services", "description", "net_amount",
]
INVOICE_OPTIONAL = ["ship_from_country", "ship_to_country", "currency", "counterparty_vat_id", "is_example_data"]
ACTUAL_REQUIRED = ["scenario_id", "actual_tax_code", "actual_rate"]
ACTUAL_OPTIONAL = ["actual_reverse_charge"]
KINDS = {"invoice": (INVOICE_REQUIRED, INVOICE_OPTIONAL), "actual": (ACTUAL_REQUIRED, ACTUAL_OPTIONAL)}

WHY_NEEDED = {
    "invoice_id": "it identifies the document in the report",
    "line_no": "it identifies the line within the document",
    "transaction_type": "sale vs purchase decides output or input VAT codes",
    "document_date": "it selects the rate valid on that date",
    "supplier_country": "place-of-supply rules need the supplier's country",
    "customer_country": "place-of-supply rules need the customer's country",
    "b2b_b2c": "B2B vs B2C decides reverse charge vs local VAT / OSS",
    "goods_or_services": "goods and services follow different place-of-supply rules",
    "description": "reduced-rate and exemption keywords are read from it",
    "net_amount": "it is totalled per tax code and return box",
    "scenario_id": "it links each engine result to its test scenario",
    "actual_tax_code": "the returned tax code is compared with the expected one",
    "actual_rate": "the returned rate is compared with the expected one",
}

# Synonyms of the generic model that were always accepted (backward compatible).
GENERIC_ALIASES: dict[str, list[str]] = {
    "scenario_id": ["scenario", "test_id", "id", "case_id"],
    "actual_tax_code": ["tax_code", "returned_tax_code", "code", "taxcode", "mwskz"],
    "actual_rate": ["rate", "tax_rate", "returned_rate", "vat_rate", "rate_%"],
    "actual_reverse_charge": ["reverse_charge", "rc_flag", "rc", "reverse_charge_flag", "self_assessed"],
}


# ---------------------------------------------------------------------------
# Preset data structure - the one place where field mappings live
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class ErpField:
    code: str  # technical field name in the file header
    source: str  # table(s) the field comes from
    aliases: tuple[str, ...] = ()  # other accepted headers on import
    value_map: dict | None = None  # internal value -> system value (export; reversed on import)
    note: str = ""


@dataclass(frozen=True)
class Preset:
    key: str
    label: str
    tables: str
    fields: dict[str, ErpField] = field(default_factory=dict)
    context_fields: tuple[str, ...] = ()  # recognised on import, not used by the analysis
    no_standard_field: dict[str, str] = field(default_factory=dict)  # internal -> why the generic name is kept

    def code(self, internal: str) -> str:
        f = self.fields.get(internal)
        return f.code if f else internal


SAP_KOART = {"sale": "D", "purchase": "K"}  # BSEG/ACDOCA-KOART: D = customer, K = vendor
ORACLE_APP = {"sale": "222", "purchase": "200"}  # FND application id: 222 Receivables, 200 Payables
ORACLE_PRODUCT_TYPE = {"goods": "GOODS", "services": "SERVICES"}  # ZX_PRODUCT_TYPE lookup

_COUNTRY_NOTE_SAP = (
    "Partner country from the partner master (KNA1 customer / LFA1 vendor). For your own side use the company-code "
    "country T001-LAND1 (e.g. the LFA1-LAND1 column of a sales extract holds the company-code country)."
)
_NO_B2B = "No standard field: derived from the partner's VAT registration / tax classification. Generic column kept."
_NO_RC_SAP = (
    "No flag field in SAP: reverse charge is a property of the tax code (offsetting entries, transaction keys such "
    "as ESA/ESE in KTOSL). Generic column kept."
)
_NO_COUNTRY_ORACLE = (
    "No country column on the transaction tables: taken from the bill-to / ship-to site address "
    "(HZ_LOCATIONS.COUNTRY). Generic column kept."
)

GENERIC = Preset(key="generic", label="Generic (current)", tables="The app's own CSV / Excel layout")

SAP_ECC = Preset(
    key="sap_ecc",
    label="SAP ECC",
    tables="BKPF (header), BSEG (line items), BSET (tax items), KNA1 / LFA1 (partner master)",
    fields={
        "invoice_id": ErpField("BELNR", "BKPF/BSEG"),
        "line_no": ErpField("BUZEI", "BSEG"),
        "document_date": ErpField("BLDAT", "BKPF", aliases=("BUDAT",), note="BUDAT (posting date) accepted if BLDAT is absent"),
        "transaction_type": ErpField("KOART", "BSEG", value_map=SAP_KOART, note="Account type: D = customer (sale), K = vendor (purchase)"),
        "supplier_country": ErpField("LFA1-LAND1", "LFA1", aliases=("LAND1_LFA1",), note=_COUNTRY_NOTE_SAP),
        "customer_country": ErpField("KNA1-LAND1", "KNA1", aliases=("LAND1_KNA1",), note=_COUNTRY_NOTE_SAP),
        "ship_from_country": ErpField("EGLLD", "BSEG", note="Supplying country (EC sales list fields)"),
        "ship_to_country": ErpField("EGBLD", "BSEG", note="Country of destination (EC sales list fields)"),
        "description": ErpField("SGTXT", "BSEG", note="Item text"),
        "net_amount": ErpField("WRBTR", "BSEG", aliases=("FWBAS", "DMBTR", "HWBAS"), note="Amount in document currency; FWBAS = tax base (BSET)"),
        "currency": ErpField("WAERS", "BKPF"),
        "counterparty_vat_id": ErpField("STCEG", "BSEG / KNA1 / LFA1"),
        "suggested_tax_code": ErpField("MWSKZ", "BSEG/BSET"),
        "actual_tax_code": ErpField("MWSKZ", "BSEG/BSET"),
        "suggested_rate": ErpField("KBETR", "BSET / KONV", note="Percentage, as shown in FTXP (SAP stores % conditions internally in per mille)"),
        "actual_rate": ErpField("KBETR", "BSET / KONV", note="Percentage, e.g. 23.0"),
        "scenario_id": ErpField("XBLNR", "BKPF", note="Reference document number - test documents carry the scenario ID"),
    },
    context_fields=("BUKRS", "GJAHR", "BUDAT", "SHKZG", "KTOSL", "HKONT", "FWSTE", "HWSTE", "BLART", "KUNNR", "LIFNR"),
    no_standard_field={
        "b2b_b2c": _NO_B2B,
        "goods_or_services": "No standard FI field (material type / item category live in SD/MM). Generic column kept.",
        "actual_reverse_charge": _NO_RC_SAP,
    },
)

SAP_S4 = Preset(
    key="sap_s4",
    label="SAP S/4HANA",
    tables="ACDOCA (Universal Journal), BKPF, BSEG / BSET (tax items), PRCD_ELEMENTS (pricing), Business Partner (KNA1 / LFA1)",
    fields={
        "invoice_id": ErpField("BELNR", "ACDOCA"),
        "line_no": ErpField("DOCLN", "ACDOCA", aliases=("BUZEI",), note="6-digit journal line; BUZEI accepted"),
        "document_date": ErpField("BLDAT", "ACDOCA", aliases=("BUDAT",)),
        "transaction_type": ErpField("KOART", "ACDOCA", value_map=SAP_KOART, note="Account type: D = customer (sale), K = vendor (purchase)"),
        "supplier_country": ErpField("LFA1-LAND1", "LFA1 (Business Partner)", aliases=("LAND1_LFA1",), note=_COUNTRY_NOTE_SAP),
        "customer_country": ErpField("KNA1-LAND1", "KNA1 (Business Partner)", aliases=("LAND1_KNA1",), note=_COUNTRY_NOTE_SAP),
        "ship_from_country": ErpField("EGLLD", "BSEG", note="Supplying country"),
        "ship_to_country": ErpField("EGBLD", "BSEG", note="Country of destination"),
        "description": ErpField("SGTXT", "ACDOCA", note="Item text"),
        "net_amount": ErpField("WSL", "ACDOCA", aliases=("TSL", "HSL", "FWBAS"), note="Amount in transaction currency"),
        "currency": ErpField("RWCUR", "ACDOCA", aliases=("RTCUR", "WAERS"), note="Transaction currency"),
        "counterparty_vat_id": ErpField("STCEG", "BSEG / Business Partner"),
        "suggested_tax_code": ErpField("MWSKZ", "ACDOCA/BSET"),
        "actual_tax_code": ErpField("MWSKZ", "ACDOCA/BSET"),
        "suggested_rate": ErpField("KBETR", "PRCD_ELEMENTS / BSET", note="Percentage"),
        "actual_rate": ErpField("KBETR", "PRCD_ELEMENTS / BSET", note="Percentage"),
        "scenario_id": ErpField("XBLNR", "BKPF", note="Reference document number - test documents carry the scenario ID"),
    },
    context_fields=("RBUKRS", "BUKRS", "GJAHR", "BUDAT", "DRCRK", "KTOSL", "RACCT", "HSL", "TSL", "KUNNR", "LIFNR", "BLART", "RLDNR"),
    no_standard_field={
        "b2b_b2c": _NO_B2B,
        "goods_or_services": "No standard journal field. Generic column kept.",
        "actual_reverse_charge": _NO_RC_SAP,
    },
)

ORACLE_11I = Preset(
    key="oracle_11i",
    label="Oracle EBS 11i",
    tables="RA_CUSTOMER_TRX_ALL, RA_CUSTOMER_TRX_LINES_ALL, AR_VAT_TAX_ALL (Receivables tax codes)",
    fields={
        "invoice_id": ErpField("TRX_NUMBER", "RA_CUSTOMER_TRX_ALL"),
        "line_no": ErpField("LINE_NUMBER", "RA_CUSTOMER_TRX_LINES_ALL"),
        "document_date": ErpField("TRX_DATE", "RA_CUSTOMER_TRX_ALL"),
        "description": ErpField("DESCRIPTION", "RA_CUSTOMER_TRX_LINES_ALL"),
        "net_amount": ErpField("EXTENDED_AMOUNT", "RA_CUSTOMER_TRX_LINES_ALL"),
        "currency": ErpField("INVOICE_CURRENCY_CODE", "RA_CUSTOMER_TRX_ALL"),
        "counterparty_vat_id": ErpField("TAX_REFERENCE", "HZ_CUST_SITE_USES_ALL", note="Customer site VAT registration"),
        "suggested_tax_code": ErpField("TAX_CODE", "AR_VAT_TAX_ALL", note="Linked to the line by VAT_TAX_ID"),
        "actual_tax_code": ErpField("TAX_CODE", "AR_VAT_TAX_ALL"),
        "suggested_rate": ErpField("TAX_RATE", "AR_VAT_TAX_ALL"),
        "actual_rate": ErpField("TAX_RATE", "AR_VAT_TAX_ALL / RA_CUSTOMER_TRX_LINES_ALL"),
        "scenario_id": ErpField("CT_REFERENCE", "RA_CUSTOMER_TRX_ALL", note="Transaction reference - test invoices carry the scenario ID"),
    },
    context_fields=("CUSTOMER_TRX_ID", "CUSTOMER_TRX_LINE_ID", "VAT_TAX_ID", "LINE_TYPE", "ORG_ID", "CUST_TRX_TYPE_ID",
                    "SET_OF_BOOKS_ID", "BILL_TO_SITE_USE_ID", "SHIP_TO_SITE_USE_ID"),
    no_standard_field={
        "transaction_type": "Receivables (AR) holds sales; purchases come from Payables (AP_INVOICES_ALL). Generic column kept for mixed extracts.",
        "supplier_country": _NO_COUNTRY_ORACLE, "customer_country": _NO_COUNTRY_ORACLE,
        "ship_from_country": _NO_COUNTRY_ORACLE, "ship_to_country": _NO_COUNTRY_ORACLE,
        "b2b_b2c": _NO_B2B, "goods_or_services": "No standard AR line field. Generic column kept.",
        "actual_reverse_charge": "No flag on 11i Receivables tax codes. Generic column kept.",
    },
)

ORACLE_R12 = Preset(
    key="oracle_r12",
    label="Oracle EBS R12 / Oracle Fusion Cloud (E-Business Tax)",
    tables="ZX_LINES (tax lines), ZX_LINES_DET_FACTORS (tax determining factors)",
    fields={
        "invoice_id": ErpField("TRX_NUMBER", "ZX_LINES"),
        "line_no": ErpField("TRX_LINE_NUMBER", "ZX_LINES"),
        "document_date": ErpField("TRX_DATE", "ZX_LINES"),
        "transaction_type": ErpField("APPLICATION_ID", "ZX_LINES", value_map=ORACLE_APP, note="222 = Receivables (sale), 200 = Payables (purchase)"),
        "goods_or_services": ErpField("PRODUCT_TYPE", "ZX_LINES_DET_FACTORS", value_map=ORACLE_PRODUCT_TYPE, note="GOODS / SERVICES"),
        "description": ErpField("TRX_LINE_DESCRIPTION", "ZX_LINES_DET_FACTORS"),
        "net_amount": ErpField("LINE_AMT", "ZX_LINES / ZX_LINES_DET_FACTORS", aliases=("TAXABLE_AMT",)),
        "currency": ErpField("TRX_CURRENCY_CODE", "ZX_LINES"),
        "counterparty_vat_id": ErpField("TAX_REGISTRATION_NUMBER", "ZX_LINES", note="Registration of the party in REGISTRATION_PARTY_TYPE"),
        "suggested_tax_code": ErpField("TAX_RATE_CODE", "ZX_LINES"),
        "actual_tax_code": ErpField("TAX_RATE_CODE", "ZX_LINES"),
        "suggested_rate": ErpField("TAX_RATE", "ZX_LINES"),
        "actual_rate": ErpField("TAX_RATE", "ZX_LINES"),
        "actual_reverse_charge": ErpField("SELF_ASSESSED_FLAG", "ZX_LINES", note="Y = self-assessed (reverse charge)"),
        "scenario_id": ErpField("TRX_NUMBER", "ZX_LINES", note="Test transactions numbered with the scenario ID"),
    },
    context_fields=("TAX_REGIME_CODE", "TAX", "TAX_STATUS_CODE", "TAX_JURISDICTION_CODE", "TAX_AMT", "TAXABLE_AMT", "ENTITY_CODE",
                    "EVENT_CLASS_CODE", "TRX_ID", "TRX_LINE_ID", "TAX_LINE_NUMBER", "LEGAL_ENTITY_ID", "INTERNAL_ORGANIZATION_ID",
                    "REGISTRATION_PARTY_TYPE", "SHIP_FROM_LOCATION_ID", "SHIP_TO_LOCATION_ID"),
    no_standard_field={
        "supplier_country": _NO_COUNTRY_ORACLE, "customer_country": _NO_COUNTRY_ORACLE,
        "ship_from_country": "SHIP_FROM_LOCATION_ID points to HZ_LOCATIONS.COUNTRY. Generic column kept.",
        "ship_to_country": "SHIP_TO_LOCATION_ID points to HZ_LOCATIONS.COUNTRY. Generic column kept.",
        "b2b_b2c": _NO_B2B,
    },
)

OTHER_KEY = "other"  # "Other system / any file": columns matched by vat_mapper.automap
PRESETS: dict[str, Preset] = {p.key: p for p in (GENERIC, SAP_ECC, SAP_S4, ORACLE_11I, ORACLE_R12)}
PRESET_KEYS = list(PRESETS) + [OTHER_KEY]
PRESET_LABELS = {**{k: p.label for k, p in PRESETS.items()}, OTHER_KEY: "Other system / any file (smart auto-mapping)"}
PRESET_LABELS_PL = {**PRESET_LABELS, "generic": "Ogólny (dotychczasowy)", OTHER_KEY: "Inny system / dowolny plik (inteligentne mapowanie)"}
SAMPLE_SUFFIX = {"sap_ecc": "sap_ecc", "sap_s4": "sap_s4", "oracle_11i": "oracle_11i", "oracle_r12": "oracle_fusion",
                 OTHER_KEY: "dynamics_like"}


def get_preset(key: str) -> Preset:
    if key not in PRESETS:
        raise ValueError(f"Unknown ERP preset '{key}'. Use one of: {', '.join(PRESETS)}")
    return PRESETS[key]


def names_for(preset: str = "generic", mapping: dict[str, str] | None = None) -> dict[str, str]:
    """internal field -> column name to write. A confirmed mapping (own column names) wins over the preset."""
    names: dict[str, str] = {}
    if preset in PRESETS:
        names.update({k: f.code for k, f in PRESETS[preset].fields.items()})
    if mapping:
        names.update({k: v for k, v in mapping.items() if v})
    return names


def value_maps_for(preset: str) -> dict[str, dict]:
    if preset not in PRESETS:
        return {}
    return {k: f.value_map for k, f in PRESETS[preset].fields.items() if f.value_map}


# ---------------------------------------------------------------------------
# Header normalisation and description-row detection
# ---------------------------------------------------------------------------
def norm(text) -> str:
    """Comparable header: upper case, no diacritics, separators unified (TABLE.FIELD / TABLE-FIELD / spaces)."""
    s = fold(text if text is not None else "").strip().upper()
    s = re.sub(r"[\s./\\\-]+", "_", s)
    return s.strip("_")


def _known_headers() -> set[str]:
    known = {norm(k) for k in DESCRIPTIONS}
    for aliases in GENERIC_ALIASES.values():
        known |= {norm(a) for a in aliases}
    for p in PRESETS.values():
        for f in p.fields.values():
            known.add(norm(f.code))
            known |= {norm(a) for a in f.aliases}
        known |= {norm(c) for c in p.context_fields}
    return known


KNOWN_HEADERS = _known_headers()
def desc_key(text) -> str:
    """Comparable description text (spaces kept, so 'Supplier country' differs from 'supplier_country')."""
    return re.sub(r"\s+", " ", fold(text).strip().lower())


KNOWN_DESCRIPTIONS = {desc_key(v) for pair in DESCRIPTIONS.values() for v in pair}
_IDENT = re.compile(r"^[A-Za-z][A-Za-z0-9_.\-]*$")


def _cells(row) -> list[str]:
    return [str(c).strip() for c in (row or []) if c is not None and str(c).strip() and str(c).strip().lower() != "nan"]


def is_description_row(row, next_row=None, after_next=None) -> bool:
    """True when a row reads like plain-language descriptions above the real header row."""
    values = _cells(row)
    if len(values) < 2:
        return False
    described = sum(1 for v in values if desc_key(v) in KNOWN_DESCRIPTIONS and (" " in v or norm(v) not in KNOWN_HEADERS))
    if described >= max(2, len(values) * 0.5):
        return True
    nxt = _cells(next_row)
    if not nxt:
        return False
    known_here = sum(1 for v in values if norm(v) in KNOWN_HEADERS)
    known_next = sum(1 for v in nxt if norm(v) in KNOWN_HEADERS)
    phrases = sum(1 for v in values if " " in v)
    if known_next >= 2 and known_next > known_here and phrases >= len(values) * 0.5:
        return True
    # unknown system: phrases above identifier-style names above data that contains digits
    idents = sum(1 for v in nxt if _IDENT.match(v) and " " not in v)
    data = _cells(after_next)
    has_digits = sum(1 for v in data if any(ch.isdigit() for ch in v))
    return (phrases >= len(values) * 0.6 and idents >= len(nxt) * 0.8 and len(nxt) >= len(values) * 0.8
            and has_digits >= max(1, len(data) * 0.3) and known_here == 0)


def read_table(source, filename: str | None = None, sheet: str | int | None = None) -> tuple[pd.DataFrame, dict]:
    """Read CSV / Excel from any system as text, find the header row, skip title and description rows.

    Returns (frame, info). info: file, encoding, delimiter, sheets, sheet, title_rows, description_row.
    """
    raw, info = read_raw(source, filename, sheet)
    if raw.empty:
        raise FileProblem("The file is empty - no rows were found.")
    head = raw.head(8).astype(object).where(raw.head(8).notna(), None).values.tolist()
    start = 0
    # title lines such as "Export from ERP, 2026-11-30" (fewer than two filled cells)
    widest = max(len(_cells(r)) for r in head)
    while widest >= 2 and start < len(head) - 1 and len(_cells(head[start])) < 2:
        start += 1
    info["title_rows"] = start
    skipped = 0
    while skipped < 2 and start + 1 < len(head) and is_description_row(
        head[start], head[start + 1], head[start + 2] if start + 2 < len(head) else None
    ):
        start += 1
        skipped += 1
    info["description_row"] = skipped > 0
    header = []
    for i, h in enumerate(head[start]):
        text = str(h).strip() if h is not None and str(h).strip() and str(h).lower() != "nan" else ""
        header.append(text or f"column_{i + 1}")
    body = raw.iloc[start + 1:].reset_index(drop=True)
    body.columns = _dedupe(header)
    body = body.fillna("").astype(str)
    empty_unnamed = [c for c in body.columns if c.startswith("column_") and not body[c].str.strip().any()]
    body = body.drop(columns=empty_unnamed)
    body = body[body.apply(lambda col: col.str.strip() != "").any(axis=1)] if len(body.columns) else body
    info["rows"] = len(body)
    return body.reset_index(drop=True), info


def _dedupe(names: list[str]) -> list[str]:
    seen: dict[str, int] = {}
    out = []
    for n in names:
        if n in seen:
            seen[n] += 1
            out.append(f"{n}.{seen[n]}")
        else:
            seen[n] = 0
            out.append(n)
    return out


# ---------------------------------------------------------------------------
# Resolving columns: preset lookup, auto-detection, field check
# ---------------------------------------------------------------------------
FOUND = "found"
FOUND_ALIAS = "found via alias"
MAPPED = "mapped (auto / confirmed)"
MISSING_REQUIRED = "missing (required)"
MISSING_OPTIONAL = "missing (optional)"


def preset_candidates(preset: str, internal: str) -> list[tuple[str, str]]:
    """(header, status) candidates for one internal field under a preset, best first."""
    out: list[tuple[str, str]] = []
    p = PRESETS.get(preset)
    f = p.fields.get(internal) if p else None
    if f:
        out.append((f.code, FOUND))
        out += [(a, FOUND_ALIAS) for a in f.aliases]
        out.append((internal, FOUND_ALIAS))  # the generic name is always accepted
    else:
        out.append((internal, FOUND))
    out += [(a, FOUND_ALIAS) for a in GENERIC_ALIASES.get(internal, [])]
    return out


def resolve_columns(columns: list[str], preset: str, kind: str) -> dict[str, tuple[str, str]]:
    """internal -> (file column, status) for every expected field that is present under the preset."""
    by_norm: dict[str, str] = {}
    for c in columns:
        by_norm.setdefault(norm(c), c)
    required, optional = KINDS[kind]
    found: dict[str, tuple[str, str]] = {}
    used: set[str] = set()
    for internal in required + optional:
        for header, status in preset_candidates(preset if preset in PRESETS else "generic", internal):
            col = by_norm.get(norm(header))
            if col is not None and col not in used:
                found[internal] = (col, status)
                used.add(col)
                break
    return found


def detect_preset(columns: list[str], kind: str | None = None) -> str:
    """Best-matching system for a header row: a preset key, 'generic', or 'other' (unknown layout)."""
    headers = {norm(c) for c in columns}
    best, best_score = "generic", 0.0
    for key, p in PRESETS.items():
        if key == "generic":
            continue
        codes = {norm(f.code) for f in p.fields.values()} | {norm(a) for f in p.fields.values() for a in f.aliases}
        context = {norm(c) for c in p.context_fields}
        score = 0.0
        for h in headers:
            if h in codes:
                shared = sum(1 for k2, p2 in PRESETS.items()
                             if k2 not in ("generic", key) and h in {norm(f.code) for f in p2.fields.values()})
                score += 1.0 / (1 + shared)
            elif h in context:
                score += 0.25
        if score > best_score:
            best, best_score = key, score
    if best_score >= 1.5:
        return best
    kinds = [kind] if kind else list(KINDS)
    generic_hits = max(len(resolve_columns(columns, "generic", k)) for k in kinds)
    return "generic" if generic_hits >= 2 else OTHER_KEY


def field_check(columns: list[str], preset: str, kind: str, mapping: dict[str, str] | None = None,
                lang: str = "en", confidences: dict[str, float] | None = None) -> dict:
    """Field check report: one row per expected field + extra columns + detected system + ok flag.

    mapping (internal -> file column, e.g. a confirmed auto-mapping; "" = deliberately unmapped) overrides
    the preset lookup.
    """
    required, optional = KINDS[kind]
    resolved = resolve_columns(columns, preset, kind) if preset != OTHER_KEY else {}
    if mapping:
        for internal, col in mapping.items():
            if internal not in required + optional:
                continue
            if col and col in columns:
                expected = names_for(preset).get(internal, internal)
                status = FOUND if norm(col) == norm(expected) and preset != OTHER_KEY else (
                    resolved[internal][1] if internal in resolved and resolved[internal][0] == col else MAPPED)
                resolved[internal] = (col, status)
            else:
                resolved.pop(internal, None)
    p = PRESETS.get(preset)
    rows = []
    for internal in required + optional:
        if internal in resolved:
            col, status = resolved[internal]
        else:
            col, status = "", MISSING_REQUIRED if internal in required else MISSING_OPTIONAL
        code = names_for(preset).get(internal, internal) if p else (col or internal)
        note = ""
        if p and internal in p.no_standard_field:
            note = p.no_standard_field[internal]
        elif p and internal in p.fields:
            note = p.fields[internal].note
        if status == MISSING_REQUIRED:
            note = f"Needed because {WHY_NEEDED.get(internal, 'the analysis uses it')}. {note}".strip()
        row = {
            "description": describe(internal, lang),
            "field_code": code,
            "internal_field": internal,
            "required": internal in required,
            "status": status,
            "file_column": col,
            "note": note,
        }
        if confidences is not None:
            row["confidence"] = round(float(confidences.get(internal, 0.0)), 2) if col else None
        rows.append(row)
    used = {r["file_column"] for r in rows if r["file_column"]}
    context = {norm(c) for pp in PRESETS.values() for c in pp.context_fields}
    extras = [c for c in columns if c not in used and norm(c) not in context]
    context_cols = [c for c in columns if c not in used and norm(c) in context]
    missing = [r for r in rows if r["status"] == MISSING_REQUIRED]
    return {
        "rows": pd.DataFrame(rows),
        "extra_columns": extras,
        "context_columns": context_cols,
        "detected_preset": detect_preset(columns, kind),
        "ok": not missing,
        "missing": [f"{r['description']} ({r['field_code']})" for r in missing],
        "missing_why": {r["internal_field"]: r["note"] for r in missing},
        "mapping": {r["internal_field"]: r["file_column"] for r in rows if r["file_column"]},
    }


# Value vocabularies (vectorised dictionary lookups; EN / PL / DE and ERP codes).
_SALE = ["sale", "sales", "s", "ar", "d", "222", "sprzedaz", "sprzedaż", "verkauf", "ausgang", "ausgangsrechnung",
         "output", "customer", "revenue", "income", "sales invoice", "outgoing", "sell", "cust", "debtor", "custinvoice"]
_PURCHASE = ["purchase", "purchases", "p", "ap", "k", "200", "zakup", "zakupy", "einkauf", "eingang", "eingangsrechnung",
             "input", "vendor", "supplier", "purchase invoice", "incoming", "buy", "expense", "vend", "creditor", "vendinvoice"]
_GOODS = ["goods", "good", "g", "item", "items", "product", "products", "towar", "towary", "ware", "waren", "lieferung",
          "material", "inventory", "inventoryitem", "stock", "stocked"]
_SERVICES = ["services", "service", "usluga", "usługa", "uslugi", "usługi", "dienstleistung", "leistung", "sonstige leistung",
             "noninventory", "non-inventory", "non inventory", "noninvtpart", "serviceitem"]
_B2B = ["b2b", "business", "company", "b", "firma", "unternehmen", "corporate", "taxable person", "vat registered", "registered"]
_B2C = ["b2c", "consumer", "private", "c", "private person", "konsument", "osoba fizyczna", "privat", "privatperson",
        "individual", "non-taxable", "unregistered"]
VALUE_VOCAB = {
    "transaction_type": {**{v: "sale" for v in _SALE}, **{v: "purchase" for v in _PURCHASE}},
    "goods_or_services": {**{v: "goods" for v in _GOODS}, **{v: "services" for v in _SERVICES}},
    "b2b_b2c": {**{v: "B2B" for v in _B2B}, **{v: "B2C" for v in _B2C}},
}
COUNTRY_FIELDS = ["supplier_country", "customer_country", "ship_from_country", "ship_to_country"]


def normalize_values(frame: pd.DataFrame) -> pd.DataFrame:
    """Translate values to the internal vocabulary (vectorised): sale/purchase, goods/services, B2B/B2C,
    ISO dates, numbers with decimal comma. Unrecognised values are kept so that the user sees them."""
    out = frame.copy()
    for col, vocab in VALUE_VOCAB.items():
        if col in out.columns:
            s = out[col].astype("string").str.strip()
            out[col] = s.str.lower().map(vocab).fillna(s).astype(str)
    for col in COUNTRY_FIELDS:
        if col in out.columns:
            out[col] = out[col].astype("string").str.strip().str.upper().fillna("").astype(str)
    if "document_date" in out.columns:
        s = out["document_date"].astype("string")
        out["document_date"] = parse_date(s).fillna(s).fillna("").astype(str)
    for col in ("net_amount", "actual_rate", "line_no"):
        if col in out.columns:
            s = out[col].astype("string")
            num = parse_number(s)
            if col == "line_no":
                txt = num.round().astype("Int64").astype("string")
            else:
                txt = num.map(lambda v: repr(float(v)), na_action="ignore").astype("string")
            out[col] = txt.where(num.notna(), s).fillna("").astype(str)
    return out


def apply_mapping(frame: pd.DataFrame, mapping: dict[str, str], preset: str = "generic") -> pd.DataFrame:
    """Rename file columns to internal names, translate system values (D/K, 222/200, GOODS ...) and normalise."""
    rename = {col: internal for internal, col in mapping.items() if col and col in frame.columns}
    out = frame[list(rename)].rename(columns=rename).copy()
    if "is_example_data" not in out.columns:
        for c in frame.columns:
            if norm(c) == "IS_EXAMPLE_DATA":
                out["is_example_data"] = frame[c]
    for internal, vmap in value_maps_for(preset).items():
        if internal in out.columns:
            reverse = {str(v).upper(): k for k, v in vmap.items()}
            s = out[internal].astype("string").str.strip()
            out[internal] = s.str.upper().map(reverse).fillna(s).astype(str)
    return normalize_values(out)


def to_internal(frame: pd.DataFrame, preset: str = "auto", kind: str = "invoice",
                mapping: dict[str, str] | None = None) -> tuple[pd.DataFrame, dict]:
    """Map a raw frame to internal column names. Returns (frame, field-check report incl. 'preset')."""
    columns = list(frame.columns)
    if preset in (None, "auto"):
        preset = detect_preset(columns, kind)
    confidences = None
    if preset == OTHER_KEY and mapping is None:
        from vat_mapper.automap import propose_mapping

        proposals = propose_mapping(frame, kind)
        mapping = {p["internal_field"]: p["file_column"] for p in proposals}
        confidences = {p["internal_field"]: p["confidence"] for p in proposals}
    check = field_check(columns, preset, kind, mapping, confidences=confidences)
    check["preset"] = preset
    return apply_mapping(frame, check["mapping"], preset), check


def load_table(source, kind: str, preset: str = "auto", mapping: dict[str, str] | None = None,
               filename: str | None = None, sheet=None) -> tuple[pd.DataFrame, dict]:
    """read_table + to_internal in one call. Raises FileProblem with a readable message on missing fields."""
    frame, info = read_table(source, filename, sheet)
    out, check = to_internal(frame, preset, kind, mapping)
    check["file_info"] = info
    return out, check


# ---------------------------------------------------------------------------
# Export helpers
# ---------------------------------------------------------------------------
def to_external(frame: pd.DataFrame, preset: str = "generic", mapping: dict[str, str] | None = None) -> pd.DataFrame:
    """Rename internal columns to the target system's names and translate values (sale -> D ...)."""
    out = frame.copy()
    for internal, vmap in value_maps_for(preset).items():
        if internal in out.columns:
            s = out[internal].astype("string")
            out[internal] = s.str.strip().str.lower().map(vmap).fillna(s).astype(object)
    names = names_for(preset, mapping)
    return out.rename(columns={c: names[c] for c in out.columns if c in names})


def default_descriptions(preset: str, descriptions: bool | None) -> bool:
    """Description row default: on for system presets, off for the generic layout (backward compatible)."""
    return (preset != "generic") if descriptions is None else bool(descriptions)


DESC_FILL_COLOR = "DDEBF7"
HEADER_FILL_COLOR = "1F4E79"


def style_header(ws, internals: list[str], with_descriptions: bool, lang: str = "en") -> int:
    """Dark-blue header row; with_descriptions puts a light-blue row of readable descriptions above it.
    Returns the header row number (1, or 2 with descriptions)."""
    from openpyxl.styles import Alignment, Font, PatternFill

    header_row = 2 if with_descriptions else 1
    for col, internal in enumerate(internals, start=1):
        h = ws.cell(header_row, col)
        h.fill = PatternFill("solid", fgColor=HEADER_FILL_COLOR)
        h.font = Font(color="FFFFFF", bold=True)
        h.alignment = Alignment(horizontal="center", vertical="center")
        if with_descriptions:
            d = ws.cell(1, col, describe(internal, lang))
            d.fill = PatternFill("solid", fgColor=DESC_FILL_COLOR)
            d.font = Font(italic=True, color=HEADER_FILL_COLOR)
            d.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    if with_descriptions:
        ws.row_dimensions[1].height = 30
    ws.freeze_panes = f"A{header_row + 1}"
    return header_row


def autofit(ws, max_width: int = 50) -> None:
    for column in ws.columns:
        width = max(len(str(c.value or "")) for c in column[:500])
        ws.column_dimensions[column[0].column_letter].width = min(max(10, width + 2), max_width)


def frame_to_sheet(writer, frame: pd.DataFrame, sheet_name: str, preset: str = "generic", *,
                   descriptions: bool = False, mapping: dict[str, str] | None = None, lang: str = "en") -> int:
    """Write an internal frame to a sheet in the target names (description row above if asked). Returns header row."""
    internals = list(frame.columns)
    to_external(frame, preset, mapping).to_excel(writer, sheet_name=sheet_name, index=False,
                                                 startrow=1 if descriptions else 0)
    ws = writer.book[sheet_name]
    autofit(ws)
    return style_header(ws, internals, descriptions, lang)


def frame_to_csv(frame: pd.DataFrame, preset: str = "generic", *, descriptions: bool = False,
                 mapping: dict[str, str] | None = None, lang: str = "en") -> bytes:
    """CSV in the target names. Technical header only by default (what test harnesses expect);
    descriptions=True adds a first row of readable descriptions (imports detect and skip it)."""
    ext = to_external(frame, preset, mapping)
    buf = io.StringIO()
    if descriptions:
        pd.DataFrame([[describe(c, lang) for c in frame.columns]]).to_csv(buf, index=False, header=False)
    ext.to_csv(buf, index=False)
    return buf.getvalue().encode("utf-8-sig")


def input_template_excel(kind: str, preset: str = "generic", mapping: dict[str, str] | None = None,
                         rows: pd.DataFrame | None = None, lang: str = "en", system_label: str = "") -> bytes:
    """Input template (empty or pre-filled) in the system's / user's column names, descriptions above."""
    required, optional = KINDS[kind]
    frame = rows if rows is not None else pd.DataFrame(columns=required + optional)
    names = names_for(preset, mapping)
    p = PRESETS.get(preset)
    guide = pd.DataFrame([
        {
            "field_code": names.get(i, i),
            "description": describe(i, lang),
            "internal_field": i,
            "required": "yes" if i in required else "no",
            "source_table": p.fields[i].source if p and i in p.fields else "",
            "note": (p.no_standard_field.get(i) or (p.fields[i].note if i in p.fields else "")) if p else "",
        }
        for i in required + optional
    ])
    buffer = io.BytesIO()
    with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
        frame_to_sheet(writer, frame, "Template", preset, descriptions=True, mapping=mapping, lang=lang)
        guide.to_excel(writer, sheet_name="Field guide", index=False)
        ws = writer.book["Field guide"]
        style_header(ws, list(guide.columns), False)
        for col, width in zip("ABCDEF", (26, 32, 22, 10, 30, 90)):
            ws.column_dimensions[col].width = width
        about = pd.DataFrame({"item": ["System", "Layout", "Note"], "value": [
            system_label or PRESET_LABELS.get(preset, preset),
            "Row 1 = readable description, row 2 = field name, data from row 3 (the importer skips row 1).",
            "Portfolio demo - fictional / example data only. Not tax advice.",
        ]})
        about.to_excel(writer, sheet_name="About", index=False)
        autofit(writer.book["About"], 110)
    return buffer.getvalue()


def field_check_excel(check: dict, system_label: str = "") -> bytes:
    """Field check report as Excel (Field check, Extra columns, About)."""
    from openpyxl.styles import PatternFill

    rows = check["rows"]
    extra = list(check.get("extra_columns", []))
    ctx = list(check.get("context_columns", []))
    extras = pd.DataFrame({"column": extra + ctx, "kind": ["not recognised"] * len(extra) + ["known context field (not used)"] * len(ctx)})
    detected = check.get("detected_preset", "")
    about = pd.DataFrame({"item": ["System", "Detected system", "Result"], "value": [
        system_label, PRESET_LABELS.get(detected, detected),
        "OK - ready for analysis" if check["ok"] else "Missing required fields: " + "; ".join(check["missing"]),
    ]})
    buffer = io.BytesIO()
    with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
        rows.to_excel(writer, sheet_name="Field check", index=False)
        extras.to_excel(writer, sheet_name="Extra columns", index=False)
        about.to_excel(writer, sheet_name="About", index=False)
        for ws in writer.book.worksheets:
            style_header(ws, [c.value for c in ws[1]], False)
            autofit(ws, 80)
        ws = writer.book["Field check"]
        status_col = list(rows.columns).index("status")
        fills = {FOUND: "C6EFCE", FOUND_ALIAS: "E2EFDA", MAPPED: "E2EFDA", MISSING_REQUIRED: "FFC7CE", MISSING_OPTIONAL: "FFEB9C"}
        for row in ws.iter_rows(min_row=2):
            colour = fills.get(row[status_col].value)
            if colour:
                row[status_col].fill = PatternFill("solid", fgColor=colour)
    return buffer.getvalue()


def mapping_table(extra: tuple[str, ...] = ("suggested_tax_code", "suggested_rate"), lang: str = "en") -> pd.DataFrame:
    """Field mapping table: one row per internal field, one column per preset (README and UI)."""
    internals: list[str] = []
    for required, optional in KINDS.values():
        for i in required + optional:
            if i not in internals and i != "is_example_data":
                internals.append(i)
    internals += [e for e in extra if e not in internals]
    rows = []
    for i in internals:
        row = {"description": describe(i, lang), "generic": i}
        for key, p in PRESETS.items():
            if key != "generic":
                row[key] = p.fields[i].code if i in p.fields else f"({i})"
        rows.append(row)
    return pd.DataFrame(rows)
