"""Input schemas of the month-end close and their ERP field names.

Field names come from the existing presets (vat_mapper.erp_presets, vat_mapper.intrastat.erp_fields) and the
aliases of the VAT-Intrastat sync (vat_mapper.sync.schema). Only the VAT GL fields that those modules do not
cover are added here. Uploaded files are parsed in memory.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import pandas as pd

from vat_mapper import erp_presets as E
from vat_mapper.intrastat import erp_fields as IE
from vat_mapper.sync import schema as S
from vat_mapper.tabular import parse_date, parse_number

PRESET_KEYS = list(E.PRESET_KEYS)
OTHER = E.OTHER_KEY
KINDS = ("vat", "intrastat", "gl")
MAX_ROWS = 5000  # rows per uploaded file in the close assistant


def preset_label(key: str, lang: str = "en") -> str:
    return (E.PRESET_LABELS_PL if lang == "pl" else E.PRESET_LABELS).get(key, key)


@dataclass(frozen=True)
class F:
    en: str
    pl: str
    erp: str = ""          # field of vat_mapper.erp_presets
    intra: str = ""        # field of vat_mapper.intrastat.erp_fields
    sync: str = ""         # field of vat_mapper.sync.schema
    names: dict = field(default_factory=dict)   # preset -> name, overrides the borrowed one
    aliases: tuple = ()
    required: bool = False
    num: bool = False
    date: bool = False


def _n(ecc="", s4="", o11="", o12=""):
    return {k: v for k, v in (("sap_ecc", ecc), ("sap_s4", s4 or ecc), ("oracle_11i", o11), ("oracle_r12", o12 or o11)) if v}


COMPANY = F("Company code", "Jednostka gospodarcza", sync="company_code", names=_n("BUKRS", "RBUKRS", "ORG_ID", "LEGAL_ENTITY_ID"),
            aliases=("entity", "company_id", "DataAreaId", "BUKRS", "ORG_ID", "LEGAL_ENTITY_ID", "SET_OF_BOOKS_ID"))
DOCUMENT = F("Document number", "Numer dokumentu", erp="invoice_id", sync="fi_document", required=True,
             aliases=("document", "document_number", "invoice_id", "invoice_number", "InvoiceId", "Voucher", "INVOICE_NUM", "XBLNR"))

VAT = {
    "company_code": COMPANY,
    "reporting_country": F("Reporting country", "Kraj raportowania", intra="reporting_country", aliases=("home_country", "T001-LAND1", "ENTITY_COUNTRY")),
    "document_no": DOCUMENT,
    "billing_ref": F("Billing reference", "Referencja fakturowania", sync="billing_doc", names=_n("VBELN", "VBELN", "CUSTOMER_TRX_ID", "TRX_ID"), aliases=("billing_doc",)),
    "line_no": F("Line number", "Numer pozycji", erp="line_no", sync="line_item"),
    "posting_date": F("Posting date", "Data księgowania", erp="document_date", sync="posting_date", names=_n("BUDAT", "BUDAT"),
                      aliases=("document_date", "invoice_date", "BLDAT", "GL_DATE", "TRX_DATE"), required=True, date=True),
    "side": F("Sale or purchase", "Sprzedaż lub zakup", erp="transaction_type", aliases=("transaction_type", "direction", "side")),
    "supply_type": F("Goods or services", "Towary lub usługi", erp="goods_or_services", aliases=("goods_or_services", "item_type")),
    "customer_type": F("B2B or B2C", "B2B lub B2C", erp="b2b_b2c", aliases=("b2b_b2c", "buyer_type")),
    "tax_code": F("VAT tax code", "Kod podatku VAT", erp="actual_tax_code", sync="tax_code", aliases=("vat_code",)),
    "vat_kind": F("Transaction kind", "Rodzaj transakcji", sync="vat_kind"),
    "partner": F("Partner", "Kontrahent", sync="partner", names=_n("NAME1", "NAME1", "CUSTOMER_NAME"), aliases=("customer_name", "partner_name", "KUNNR", "LIFNR")),
    "partner_country": F("Partner country", "Kraj kontrahenta", sync="partner_country", names=_n("LAND1", "LAND1", "COUNTRY"),
                         aliases=("customer_country", "KNA1-LAND1", "LFA1-LAND1", "BILL_TO_COUNTRY")),
    "vat_id": F("Partner VAT ID", "Numer VAT kontrahenta", erp="counterparty_vat_id", sync="vat_id",
                aliases=("counterparty_vat_id", "customer_vat_id", "TAX_REGISTRATION_NUMBER")),
    "description": F("Description", "Opis", erp="description", aliases=("opis", "item_description")),
    "net_amount": F("Net amount (tax base)", "Kwota netto (podstawa)", erp="net_amount", sync="net_value", names=_n("HWBAS", "HWBAS", "EXTENDED_AMOUNT", "TAXABLE_AMT"),
                    aliases=("net_value", "taxable_amount", "tax_base", "FWBAS", "LINE_AMT"), num=True),
    "vat_amount": F("VAT amount", "Kwota VAT", names=_n("HWSTE", "HWSTE", "TAX_AMOUNT", "TAX_AMT"),
                    aliases=("tax_amount", "tax_amt", "vat", "FWSTE", "TAX_AMT", "kwota vat", "podatek", "vat value"), num=True),
    "currency": F("Currency", "Waluta", erp="currency", sync="currency"),
}

INTRASTAT = {
    "company_code": F("Company code", "Jednostka gospodarcza", intra="company_code", sync="company_code", aliases=COMPANY.aliases),
    "document_no": F("Document number", "Numer dokumentu", intra="invoice_number", sync="reference",
                     aliases=("document_number", "document_id", "BELNR", "document")),
    "billing_ref": F("Billing reference", "Referencja fakturowania", intra="document_id", sync="billing_ref", names=_n("VBELN_VF", "VBELN_VF"), aliases=("VBELN",)),
    "movement_date": F("Movement / billing date", "Data ruchu / faktury", intra="document_date", sync="movement_date", date=True, required=True),
    "flow": F("Flow (dispatch / arrival)", "Kierunek (wywóz / przywóz)", intra="flow", sync="flow", names=_n("FLOW", "FLOW")),
    "partner_country": F("Partner country", "Kraj kontrahenta", intra="partner_country", sync="partner_country", aliases=("destination_country",)),
    "vat_id": F("Partner VAT ID", "Numer VAT kontrahenta", intra="partner_vat_id", aliases=("partner_vat_id", "STCEG")),
    "cn8": F("CN8 commodity code", "Kod towarowy CN8", intra="cn8", sync="cn8", aliases=("COMMODITY_CODE",)),
    "material": F("Material", "Materiał", intra="material_id", sync="material"),
    "net_kg": F("Net mass (kg)", "Masa netto (kg)", intra="net_mass_kg", sync="net_kg", num=True),
    "value": F("Intrastat value", "Wartość Intrastat", intra="invoice_value", sync="stat_value", aliases=("STAT_VALUE", "STAWE", "invoice_value", "stat_value"), num=True, required=True),
    "nature": F("Nature of transaction", "Rodzaj transakcji", intra="nature_of_transaction", sync="transaction_nature"),
}

GL = {
    "company_code": F("Company code", "Jednostka gospodarcza", sync="company_code", names=_n("BUKRS", "RBUKRS", "SET_OF_BOOKS_ID", "LEDGER_ID"), aliases=COMPANY.aliases + ("LEDGER_ID",)),
    "gl_account": F("VAT GL account", "Konto VAT w księdze głównej", names=_n("HKONT", "RACCT", "CODE_COMBINATION_ID"),
                    aliases=("account", "account_number", "HKONT", "RACCT", "SAKNR", "konto", "MainAccount", "CODE_COMBINATION_ID")),
    "document_no": F("Document number", "Numer dokumentu", erp="invoice_id", sync="fi_document", required=True, aliases=DOCUMENT.aliases + ("JE_HEADER_ID",)),
    "posting_date": F("Posting date", "Data księgowania", sync="posting_date", names=_n("BUDAT", "BUDAT", "EFFECTIVE_DATE"), aliases=("EFFECTIVE_DATE", "ACCOUNTING_DATE", "TransDate"), required=True, date=True),
    "vat_side": F("VAT side (output / input)", "Strona VAT (należny / naliczony)", names=_n("KTOSL", "KTOSL"),
                  aliases=("KTOSL", "tax_side", "side", "vat_type")),
    "tax_code": F("VAT tax code", "Kod podatku VAT", erp="actual_tax_code", sync="tax_code"),
    "posting_type": F("Posting type (invoice / non-invoice)", "Typ księgowania (faktura / inne)", sync="doc_type",
                      names=_n("BLART", "BLART", "JE_CATEGORY"), aliases=("JE_CATEGORY", "JE_SOURCE", "entry_type", "category")),
    "amount": F("Amount on the VAT account", "Kwota na koncie VAT", names=_n("DMBTR", "HSL", "ACCOUNTED_AMOUNT"),
                aliases=("gl_amount", "DMBTR", "HSL", "WRBTR", "ACCOUNTED_AMOUNT", "kwota", "AmountMST", "vat_amount"), num=True, required=True),
    "currency": F("Currency", "Waluta", erp="currency", sync="currency", names=_n("WAERS", "RHCUR", "CURRENCY_CODE")),
    "description": F("Posting text", "Tekst księgowania", erp="description", names=_n("SGTXT", "SGTXT", "DESCRIPTION"), aliases=("text", "opis", "Txt")),
    "clearing_doc": F("Clearing document", "Dokument rozliczenia", names=_n("AUGBL", "AUGBL"), aliases=("AUGBL", "settled", "cleared", "clearing_document")),
    "owner": F("Owner", "Osoba odpowiedzialna", names=_n("USNAM", "USNAM", "CREATED_BY"), aliases=("responsible", "USNAM", "CREATED_BY", "wlasciciel")),
    "status": F("Item status", "Status pozycji", aliases=("item_status",)),
    "explanation": F("Explanation", "Wyjaśnienie", aliases=("comment", "wyjasnienie", "komentarz", "reason")),
}

SCHEMAS = {"vat": VAT, "intrastat": INTRASTAT, "gl": GL}

# Values written in the system's own vocabulary (internal -> external).
_SAP_TYPES = {"invoice": "RV", "manual": "SA", "payment": "KZ", "deferred": "SA"}
_ORA_TYPES = {"invoice": "Sales Invoices", "manual": "Adjustment", "payment": "Payments", "deferred": "Adjustment"}
VALUE_MAPS = {
    ("gl", "posting_type"): {"sap_ecc": _SAP_TYPES, "sap_s4": _SAP_TYPES, "oracle_11i": _ORA_TYPES, "oracle_r12": _ORA_TYPES},
    ("gl", "vat_side"): {k: {"output": "MWS", "input": "VST"} for k in ("sap_ecc", "sap_s4")},
    ("intrastat", "flow"): {k: {"D": "DISPATCH", "A": "ARRIVAL"} for k in ("oracle_11i", "oracle_r12")},
}

_INVOICE_TYPES = {"invoice", "inv", "rv", "re", "dr", "kr", "dg", "kg", "sales invoices", "purchase invoices", "credit memos", "faktura", "ar", "ap", "receivables", "payables"}
_TYPE_IN = {"sa": "manual", "ab": "manual", "adjustment": "manual", "manual": "manual", "journal": "manual",
            "kz": "payment", "dz": "payment", "zp": "payment", "payments": "payment", "payment": "payment", "receipts": "payment",
            "deferred": "deferred", "correction": "correction"}
_SIDE_IN = {"mws": "output", "output": "output", "out": "output", "sale": "output", "sales": "output", "nalezny": "output",
            "vst": "input", "input": "input", "in": "input", "purchase": "input", "purchases": "input", "naliczony": "input"}


def _sync_spec(kind: str, f: F):
    if not f.sync:
        return None
    return (S.INT_FIELDS if kind == "intrastat" else S.VAT_FIELDS).get(f.sync)


def field_name(kind: str, name: str, preset: str = "generic", mapping: dict | None = None) -> str:
    """Column name of a canonical field in the chosen ERP system."""
    if preset == OTHER and mapping and mapping.get(name):
        return mapping[name]
    f = SCHEMAS.get(kind, {}).get(name)
    if f is None or preset in ("generic", OTHER):
        return name
    if preset in f.names:
        return f.names[preset]
    if f.erp:
        code = E.names_for(preset).get(f.erp)
        if code:
            return code
    if f.intra:
        code = IE.names_for(preset).get(f.intra)
        if code:
            return code
    return name


def describe(kind: str, name: str, lang: str = "en") -> str:
    f = SCHEMAS.get(kind, {}).get(name)
    if f is None:
        return ""
    return f.pl if lang == "pl" else f.en


def label(kind: str, name: str, preset: str = "generic", lang: str = "en", mapping: dict | None = None) -> str:
    """'MWSKZ · VAT tax code' - technical name with a readable description."""
    shown, desc = field_name(kind, name, preset, mapping), describe(kind, name, lang)
    if not desc:
        return shown
    return f"{shown} · {desc}"


def _value_map(kind: str, name: str, preset: str) -> dict:
    vm = VALUE_MAPS.get((kind, name), {}).get(preset)
    if vm:
        return vm
    f = SCHEMAS[kind][name]
    return E.value_maps_for(preset).get(f.erp, {}) if f.erp else {}


def to_external(frame: pd.DataFrame, kind: str, preset: str) -> pd.DataFrame:
    """Canonical frame -> the system's column names and value vocabulary."""
    out = frame.copy()
    for c in out.columns:
        f = SCHEMAS[kind].get(c)
        if f is None:
            continue
        if f.date and pd.api.types.is_datetime64_any_dtype(out[c]):
            out[c] = out[c].dt.strftime("%Y-%m-%d").fillna("")
        vm = _value_map(kind, c, preset)
        if vm:
            out[c] = out[c].map(lambda v: vm.get(v, v))
    return out.rename(columns={c: field_name(kind, c, preset) for c in out.columns})


