"""Write the Excel report (line-by-line results + a summary sheet)."""

from __future__ import annotations

from collections import defaultdict
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from vat_mapper.countries import CountryConfig
from vat_mapper.erp_presets import (
    OTHER_KEY, PRESET_LABELS, default_descriptions, names_for, style_header, value_maps_for,
)
from vat_mapper.models import MappedLine

HEADER_FILL = PatternFill("solid", fgColor="1F4E79")
HEADER_FONT = Font(color="FFFFFF", bold=True)
OK_FILL = PatternFill("solid", fgColor="C6EFCE")
REVIEW_FILL = PatternFill("solid", fgColor="FFC7CE")
MOCK_FILL = PatternFill("solid", fgColor="FFF2CC")
THIN = Border(
    left=Side(style="thin", color="D9D9D9"),
    right=Side(style="thin", color="D9D9D9"),
    top=Side(style="thin", color="D9D9D9"),
    bottom=Side(style="thin", color="D9D9D9"),
)
WRAP = Alignment(wrap_text=True, vertical="top")

LINE_HEADERS = [
    "invoice_id",
    "line_no",
    "document_date",
    "transaction_type",
    "supplier_country",
    "customer_country",
    "ship_from_country",
    "ship_to_country",
    "b2b_b2c",
    "goods_or_services",
    "description",
    "net_amount",
    "currency",
    "counterparty_vat_id",
    "rule_treatment",
    "rule_notes",
    "suggested_tax_code",
    "suggested_rate",
    "catalog_description",
    "return_boxes",
    "return_boxes_status",
    "justification",
    "confidence",
    "llm_mode",
    "status",
    "flags",
    "is_example_data",
]


def write_report(
    results: list[MappedLine],
    output_path: str | Path,
    *,
    llm_mode: str,
    country: CountryConfig | None = None,
    preset: str = "generic",
    mapping: dict[str, str] | None = None,
    descriptions: bool | None = None,
    system_label: str = "",
) -> Path:
    """Create an .xlsx workbook and return the path that was written.

    preset / mapping: write the invoice and tax-code columns in an ERP's field names (BELNR, MWSKZ ...) or in
    the user's own column names. descriptions: a row of readable descriptions above the field-name row
    (default: on for ERP presets, off for the generic layout).
    """

    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)

    workbook = Workbook()
    with_desc = default_descriptions(preset, descriptions)
    _write_lines_sheet(workbook.active, results, country, preset, mapping, with_desc)
    label = PRESET_LABELS.get(preset, preset) if preset != OTHER_KEY or not system_label else system_label
    if system_label and preset != OTHER_KEY:
        label = f"{label} – {system_label}"
    _write_summary_sheet(workbook.create_sheet("Summary"), results, llm_mode, country, label)
    _write_disclaimer_sheet(workbook.create_sheet("Disclaimer"), llm_mode, country)

    workbook.save(path)
    return path


