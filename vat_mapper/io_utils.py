"""Read invoice lines from a CSV or Excel file (generic layout, ERP presets or any file via auto-mapping)."""

from __future__ import annotations

from pathlib import Path

from vat_mapper.erp_presets import INVOICE_OPTIONAL, INVOICE_REQUIRED, load_table
from vat_mapper.models import InvoiceLine
from vat_mapper.tabular import parse_number

REQUIRED_COLUMNS = list(INVOICE_REQUIRED)
OPTIONAL_COLUMNS = list(INVOICE_OPTIONAL)


def load_invoices(
    path: str | Path | bytes,
    preset: str = "auto",
    mapping: dict[str, str] | None = None,
    *,
    filename: str | None = None,
    sheet: str | int | None = None,
) -> list[InvoiceLine]:
    """Load invoice lines from .csv / .txt / .xlsx / .xls.

    preset: "auto" (detect from the headers), "generic", "sap_ecc", "sap_s4", "oracle_11i", "oracle_r12" or
    "other" (smart auto-mapping). mapping: a confirmed internal -> column mapping (overrides the preset).
    A row of readable descriptions above the header is detected and skipped.
    """

    if not isinstance(path, (bytes, bytearray)):
        file_path = Path(path)
        if not file_path.exists():
            raise FileNotFoundError(f"Invoice file not found: {file_path}")
    frame, check = load_table(path, "invoice", preset, mapping, filename=filename, sheet=sheet)
    if not check["ok"]:
        raise ValueError(
            "Invoice file is missing required columns: " + ", ".join(check["missing"])
            + ". Check the field mapping (field check) or pick another source system."
        )

    amounts = parse_number(frame["net_amount"])
    bad = amounts.isna() & (frame["net_amount"].astype(str).str.strip() != "")
    if bad.any():
        first = frame.loc[bad.idxmax()]
        raise ValueError(f"Invalid net_amount on invoice {first['invoice_id']}: {first['net_amount']}")
    frame = frame.assign(_amount=amounts.fillna(0.0))
    line_numbers = parse_number(frame["line_no"]).fillna(1).astype(int)
    frame = frame.assign(_line=line_numbers)
    for col in OPTIONAL_COLUMNS:
        if col not in frame.columns:
            frame[col] = ""

    lines: list[InvoiceLine] = []
    for row in frame.to_dict(orient="records"):
        lines.append(
            InvoiceLine(
                invoice_id=str(row["invoice_id"]).strip(),
                line_no=int(row["_line"]),
                transaction_type=str(row["transaction_type"]).strip().lower(),
                document_date=str(row["document_date"]).strip(),
                supplier_country=str(row["supplier_country"]).strip().upper(),
                customer_country=str(row["customer_country"]).strip().upper(),
                ship_from_country=str(row["ship_from_country"]).strip().upper(),
                ship_to_country=str(row["ship_to_country"]).strip().upper(),
                b2b_b2c=str(row["b2b_b2c"]).strip().upper(),
                goods_or_services=str(row["goods_or_services"]).strip().lower(),
                description=str(row["description"]).strip(),
                net_amount=float(row["_amount"]),
                currency=str(row["currency"]).strip() or "PLN",
                counterparty_vat_id=str(row["counterparty_vat_id"]).strip(),
                is_example_data=str(row["is_example_data"]).strip() or "YES",
            )
        )

    if not lines:
        raise ValueError(f"No invoice lines found in {filename or path}")

    return lines


# ---------------------------------------------------------------------------
# Generic sample: placeholders that are filled in for the selected country
# ---------------------------------------------------------------------------

HOME = "HOME"  # the reporting entity's country (the selected module)
EU_OTHER = "EU_OTHER"  # any other EU Member State
HOME_CURRENCY = "HOME_CCY"


def partner_eu_country(home: str) -> str:
    """A fixed 'other EU country' for the generic sample (never equal to home)."""
    return "DE" if home.upper() != "DE" else "FR"


def resolve_placeholders(lines: list[InvoiceLine], home: str, currency: str = "EUR") -> list[InvoiceLine]:
    """Replace HOME / EU_OTHER / HOME_CCY so one fictional file works for every country.

    Files without placeholders (e.g. the bespoke PL/DE/IE samples) are returned unchanged.
    Greece uses 'EL' as the prefix of VAT numbers, so a HOME VAT id becomes EL... there.
    """

    home = home.upper()
    other = partner_eu_country(home)
    vat_prefix = {"GR": "EL"}

    def country(value: str) -> str:
        if value == HOME:
            return home
        if value == EU_OTHER:
            return other
        return value

    def vat_id(value: str) -> str:
        if value.startswith(HOME):
            return vat_prefix.get(home, home) + value[len(HOME):]
        if value.startswith(EU_OTHER):
            return vat_prefix.get(other, other) + value[len(EU_OTHER):]
        return value

    for line in lines:
        line.supplier_country = country(line.supplier_country)
        line.customer_country = country(line.customer_country)
        line.ship_from_country = country(line.ship_from_country)
        line.ship_to_country = country(line.ship_to_country)
        line.counterparty_vat_id = vat_id(line.counterparty_vat_id)
        if line.currency == HOME_CURRENCY:
            line.currency = currency
    return lines