def _aliases(kind: str, name: str, f: F, preset: str) -> list[str]:
    out = [field_name(kind, name, preset), name, *f.names.values(), *f.aliases]
    for p in E.PRESETS:
        if f.erp and f.erp in E.PRESETS[p].fields:
            ef = E.PRESETS[p].fields[f.erp]
            out += [ef.code, *ef.aliases]
        if f.intra and f.intra in IE.INTRASTAT_PRESETS.get(p, {}):
            ef = IE.INTRASTAT_PRESETS[p][f.intra]
            out += [ef.code, *ef.aliases]
    spec = _sync_spec(kind, f)
    if spec:
        out += [f.sync, *spec[2]]
    if f.erp:
        out.append(f.erp)
    return out


def propose(raw: pd.DataFrame, kind: str, preset: str = "generic") -> dict[str, str]:
    """canonical field -> file column. Exact names first, then known aliases, then the existing smart auto-mapping."""
    fields = SCHEMAS[kind]
    cols = [str(c) for c in raw.columns]
    by_norm = {}
    for c in cols:
        by_norm.setdefault(E.norm(c), c)
    out, used = {}, set()
    for exact in (True, False):
        for name, f in fields.items():
            if name in out:
                continue
            cands = [field_name(kind, name, preset), name] if exact else _aliases(kind, name, f, preset)
            for a in cands:
                c = by_norm.get(E.norm(a))
                if c is not None and c not in used:
                    out[name] = c
                    used.add(c)
                    break
    rest = [c for c in cols if c not in used]
    if rest and kind in ("vat", "intrastat") and (preset == OTHER or missing(out, kind)):
        sub = raw[rest]
        if kind == "vat":
            from vat_mapper.automap import propose_mapping
            props = {p["internal_field"]: p["file_column"] for p in propose_mapping(sub, "invoice") if p["file_column"] and p["confidence"] >= 0.5}
            for name, f in fields.items():
                c = props.get(f.erp) if f.erp else None
                if name not in out and c and c not in used:
                    out[name] = c
                    used.add(c)
            for extra in ("supplier_country", "customer_country"):
                c = props.get(extra)
                if c and c not in used:
                    out["_" + extra] = c
                    used.add(c)
        else:
            props = {p["internal_field"]: p["file_column"] for p in IE.propose_mapping(sub) if p["file_column"] and p["confidence"] >= 0.5}
            for name, f in fields.items():
                c = props.get(f.intra) if f.intra else None
                if name not in out and c and c not in used:
                    out[name] = c
                    used.add(c)
    elif kind == "vat" and "partner_country" not in out:
        for extra, cands in (("supplier_country", ("supplier_country", "LFA1-LAND1")), ("customer_country", ("customer_country", "KNA1-LAND1"))):
            for a in cands:
                if E.norm(a) in by_norm:
                    out["_" + extra] = by_norm[E.norm(a)]
    return out


