"""ERP field presets, field check and auto-mapping for Intrastat extracts.

Uses the same system keys as vat_mapper.erp_presets (generic, sap_ecc, sap_s4, oracle_11i, oracle_r12, other)
so the app can offer one system selector. Field names are a documented, simplified subset:

* SAP ECC / S/4HANA - SD billing (VBRK/VBRP), MM purchasing (EKKO/EKPO, MSEG) and foreign-trade data
  (EIKP/EIPO, material master MARC/MARA): STAWN commodity code, HERKL country of origin, HERKR region,
  EXART business transaction type, EXPVZ mode of transport at the border, INCO1 Incoterms, NTGEW net weight.
  S/4HANA International Trade keeps the commodity code in the product classification; STAWN is accepted.
* Oracle EBS 11i / R12 - Inventory Movement Statistics (MTL_MOVEMENT_STATISTICS): MOVEMENT_TYPE, COMMODITY_CODE,
  TRANSACTION_NATURE, DELIVERY_TERMS, TRANSPORT_MODE, ORIGIN_TERRITORY_CODE, TOTAL_WEIGHT, ALTERNATE_QUANTITY ...
  Oracle Fusion Cloud has its own Intrastat reporting data; the EBS column names are accepted for it.
* Other system - header synonyms (EN/PL/DE) + profiling of the values (no API key needed).
"""

from __future__ import annotations

import difflib
import io
import re

import pandas as pd

from vat_mapper.erp_presets import (
    DESC_FILL_COLOR, FOUND, FOUND_ALIAS, HEADER_FILL_COLOR, MAPPED, MISSING_OPTIONAL, MISSING_REQUIRED, OTHER_KEY,
    ErpField, norm,
)
from vat_mapper.intrastat.reference import EU27, VALID_PARTNERS
from vat_mapper.intrastat.schema import ALIASES, FIELDS, REQUIRED_FIELDS, missing_required

DESCRIPTIONS_PL: dict[str, str] = {
    "document_id": "Numer dokumentu (faktura / przyjęcie / dostawa)", "line_no": "Pozycja dokumentu",
    "flow": "Kierunek: przywóz lub wywóz", "document_date": "Data dokumentu / ruchu towaru",
    "reporting_country": "Kraj raportujący (kraj jednostki / rejestracji VAT)",
    "partner_country": "Kraj partnera (wywóz: przeznaczenia, przywóz: wysyłki)",
    "partner_vat_id": "NIP UE partnera (z prefiksem) - obowiązkowy w wywozie", "cn8": "Kod CN (8 cyfr)",
    "description": "Opis towaru", "net_mass_kg": "Masa netto (kg)",
    "supplementary_qty": "Ilość w jednostce uzupełniającej (szt., l, pa ...)",
    "invoice_value": "Wartość fakturowa (waluta dokumentu)", "statistical_value": "Wartość statystyczna (waluta krajowa)",
    "currency": "Waluta dokumentu", "fx_rate": "Kurs do waluty krajowej", "value_national": "Wartość w walucie krajowej",
    "nature_of_transaction": "Rodzaj transakcji (2 cyfry)", "delivery_terms": "Warunki dostawy (Incoterms 2020)",
    "mode_of_transport": "Rodzaj transportu na granicy (1-9)", "country_of_origin": "Kraj pochodzenia",
    "region": "Region (województwo / Bundesland)", "material_id": "Numer materiału (kartoteka materiałowa)",
    "partner_id": "Numer klienta / dostawcy", "process": "Proces źródłowy: OTC, STP, STO, RET, REP",
    "same_legal_entity": "Przesunięcie w ramach tej samej spółki (T/N)", "ship_from_country": "Kraj początku transportu",
    "ship_to_country": "Kraj końca transportu", "vat_tax_code": "Kod podatkowy VAT (np. MWSKZ)",
    "esl_flag": "Wykazane w informacji podsumowującej VIES (T/N)", "triangulation": "Transakcja trójstronna / łańcuchowa (T/N)",
    "is_example_data": "Znacznik danych przykładowych",
}

WHY_NEEDED = {
    "document_id": "it identifies the document behind each finding",
    "flow": "arrivals and dispatches are separate declarations with different rules",
    "reporting_country": "thresholds, currency and national fields depend on it",
    "partner_country": "it is part of the aggregation key and checked against EU-27 / XI",
    "cn8": "the commodity code is the core of the declaration",
    "invoice_value": "values are summed per declaration line and reconciled with ESL / VAT return",
}

