"""Excel report for the Intrastat module: readable description row above the technical field names."""

from __future__ import annotations

import io
from pathlib import Path

import pandas as pd
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from vat_mapper.intrastat.declaration import DESCRIPTIONS as DECL_DESC
from vat_mapper.intrastat.reference import country_rules_doc
from vat_mapper.intrastat.schema import FIELDS

HEADER_FILL = PatternFill("solid", fgColor="1F4E79")
HEADER_FONT = Font(color="FFFFFF", bold=True)
DESC_FILL = PatternFill("solid", fgColor="DDEBF7")
DESC_FONT = Font(italic=True, color="1F4E79")
SEV_FILL = {"ERROR": PatternFill("solid", fgColor="FFC7CE"), "WARNING": PatternFill("solid", fgColor="FFEB9C"),
            "INFO": PatternFill("solid", fgColor="DDEBF7")}
OK_FILL = PatternFill("solid", fgColor="C6EFCE")
DISCLAIMER = ("Portfolio demo - not legal or tax advice. Example data only. Country thresholds are a snapshot "
              "(see Country_rules for source and verification status per country). National portal file formats "
              "(XML/INSTAT, CSV layouts) differ and are out of scope: the CSV is a generic layout.")

GENERIC_DESC = {
    "check_id": "Check code", "title": "Check", "severity": "Severity", "root_cause": "Root-cause category",
    "row_id": "Row in the uploaded file", "field": "Field", "value": "Value found", "message": "What is wrong",
    "where_to_fix": "Where to fix (typical ERP location)", "lines": "Number of affected lines",
    "intrastat_dispatch_value": "Intrastat dispatches (national currency)", "esl_goods_value": "ESL goods value",
    "esl_services_value": "ESL services value", "esl_triangulation_value": "ESL triangulation value",
    "difference": "Difference (Intrastat - other)", "status": "Status", "likely_reasons": "Likely reasons",
    "intrastat_value": "Intrastat value (national currency)", "vat_return_value": "VAT return box value",
    "threshold": "Exemption threshold (national currency)", "threshold_year": "Threshold year",
    "threshold_data_status": "Threshold data status", "basis": "Threshold basis", "prior_year_value": "Prior-year value",
    "cumulative_value": "Cumulative value in data", "first_month": "First month", "last_month": "Last month",
    "triggered_month": "Month threshold exceeded", "obligation": "Obligation status", "note": "Note",
    "national_currency": "National currency", "value_nat": "Value in national currency", "period": "Period",
    "errors": "ERROR findings", "warnings": "WARNING findings", "infos": "INFO findings",
}


def _desc(col: str) -> str:
    if col in DECL_DESC:
        return DECL_DESC[col]
    if col in FIELDS:
        return FIELDS[col][0]
    return GENERIC_DESC.get(col, col.replace("_", " ").capitalize())


def write_sheet(writer, frame: pd.DataFrame, name: str, descriptions: bool = True, widths: int = 45) -> int:
    """Row 1 readable description, row 2 field name, data from row 3. Returns the header row number."""
    start = 1 if descriptions else 0
    frame.to_excel(writer, sheet_name=name, index=False, startrow=start)
    ws = writer.book[name]
    header = start + 1
    for idx, col in enumerate(frame.columns, start=1):
        if descriptions:
            cell = ws.cell(1, idx, _desc(str(col)))
            cell.fill, cell.font = DESC_FILL, DESC_FONT
            cell.alignment = Alignment(wrap_text=True, vertical="top")
        h = ws.cell(header, idx)
        h.fill, h.font = HEADER_FILL, HEADER_FONT
        values = [str(col)] + [str(v) for v in frame[col].head(200).tolist()]
        ws.column_dimensions[get_column_letter(idx)].width = min(max(10, max(len(v) for v in values) + 2), widths)
    if descriptions:
        ws.row_dimensions[1].height = 45
    ws.freeze_panes = ws.cell(header + 1, 1)
    if len(frame.columns):
        ws.auto_filter.ref = f"A{header}:{get_column_letter(len(frame.columns))}{header + len(frame)}"
    return header


def _colour(ws, header: int, frame: pd.DataFrame, column: str, mapping: dict):
    if column not in frame.columns:
        return
    col = list(frame.columns).index(column) + 1
    for r in range(header + 1, header + 1 + len(frame)):
        cell = ws.cell(r, col)
        fill = mapping.get(cell.value)
        if fill:
            cell.fill = fill


