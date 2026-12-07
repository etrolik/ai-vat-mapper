"""Read invoice lines from a CSV or Excel file."""

from __future__ import annotations

from pathlib import Path

import pandas as pd

from vat_mapper.models import InvoiceLine

REQUIRED_COLUMNS = [
    "invoice_id",
    "line_no",
    "transaction_type",
    "document_date",
    "supplier_country",
    "customer_country",
    "b2b_b2c",
    "goods_or_services",
    "description",
    "net_amount",
]

OPTIONAL_COLUMNS = [
    "ship_from_country",
    "ship_to_country",
    "currency",
    "counterparty_vat_id",
    "is_example_data",
]


def load_invoices(path: str | Path) -> list[InvoiceLine]:
    """Load invoice lines from .csv, .xlsx or .xls."""

    file_path = Path(path)
    if not file_path.exists():
        raise FileNotFoundError(f"Invoice file not found: {file_path}")

    suffix = file_path.suffix.lower()
    if suffix == ".csv":
        frame = pd.read_csv(file_path, dtype=str)
    elif suffix in {".xlsx", ".xls"}:
        frame = pd.read_excel(file_path, dtype=str)
    else:
        raise ValueError(
            f"Unsupported file type '{suffix}'. Please use CSV or Excel."
        )

    frame = frame.fillna("")
    missing = [col for col in REQUIRED_COLUMNS if col not in frame.columns]
    if missing:
        raise ValueError(
            "Invoice file is missing required columns: " + ", ".join(missing)
        )

    lines: list[InvoiceLine] = []
    for row in frame.to_dict(orient="records"):
        amount_raw = str(row.get("net_amount", "")).strip().replace(",", ".")
        try:
            amount = float(amount_raw) if amount_raw else 0.0
        except ValueError as exc:
            raise ValueError(
                f"Invalid net_amount on invoice {row.get('invoice_id')}: {amount_raw}"
            ) from exc

        try:
            line_no = int(float(str(row.get("line_no", "1")).strip() or "1"))
        except ValueError:
            line_no = 1

        lines.append(
            InvoiceLine(
                invoice_id=str(row.get("invoice_id", "")).strip(),
                line_no=line_no,
                transaction_type=str(row.get("transaction_type", "")).strip().lower(),
                document_date=str(row.get("document_date", "")).strip(),
                supplier_country=str(row.get("supplier_country", "")).strip().upper(),
                customer_country=str(row.get("customer_country", "")).strip().upper(),
                ship_from_country=str(row.get("ship_from_country", "")).strip().upper(),
                ship_to_country=str(row.get("ship_to_country", "")).strip().upper(),
                b2b_b2c=str(row.get("b2b_b2c", "")).strip().upper(),
                goods_or_services=str(row.get("goods_or_services", "")).strip().lower(),
                description=str(row.get("description", "")).strip(),
                net_amount=amount,
                currency=str(row.get("currency", "PLN")).strip() or "PLN",
                counterparty_vat_id=str(row.get("counterparty_vat_id", "")).strip(),
                is_example_data=str(row.get("is_example_data", "YES")).strip() or "YES",
            )
        )

    if not lines:
        raise ValueError(f"No invoice lines found in {file_path}")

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
