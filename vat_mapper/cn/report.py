"""Localized results table and Excel export of the CN8 check (v3.10.0)."""

from __future__ import annotations

import io

import pandas as pd
from openpyxl import Workbook

from vat_mapper.cn import nomenclature as N
from vat_mapper.cn import texts as X
from vat_mapper.vatid.report import _sheet


def localized_frame(checked: pd.DataFrame, lang: str = "en") -> pd.DataFrame:
    """checked = nomenclature.check_frame(...). Hidden column _status keeps the status code for colouring."""
    lg = X.L(lang)
    if checked is None or checked.empty:
        return pd.DataFrame(columns=["_status"])
    su = checked["supplementary_unit"].map(lambda a: N.unit_label(a, lg) if a else "")
    causes = [X.cause_key(s, p, n) for s, p, n in zip(checked["status"], checked["supplementary_check"], checked["changes_next_year"])]
    return pd.DataFrame({
        "_status": checked["status"],
        X.ui("c_input", lg): checked["input_code"],
        X.ui("c_cn8", lg): checked["cn8"],
        X.ui("c_year", lg): checked["cn_year"],
        X.ui("c_status", lg): checked["status"].map(X.STATUS[lg]),
        X.ui("c_su", lg): su,
        X.ui("c_qty", lg): checked["supplementary_qty"].astype(str),
        X.ui("c_supp", lg): checked["supplementary_check"].map(X.SUPP[lg]).fillna(""),
        X.ui("c_succ", lg): checked["successors"],
        X.ui("c_pred", lg): checked["predecessors"],
        X.ui("c_next", lg): checked["changes_next_year"],
        X.ui("c_similar", lg): checked["similar_codes"],
        X.ui("c_desc", lg): checked["desc_pl" if lg == "pl" else "desc_en"],
        X.ui("c_cause", lg): [X.CAUSE[lg][c] for c in causes],
    })


def kpis(checked: pd.DataFrame) -> dict[str, int]:
    if checked is None or checked.empty:
        return {"total": 0, "valid": 0, "problem": 0, "supp": 0}
    return {"total": len(checked), "valid": int((checked["status"] == "VALID").sum()),
            "problem": int(checked["status"].isin(["EXPIRED", "NOT_YET_VALID", "NOT_IN_CN", "FORMAT"]).sum()),
            "supp": int(checked["supplementary_check"].isin(["MISSING", "NOT_EXPECTED"]).sum())}


def write_excel(checked: pd.DataFrame, lang: str = "en") -> bytes:
    lg = X.L(lang)
    frame = localized_frame(checked, lg)
    statuses = list(frame.pop("_status"))
    wb = Workbook()
    ws = wb.active
    ws.title = X.ui("sheet_results", lg)
    _sheet(ws, frame, X.ui("c_status", lg), statuses, X.COLOUR)
    about = pd.DataFrame([line.split("|", 1) for line in X.ui("about_rows", lg).split("\n")], columns=["", " "])
    _sheet(wb.create_sheet(X.ui("sheet_about", lg)), about)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
