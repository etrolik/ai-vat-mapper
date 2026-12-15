"""Internal line-level Intrastat dataset: field list, descriptions, aliases and robust normalisation."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

import pandas as pd

# field name -> (readable description, kind)
FIELDS: dict[str, tuple[str, str]] = {
    "document_id": ("Source document number (SAP billing document VBRK-VBELN / MIRO invoice document RBKP-BELNR; Oracle CUSTOMER_TRX_ID / INVOICE_ID) - not necessarily the invoice number", "text"),
    "line_no": ("Line number in the document", "text"),
    "invoice_number": ("External / legal invoice number printed on the invoice (SAP XBLNR or legal number e.g. ODN; Oracle TRX_NUMBER / INVOICE_NUM)", "text"),
    "fi_document": ("Accounting document number (SAP BKPF-BELNR; Oracle GL/XLA voucher / document sequence)", "text"),
    "company_code": ("Company code / legal entity (SAP BUKRS)", "text"),
    "fiscal_year": ("Fiscal year of the accounting document (SAP GJAHR)", "text"),
    "delivery_id": ("Delivery / shipment number (SAP LIKP-VBELN; Oracle shipment reference)", "text"),
    "delivery_item": ("Delivery item (SAP LIPS-POSNR; Oracle shipment line reference)", "text"),
    "material_document": ("Material document / goods movement (SAP MKPF-MBLNR; Oracle movement id)", "text"),
    "flow": ("Flow: arrival or dispatch (optional when it can be derived from document type, process or ship-from / ship-to)", "flow"),
    "document_type": ("Document / transaction type (billing, delivery, goods receipt, vendor invoice, stock transfer, return; SAP FKART / BWART, Oracle source type)", "text"),
    "document_date": ("Document / movement date", "date"),
    "reporting_country": ("Reporting Member State (company code country / VAT registration)", "country"),
    "partner_country": ("Partner Member State (dispatch: destination, arrival: consignment)", "country"),
    "partner_vat_id": ("Partner VAT ID (with country prefix) - mandatory on dispatches", "text"),
    "cn8": ("CN8 commodity code (8 digits)", "cn8"),
    "description": ("Goods description", "text"),
    "net_mass_kg": ("Net mass in kg (as reported / extracted)", "number"),
    "quantity": ("Quantity in the sales / order unit (SAP FKIMG / LFIMG / MENGE; Oracle TRANSACTION_QUANTITY)", "number"),
    "quantity_uom": ("Unit of the quantity (SAP VRKME / ERFME; Oracle TRANSACTION_UOM_CODE), e.g. PC, BOX, CAR, PAL", "text"),
    "base_uom": ("Base unit of measure (SAP MARA-MEINS; Oracle PRIMARY_UOM_CODE)", "text"),
    "uom_numerator": ("Base units per alternative unit - numerator (SAP MARM-UMREZ; Oracle MTL_UOM_CONVERSIONS rate)", "number"),
    "uom_denominator": ("Conversion denominator (SAP MARM-UMREN; 1 if empty)", "number"),
    "net_weight_per_unit": ("Net weight per base unit (SAP MARA-NTGEW; Oracle MTL_SYSTEM_ITEMS UNIT_WEIGHT)", "number"),
    "gross_weight_per_unit": ("Gross weight per base unit (SAP MARA-BRGEW)", "number"),
    "weight_unit": ("Weight unit of the weights (SAP GEWEI; Oracle WEIGHT_UOM_CODE): G, KG, LB, TO ...", "text"),
    "delivery_net_weight": ("Delivery net weight, header (SAP LIKP-NTGEW; Oracle shipment net weight), in the weight unit", "number"),
    "supplementary_qty": ("Quantity in supplementary unit (p/st, l, pa ...)", "number"),
    "invoice_value": ("Invoice value (document currency)", "number"),
    "statistical_value": ("Statistical value (national currency, if collected)", "number"),
    "currency": ("Document currency (ISO 4217)", "text"),
    "fx_rate": ("Exchange rate to national currency (1 document unit = x national)", "number"),
    "value_national": ("Invoice value in national currency (if already converted)", "number"),
    "nature_of_transaction": ("Nature of transaction (2-digit, Reg. 2020/1197)", "code"),
    "delivery_terms": ("Delivery terms (Incoterms 2020)", "text"),
    "mode_of_transport": ("Mode of transport at the border (1-9)", "code"),
    "country_of_origin": ("Country of origin (ISO alpha-2)", "country"),
    "region": ("Region of origin / destination (national)", "text"),
    "material_id": ("Material number (material master)", "text"),
    "partner_id": ("Customer / vendor number (business partner master)", "text"),
    "process": ("Source process: OTC (sales), STP (purchasing), STO (stock transfer), RET (return), REP (repair)", "process"),
    "same_legal_entity": ("Stock transfer within the same legal entity (Y/N)", "bool"),
    "ship_from_country": ("Country where the transport starts", "country"),
    "ship_to_country": ("Country where the transport ends", "country"),
    "vat_tax_code": ("VAT tax code on the document (e.g. SAP MWSKZ)", "text"),
    "esl_flag": ("Reported in EC Sales List (Y/N)", "bool"),
    "triangulation": ("Triangular / chain transaction flag (Y/N)", "bool"),
    "is_example_data": ("Example data marker", "text"),
}
REQUIRED_FIELDS = ["document_id", "flow", "reporting_country", "partner_country", "cn8", "invoice_value"]
# "flow" is required only when it cannot be derived (see flow_derivable / vat_mapper.intrastat.decision.derive_flow)
FLOW_SOURCES = ("document_type", "process")


def flow_derivable(present) -> bool:
    """True when the flow can be derived from the columns present (document type, process or both ship countries)."""
    present = set(present)
    return bool(present & set(FLOW_SOURCES)) or {"ship_from_country", "ship_to_country"} <= present


# Document keys, most precise first. document_id may be replaced by any of the other keys.
DOC_KEY_FIELDS = ("document_id", "fi_document", "invoice_number", "delivery_id", "material_document")


def missing_required(present) -> list[str]:
    present = set(present)
    out = []
    for f in REQUIRED_FIELDS:
        if f in present or (f == "flow" and flow_derivable(present)):
            continue
        if f == "document_id" and present & set(DOC_KEY_FIELDS):
            continue
        out.append(f)
    return out

ALIASES: dict[str, list[str]] = {
    "document_id": ["document", "doc_id", "doc_no", "document_no", "document_number", "doc_number", "invoice_id", "vbeln", "billing_document", "billing_doc", "customer_trx_id", "re_belnr", "beleg", "dokument", "numer_dokumentu"],
    "invoice_number": ["invoice_number", "invoice_no", "invoice", "invoice_num", "xblnr", "trx_number", "legal_number", "odn", "external_invoice_number", "reference", "numer_faktury", "nr_faktury", "rechnungsnummer"],
    "fi_document": ["fi_document", "accounting_document", "belnr", "fi_doc", "voucher", "voucher_num", "doc_sequence_value", "dokument_ksiegowy", "buchungsbeleg"],
    "company_code": ["bukrs", "company", "legal_entity", "spolka", "buchungskreis"],
    "fiscal_year": ["gjahr", "year", "fiscal_year", "rok_obrotowy", "geschaeftsjahr"],
    "delivery_id": ["delivery", "delivery_number", "delivery_no", "vbeln_vl", "likp_vbeln", "shipment", "shipment_number", "shipment_reference", "wz", "lieferung", "dostawa"],
    "delivery_item": ["delivery_line", "posnr_vl", "lips_posnr", "shipment_line_reference", "pozycja_dostawy"],
    "quantity": ["qty", "fkimg", "lfimg", "menge", "transaction_quantity", "ilosc", "menge_vrkme"],
    "quantity_uom": ["uom", "vrkme", "erfme", "sales_unit", "unit", "transaction_uom_code", "jm", "jednostka", "mengeneinheit"],
    "base_uom": ["meins", "mara_meins", "primary_uom_code", "base_unit", "jm_bazowa", "basismengeneinheit"],
    "uom_numerator": ["umrez", "conversion_rate", "conversion_numerator", "przelicznik"],
    "uom_denominator": ["umren", "conversion_denominator"],
    "net_weight_per_unit": ["mara_ntgew", "unit_weight", "net_weight_per_unit", "net_weight_unit", "masa_netto_jedn"],
    "gross_weight_per_unit": ["brgew", "mara_brgew", "gross_weight", "unit_gross_weight", "masa_brutto"],
    "weight_unit": ["gewei", "weight_uom_code", "weight_uom", "jednostka_wagi", "gewichtseinheit"],
    "delivery_net_weight": ["likp_ntgew", "delivery_weight", "shipment_net_weight", "masa_dostawy"],
    "material_document": ["mblnr", "material_doc", "goods_movement", "movement_id", "dokument_magazynowy", "materialbeleg"],
    "line_no": ["line", "item", "posnr", "buzei", "line_number", "pozycja"],
    "flow": ["direction", "flow_type", "arrival_dispatch", "kierunek", "verkehrsrichtung"],
    "document_type": ["doc_type", "transaction_type", "fkart", "bwart", "vbtyp", "bsart", "blart", "billing_type",
                      "movement_type_code", "document_source_type", "source_type", "typ_dokumentu", "rodzaj_dokumentu", "belegart"],
    "document_date": ["date", "posting_date", "budat", "fkdat", "invoice_date", "trx_date", "data"],
    "reporting_country": ["reporting_ms", "declarant_country", "company_country", "land1_company"],
    "partner_country": ["partner_ms", "member_state", "country_of_destination", "country_of_consignment", "kraj_partnera"],
    "partner_vat_id": ["partner_vat", "vat_id", "counterparty_vat_id", "stceg", "customer_vat", "vendor_vat", "tax_reference", "nip_kontrahenta"],
    "cn8": ["cn", "cn_code", "commodity_code", "stawn", "hs_code", "kod_cn", "warennummer", "tariff_code"],
    "description": ["goods_description", "maktx", "item_description", "opis"],
    "net_mass_kg": ["net_mass", "net_weight", "ntgew", "weight_kg", "masa_netto", "eigenmasse"],
    "supplementary_qty": ["supplementary_units", "supp_qty", "eipo_menge", "supplementary_unit_qty", "besondere_masseinheit", "ilosc_jm_uzup"],
    "invoice_value": ["value", "net_amount", "invoice_amount", "netwr", "rechnungsbetrag", "wartosc_fakturowa"],
    "statistical_value": ["stat_value", "statistischer_wert", "wartosc_statystyczna"],
    "currency": ["waers", "curr", "waluta", "invoice_currency"],
    "fx_rate": ["exchange_rate", "kurs", "kursf"],
    "value_national": ["value_local", "amount_local", "local_amount", "dmbtr", "value_lc"],
    "nature_of_transaction": ["not", "transaction_nature", "nature", "business_transaction_type", "rodzaj_transakcji", "art_des_geschafts"],
    "delivery_terms": ["incoterms", "inco1", "warunki_dostawy", "lieferbedingung"],
    "mode_of_transport": ["transport_mode", "mot", "rodzaj_transportu", "verkehrszweig"],
    "country_of_origin": ["origin", "origin_country", "herkl", "kraj_pochodzenia", "ursprungsland"],
    "region": ["region_of_origin", "region_of_destination", "bundesland", "wojewodztwo"],
    "material_id": ["material", "matnr", "item_number", "sku", "inventory_item_id"],
    "partner_id": ["customer_id", "vendor_id", "kunnr", "lifnr", "business_partner", "bp"],
    "process": ["source_process", "process_type"],
    "same_legal_entity": ["intra_company", "same_entity"],
    "ship_from_country": ["dispatch_country", "from_country"],
    "ship_to_country": ["destination_country", "to_country"],
    "vat_tax_code": ["tax_code", "mwskz", "vat_code"],
    "esl_flag": ["esl", "ec_sales_list", "vies_flag", "in_esl"],
    "triangulation": ["triangular", "chain_transaction"],
}

FLOW_MAP = {
    "arrival": "arrival", "arrivals": "arrival", "a": "arrival", "1": "arrival", "e": "arrival", "eingang": "arrival",
    "p": "arrival", "przywoz": "arrival", "przywóz": "arrival", "import": "arrival", "acquisition": "arrival",
    "dispatch": "dispatch", "dispatches": "dispatch", "d": "dispatch", "2": "dispatch", "v": "dispatch",
    "versendung": "dispatch", "aa": "arrival", "da": "dispatch", "w": "dispatch", "wywoz": "dispatch", "wywóz": "dispatch", "export": "dispatch", "supply": "dispatch",
}
PROCESS_MAP = {
    "otc": "OTC", "o2c": "OTC", "sales": "OTC", "sd": "OTC", "stp": "STP", "p2p": "STP", "purchasing": "STP", "mm": "STP",
    "sto": "STO", "stock transfer": "STO", "stock_transfer": "STO", "transfer": "STO", "ret": "RET", "return": "RET",
    "rep": "REP", "repair": "REP",
}
TRUE_VALUES = {"y", "yes", "t", "true", "1", "x", "tak", "ja"}
FALSE_VALUES = {"n", "no", "f", "false", "0", "", "nie", "nein"}


@dataclass
class NormalizeResult:
    frame: pd.DataFrame
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    mapping: dict[str, str] = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return not self.errors


def _key(name) -> str:
    text = str(name).strip().lower()
    text = re.sub(r"[^0-9a-ząćęłńóśźżäöüß]+", "_", text)
    return text.strip("_")


def _lookup() -> dict[str, str]:
    table = {}
    for canonical, aliases in ALIASES.items():
        for alias in aliases:
            table[_key(alias)] = canonical
    for canonical in FIELDS:
        table[_key(canonical)] = canonical
    return table


def to_number(value) -> float | None:
    """Parse '1 234,56', '1.234,56', '1,234.56', '-12' ... Returns None for blanks / garbage."""
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return None if pd.isna(value) else float(value)
    text = str(value).strip().replace("\u00a0", "").replace(" ", "")
    if not text or text.lower() in {"nan", "none", "null", "-"}:
        return None
    negative = text.endswith("-")  # SAP style 100-
    text = text.rstrip("-") if negative else text
    if "," in text and "." in text:
        if text.rfind(",") > text.rfind("."):
            text = text.replace(".", "").replace(",", ".")
        else:
            text = text.replace(",", "")
    elif "," in text:
        text = text.replace(",", ".") if text.count(",") == 1 else text.replace(",", "")
    try:
        number = float(text)
    except ValueError:
        return None
    return -number if negative else number


def to_bool(value) -> bool | None:
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return None
    text = str(value).strip().lower()
    if text in TRUE_VALUES:
        return True
    if text in FALSE_VALUES:
        return False if text else None
    return None


def _clean_text(value) -> str:
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return ""
    text = str(value).strip()
    return "" if text.lower() in {"nan", "none", "null"} else text


def _clean_code(value, width: int) -> str:
    text = _clean_text(value)
    if re.fullmatch(r"\d+\.0", text):
        text = text[:-2]
    if text.isdigit() and len(text) < width:
        text = text.zfill(width)
    return text


def _clean_cn8(value) -> str:
    """Strip spaces/dots; restore one leading zero lost by Excel (7 digits -> chapters 01-09). Other lengths are kept."""
    text = _clean_text(value)
    if re.fullmatch(r"\d+\.0", text):
        text = text[:-2]
    text = re.sub(r"[\s.]", "", text)
    if re.fullmatch(r"\d{7}", text):
        text = "0" + text
    return text


def normalize_lines(raw: pd.DataFrame | None) -> NormalizeResult:
    """Map messy input columns to the internal schema. Never raises on bad data: problems go to errors/warnings."""
    if raw is None or not isinstance(raw, pd.DataFrame):
        return NormalizeResult(pd.DataFrame(columns=list(FIELDS)), ["No data: expected a table (DataFrame)."])
    lookup = _lookup()
    frame = raw.copy()
    frame = frame.dropna(axis=1, how="all").dropna(axis=0, how="all")
    mapping: dict[str, str] = {}
    warnings: list[str] = []
    rename = {}
    for col in frame.columns:
        canonical = lookup.get(_key(col))
        if canonical and canonical not in mapping:
            mapping[canonical] = str(col)
            rename[col] = canonical
        elif canonical:
            warnings.append(f"Column '{col}' ignored: '{canonical}' already mapped from '{mapping[canonical]}'.")
    frame = frame.rename(columns=rename)[list(rename.values())] if rename else pd.DataFrame(index=frame.index)
    if "document_id" not in frame.columns:
        alt = next((k for k in DOC_KEY_FIELDS[1:] if k in frame.columns), None)
        if alt:
            frame["document_id"] = frame[alt]
            warnings.append(f"No source document number column - '{alt}' used as document key.")
    errors = [f"Missing required column '{f}' ({FIELDS[f][0]})." for f in missing_required(frame.columns)]
    for name in FIELDS:
        if name not in frame.columns:
            frame[name] = None
    frame = frame[list(FIELDS)].reset_index(drop=True)
    out = pd.DataFrame(index=frame.index)
    for name, (_, kind) in FIELDS.items():
        col = frame[name]
        if kind == "number":
            out[name] = col.map(to_number).astype("float64")
        elif kind == "bool":
            out[name] = col.map(to_bool).astype("object")
        elif kind == "date":
            out[name] = pd.to_datetime(col.map(_clean_text).replace("", None), errors="coerce", dayfirst=False)
        elif kind == "country":
            out[name] = col.map(_clean_text).str.upper()
        elif kind == "cn8":
            out[name] = col.map(_clean_cn8)
        elif kind == "code":
            width = 2 if name == "nature_of_transaction" else 1
            out[name] = col.map(lambda v, w=width: _clean_code(v, w))
        elif kind == "flow":
            out[name] = col.map(lambda v: FLOW_MAP.get(_clean_text(v).lower(), _clean_text(v).lower()))
        elif kind == "process":
            out[name] = col.map(lambda v: PROCESS_MAP.get(_clean_text(v).lower(), _clean_text(v).upper()))
        else:
            out[name] = col.map(_clean_text)
    out["delivery_terms"] = out["delivery_terms"].str.upper()
    out["currency"] = out["currency"].str.upper()
    out["partner_vat_id"] = out["partner_vat_id"].str.replace(r"[\s.\-]", "", regex=True).str.upper()
    bad_flow = ~out["flow"].isin(["arrival", "dispatch"]) & (out["flow"] != "")
    if "flow" in mapping and bad_flow.any():
        warnings.append(f"{int(bad_flow.sum())} line(s) with an unrecognised flow value (expected arrival/dispatch).")
    if "document_date" in mapping and out["document_date"].isna().any():
        warnings.append(f"{int(out['document_date'].isna().sum())} line(s) without a readable document date.")
    from vat_mapper.intrastat.decision import derive_flow

    out = derive_flow(out)
    n_derived = int((out["flow_source"].isin(["document_type", "process", "ship"])).sum())
    if n_derived:
        warnings.append(f"Flow derived for {n_derived} line(s) from document type / process / ship-from-ship-to.")
    out["row_id"] = range(1, len(out) + 1)
    return NormalizeResult(out, errors, warnings, mapping)


def read_any(path_or_buffer, sheet_name=0) -> pd.DataFrame:
    """Read CSV (comma/semicolon/tab, utf-8 or cp1250) or Excel; skips a description row above the header."""
    name = str(getattr(path_or_buffer, "name", path_or_buffer)).lower()
    if name.endswith((".xlsx", ".xlsm", ".xls")):
        frame = pd.read_excel(path_or_buffer, sheet_name=sheet_name, dtype=str)
    else:
        frame = None
        for encoding in ("utf-8-sig", "cp1250", "latin-1"):
            try:
                if hasattr(path_or_buffer, "seek"):
                    path_or_buffer.seek(0)
                frame = pd.read_csv(path_or_buffer, sep=None, engine="python", dtype=str, encoding=encoding, comment="#")
                break
            except (UnicodeDecodeError, pd.errors.ParserError):
                continue
        if frame is None:
            raise ValueError("Could not read the file as CSV (tried utf-8, cp1250, latin-1).")
    known = set(_lookup())
    try:  # ERP field names of the presets (SAP / Oracle) also count as headers
        from vat_mapper.intrastat.erp_fields import INTRASTAT_PRESETS

        for fields in INTRASTAT_PRESETS.values():
            for f in fields.values():
                known |= {_key(f.code)} | {_key(a) for a in f.aliases}
    except ImportError:  # pragma: no cover
        pass
    hits_header = sum(_key(c) in known for c in frame.columns)
    if len(frame):
        first = frame.iloc[0].tolist()
        hits_first = sum(_key(v) in known for v in first if isinstance(v, str))
        if hits_first >= 2 and hits_first > hits_header:
            frame.columns = [str(v) for v in first]
            frame = frame.iloc[1:].reset_index(drop=True)
    return frame
