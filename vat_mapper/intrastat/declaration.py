"""Aggregate validated lines into declaration lines per reporting country (standard aggregation key)."""

from __future__ import annotations

import pandas as pd

from vat_mapper.intrastat.checks import add_national_value
from vat_mapper.intrastat.reference import VALID_PARTNERS

AGGREGATION_KEY = ["reporting_country", "period", "flow", "partner_country", "cn8", "nature_of_transaction",
                   "mode_of_transport", "delivery_terms", "country_of_origin", "partner_vat_id"]
DECLARATION_COLUMNS = AGGREGATION_KEY + ["net_mass_kg", "supplementary_qty", "invoice_value_national", "statistical_value",
                                         "national_currency", "source_lines", "lines_with_errors"]
DESCRIPTIONS = {
    "reporting_country": "Reporting Member State", "period": "Reference period (YYYY-MM)",
    "flow": "Flow (arrival / dispatch)", "partner_country": "Partner Member State",
    "cn8": "CN8 commodity code", "nature_of_transaction": "Nature of transaction (2-digit)",
    "mode_of_transport": "Mode of transport", "delivery_terms": "Delivery terms (Incoterms)",
    "country_of_origin": "Country of origin", "partner_vat_id": "Partner VAT ID (dispatches)",
    "net_mass_kg": "Net mass (kg)", "supplementary_qty": "Supplementary units",
    "invoice_value_national": "Invoice value (national currency)", "statistical_value": "Statistical value (if collected)",
    "national_currency": "National currency", "source_lines": "Number of source lines",
    "lines_with_errors": "Source lines with ERROR findings (fix before filing)",
}


def eligible_mask(frame: pd.DataFrame) -> pd.Series:
    """Lines that belong in an Intrastat declaration (not whether they are error-free)."""
    rc, pc = frame["reporting_country"], frame["partner_country"]
    moved = ~((frame["ship_from_country"] != "") & (frame["ship_to_country"] != "")
              & (frame["ship_from_country"] != rc) & (frame["ship_to_country"] != rc))
    return (frame["flow"].isin(["arrival", "dispatch"]) & pc.isin(VALID_PARTNERS) & (pc != rc)
            & (frame["invoice_value"].fillna(0) >= 0) & moved & (frame["process"] != "REP")
            & frame["document_date"].notna()
            & (frame["doc_kind"] != "service" if "doc_kind" in frame else True))


def build_declaration(lines: pd.DataFrame, findings: pd.DataFrame | None = None, exclude_errors: bool = False) -> pd.DataFrame:
    if lines is None or lines.empty:
        return pd.DataFrame(columns=DECLARATION_COLUMNS)
    frame = add_national_value(lines)
    frame = frame[eligible_mask(frame)].copy()
    err_rows = set()
    if findings is not None and not findings.empty:
        err_rows = set(findings.loc[findings["severity"] == "ERROR", "row_id"].dropna().astype(int))
    frame["has_error"] = frame["row_id"].isin(err_rows)
    if exclude_errors:
        frame = frame[~frame["has_error"]]
    frame.loc[frame["flow"] == "arrival", "partner_vat_id"] = ""
    for col in AGGREGATION_KEY:
        frame[col] = frame[col].fillna("").astype(str)
    if frame.empty:
        return pd.DataFrame(columns=DECLARATION_COLUMNS)
    out = frame.groupby(AGGREGATION_KEY, as_index=False, dropna=False).agg(
        net_mass_kg=("net_mass_kg", "sum"), supplementary_qty=("supplementary_qty", "sum"),
        invoice_value_national=("value_nat", lambda s: s.sum(min_count=1)),
        statistical_value=("statistical_value", lambda s: s.sum(min_count=1)),
        national_currency=("national_currency", "first"), source_lines=("row_id", "size"),
        lines_with_errors=("has_error", "sum"))
    out["net_mass_kg"] = out["net_mass_kg"].round(3)
    out["invoice_value_national"] = out["invoice_value_national"].round(2)
    return out[DECLARATION_COLUMNS].sort_values(AGGREGATION_KEY).reset_index(drop=True)


def declaration_csv(declaration: pd.DataFrame, sep: str = ";") -> bytes:
    """Generic CSV (not a national portal format). Semicolon + decimal point, UTF-8 with BOM for Excel."""
    return declaration.to_csv(index=False, sep=sep).encode("utf-8-sig")
