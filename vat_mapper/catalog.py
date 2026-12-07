"""Load and look up a tax-code catalog (the small ERP-style table of one country)."""

from __future__ import annotations

from pathlib import Path

import pandas as pd

from vat_mapper.models import TaxCode

# Default location of the catalog shipped with the project.
# The default catalog is now chosen by the country module (countries/<CC>/tax_codes.csv).
# This constant is kept only as the Polish default for backwards compatibility.
DEFAULT_CATALOG_PATH = (
    Path(__file__).resolve().parent.parent / "countries" / "PL" / "tax_codes.csv"
)


def load_catalog(path: str | Path | None = None) -> dict[str, TaxCode]:
    """Read the CSV catalog and return a dict keyed by tax code, e.g. 'AWDT'."""

    catalog_path = Path(path) if path else DEFAULT_CATALOG_PATH
    if not catalog_path.exists():
        raise FileNotFoundError(f"Tax-code catalog not found: {catalog_path}")

    frame = pd.read_csv(catalog_path, dtype=str).fillna("")
    # Version 1 of the project called this column 'jpk_v7_boxes'. Accept both names.
    if "return_boxes" not in frame.columns and "jpk_v7_boxes" in frame.columns:
        frame = frame.rename(columns={"jpk_v7_boxes": "return_boxes"})
    catalog: dict[str, TaxCode] = {}

    for row in frame.to_dict(orient="records"):
        code = str(row["code"]).strip().upper()
        catalog[code] = TaxCode(
            code=code,
            rate=float(row["rate"]),
            side=str(row["side"]).strip().lower(),
            treatment=str(row["treatment"]).strip().lower(),
            description_en=str(row["description_en"]).strip(),
            description_pl=str(row["description_pl"]).strip(),
            return_boxes=str(row["return_boxes"]).strip(),
            notes=str(row["notes"]).strip(),
            valid_from=str(row.get("valid_from", "")).strip(),
            valid_to=str(row.get("valid_to", "")).strip(),
        )

    if not catalog:
        raise ValueError(f"Tax-code catalog is empty: {catalog_path}")

    return catalog


def codes_for(catalog: dict[str, TaxCode], *, side: str, treatment: str) -> list[str]:
    """Return catalog codes that match a transaction side and a VAT treatment."""

    side = side.lower()
    treatment = treatment.lower()
    return [
        item.code
        for item in catalog.values()
        if item.side == side and item.treatment == treatment
    ]