_SAP_COMMON = {
    "document_id": ErpField("VBELN", "VBRK/VBRP billing document (sales) / RBKP-BELNR MIRO invoice document (purchasing)",
                            aliases=("RE_BELNR", "RBKP-BELNR"), note="Internal document number - not the printed invoice number (XBLNR)"),
    "invoice_number": ErpField("XBLNR", "VBRK / BKPF / RBKP (reference = external or legal invoice number)", aliases=("ODN", "LEGAL_NUMBER"),
                               note="Printed / legal invoice number; some countries use the official document number (ODN)"),
    "fi_document": ErpField("BELNR", "BKPF (accounting document)", aliases=("BKPF-BELNR",)),
    "company_code": ErpField("BUKRS", "BKPF / T001 (company code)"),
    "fiscal_year": ErpField("GJAHR", "BKPF (fiscal year)"),
    "delivery_id": ErpField("VBELN_VL", "LIKP/LIPS-VBELN (outbound / inbound delivery)", aliases=("LIKP-VBELN",),
                            note="Intrastat is often driven by the delivery / goods movement"),
    "delivery_item": ErpField("POSNR_VL", "LIPS-POSNR (delivery item)", aliases=("LIPS-POSNR",)),
    "material_document": ErpField("MBLNR", "MKPF/MSEG (material document / goods movement)", aliases=("MKPF-MBLNR",)),
    "document_type": ErpField("FKART", "VBRK billing type / MSEG-BWART movement type", aliases=("BWART", "VBTYP", "BSART"),
                              note="F2 invoice, RE returns, 101 goods receipt, 641/643 stock transfer, 122 return to vendor"),
    "quantity": ErpField("FKIMG", "VBRP (billed quantity) / LIPS-LFIMG / MSEG-MENGE", aliases=("LFIMG", "MENGE")),
    "quantity_uom": ErpField("VRKME", "VBRP (sales unit) / MSEG-ERFME", aliases=("ERFME",)),
    "base_uom": ErpField("MEINS", "MARA (base unit of measure)", aliases=("MARA-MEINS",)),
    "uom_numerator": ErpField("UMREZ", "MARM (numerator for conversion to base unit, per MEINH)"),
    "uom_denominator": ErpField("UMREN", "MARM (denominator for conversion to base unit)"),
    "net_weight_per_unit": ErpField("MARA-NTGEW", "MARA (net weight per base unit)", aliases=("NTGEW_MARA",)),
    "gross_weight_per_unit": ErpField("BRGEW", "MARA (gross weight per base unit)", aliases=("MARA-BRGEW",)),
    "weight_unit": ErpField("GEWEI", "MARA / VBRP (weight unit)"),
    "delivery_net_weight": ErpField("LIKP-NTGEW", "LIKP (delivery net weight, header)", aliases=("NTGEW_LIKP",)),
    "line_no": ErpField("POSNR", "VBRP", aliases=("EBELP", "ZEILE", "BUZEI")),
    "document_date": ErpField("FKDAT", "VBRK", aliases=("BUDAT", "BLDAT"), note="Billing date; BUDAT for goods receipts"),
    "reporting_country": ErpField("T001-LAND1", "T001 (company code country)", aliases=("LAND1_T001",)),
    "partner_country": ErpField("LAND1", "VBRK / LFA1 (country of destination / dispatch)", aliases=("LAND1_WE", "EGBLD")),
    "partner_vat_id": ErpField("STCEG", "VBRK / KNA1 / LFA1"),
    "cn8": ErpField("STAWN", "MARC / EIPO (commodity code)", aliases=("COMMODITY_CODE",)),
    "description": ErpField("ARKTX", "VBRP", aliases=("MAKTX", "TXZ01")),
    "net_mass_kg": ErpField("NTGEW", "VBRP / MARA (net weight)", note="Unit GEWEI must be KG; convert G/TO"),
    "supplementary_qty": ErpField("EIPO-MENGE", "EIPO (quantity in the supplementary unit)", aliases=("SUPP_QTY",), note="Must be in the CN supplementary unit"),
    "invoice_value": ErpField("NETWR", "VBRP / EKPO", aliases=("WRBTR",)),
    "statistical_value": ErpField("STAWE", "EIPO (statistical value)"),
    "currency": ErpField("WAERK", "VBRK", aliases=("WAERS",)),
    "fx_rate": ErpField("KURRF", "VBRK (exchange rate for FI postings)", aliases=("KURSF",)),
    "nature_of_transaction": ErpField("EXART", "EIPO (business transaction type)"),
    "delivery_terms": ErpField("INCO1", "VBRK / EKKO"),
    "mode_of_transport": ErpField("EXPVZ", "EIKP (mode of transport at the border)"),
    "country_of_origin": ErpField("HERKL", "MARC / EIPO"),
    "region": ErpField("HERKR", "EIPO / MARC (region of origin)"),
    "material_id": ErpField("MATNR", "VBRP / EKPO / MARA"),
    "partner_id": ErpField("KUNAG", "VBRK (sold-to)", aliases=("KUNNR", "LIFNR")),
    "ship_from_country": ErpField("EGLLD", "BSEG (supplying country)"),
    "ship_to_country": ErpField("EGBLD", "BSEG (destination country)"),
    "vat_tax_code": ErpField("MWSKZ", "VBRP / BSEG"),
}
_SAP_NO_FIELD = {
    "flow": "No single field: derived from the document type (FKART / BWART) or ship-from / ship-to when not given. Generic column kept.",
    "process": "Derived from the document type (VBTYP / BSART / movement type). Generic column kept.",
    "same_legal_entity": "Derived from company codes of supplying and receiving plant. Generic column kept.",
    "esl_flag": "Property of the tax code (EU code in FTXP). Generic column kept.",
    "triangulation": "Triangular deal indicator lives in the billing document (XEGDR). Generic column kept.",
}
_ORACLE = {
    "document_id": ErpField("CUSTOMER_TRX_ID", "RA_CUSTOMER_TRX_ALL (AR) / AP_INVOICES_ALL.INVOICE_ID (AP)",
                            aliases=("INVOICE_ID", "DOCUMENT_REFERENCE"), note="Internal id - not the printed invoice number"),
    "invoice_number": ErpField("TRX_NUMBER", "RA_CUSTOMER_TRX_ALL (AR) / AP_INVOICES_ALL.INVOICE_NUM (AP)", aliases=("INVOICE_NUM",)),
    "fi_document": ErpField("DOC_SEQUENCE_VALUE", "GL / XLA voucher (document sequence)", aliases=("VOUCHER_NUM",)),
    "company_code": ErpField("LEGAL_ENTITY_ID", "XLE legal entity", aliases=("ORG_ID",)),
    "delivery_id": ErpField("SHIPMENT_REFERENCE", "MTL_MOVEMENT_STATISTICS / WSH_NEW_DELIVERIES", aliases=("DELIVERY_NAME",)),
    "delivery_item": ErpField("SHIPMENT_LINE_REFERENCE", "MTL_MOVEMENT_STATISTICS"),
    "material_document": ErpField("MOVEMENT_ID", "MTL_MOVEMENT_STATISTICS (movement id)", aliases=("TRANSACTION_ID",)),
    "document_type": ErpField("DOCUMENT_SOURCE_TYPE", "MTL_MOVEMENT_STATISTICS", note="SO, PO, RMA, RTV, IO (internal order)"),
    "quantity": ErpField("TRANSACTION_QUANTITY", "MTL_MOVEMENT_STATISTICS"),
    "quantity_uom": ErpField("TRANSACTION_UOM_CODE", "MTL_MOVEMENT_STATISTICS"),
    "base_uom": ErpField("PRIMARY_UOM_CODE", "MTL_SYSTEM_ITEMS_B"),
    "uom_numerator": ErpField("CONVERSION_RATE", "MTL_UOM_CONVERSIONS"),
    "net_weight_per_unit": ErpField("UNIT_WEIGHT", "MTL_SYSTEM_ITEMS_B"),
    "weight_unit": ErpField("WEIGHT_UOM_CODE", "MTL_SYSTEM_ITEMS_B"),
    "delivery_net_weight": ErpField("NET_WEIGHT", "WSH_NEW_DELIVERIES"),
    "line_no": ErpField("CUSTOMER_TRX_LINE_ID", "RA_CUSTOMER_TRX_LINES_ALL / AP_INVOICE_LINES_ALL", aliases=("LINE_NUMBER", "DOCUMENT_LINE_REFERENCE")),
    "flow": ErpField("MOVEMENT_TYPE", "MTL_MOVEMENT_STATISTICS", note="A = arrival, D = dispatch (adjustments AA/DA not modelled)"),
    "document_date": ErpField("TRANSACTION_DATE", "MTL_MOVEMENT_STATISTICS"),
    "reporting_country": ErpField("ENTITY_COUNTRY", "legal entity address (HR_LOCATIONS / XLE)", note="Not a column of the table itself"),
    "partner_country": ErpField("DESTINATION_TERRITORY_CODE", "MTL_MOVEMENT_STATISTICS", aliases=("DISPATCH_TERRITORY_CODE",),
                                note="Dispatch: destination territory; arrival: dispatch territory"),
    "partner_vat_id": ErpField("CUSTOMER_VAT_NUMBER", "MTL_MOVEMENT_STATISTICS", aliases=("TAX_REGISTRATION_NUMBER",)),
    "cn8": ErpField("COMMODITY_CODE", "MTL_MOVEMENT_STATISTICS"),
    "description": ErpField("ITEM_DESCRIPTION", "MTL_MOVEMENT_STATISTICS", aliases=("COMMODITY_DESCRIPTION",)),
    "net_mass_kg": ErpField("TOTAL_WEIGHT", "MTL_MOVEMENT_STATISTICS", note="WEIGHT_UOM_CODE must be KG"),
    "supplementary_qty": ErpField("ALTERNATE_QUANTITY", "MTL_MOVEMENT_STATISTICS"),
    "invoice_value": ErpField("DOCUMENT_LINE_EXT_VALUE", "MTL_MOVEMENT_STATISTICS", aliases=("INVOICE_LINE_EXT_VALUE",)),
    "statistical_value": ErpField("STAT_EXT_VALUE", "MTL_MOVEMENT_STATISTICS", aliases=("STATISTICAL_VALUE",)),
    "currency": ErpField("CURRENCY_CODE", "MTL_MOVEMENT_STATISTICS"),
    "fx_rate": ErpField("CURRENCY_CONVERSION_RATE", "MTL_MOVEMENT_STATISTICS"),
    "nature_of_transaction": ErpField("TRANSACTION_NATURE", "MTL_MOVEMENT_STATISTICS"),
    "delivery_terms": ErpField("DELIVERY_TERMS", "MTL_MOVEMENT_STATISTICS"),
    "mode_of_transport": ErpField("TRANSPORT_MODE", "MTL_MOVEMENT_STATISTICS"),
    "country_of_origin": ErpField("ORIGIN_TERRITORY_CODE", "MTL_MOVEMENT_STATISTICS"),
    "region": ErpField("AREA", "MTL_MOVEMENT_STATISTICS"),
    "material_id": ErpField("INVENTORY_ITEM_ID", "MTL_MOVEMENT_STATISTICS", aliases=("ITEM_NUMBER", "SEGMENT1")),
    "partner_id": ErpField("SHIP_TO_CUSTOMER_ID", "MTL_MOVEMENT_STATISTICS", aliases=("VENDOR_ID", "BILL_TO_CUSTOMER_ID")),
    "triangulation": ErpField("TRIANGULATION_COUNTRY_CODE", "MTL_MOVEMENT_STATISTICS", note="Filled = triangular movement"),
}
_ORACLE_NO_FIELD = {
    "process": "Derived from DOCUMENT_SOURCE_TYPE (SO, PO, RMA, IO). Generic column kept.",
    "fiscal_year": "Oracle uses accounting periods; generic column kept.",
    "uom_denominator": "MTL_UOM_CONVERSIONS holds one rate; generic column kept (1).",
    "gross_weight_per_unit": "No standard gross weight per unit on the item in this subset; generic column kept.",
    "same_legal_entity": "Derived from the inventory organisations of an internal order. Generic column kept.",
    "vat_tax_code": "Tax code lives on the AR/AP invoice (ZX_LINES.TAX_RATE_CODE). Generic column kept.",
    "esl_flag": "Not in movement statistics; taken from the tax reporting setup. Generic column kept.",
}