def country_rules_frame() -> pd.DataFrame:
    rows = []
    for c in country_rules_doc()["countries"]:
        rows.append({
            "code": c["code"], "name": c["name"], "currency": c["currency"], "threshold_year": c["threshold_year"],
            "arrivals_threshold": c["arrivals_threshold"], "dispatches_threshold": c["dispatches_threshold"],
            "threshold_data_status": c["threshold_status"], "basis": c.get("threshold_basis"),
            "special_rule": c.get("special_rule") or "", "simplified": c.get("simplified") or "",
            "next_year": (f"{c['next_year']['year']}: arrivals {c['next_year']['arrivals_threshold']:,}, dispatches "
                          f"{c['next_year']['dispatches_threshold']:,}") if c.get("next_year") else "",
            "portal": (c["portal"]["name"] + ("" if c["portal"]["status"] == "verified" else " (to verify)")) if c.get("portal") else "to verify",
            "delivery_terms_collected": {True: "yes", False: "no", None: "to verify"}[c.get("delivery_terms_collected")],
            "mode_of_transport_collected": {True: "yes", False: "no", None: "to verify"}[c.get("mode_of_transport_collected")],
            "official_source": next((s["url"] for s in c["sources"] if s["type"] == "official"), ""),
            "source_note": next((s["note"] for s in c["sources"] if s["type"] == "official"), c["sources"][0]["note"]),
        })
    return pd.DataFrame(rows)


def write_intrastat_report(result, path: str | Path | None = None) -> bytes:
    """result: IntrastatResult from pipeline.run_intrastat. Returns the workbook bytes (and writes it if path)."""
    findings = result.findings
    about = pd.DataFrame({"item": ["Module", "Lines analysed", "Reporting countries", "ERROR / WARNING / INFO",
                                   "Declaration lines", "Country rules snapshot", "Input notes", "Disclaimer"],
                          "value": ["AI VAT Tax-Code Mapper - Intrastat data quality, reconciliation and declaration (EU-27)",
                                    str(len(result.lines)), ", ".join(sorted(set(result.lines["reporting_country"]) - {""})),
                                    " / ".join(str(int((findings["severity"] == s).sum())) for s in ("ERROR", "WARNING", "INFO")),
                                    str(len(result.declaration)), country_rules_doc()["snapshot_date"],
                                    "; ".join(result.input_errors + result.input_warnings) or "none", DISCLAIMER]})
    from vat_mapper.intrastat.checks import summarize_findings

    buffer = io.BytesIO()
    with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
        about.to_excel(writer, sheet_name="About", index=False)
        ws = writer.book["About"]
        for cell in ws[1]:
            cell.fill, cell.font = HEADER_FILL, HEADER_FONT
        ws.column_dimensions["A"].width, ws.column_dimensions["B"].width = 26, 120
        for row in ws.iter_rows(min_row=2):
            row[1].alignment = Alignment(wrap_text=True, vertical="top")
        h = write_sheet(writer, result.root_cause_summary, "Root_causes")
        h = write_sheet(writer, summarize_findings(findings), "Checks")
        _colour(writer.book["Checks"], h, summarize_findings(findings), "severity", SEV_FILL)
        h = write_sheet(writer, findings, "Findings")
        _colour(writer.book["Findings"], h, findings, "severity", SEV_FILL)
        h = write_sheet(writer, result.thresholds, "Thresholds")
        if result.esl_recon is not None:
            h = write_sheet(writer, result.esl_recon, "ESL_reconciliation")
            _colour(writer.book["ESL_reconciliation"], h, result.esl_recon, "status", {"Match": OK_FILL, "Difference": SEV_FILL["ERROR"]})
        if result.vat_recon is not None:
            h = write_sheet(writer, result.vat_recon, "VAT_return_recon")
            _colour(writer.book["VAT_return_recon"], h, result.vat_recon, "status", {"Match": OK_FILL, "Difference": SEV_FILL["ERROR"]})
        write_sheet(writer, result.declaration, "Declaration_all")
        for country in sorted(set(result.declaration["reporting_country"])):
            write_sheet(writer, result.declaration[result.declaration["reporting_country"] == country], f"Decl_{country}")
        lines = result.lines.copy()
        lines["document_date"] = lines["document_date"].dt.strftime("%Y-%m-%d")
        write_sheet(writer, lines, "Lines")
        write_sheet(writer, country_rules_frame(), "Country_rules", widths=60)
    data = buffer.getvalue()
    if path:
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        Path(path).write_bytes(data)
    return data
