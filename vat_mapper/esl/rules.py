"""EU-27 EC Sales List (ESL) classification rules, country form names, and column normalization."""

from __future__ import annotations

import re
from typing import Any

import pandas as pd

# Official EU-27 Member States (ISO 3166-1 alpha-2; Greece is GR in ISO and EL in VIES)
EU27_COUNTRIES: frozenset[str] = frozenset({
    "AT", "BE", "BG", "CY", "CZ", "DE", "DK", "EE", "ES", "FI", "FR", "GR",
    "HR", "HU", "IE", "IT", "LT", "LU", "LV", "MT", "NL", "PL", "PT", "RO",
    "SE", "SI", "SK",
})
# VIES prefixes accepted for EU ESL reporting (EL = Greece, XI = Northern Ireland for goods)
ESL_VAT_PREFIXES: frozenset[str] = (EU27_COUNTRIES - {"GR"}) | {"EL", "XI"}

# Official EU ESL categories
CAT_GOODS = "G"           # Intra-Community Supply of Goods (Art. 138 VAT Directive)
CAT_SERVICES = "S"        # B2B Cross-Border Services, Reverse Charge (Art. 44 / 196)
CAT_TRIANGULATION = "T"   # Simplified Triangulation (Art. 141)
CAT_EXCLUDED = "EXCLUDED"

ESL_CATEGORIES = (CAT_GOODS, CAT_SERVICES, CAT_TRIANGULATION)

# National EC Sales List form names across EU-27
ESL_FORM_NAMES: dict[str, str] = {
    "AT": "ZM (Zusammenfassende Meldung)",
    "BE": "Intercommunautaire opgave / Relevé IC",
    "BG": "VIES-декларация (VIES Declaration)",
    "CY": "VIES Return (Form TD 1)",
    "CZ": "Souhrnné hlášení (SH)",
    "DE": "ZM (Zusammenfassende Meldung)",
    "DK": "EU-salg uden moms",
    "EE": "VD (Ühendusesisese käibe aruanne)",
    "ES": "Modelo 349",
    "FI": "ALV-yhteenvetoilmoitus",
    "FR": "État récapitulatif TVA (EMEBI/DES)",
    "GR": "Ανακεφαλαιωτικός Πίνακας (VIES)",
    "HR": "Zbirna prijava (ZP)",
    "HU": "A60 (Összesítő nyilatkozat)",
    "IE": "VIES Statement",
    "IT": "Elenchi riepilogativi (Intrastat / ESL)",
    "LT": "FR0564",
    "LU": "État récapitulatif",
    "LV": "PVN 2",
    "MT": "Recapitulative Statement",
    "NL": "ICP (Opgaaf ICP)",
    "PL": "VAT-UE",
    "PT": "Declaração Recapitulativa",
    "RO": "D390 (Declarația recapitulativă)",
    "SE": "Periodisk sammanställning",
    "SI": "RP-O (Rekapitulacijsko poročilo)",
    "SK": "Súhrnný výkaz (SV)",
}

# Exclusion reason codes
EXCL_DOMESTIC = "DOMESTIC_SUPPLY"
EXCL_NON_EU = "NON_EU_EXPORT"
EXCL_B2C = "B2C_SUPPLY"
EXCL_NON_SALES = "NON_SALES_FLOW"
EXCL_OUT_OF_SCOPE = "OUT_OF_SCOPE"


def normalize_country(code: Any) -> str:
    """Normalize a 2-letter country code (maps EL -> GR for ISO comparison)."""
    s = re.sub(r"[^A-Za-z]", "", str(code or "")).upper()[:2]
    if s == "EL":
        return "GR"
    return s


def vat_prefix_to_iso(prefix: str) -> str:
    """Map a VIES 2-letter prefix to ISO country code (EL -> GR, XI -> XI)."""
    p = str(prefix or "").upper()[:2]
    return "GR" if p == "EL" else p


def form_name_for(reporting_country: str) -> str:
    cc = normalize_country(reporting_country)
    return ESL_FORM_NAMES.get(cc, "EC Sales List (ESL)")


def _clean_token(value: Any) -> str:
    return re.sub(r"[\s_/-]+", "_", str(value or "").strip().lower()).strip("_")