INTRASTAT_PRESETS: dict[str, dict[str, ErpField]] = {
    "generic": {},
    "sap_ecc": dict(_SAP_COMMON),
    "sap_s4": {**_SAP_COMMON, "cn8": ErpField("STAWN", "Product classification (International Trade) / MARC",
                                             aliases=("COMMODITY_CODE", "TRDCLASSFCTNNMBR"),
                                             note="S/4HANA International Trade: commodity code from 'Classify Products - Commodity Codes'")},
    "oracle_11i": dict(_ORACLE),
    "oracle_r12": dict(_ORACLE),
}
NO_STANDARD_FIELD = {"sap_ecc": _SAP_NO_FIELD, "sap_s4": _SAP_NO_FIELD, "oracle_11i": _ORACLE_NO_FIELD, "oracle_r12": _ORACLE_NO_FIELD}
MIN_CONFIDENCE = 0.35


DESCRIPTIONS_PL.update({
    "flow": "Kierunek: przywóz lub wywóz (opcjonalny, gdy da się go ustalić z typu dokumentu, procesu lub krajów nadania / przeznaczenia)",
    "document_type": "Typ dokumentu / transakcji (faktura, dostawa, przyjęcie, faktura zakupu, przesunięcie, zwrot; SAP FKART / BWART, Oracle typ źródła)",
    "document_id": "Numer dokumentu źródłowego (SAP VBRK-VBELN / RBKP-BELNR; Oracle CUSTOMER_TRX_ID / INVOICE_ID) – niekoniecznie numer faktury",
    "invoice_number": "Zewnętrzny / prawny numer faktury (SAP XBLNR lub numer prawny np. ODN; Oracle TRX_NUMBER / INVOICE_NUM)",
    "fi_document": "Numer dokumentu księgowego (SAP BKPF-BELNR; Oracle dowód GL/XLA)",
    "company_code": "Jednostka gospodarcza / podmiot prawny (SAP BUKRS)",
    "fiscal_year": "Rok obrotowy dokumentu księgowego (SAP GJAHR)",
    "delivery_id": "Numer dostawy / wysyłki (SAP LIKP-VBELN; Oracle numer wysyłki)",
    "delivery_item": "Pozycja dostawy (SAP LIPS-POSNR; Oracle pozycja wysyłki)",
    "material_document": "Dokument materiałowy / ruch towaru (SAP MKPF-MBLNR; Oracle id ruchu)",
    "net_mass_kg": "Masa netto w kg (wykazana / z ekstraktu)",
    "quantity": "Ilość w jednostce sprzedaży / zamówienia (SAP FKIMG / LFIMG / MENGE; Oracle TRANSACTION_QUANTITY)",
    "quantity_uom": "Jednostka ilości (SAP VRKME / ERFME; Oracle TRANSACTION_UOM_CODE), np. PC, BOX, CAR, PAL",
    "base_uom": "Bazowa jednostka miary (SAP MARA-MEINS; Oracle PRIMARY_UOM_CODE)",
    "uom_numerator": "Liczba jednostek bazowych na jednostkę alternatywną – licznik (SAP MARM-UMREZ; Oracle MTL_UOM_CONVERSIONS)",
    "uom_denominator": "Mianownik przeliczenia (SAP MARM-UMREN; 1, jeśli puste)",
    "net_weight_per_unit": "Masa netto na jednostkę bazową (SAP MARA-NTGEW; Oracle UNIT_WEIGHT)",
    "gross_weight_per_unit": "Masa brutto na jednostkę bazową (SAP MARA-BRGEW)",
    "weight_unit": "Jednostka wagi (SAP GEWEI; Oracle WEIGHT_UOM_CODE): G, KG, LB, TO ...",
    "delivery_net_weight": "Masa netto dostawy z nagłówka (SAP LIKP-NTGEW; Oracle masa netto wysyłki), w jednostce wagi",
})


