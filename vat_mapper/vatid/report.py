"""Results table and Excel export (with evidence) of the VAT ID check (v3.10.0)."""

from __future__ import annotations

import io

import pandas as pd
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from vat_mapper.vatid import texts as X

COLUMNS = ["vat_id", "country", "status", "offline_status", "offline_reason", "name", "address", "request_date",
           "consultation_number", "requester", "error_code", "source", "cause", "checked_at", "attempts"]
_HEAD = {"vat_id": "c_vat", "country": "c_country", "status": "c_status", "offline_status": "c_offline", "offline_reason": "c_reason",
         "name": "c_name", "address": "c_address", "request_date": "c_date", "consultation_number": "c_consult",
         "requester": "c_requester", "error_code": "c_error", "source": "c_source", "cause": "c_cause", "checked_at": "c_checked",
         "attempts": "c_attempts"}


def _d(r) -> dict:
    return r if isinstance(r, dict) else r.to_dict()


def raw_frame(results) -> pd.DataFrame:
    rows = [_d(r) for r in results]
    frame = pd.DataFrame(rows)
    for c in COLUMNS:
        if c not in frame:
            frame[c] = ""
    frame["cause"] = [X.cause_key(s, o) for s, o in zip(frame["status"], frame["offline_status"])]
    return frame[COLUMNS]


def localized_frame(results, lang: str = "en") -> pd.DataFrame:
    """Display / export table in one language (status codes kept in the hidden column _status for colouring)."""
    lg = X.L(lang)
    raw = raw_frame(results)
    out = pd.DataFrame({
        "_status": raw["status"],
        X.ui("c_vat", lg): raw["vat_id"],
        X.ui("c_country", lg): raw["country"],
        X.ui("c_status", lg): raw["status"].map(X.STATUS[lg]).fillna(raw["status"]),
        X.ui("c_offline", lg): raw["offline_status"].map(X.OFFLINE[lg]).fillna(raw["offline_status"]),
        X.ui("c_reason", lg): raw["offline_reason"].map(X.REASON[lg]).fillna(raw["offline_reason"]),
        X.ui("c_name", lg): raw["name"],
        X.ui("c_address", lg): raw["address"],
        X.ui("c_date", lg): raw["request_date"],
        X.ui("c_consult", lg): raw["consultation_number"],
        X.ui("c_requester", lg): raw["requester"],
        X.ui("c_error", lg): [X.error_text(c, lg) for c in raw["error_code"]],
        X.ui("c_source", lg): raw["source"].map(X.SOURCE[lg]).fillna(raw["source"]),
        X.ui("c_cause", lg): raw["cause"].map(X.CAUSE[lg]).fillna(""),
        X.ui("c_checked", lg): raw["checked_at"],
        X.ui("c_attempts", lg): raw["attempts"],
    })
    return out


def kpis(results) -> dict[str, int]:
    raw = raw_frame(results)
    return {"total": len(raw), "valid": int((raw["status"] == "VALID").sum()), "invalid": int((raw["status"] == "INVALID").sum()),
            "typo": int((raw["offline_status"] == "CHECKSUM_ERROR").sum()), "format": int((raw["offline_status"] == "FORMAT_ERROR").sum()),
            "error": int((raw["status"] == "ERROR").sum())}


def _sheet(ws, frame: pd.DataFrame, colour_col: str | None = None, statuses: list[str] | None = None,
           colours: dict[str, str] | None = None) -> None:
    colours = X.COLOUR if colours is None else colours
    ws.append(list(frame.columns))
    for cell in ws[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="1F4E78")
        cell.alignment = Alignment(wrap_text=True, vertical="top")
    idx = list(frame.columns).index(colour_col) + 1 if colour_col in frame.columns else None
    for i, row in enumerate(frame.itertuples(index=False), start=2):
        ws.append(["" if (isinstance(v, float) and pd.isna(v)) else v for v in row])
        if idx and statuses:
            colour = colours.get(statuses[i - 2])
            if colour:
                ws.cell(row=i, column=idx).fill = PatternFill("solid", fgColor=colour.lstrip("#"))
    for j, col in enumerate(frame.columns, start=1):
        width = max([len(str(col))] + [len(str(v)) for v in frame[col].head(200)])
        ws.column_dimensions[get_column_letter(j)].width = min(max(10, width + 2), 60)
    ws.freeze_panes = "A2"


def write_excel(results, lang: str = "en") -> bytes:
    lg = X.L(lang)
    frame = localized_frame(results, lg)
    statuses = list(frame.pop("_status"))
    wb = Workbook()
    ws = wb.active
    ws.title = X.ui("sheet_results", lg)
    _sheet(ws, frame, X.ui("c_status", lg), statuses)
    ev_cols = [X.ui(k, lg) for k in ("c_vat", "c_status", "c_name", "c_address", "c_date", "c_consult", "c_requester")]
    evidence = frame.loc[[s in ("VALID", "INVALID") for s in statuses], ev_cols]
    _sheet(wb.create_sheet(X.ui("sheet_evidence", lg)), evidence)
    about = pd.DataFrame([line.split("|", 1) for line in X.ui("about_rows", lg).split("\n")], columns=["", " "])
    _sheet(wb.create_sheet(X.ui("sheet_about", lg)), about)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