def classify_line(
    row: dict[str, Any],
    reporting_country: str,
) -> tuple[str, str]:
    """Classify a single sales/ERP line into (esl_category, exclusion_reason).

    Returns one of:
      ("G", "")               - Intra-Community Supply of Goods (Art. 138)
      ("S", "")               - B2B EU Cross-Border Services (Art. 44/196)
      ("T", "")               - Simplified Triangulation (Art. 141)
      ("EXCLUDED", <reason>)  - Non-ESL transaction with structured reason code
    """
    rep_cc = normalize_country(reporting_country)
    cust_cc = normalize_country(row.get("customer_country", ""))
    cust_type = _clean_token(row.get("customer_type", "b2b") or "b2b")
    flow = _clean_token(row.get("flow", "sales") or "sales")
    raw_cat = _clean_token(row.get("esl_category", ""))
    tx_type = _clean_token(row.get("transaction_type", ""))
    supply_type = _clean_token(row.get("supply_type", ""))
    vat_code = _clean_token(row.get("vat_code", ""))

    # Non-sales flows (AP / purchases / arrivals) never belong on an EC Sales List
    if flow and flow not in ("sales", "ar", "outbound", "dispatch", "dispatches", "output", "o", "sale"):
        return CAT_EXCLUDED, EXCL_NON_SALES

    # B2C transactions are excluded from EC Sales List
    if cust_type in ("b2c", "consumer", "private", "individual", "retail"):
        return CAT_EXCLUDED, EXCL_B2C

    # Domestic sales are excluded from ESL
    if cust_cc and rep_cc and cust_cc == rep_cc:
        return CAT_EXCLUDED, EXCL_DOMESTIC

    # Non-EU exports are excluded from ESL (XI is allowed for goods under Windsor Framework)
    if cust_cc and cust_cc not in EU27_COUNTRIES and cust_cc != "XI":
        return CAT_EXCLUDED, EXCL_NON_EU

    # Check explicit / inferred category tokens
    combined = " ".join(x for x in (raw_cat, tx_type, supply_type, vat_code) if x)

    if any(k in combined for k in ("excluded", "domestic", "export", "non_eu", "out_of_scope", "exempt_dom")):
        if "domestic" in combined:
            return CAT_EXCLUDED, EXCL_DOMESTIC
        if "export" in combined or "non_eu" in combined:
            return CAT_EXCLUDED, EXCL_NON_EU
        return CAT_EXCLUDED, EXCL_OUT_OF_SCOPE

    if raw_cat in ("t", "tri", "triangulation") or any(k in combined for k in ("triangulation", "triang", "art_141", "art141", "trojstronn")):
        return CAT_TRIANGULATION, ""

    if raw_cat in ("s", "svc", "service", "services") or any(
        k in combined for k in ("service", "services", "b2b_service", "reverse_charge", "art_44", "art44", "art_28b", "uslug", "rc_svc")
    ):
        # XI (Northern Ireland) is EU-aligned for goods only, not services
        if cust_cc == "XI":
            return CAT_EXCLUDED, EXCL_NON_EU
        return CAT_SERVICES, ""

    if raw_cat in ("g", "goods", "ics", "wdt", "ic_supply") or any(
        k in combined for k in ("goods", "ics", "wdt", "intra_community", "dispatch", "towar", "art_138", "art138")
    ):
        return CAT_GOODS, ""

    # If customer country is EU-27 and nothing else was specified, default to Goods (G)
    if cust_cc in EU27_COUNTRIES or cust_cc == "XI":
        return CAT_GOODS, ""

    return CAT_EXCLUDED, EXCL_OUT_OF_SCOPE


# ---------------------------------------------------------------------------
# Column auto-detection & DataFrame normalization for CSV / Excel uploads
# ---------------------------------------------------------------------------

_SALES_ALIASES: dict[str, tuple[str, ...]] = {
    "document_number": ("document_number", "doc_no", "invoice_number", "invoice_no", "belnr", "xblnr", "document", "nr_dokumentu", "faktura"),
    "posting_date": ("posting_date", "invoice_date", "budat", "bldat", "date", "data", "data_ksiegowania"),
    "period": ("period", "reporting_period", "month", "okres", "miesiac"),
    "company_code": ("company_code", "bukrs", "entity", "spolka"),
    "customer_name": ("customer_name", "partner_name", "customer", "counterparty", "name1", "kontrahent"),
    "customer_vat_id": ("customer_vat_id", "partner_vat_id", "vat_id", "stceg", "nip", "tax_id", "buyer_vat_id", "vat_number"),
    "customer_country": ("customer_country", "partner_country", "destination_country", "country", "land1", "kraj_kontrahenta", "dest_country"),
    "customer_type": ("customer_type", "buyer_type", "segment", "typ_klienta"),
    "transaction_type": ("transaction_type", "tx_type", "supply_type", "esl_category", "category", "type", "typ_transakcji", "kategoria"),
    "vat_code": ("vat_code", "tax_code", "mwskz", "kod_vat"),
    "net_amount": ("net_amount", "net_value", "amount", "amount_eur", "invoice_value", "tax_base", "hwbas", "kwota_netto", "wartosc"),
    "currency": ("currency", "waers", "ccy", "waluta"),
    "flow": ("flow", "direction", "side", "kierunek"),
    "description": ("description", "item_description", "sgtxt", "opis"),
}