def describe(internal: str, lang: str = "en") -> str:
    if lang == "pl" and internal in DESCRIPTIONS_PL:
        return DESCRIPTIONS_PL[internal]
    return FIELDS.get(internal, (internal.replace("_", " ").capitalize(), ""))[0]


def names_for(preset: str, mapping: dict[str, str] | None = None) -> dict[str, str]:
    names = {k: k for k in FIELDS}
    names.update({k: f.code for k, f in INTRASTAT_PRESETS.get(preset, {}).items()})
    if mapping:
        names.update({k: v for k, v in mapping.items() if v})
    return names


def _candidates(preset: str, internal: str) -> list[tuple[str, str]]:
    out = []
    f = INTRASTAT_PRESETS.get(preset, {}).get(internal)
    if f:
        out.append((f.code, FOUND))
        out += [(a, FOUND_ALIAS) for a in f.aliases]
        out.append((internal, FOUND_ALIAS))
    else:
        out.append((internal, FOUND))
    out += [(a, FOUND_ALIAS) for a in ALIASES.get(internal, [])]
    return out


def resolve(columns: list[str], preset: str) -> dict[str, tuple[str, str]]:
    """internal field -> (file column, status) for a preset (header matching only)."""
    lookup = {norm(c): c for c in columns}
    out = {}
    for internal in FIELDS:
        for header, status in _candidates(preset, internal):
            col = lookup.get(norm(header))
            if col is not None and col not in {v[0] for v in out.values()}:
                out[internal] = (col, status)
                break
    return out


