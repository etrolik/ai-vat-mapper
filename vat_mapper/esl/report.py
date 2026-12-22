"""Localized views and formatted Excel workbook export for EC Sales List & 3-Way Check (v3.12.0)."""

from __future__ import annotations

import io

import pandas as pd
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from vat_mapper import __version__
from vat_mapper.esl import texts as X
from vat_mapper.esl.engine import EslResult


def localized_recon_frame(result: EslResult, lang: str = "en") -> pd.DataFrame:
    lg = X.L(lang)
    rows = []
    for r in result.recon_table.itertuples(index=False):
        cat_txt = X.ui("total_row", lg) if r.category == "TOTAL" else X.cat_label(r.category, lg)
        exp_txt = "—" if r.category == "TOTAL" else (X.ui("yes", lg) if r.expected_intrastat else X.ui("no", lg))
        rows.append({
            X.ui("c_category", lg): cat_txt,
            X.ui("c_vat_return", lg): round(float(r.vat_return), 2),
            X.ui("c_esl", lg): round(float(r.esl), 2),
            X.ui("c_intrastat", lg): round(float(r.intrastat), 2),
            X.ui("c_expected_int", lg): exp_txt,
            X.ui("c_diff_vat_esl", lg): round(float(r.diff_vat_esl), 2),
            X.ui("c_diff_esl_int", lg): round(float(r.diff_esl_intrastat), 2),
            X.ui("c_status", lg): X.recon_status_label(r.status, lg),
            "_status": r.status,
        })
    return pd.DataFrame(rows)


def localized_esl_frame(result: EslResult, lang: str = "en") -> pd.DataFrame:
    lg = X.L(lang)
    cols = [
        X.ui("c_period", lg), X.ui("c_form", lg), X.ui("c_vat_id", lg), X.ui("c_country", lg),
        X.ui("c_category", lg), X.ui("c_lines", lg), X.ui("c_amount", lg),
        X.ui("c_vat_status", lg), X.ui("c_blocker", lg), X.ui("c_consult", lg), "_status",
    ]
    if result.esl_summary.empty:
        return pd.DataFrame(columns=cols)
    rows = []
    for r in result.esl_summary.itertuples(index=False):
        rows.append({
            X.ui("c_period", lg): r.period,
            X.ui("c_form", lg): r.form_name,
            X.ui("c_vat_id", lg): r.customer_vat_id,
            X.ui("c_country", lg): r.customer_country,
            X.ui("c_category", lg): X.cat_label(r.esl_category, lg),
            X.ui("c_lines", lg): int(r.line_count),
            X.ui("c_amount", lg): round(float(r.net_amount), 2),
            X.ui("c_vat_status", lg): X.vat_status_label(r.vat_id_status, lg),
            X.ui("c_blocker", lg): X.ui("yes", lg) if r.filing_blocker else X.ui("no", lg),
            X.ui("c_consult", lg): r.vies_consultation_number,
            "_status": r.vat_id_status,
        })
    return pd.DataFrame(rows, columns=cols)


def localized_lines_frame(result: EslResult, lang: str = "en") -> pd.DataFrame:
    lg = X.L(lang)
    cols = [
        X.ui("c_doc", lg), X.ui("c_period", lg), X.ui("c_customer", lg), X.ui("c_country", lg),
        X.ui("c_vat_id", lg), X.ui("c_tx_type", lg), X.ui("c_category", lg),
        X.ui("c_excl_reason", lg), X.ui("c_amount", lg), X.ui("c_vat_status", lg),
        X.ui("c_consult", lg), "_status",
    ]
    if result.lines.empty:
        return pd.DataFrame(columns=cols)
    rows = []
    for r in result.lines.itertuples(index=False):
        rows.append({
            X.ui("c_doc", lg): r.document_number,
            X.ui("c_period", lg): r.period,
            X.ui("c_customer", lg): r.customer_name,
            X.ui("c_country", lg): r.customer_country,
            X.ui("c_vat_id", lg): r.normalized_vat_id or r.customer_vat_id,
            X.ui("c_tx_type", lg): r.transaction_type,
            X.ui("c_category", lg): X.cat_label(r.esl_category, lg),
            X.ui("c_excl_reason", lg): X.excl_label(r.exclusion_reason, lg),
            X.ui("c_amount", lg): round(float(r.net_amount), 2),
            X.ui("c_vat_status", lg): X.vat_status_label(r.vat_id_status, lg),
            X.ui("c_consult", lg): r.vies_consultation_number,
            "_status": r.vat_id_status,
        })
    return pd.DataFrame(rows, columns=cols)


