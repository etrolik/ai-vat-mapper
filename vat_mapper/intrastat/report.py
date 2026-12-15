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
    # v3.6.1 - decision, net mass, completeness
    "intrastat_decision": "Intrastat decision (code)", "decision_reason": "Reason (code)",
    "decision_text": "Intrastat decision", "decision_reason_text": "Why", "decision_kind": "Kind of movement",
    "decision_month": "Month the threshold was exceeded", "flow_source": "Where the flow comes from (file / derived)",
    "flow_derived": "Flow derived from document type / process / ship countries", "flow_derived_from": "Derivation source",
    "doc_kind": "Document kind (sale, purchase, transfer, return, service ...)",
    "qty_base": "Quantity in base unit", "expected_net_kg": "Expected net mass (kg)", "expected_gross_kg": "Expected gross mass (kg)",
    "mass_diff_kg": "Reported minus expected (kg)", "mass_diff_pct": "Difference in % of expected", "mass_cause": "Likely cause (code)",
    "mass_cause_text": "Likely cause", "kg_per_base_unit": "Reported kg per base unit",
    "lines_checked": "Lines with computable expected mass", "lines_with_difference": "Lines with a difference",
    "reported_kg": "Reported net mass (kg)", "expected_kg": "Expected net mass (kg)", "over_reported_kg": "Over-reported kg",
    "under_reported_kg": "Under-reported kg", "net_difference_kg": "Net difference (kg)",
    "invoice_key": "Invoice (source document)", "required_lines": "Lines requiring Intrastat", "reported_lines": "Reported lines",
    "required_value": "Value requiring Intrastat (document currency)", "reported_value": "Reported value",
    "matched_by": "Matched by key", "matched_key": "Matched by key", "line_status": "Line status",
    "reported_cn8": "CN8 as reported", "reported_required_lines": "Required lines reported",
    "required_value_nat": "Value requiring Intrastat (national currency)", "reported_value_nat": "Reported value (national currency)",
    "coverage_pct": "Coverage % (reported / required)", "not_reported_value_nat": "Not reported (national currency)",
    "over_reported_value_nat": "Reported but not required (national currency)",
    "level": "Level (invoice / CN8 / line)", "invoice_kg": "Net kg on the invoice lines (expected where computable)",
    "delivery_net_kg": "Delivery net weight (kg)", "kg_diff": "Reported minus invoice (kg)", "cause": "Attributed cause",
    "status_text": "Status", "total": "Total",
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


def write_intrastat_report(result, path: str | Path | None = None, lang: str = "en") -> bytes:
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
        _extra_sheets(writer, result, lines, lang)
        write_sheet(writer, lines.drop(columns=[c for c in ("rep_ids",) if c in lines]), "Lines")
        write_sheet(writer, country_rules_frame(), "Country_rules", widths=60)
    data = buffer.getvalue()
    if path:
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        Path(path).write_bytes(data)
    return data


DECISION_FILL = {"ARRIVAL_REQUIRED": PatternFill("solid", fgColor="C6EFCE"), "DISPATCH_REQUIRED": PatternFill("solid", fgColor="C6EFCE"),
                 "BELOW_THRESHOLD": PatternFill("solid", fgColor="DDEBF7"), "NOT_APPLICABLE": PatternFill("solid", fgColor="EDEDED"),
                 "CHECK_MANUALLY": PatternFill("solid", fgColor="FFEB9C")}


def _extra_sheets(writer, result, lines: pd.DataFrame, lang: str) -> None:
    """v3.6.1 sheets: per-line decision, decision summary, net mass, completeness and invoice kg reconciliation."""
    from vat_mapper.intrastat.completeness import kg_drilldown
    from vat_mapper.intrastat.completeness import text as cmp_text
    from vat_mapper.intrastat.decision import decision_summary, localize
    from vat_mapper.intrastat.mass import text as mass_text

    if "intrastat_decision" not in lines:
        return
    loc = localize(lines, lang)
    dec_cols = ["row_id", "document_id", "line_no", "invoice_number", "reporting_country", "partner_country", "flow",
                "flow_source", "document_type", "cn8", "invoice_value", "intrastat_decision", "decision_text", "decision_reason_text"]
    dec = loc[[c for c in dec_cols if c in loc]]
    h = write_sheet(writer, dec, "Line_decisions", widths=70)
    _colour(writer.book["Line_decisions"], h, dec, "intrastat_decision", DECISION_FILL)
    write_sheet(writer, decision_summary(lines, lang), "Decision_summary")
    if "expected_net_kg" in lines and lines["expected_net_kg"].notna().any():
        m_cols = ["row_id", "document_id", "line_no", "cn8", "material_id", "quantity", "quantity_uom", "base_uom", "uom_numerator",
                  "uom_denominator", "qty_base", "net_weight_per_unit", "gross_weight_per_unit", "weight_unit", "expected_net_kg",
                  "net_mass_kg", "mass_diff_kg", "mass_diff_pct", "mass_cause"]
        m = lines[lines["mass_cause"] != "NOT_COMPUTABLE"][[c for c in m_cols if c in lines]].copy()
        m["mass_cause_text"] = m["mass_cause"].map(lambda c: mass_text(f"cause_{c}", lang))
        write_sheet(writer, m, "Net_mass")
        if result.mass is not None:
            write_sheet(writer, result.mass, "Net_mass_summary")
    comp = result.completeness or {}
    inv = comp.get("invoices")
    if inv is not None and not inv.empty:
        inv = inv.assign(status_text=inv["status"].map(lambda s: cmp_text(f"st_{s}", lang)))
        write_sheet(writer, inv, "Completeness_invoices")
        cl = lines[[c for c in ("row_id", "document_id", "line_no", "invoice_number", "fi_document", "delivery_id", "cn8",
                                "reported_cn8", "invoice_value", "reported_value", "intrastat_decision", "line_status",
                                "matched_key") if c in lines]].copy()
        cl["line_status"] = cl["line_status"].map(lambda s: cmp_text(f"ln_{s}", lang) if s else "")
        cl["matched_key"] = cl["matched_key"].map(lambda k: cmp_text(f"key_{k}", lang) if k else cmp_text("key_none", lang))
        write_sheet(writer, cl, "Completeness_lines")
        write_sheet(writer, comp["coverage"], "Coverage")
    kg = kg_drilldown(comp, lang)
    if not kg.empty:
        h = write_sheet(writer, kg, "Invoice_kg_recon", widths=60)
        ws = writer.book["Invoice_kg_recon"]
        status_col = list(kg.columns).index("status") + 1
        level_col = list(kg.columns).index("level") + 1
        for r in range(h + 1, h + 1 + len(kg)):
            st = ws.cell(r, status_col).value
            if st:
                ws.cell(r, status_col).fill = OK_FILL if st in (cmp_text("kg_MATCH", "en"), cmp_text("kg_MATCH", "pl")) else SEV_FILL["ERROR"]
            if ws.cell(r, level_col).value in ("Invoice", "Faktura"):
                for c in range(1, len(kg.columns) + 1):
                    ws.cell(r, c).font = Font(bold=True)