def detect_preset(columns: list[str]) -> str:
    scores = {}
    norms = {norm(c) for c in columns}
    for key, fields in INTRASTAT_PRESETS.items():
        if key == "generic":
            scores[key] = sum(norm(k) in norms for k in FIELDS)
        else:
            scores[key] = sum(norm(f.code) in norms for f in fields.values())
    best = max(scores, key=lambda k: (scores[k], k == "generic"))
    return best if scores[best] >= 3 else "generic"


def field_check(columns: list[str], preset: str, mapping: dict[str, str] | None = None, lang: str = "en",
                confidences: dict[str, float] | None = None) -> dict:
    """Same shape as vat_mapper.erp_presets.field_check: rows, ok, mapping, missing_why, extra columns."""
    found = {} if preset == OTHER_KEY else resolve(columns, preset)
    if mapping:
        for internal, col in mapping.items():
            if col and col in columns:
                found[internal] = (col, MAPPED)
            elif internal in found and mapping.get(internal) == "":
                found.pop(internal)
    rows = []
    for internal in FIELDS:
        if internal == "is_example_data":
            continue
        required = internal in missing_required(set(found) - {internal}) if internal in REQUIRED_FIELDS else False
        f = INTRASTAT_PRESETS.get(preset, {}).get(internal)
        col, status = found.get(internal, ("", MISSING_REQUIRED if required else MISSING_OPTIONAL))
        note = (f.note if f else "") or NO_STANDARD_FIELD.get(preset, {}).get(internal, "")
        if not col and required:
            note = (note + " " if note else "") + "Needed because " + WHY_NEEDED.get(internal, "the checks use it") + "."
        row = {"description": describe(internal, lang), "field_code": f.code if f else internal, "internal_field": internal,
               "required": required, "status": status, "file_column": col, "note": note}
        if confidences is not None:
            row["confidence"] = confidences.get(internal, 0.0) if col else None
        rows.append(row)
    frame = pd.DataFrame(rows)
    used = {r["file_column"] for r in rows if r["file_column"]}
    missing = [r for r in rows if r["status"] == MISSING_REQUIRED]
    return {
        "rows": frame, "ok": not missing, "detected_preset": detect_preset(columns),
        "missing_why": {r["internal_field"]: r["note"] for r in missing},
        "mapping": {r["internal_field"]: r["file_column"] for r in rows if r["file_column"]},
        "extra_columns": [c for c in columns if c not in used], "context_columns": [],
    }