_INTRASTAT_ALIASES: dict[str, tuple[str, ...]] = {
    "document_number": ("document_number", "doc_no", "invoice_number", "belnr", "xblnr", "document", "nr_dokumentu"),
    "period": ("period", "reporting_period", "month", "okres"),
    "partner_vat_id": ("partner_vat_id", "customer_vat_id", "vat_id", "stceg", "counterparty_vat_id"),
    "destination_country": ("destination_country", "partner_country", "customer_country", "country", "kraj"),
    "supply_type": ("supply_type", "transaction_type", "esl_category", "category", "type", "typ_transakcji"),
    "cn8": ("cn8", "commodity_code", "cn_code", "stawn", "kod_cn8"),
    "invoice_value": ("invoice_value", "statistical_value", "net_amount", "net_value", "amount", "amount_eur", "wartosc"),
    "description": ("description", "opis"),
}


def _match_columns(columns: list[str], aliases: dict[str, tuple[str, ...]]) -> dict[str, str]:
    """Return {canonical_col: source_col} using case/punctuation-insensitive matching."""
    norm_map = {_clean_token(c): str(c) for c in columns}
    found: dict[str, str] = {}
    for canonical, candidates in aliases.items():
        for cand in candidates:
            if cand in norm_map:
                found[canonical] = norm_map[cand]
                break
    return found


def _to_float(series: pd.Series) -> pd.Series:
    if pd.api.types.is_numeric_dtype(series):
        return series.fillna(0.0).astype(float)
    cleaned = (
        series.astype(str)
        .str.replace(r"[\s\u00a0]", "", regex=True)
        .str.replace(",", ".", regex=False)
    )
    return pd.to_numeric(cleaned, errors="coerce").fillna(0.0).astype(float)


def normalize_sales_frame(df: pd.DataFrame) -> pd.DataFrame:
    """Normalize arbitrary sales CSV/Excel columns into canonical ESL input columns."""
    if df is None or df.empty:
        return pd.DataFrame(columns=list(_SALES_ALIASES))
    mapping = _match_columns(list(df.columns), _SALES_ALIASES)
    out = pd.DataFrame(index=df.index)
    for col in _SALES_ALIASES:
        src = mapping.get(col)
        if src is not None:
            out[col] = df[src]
        else:
            out[col] = ""
    out["net_amount"] = _to_float(out["net_amount"])
    if (out["customer_type"].astype(str).str.strip() == "").all():
        out["customer_type"] = "B2B"
    if (out["currency"].astype(str).str.strip() == "").all():
        out["currency"] = "EUR"
    if (out["flow"].astype(str).str.strip() == "").all():
        out["flow"] = "sales"
    # Infer customer_country from VAT ID prefix if blank
    blank_cc = out["customer_country"].astype(str).str.strip() == ""
    if blank_cc.any():
        inferred = out.loc[blank_cc, "customer_vat_id"].astype(str).str.strip().str.upper().str[:2]
        out.loc[blank_cc, "customer_country"] = inferred.map(lambda p: vat_prefix_to_iso(p) if p.isalpha() else "")
    return out.reset_index(drop=True)


def normalize_intrastat_frame(df: pd.DataFrame) -> pd.DataFrame:
    """Normalize an Intrastat Dispatches DataFrame into canonical columns."""
    if df is None or df.empty:
        return pd.DataFrame(columns=list(_INTRASTAT_ALIASES))
    mapping = _match_columns(list(df.columns), _INTRASTAT_ALIASES)
    out = pd.DataFrame(index=df.index)
    for col in _INTRASTAT_ALIASES:
        src = mapping.get(col)
        out[col] = df[src] if src is not None else ""
    out["invoice_value"] = _to_float(out["invoice_value"])
    return out.reset_index(drop=True)