def missing(mapping: dict, kind: str) -> list[str]:
    return [n for n, f in SCHEMAS[kind].items() if f.required and not mapping.get(n) and not (n == "document_no" and mapping.get("billing_ref"))]


def _txt(s: pd.Series) -> pd.Series:
    return s.astype("string").fillna("").str.strip().astype(object)


def _num(s: pd.Series) -> pd.Series:
    if pd.api.types.is_numeric_dtype(s):
        return s.fillna(0.0).astype(float)
    return parse_number(s).astype(float).fillna(0.0)


def _date(s: pd.Series) -> pd.Series:
    if pd.api.types.is_datetime64_any_dtype(s):
        return s.astype("datetime64[ns]")
    iso = parse_date(s)
    d = pd.to_datetime(iso, errors="coerce")
    return d.fillna(S.to_date(s)).astype("datetime64[ns]")


def _vocab(s: pd.Series, internal: str) -> pd.Series:
    rev = {}
    for p in E.PRESETS:
        vm = E.value_maps_for(p).get(internal, {})
        rev.update({str(v).lower(): k for k, v in vm.items()})
    vocab = {**rev, **E.VALUE_VOCAB[internal]}
    return s.map(lambda v: vocab.get(str(v).lower(), ""))


def normalize(raw: pd.DataFrame, kind: str, mapping: dict[str, str]) -> pd.DataFrame:
    """Raw frame -> canonical frame with every field present."""
    raw = raw.reset_index(drop=True)
    out = pd.DataFrame(index=raw.index)
    for name, f in SCHEMAS[kind].items():
        col = mapping.get(name)
        has = bool(col) and col in raw.columns
        if f.num:
            out[name] = _num(raw[col]) if has else 0.0
        elif f.date:
            out[name] = _date(raw[col]) if has else pd.Series(pd.NaT, index=raw.index, dtype="datetime64[ns]")
        else:
            out[name] = _txt(raw[col]) if has else ""
            out[name] = out[name].astype(object)
    if "billing_ref" in out:
        out["billing_ref"] = out["billing_ref"].str.replace(r"^(\d+)\.0$", r"\1", regex=True)
        out["document_no"] = out["document_no"].where(out["document_no"] != "", out["billing_ref"])
    for c in ("document_no", "company_code", "line_no", "cn8", "gl_account", "clearing_doc", "nature"):
        if c in out:
            out[c] = out[c].str.replace(r"^(\d+)\.0$", r"\1", regex=True)
    for c in ("partner_country", "reporting_country", "tax_code", "currency"):
        if c in out:
            out[c] = out[c].str.upper()
    for c in ("partner_country", "reporting_country"):
        if c in out:
            out[c] = out[c].replace({"EL": "GR", "UK": "GB"})
    if kind == "vat":
        out["side"] = _vocab(out["side"], "transaction_type")
        tri = out["supply_type"].str.lower().str.contains("triang")
        out["supply_type"] = _vocab(out["supply_type"], "goods_or_services")
        out.loc[tri & (out["vat_kind"] == ""), "vat_kind"] = "triangulation"
        out.loc[tri, "supply_type"] = "goods"
        out["customer_type"] = _vocab(out["customer_type"], "b2b_b2c")
        out["vat_kind"] = out["vat_kind"].str.lower()
        sup, cus = mapping.get("_supplier_country"), mapping.get("_customer_country")
        if sup in raw.columns or cus in raw.columns:
            s_ = _txt(raw[sup]).str.upper() if sup in raw.columns else pd.Series("", index=raw.index)
            c_ = _txt(raw[cus]).str.upper() if cus in raw.columns else pd.Series("", index=raw.index)
            buy = out["side"] == "purchase"
            out["partner_country"] = out["partner_country"].where(out["partner_country"] != "", s_.where(buy, c_))
            out["reporting_country"] = out["reporting_country"].where(out["reporting_country"] != "", c_.where(buy, s_))
    elif kind == "intrastat":
        out["flow"] = out["flow"].map(lambda v: S.FLOW_VALUES.get(str(v).lower(), str(v).upper() if v else "D"))
    else:
        out["vat_side"] = out["vat_side"].map(lambda v: _SIDE_IN.get(E.norm(v).lower(), "output"))
        has_code = "tax_code" in mapping

        def ptype(v, code):
            k = str(v).strip().lower()
            if k in _INVOICE_TYPES:
                return "invoice"
            if k:
                return _TYPE_IN.get(k, "other")
            return "invoice" if (code or not has_code) else "manual"
        out["posting_type"] = [ptype(v, c) for v, c in zip(out["posting_type"], out["tax_code"])]
        out["clearing_doc"] = out["clearing_doc"].map(lambda v: "" if str(v).lower() in ("no", "n", "false", "0", "nie", "open") else v)
        out["status"] = out["status"].map(lambda v: {"open": "open", "otwarte": "open", "in_progress": "in_progress", "in progress": "in_progress",
                                                     "w toku": "in_progress", "explained": "explained", "wyjasnione": "explained"}.get(E.norm(v).lower(), ""))
    return out


def identity(kind: str) -> dict[str, str]:
    return {n: n for n in SCHEMAS[kind]}