def apply_mapping(frame: pd.DataFrame, mapping: dict[str, str]) -> pd.DataFrame:
    """Rename mapped file columns to internal names (unmapped columns are dropped)."""
    cols = {v: k for k, v in mapping.items() if v and v in frame.columns}
    return frame[list(cols)].rename(columns=cols)


# ---------------------------------------------------------------------------
# Smart auto-mapping for any file (no API key)
# ---------------------------------------------------------------------------
def _words(header: str) -> list[str]:
    text = re.sub(r"([a-z])([A-Z])", r"\1 \2", str(header))
    return [w for w in re.split(r"[^0-9A-Za-ząćęłńóśźżäöüß]+", text.lower()) if w]


def _name_score(header: str, internal: str) -> tuple[float, str]:
    h = norm(header)
    if h == norm(internal):
        return 1.0, f"header is the app's own field name '{internal}'"
    for fields in INTRASTAT_PRESETS.values():
        f = fields.get(internal)
        if f and h in {norm(f.code)} | {norm(a) for a in f.aliases}:
            return 0.95, f"header '{header}' is the ERP field {f.code}"
    best, why = 0.0, ""
    hw = _words(header)
    for alias in ALIASES.get(internal, []) + [FIELDS[internal][0]]:
        a = norm(alias)
        if h == a:
            return 0.9, f"header '{header}' = synonym '{alias}'"
        aw = _words(alias)
        if len(aw) >= 2 and set(aw) <= set(hw):
            score = 0.75
        elif len(a) >= 6 and len(h) >= 6:
            score = 0.7 * difflib.SequenceMatcher(None, h, a).ratio()
            score = score if score >= 0.6 else 0.0
        else:
            score = 0.0
        if score > best:
            best, why = score, f"header '{header}' resembles '{alias}'"
    return best, why