def _write_lines_sheet(sheet, results: list[MappedLine], country: CountryConfig | None = None,
                       preset: str = "generic", mapping: dict[str, str] | None = None,
                       with_desc: bool = False) -> None:
    sheet.title = "Mapped lines"
    names = names_for(preset, mapping)
    vmaps = value_maps_for(preset)
    header_row = 2 if with_desc else 1
    for col, header in enumerate(LINE_HEADERS, start=1):
        sheet.cell(header_row, col, names.get(header, header))
    style_header(sheet, LINE_HEADERS, with_desc)
    sheet.auto_filter.ref = f"A{header_row}:{get_column_letter(len(LINE_HEADERS))}{header_row}"

    def sys_value(field: str, value):
        return vmaps.get(field, {}).get(value, value)

    for row_idx, item in enumerate(results, start=header_row + 1):
        inv = item.invoice
        values = [
            inv.invoice_id,
            inv.line_no,
            inv.document_date,
            sys_value("transaction_type", inv.transaction_type),
            inv.supplier_country,
            inv.customer_country,
            inv.ship_from_country,
            inv.ship_to_country,
            inv.b2b_b2c,
            sys_value("goods_or_services", inv.goods_or_services),
            inv.description,
            inv.net_amount,
            inv.currency,
            inv.counterparty_vat_id,
            item.rule.treatment,
            item.rule.notes,
            item.final_code,
            item.final_rate,
            item.catalog_description,
            item.return_boxes,
            _box_status(country),
            item.suggestion.justification,
            round(item.suggestion.confidence, 2),
            item.suggestion.mode,
            item.status,
            " | ".join(item.flags),
            inv.is_example_data,
        ]
        for col, value in enumerate(values, start=1):
            cell = sheet.cell(row_idx, col, value)
            cell.border = THIN
            cell.alignment = WRAP
        status_cell = sheet.cell(row_idx, LINE_HEADERS.index("status") + 1)
        status_cell.fill = REVIEW_FILL if item.status != "OK" else OK_FILL
        mode_cell = sheet.cell(row_idx, LINE_HEADERS.index("llm_mode") + 1)
        if item.suggestion.mode == "MOCK":
            mode_cell.fill = MOCK_FILL
        amount_cell = sheet.cell(row_idx, LINE_HEADERS.index("net_amount") + 1)
        amount_cell.number_format = "#,##0.00"

    widths = {
        "A": 14, "B": 10, "C": 14, "D": 16, "E": 14, "F": 16,
        "G": 16, "H": 16, "I": 10, "J": 16, "K": 46, "L": 14,
        "M": 10, "N": 20, "O": 20, "P": 36, "Q": 16, "R": 14,
        "S": 40, "T": 28, "U": 44, "V": 12, "W": 12, "X": 24,
        "Y": 50, "Z": 16,
    }
    for col, width in widths.items():
        sheet.column_dimensions[col].width = width
    sheet.row_dimensions[header_row].height = 22
    for row in range(header_row + 1, len(results) + header_row + 1):
        sheet.row_dimensions[row].height = 48


def _write_summary_sheet(sheet, results: list[MappedLine], llm_mode: str, country: CountryConfig | None = None,
                         system_label: str = "Generic (current)") -> None:
    sheet["A1"] = "VAT mapping summary"
    sheet["A1"].font = Font(bold=True, size=14, color="1F4E79")
    sheet.merge_cells("A1:D1")

    ok_count = sum(1 for item in results if item.status == "OK")
    review_count = len(results) - ok_count
    total_net = sum(item.invoice.net_amount for item in results)

    rows = [
        ("Country module", f"{country.name_en} ({country.code}) – return: {country.return_name}" if country else "n/a"),
        (
            "Return boxes",
            (
                f"{country.return_boxes_label.upper()} – {country.return_boxes_note}"
                if country
                else "n/a"
            ),
        ),
        ("LLM mode", llm_mode + ("  – OFFLINE MOCK, not a live model" if llm_mode == "MOCK" else "")),
        ("Invoice lines", len(results)),
        ("Accepted (OK)", ok_count),
        ("Flagged for manual review (do weryfikacji ręcznej)", review_count),
        ("Total net amount", total_net),
        ("Field names / source system", system_label),
    ]
    sheet["A3"] = "Overview"
    sheet["A3"].font = Font(bold=True, size=12)
    for offset, (label, value) in enumerate(rows):
        sheet.cell(4 + offset, 1, label).font = Font(bold=True)
        cell = sheet.cell(4 + offset, 2, value)
        if label == "Total net amount":
            cell.number_format = "#,##0.00"

    # Totals by tax code
    start = 13
    sheet.cell(start, 1, "By suggested tax code").font = Font(bold=True, size=12)
    for col, header in enumerate(["tax_code", "lines", "net_amount", "return_boxes", "review_lines"], start=1):
        cell = sheet.cell(start + 1, col, header)
        cell.fill = HEADER_FILL
        cell.font = HEADER_FONT

    grouped: dict[str, list[MappedLine]] = defaultdict(list)
    for item in results:
        grouped[item.final_code or "(none)"].append(item)

    row = start + 2
    for code, items in sorted(grouped.items()):
        sheet.cell(row, 1, code)
        sheet.cell(row, 2, len(items))
        amount_cell = sheet.cell(row, 3, sum(i.invoice.net_amount for i in items))
        amount_cell.number_format = "#,##0.00"
        sheet.cell(row, 4, items[0].return_boxes)
        sheet.cell(row, 5, sum(1 for i in items if i.status != "OK"))
        row += 1

    row += 1
    sheet.cell(row, 1, "By rule treatment").font = Font(bold=True, size=12)
    row += 1
    for col, header in enumerate(["treatment", "lines", "net_amount", "review_lines"], start=1):
        cell = sheet.cell(row, col, header)
        cell.fill = HEADER_FILL
        cell.font = HEADER_FONT
    row += 1
    by_treatment: dict[str, list[MappedLine]] = defaultdict(list)
    for item in results:
        by_treatment[item.rule.treatment].append(item)
    for treatment, items in sorted(by_treatment.items()):
        sheet.cell(row, 1, treatment)
        sheet.cell(row, 2, len(items))
        amount_cell = sheet.cell(row, 3, sum(i.invoice.net_amount for i in items))
        amount_cell.number_format = "#,##0.00"
        sheet.cell(row, 4, sum(1 for i in items if i.status != "OK"))
        row += 1

    for col, width in {"A": 56, "B": 14, "C": 16, "D": 42, "E": 14}.items():
        sheet.column_dimensions[col].width = width