def localized_findings_frame(result: EslResult, lang: str = "en") -> pd.DataFrame:
    lg = X.L(lang)
    cols = [
        X.ui("c_severity", lg), X.ui("c_code", lg), X.ui("c_category", lg),
        X.ui("c_impact", lg), X.ui("c_docs", lg), X.ui("c_vat_id", lg),
        X.ui("c_cause", lg), X.ui("c_fix", lg), "_status",
    ]
    if not result.findings:
        return pd.DataFrame(columns=cols)
    rows = []
    for f in result.findings:
        rows.append({
            X.ui("c_severity", lg): X.severity_label(f.severity, lg),
            X.ui("c_code", lg): f.code,
            X.ui("c_category", lg): f.category if f.category == "ALL" else X.cat_label(f.category, lg),
            X.ui("c_impact", lg): round(float(f.amount_impact), 2),
            X.ui("c_docs", lg): f.documents,
            X.ui("c_vat_id", lg): f.vat_id,
            X.ui("c_cause", lg): f.root_cause_pl if lg == "pl" else f.root_cause_en,
            X.ui("c_fix", lg): f.fix_pl if lg == "pl" else f.fix_en,
            "_status": f.severity,
        })
    return pd.DataFrame(rows, columns=cols)


def _write_sheet(
    ws,
    frame: pd.DataFrame,
    colour_col: str | None = None,
    statuses: list[str] | None = None,
) -> None:
    ws.append(list(frame.columns))
    for cell in ws[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="1F4E78")
        cell.alignment = Alignment(wrap_text=True, vertical="top")
    idx = list(frame.columns).index(colour_col) + 1 if colour_col and colour_col in frame.columns else None
    for i, row in enumerate(frame.itertuples(index=False), start=2):
        ws.append(["" if (isinstance(v, float) and pd.isna(v)) else v for v in row])
        if idx and statuses and i - 2 < len(statuses):
            colour = X.COLOUR.get(statuses[i - 2])
            if colour:
                ws.cell(row=i, column=idx).fill = PatternFill("solid", fgColor=colour.lstrip("#"))
    for j, col in enumerate(frame.columns, start=1):
        width = max([len(str(col))] + [len(str(v)) for v in frame[col].head(200)])
        ws.column_dimensions[get_column_letter(j)].width = min(max(12, width + 2), 65)
    ws.freeze_panes = "A2"


def write_excel(result: EslResult, lang: str = "en") -> bytes:
    """Export a formatted 5-sheet Excel workbook (EN / PL) for ESL & 3-Way Reconciliation."""
    lg = X.L(lang)
    wb = Workbook()

    # Sheet 1: Summary & 3-Way Reconciliation
    recon_df = localized_recon_frame(result, lg)
    recon_statuses = list(recon_df.pop("_status"))
    ws1 = wb.active
    ws1.title = X.ui("sheet_summary", lg)
    _write_sheet(ws1, recon_df, X.ui("c_status", lg), recon_statuses)

    # Sheet 2: EC Sales List (aggregated)
    esl_df = localized_esl_frame(result, lg)
    esl_statuses = list(esl_df.pop("_status"))
    _write_sheet(wb.create_sheet(X.ui("sheet_esl", lg)), esl_df, X.ui("c_vat_status", lg), esl_statuses)

    # Sheet 3: Line-Level Detail & VAT ID Check
    lines_df = localized_lines_frame(result, lg)
    lines_statuses = list(lines_df.pop("_status"))
    _write_sheet(wb.create_sheet(X.ui("sheet_lines", lg)), lines_df, X.ui("c_vat_status", lg), lines_statuses)

    # Sheet 4: Discrepancies & Root Causes
    find_df = localized_findings_frame(result, lg)
    find_statuses = list(find_df.pop("_status"))
    _write_sheet(wb.create_sheet(X.ui("sheet_findings", lg)), find_df, X.ui("c_severity", lg), find_statuses)

    # Sheet 5: About & Disclaimer
    about_text = X.ui("about_rows", lg, version=__version__)
    about_df = pd.DataFrame([line.split("|", 1) for line in about_text.splitlines()], columns=["Item", "Details"] if lg == "en" else ["Pozycja", "Szczegóły"])
    _write_sheet(wb.create_sheet(X.ui("sheet_about", lg)), about_df)

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