def _profile(values: pd.Series) -> dict[str, float]:
    s = values.astype("string").str.strip()
    s = s[s.notna() & (s != "")].head(2000)
    if s.empty:
        return {}
    up = s.str.upper()
    num = pd.to_numeric(s.str.replace(" ", "").str.replace(",", "."), errors="coerce")
    return {
        "country": float(up.isin(VALID_PARTNERS | {"GB", "CN", "US", "TR", "VN", "BD", "IN", "JP", "CH"}).mean()),
        "vat": float(up.str.replace(r"[\s.\-]", "", regex=True).str.fullmatch(r"(?:[A-Z]{2})[0-9A-Z+*]{8,12}").fillna(False).mean()),
        "cn8": float(s.str.replace(r"[\s.]", "", regex=True).str.fullmatch(r"\d{7,8}").fillna(False).mean()),
        "not": float(s.str.fullmatch(r"[1-9][0-9]").fillna(False).mean()),
        "mot": float(s.str.fullmatch(r"[1-9]").fillna(False).mean()),
        "flow": float(up.isin({"A", "D", "ARRIVAL", "DISPATCH", "E", "V", "P", "W", "1", "2"}).mean()),
        "inco": float(up.isin({"EXW", "FCA", "CPT", "CIP", "DAP", "DPU", "DDP", "FAS", "FOB", "CFR", "CIF", "XXX", "DDU", "DAT"}).mean()),
        "currency": float(up.isin({"EUR", "PLN", "CZK", "HUF", "SEK", "DKK", "RON", "BGN", "USD", "GBP", "CHF"}).mean()),
        "date": float(pd.to_datetime(s, errors="coerce", format="mixed").notna().mean()) if s.str.len().median() >= 8 else 0.0,
        "numeric": float(num.notna().mean()),
        "text": float(((s.str.len() >= 8) & s.str.contains(" ")).mean()),
        "flag": float(up.isin({"Y", "N", "YES", "NO", "T", "TAK", "NIE", "X", "TRUE", "FALSE"}).mean()),
    }


_PROFILE_FIELD = {
    "partner_country": "country", "reporting_country": "country", "country_of_origin": "country",
    "ship_from_country": "country", "ship_to_country": "country", "partner_vat_id": "vat", "cn8": "cn8",
    "nature_of_transaction": "not", "mode_of_transport": "mot", "flow": "flow", "delivery_terms": "inco",
    "currency": "currency", "document_date": "date", "net_mass_kg": "numeric", "supplementary_qty": "numeric",
    "invoice_value": "numeric", "description": "text", "esl_flag": "flag", "triangulation": "flag", "same_legal_entity": "flag",
}