def _write_disclaimer_sheet(sheet, llm_mode: str, country: CountryConfig | None = None) -> None:
    sheet["A1"] = "Disclaimer"
    sheet["A1"].font = Font(bold=True, size=14, color="1F4E79")
    paragraphs = [
        "This workbook is the output of an educational portfolio project "
        "(AI-assisted VAT tax-code mapping). It is not tax advice and must not "
        "be used to file a VAT return or to post entries in a live ERP.",
        "The invoice lines and the tax-code catalog are fictional / indicative example data.",
        f"LLM mode used for this run: {llm_mode}."
        + (
            " MOCK means no external AI model was called. Suggestions come from "
            "deterministic rules plus a small keyword helper."
            if llm_mode == "MOCK"
            else " OPENAI means a language model proposed the tax code; every "
            "proposal was checked against the catalog and the rule engine."
        ),
        "Lines with status 'do weryfikacji ręcznej' must be reviewed by a person. "
        "Even an 'OK' line is only as good as this simplified rule set.",
        "Do not upload real invoices containing personal data to a public AI API "
        "without a legal basis and an appropriate data-processing agreement (RODO/GDPR).",
    ]
    if country is not None:
        source = country.rates_source
        paragraphs.append(
            f"Country module: {country.name_en} ({country.code}). Rates source: {source.get('url', 'n/a')} "
            f"(checked on {source.get('checked_on', 'n/a')}). {country.check_before_use}"
        )
        paragraphs.append(
            f"Return boxes: {country.return_boxes_label}. {country.return_boxes_note}"
        )
        if country.unverified:
            paragraphs.append("Not verified in this module: " + " ".join(f"• {item}" for item in country.unverified))
    for idx, text in enumerate(paragraphs, start=3):
        sheet.cell(idx, 1, text).alignment = Alignment(wrap_text=True, vertical="top")
        sheet.row_dimensions[idx].height = 48
    sheet.column_dimensions["A"].width = 110


def _box_status(country: CountryConfig | None) -> str:
    if country is None:
        return ""
    return "verified" if country.return_boxes_verified else "indicative (generic)"


def results_to_dataframe(results: list[MappedLine], country: CountryConfig | None = None):
    """Flat table of the results - used by the Streamlit demo and handy in notebooks."""

    import pandas as pd

    rows = []
    for item in results:
        inv = item.invoice
        rows.append(
            {
                "invoice_id": inv.invoice_id,
                "line_no": inv.line_no,
                "description": inv.description,
                "net_amount": inv.net_amount,
                "currency": inv.currency,
                "rule_treatment": item.rule.treatment,
                "suggested_tax_code": item.final_code,
                "suggested_rate": item.final_rate,
                "return_boxes": item.return_boxes,
                "return_boxes_status": _box_status(country),
                "confidence": round(item.suggestion.confidence, 2),
                "status": item.status,
                "flags": " | ".join(item.flags),
                "justification": item.suggestion.justification,
                "llm_mode": item.suggestion.mode,
            }
        )
    return pd.DataFrame(rows)