def propose_mapping(frame: pd.DataFrame, hints: dict[str, str] | None = None) -> list[dict]:
    """Proposals for every internal field: file_column, confidence 0-1 and reason (greedy one-to-one)."""
    profiles = {c: _profile(frame[c]) for c in frame.columns}
    pairs = []
    for internal in FIELDS:
        if internal == "is_example_data":
            continue
        for col in frame.columns:
            ns, why = _name_score(str(col), internal)
            key = _PROFILE_FIELD.get(internal)
            ps = profiles[col].get(key, 0.0) if key else 0.0
            conf = max(ns, 0.55 * ps) if ns < 0.9 else ns
            if ns and ps >= 0.6:
                conf = min(0.99, conf + 0.1)
            reason = why or (f"{ps * 100:.0f}% of values look like {key}" if ps else "")
            if hints and hints.get(internal) == col:
                conf, reason = min(0.99, conf + 0.25), (reason + "; " if reason else "") + "saved mapping"
            if conf >= MIN_CONFIDENCE and key != "numeric" or ns >= MIN_CONFIDENCE:
                pairs.append((round(conf, 2), ns, internal, col, reason))
    pairs.sort(key=lambda x: (-x[0], -x[1]))
    chosen, used = {}, set()
    for conf, _, internal, col, why in pairs:
        if internal in chosen or col in used:
            continue
        chosen[internal] = (col, conf, why)
        used.add(col)
    return [{"internal_field": i, "description": describe(i), "required": i in REQUIRED_FIELDS,
             "file_column": chosen.get(i, ("", 0.0, ""))[0], "confidence": chosen.get(i, ("", 0.0, ""))[1],
             "reason": chosen.get(i, ("", 0.0, "no matching column found"))[2]}
            for i in FIELDS if i != "is_example_data"]


# ---------------------------------------------------------------------------
# Templates and samples in a system's field names
# ---------------------------------------------------------------------------
def to_external(frame: pd.DataFrame, preset: str, mapping: dict[str, str] | None = None) -> pd.DataFrame:
    names = names_for(preset, mapping)
    return frame.rename(columns={c: names[c] for c in frame.columns if c in names})


def sample_for(preset: str, raw_sample: pd.DataFrame) -> pd.DataFrame:
    """The bundled generic sample renamed to the selected system's field names (Oracle: flow as A/D)."""
    frame = raw_sample[[c for c in raw_sample.columns if c in FIELDS]].copy()
    if preset in ("oracle_11i", "oracle_r12"):
        frame["flow"] = frame["flow"].map({"arrival": "A", "dispatch": "D"}).fillna(frame["flow"])
    return to_external(frame, preset if preset != OTHER_KEY else "generic")


def template_excel(preset: str, lang: str = "en", mapping: dict[str, str] | None = None, example: pd.DataFrame | None = None) -> bytes:
    """Input template: row 1 readable description, row 2 field name, optional example rows from row 3."""
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    names = names_for(preset if preset != OTHER_KEY else "generic", mapping)
    internals = [i for i in FIELDS if i != "is_example_data"]
    wb = Workbook()
    ws = wb.active
    ws.title = "Intrastat_lines"
    for idx, internal in enumerate(internals, start=1):
        mark = " (*)" if internal in ("flow", "document_id") else (" *" if internal in REQUIRED_FIELDS else "")
        d = ws.cell(1, idx, describe(internal, lang) + mark)
        d.fill, d.font, d.alignment = PatternFill("solid", fgColor=DESC_FILL_COLOR), Font(italic=True, color=HEADER_FILL_COLOR), Alignment(wrap_text=True, vertical="top")
        h = ws.cell(2, idx, names.get(internal, internal))
        h.fill, h.font = PatternFill("solid", fgColor=HEADER_FILL_COLOR), Font(color="FFFFFF", bold=True)
        ws.column_dimensions[get_column_letter(idx)].width = max(14, min(40, len(str(h.value)) + 4))
    ws.row_dimensions[1].height = 48
    ws.freeze_panes = "A3"
    if example is not None and not example.empty:
        ext = example
        for r, rec in enumerate(ext.head(5).to_dict("records"), start=3):
            for idx, internal in enumerate(internals, start=1):
                value = rec.get(names.get(internal, internal), "")
                ws.cell(r, idx, None if pd.isna(value) else value)
    info = wb.create_sheet("About")
    info.append(["Row 1 = readable description (* = required), row 2 = field name, data from row 3. The app skips row 1 on upload."])
    info.append(["(*) = flow is needed only when it cannot be derived from document type / process / ship-from-ship-to; document_id can be replaced by another document key (invoice number, accounting document, delivery, material document)."])
    info.append(["Example rows (if any) are fictional. Portfolio demo - not legal or tax advice."])
    buffer = io.BytesIO()
    wb.save(buffer)
    return buffer.getvalue()
