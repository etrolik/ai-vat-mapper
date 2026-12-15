"""Reconcile Intrastat with the EC Sales List (VIES recapitulative statement) and the VAT return."""

from __future__ import annotations

import pandas as pd

from vat_mapper.intrastat.checks import add_national_value
from vat_mapper.intrastat.declaration import eligible_mask
from vat_mapper.intrastat.schema import to_number

PROCESSING = {"41", "42", "51", "52"}
ESL_ALIASES = {
    "reporting_country": ["reporting_country", "country", "declarant_country"],
    "period": ["period", "month", "reporting_period"],
    "partner_vat_id": ["partner_vat_id", "vat_id", "customer_vat", "acquirer_vat_id"],
    "goods_value": ["goods_value", "goods", "supplies_of_goods", "value_goods", "l_goods"],
    "services_value": ["services_value", "services", "supplies_of_services"],
    "triangulation_value": ["triangulation_value", "triangular", "abc_value", "t_value"],
}
VAT_ALIASES = {
    "reporting_country": ["reporting_country", "country"],
    "period": ["period", "month"],
    "intra_eu_supplies_goods": ["intra_eu_supplies_goods", "intra_eu_supplies", "ic_supplies"],
    "intra_eu_acquisitions_goods": ["intra_eu_acquisitions_goods", "intra_eu_acquisitions", "ic_acquisitions"],
}
ESL_COLUMNS = ["reporting_country", "period", "partner_vat_id", "intrastat_dispatch_value", "esl_goods_value",
               "esl_services_value", "esl_triangulation_value", "difference", "status", "likely_reasons"]
VAT_COLUMNS = ["reporting_country", "period", "flow", "intrastat_value", "vat_return_value", "difference", "status", "likely_reasons"]


def _norm(frame: pd.DataFrame | None, aliases: dict[str, list[str]], numeric: list[str]) -> tuple[pd.DataFrame, list[str]]:
    if frame is None or frame.empty:
        return pd.DataFrame(columns=list(aliases)), []
    lower = {str(c).strip().lower(): c for c in frame.columns}
    out, missing = pd.DataFrame(index=frame.index), []
    for name, options in aliases.items():
        src = next((lower[o] for o in options if o in lower), None)
        if src is None:
            out[name] = 0.0 if name in numeric else ""
            if name not in numeric or name.startswith(("goods", "intra")):
                missing.append(name)
        else:
            out[name] = frame[src].map(to_number).fillna(0.0) if name in numeric else frame[src].astype(str).str.strip().str.upper()
    if "partner_vat_id" in out:
        out["partner_vat_id"] = out["partner_vat_id"].str.replace(r"[\s.\-]", "", regex=True)
    out["period"] = out["period"].astype(str).str.slice(0, 7)
    return out, missing


def _within(diff: float, base: float, abs_tol: float, rel_tol: float) -> bool:
    return abs(diff) <= max(abs_tol, abs(base) * rel_tol)


def reconcile_esl(lines: pd.DataFrame, esl: pd.DataFrame | None, abs_tol: float = 1.0, rel_tol: float = 0.005) -> pd.DataFrame:
    """Intrastat dispatch value (national currency) vs ESL goods value per reporting country, period, partner VAT ID."""
    esl_n, missing = _norm(esl, ESL_ALIASES, ["goods_value", "services_value", "triangulation_value"])
    if missing:
        raise ValueError("EC Sales List file is missing column(s): " + ", ".join(missing))
    frame = add_national_value(lines)
    frame = frame[eligible_mask(frame) | (frame["invoice_value"].fillna(0) < 0)]
    disp = frame[(frame["flow"] == "dispatch") & frame["period"].notna()].copy()
    disp["dup"] = disp.duplicated(["document_id", "line_no", "cn8", "invoice_value", "flow"], keep="first")
    key = ["reporting_country", "period", "partner_vat_id"]
    disp["pos_value"] = disp["value_nat"].where(disp["value_nat"] > 0, 0).fillna(0)
    disp["neg"] = disp["value_nat"] < 0
    disp["proc"] = disp["nature_of_transaction"].isin(PROCESSING)
    disp["sto"] = disp["process"].eq("STO")
    disp["call_off"] = disp["nature_of_transaction"].eq("32")
    disp["tri"] = disp["triangulation"].eq(True)
    disp["no_esl"] = disp["esl_flag"].eq(False)
    disp["fx"] = disp["value_nat"].isna()
    agg = disp.groupby(key, as_index=False).agg(
        intrastat_dispatch_value=("pos_value", "sum"), neg=("neg", "any"), proc=("proc", "any"),
        proc_value=("pos_value", lambda s: float(s[disp.loc[s.index, "proc"]].sum())),
        sto=("sto", "any"), call_off=("call_off", "any"), tri=("tri", "any"), no_esl=("no_esl", "any"), fx=("fx", "any"), dup=("dup", "any"))
    esl_agg = esl_n.groupby(key, as_index=False).agg(esl_goods_value=("goods_value", "sum"),
                                                    esl_services_value=("services_value", "sum"),
                                                    esl_triangulation_value=("triangulation_value", "sum"))
    merged = agg.merge(esl_agg, on=key, how="outer", indicator="side")
    for col in ("neg", "proc", "sto", "call_off", "tri", "no_esl", "fx", "dup"):
        merged[col] = merged[col].astype("boolean").fillna(False).astype(bool)
    rows = []
    for r in merged.itertuples(index=False):
        intra = float(r.intrastat_dispatch_value) if pd.notna(r.intrastat_dispatch_value) else 0.0
        goods = float(r.esl_goods_value) if pd.notna(r.esl_goods_value) else 0.0
        services = float(r.esl_services_value) if pd.notna(r.esl_services_value) else 0.0
        tri_v = float(r.esl_triangulation_value) if pd.notna(r.esl_triangulation_value) else 0.0
        diff = round(intra - goods, 2)
        reasons = []
        if r.side == "right_only":
            reasons.append("In ESL but no Intrastat dispatch: possible missing Intrastat lines, goods not physically "
                           "dispatched from this country (chain/triangulation), or flow below the Intrastat threshold")
            if services:
                reasons.append("ESL contains services (not in Intrastat)")
            if tri_v:
                reasons.append("Triangulation (intermediary) reported in ESL - no Intrastat for the middle party")
        elif r.side == "left_only":
            reasons.append("Intrastat dispatch without ESL entry: missing ESL line or VAT tax code not flagged for ESL")
            if r.proc:
                reasons.append("Goods sent for processing (NoT 4x/5x) - not a supply, normally not in ESL")
            if r.sto:
                reasons.append("Stock transfer - check if it is a transfer of own goods to be reported in ESL")
            if r.call_off:
                reasons.append("Call-off stock (NoT 32) - ESL reports the call-off stock arrangement separately")
        if r.side != "right_only" and r.side != "left_only" or not _within(diff, goods, abs_tol, rel_tol):
            if not r.partner_vat_id and r.side == "left_only":
                reasons.append("Intrastat lines without partner VAT ID cannot be matched to the ESL (fix customer master)")
            if r.dup:
                reasons.append("Duplicate lines in the Intrastat extract")
            if r.neg:
                reasons.append("Credit notes: negative values excluded from Intrastat but reduce the ESL")
            if r.proc and r.side == "both":
                reasons.append(f"Processing lines in Intrastat ({r.proc_value:,.2f}) not in ESL")
            if r.no_esl and r.side == "both":
                reasons.append("Some dispatch lines not flagged for ESL (VAT code)")
            if r.fx:
                reasons.append("Lines without exchange rate - value missing in national currency")
            if tri_v and r.side == "both":
                reasons.append("Triangulation value in ESL")
            if r.side == "both" and not _within(diff, goods, abs_tol, rel_tol) and len(reasons) == 0:
                reasons.append("Timing (invoice date vs movement month), exchange-rate type or missing lines")
        status = "Match" if _within(diff, goods, abs_tol, rel_tol) and r.side == "both" else "Difference"
        if status == "Match":
            reasons = []
        rows.append({"reporting_country": r.reporting_country, "period": r.period, "partner_vat_id": r.partner_vat_id,
                     "intrastat_dispatch_value": round(intra, 2), "esl_goods_value": round(goods, 2),
                     "esl_services_value": round(services, 2), "esl_triangulation_value": round(tri_v, 2),
                     "difference": diff, "status": status, "likely_reasons": "; ".join(dict.fromkeys(reasons))})
    return pd.DataFrame(rows, columns=ESL_COLUMNS).sort_values(["reporting_country", "period", "partner_vat_id"]).reset_index(drop=True)


def reconcile_vat_return(lines: pd.DataFrame, vat: pd.DataFrame | None, abs_tol: float = 1.0, rel_tol: float = 0.005) -> pd.DataFrame:
    """Intrastat totals vs VAT return intra-EU supply (dispatches) and acquisition (arrivals) boxes per country and period."""
    vat_n, missing = _norm(vat, VAT_ALIASES, ["intra_eu_supplies_goods", "intra_eu_acquisitions_goods"])
    if missing:
        raise ValueError("VAT return file is missing column(s): " + ", ".join(missing))
    frame = add_national_value(lines)
    frame = frame[(eligible_mask(frame) | (frame["invoice_value"].fillna(0) < 0)) & frame["period"].notna()].copy()
    frame["pos_value"] = frame["value_nat"].where(frame["value_nat"] > 0, 0).fillna(0)
    rows = []
    keys = set(map(tuple, frame[["reporting_country", "period"]].drop_duplicates().values)) | \
        set(map(tuple, vat_n[["reporting_country", "period"]].drop_duplicates().values))
    for country, period in sorted(keys):
        sub = frame[(frame["reporting_country"] == country) & (frame["period"] == period)]
        vrow = vat_n[(vat_n["reporting_country"] == country) & (vat_n["period"] == period)]
        for flow, box in (("dispatch", "intra_eu_supplies_goods"), ("arrival", "intra_eu_acquisitions_goods")):
            part = sub[sub["flow"] == flow]
            intra = float(part["pos_value"].sum())
            vat_value = float(vrow[box].sum()) if not vrow.empty else 0.0
            diff = round(intra - vat_value, 2)
            reasons = []
            if not _within(diff, vat_value, abs_tol, rel_tol):
                if vrow.empty:
                    reasons.append("No VAT return data for this period")
                proc = part[part["nature_of_transaction"].isin(PROCESSING)]["pos_value"].sum()
                if proc:
                    reasons.append(f"Processing movements ({proc:,.2f}) in Intrastat are not intra-EU supplies/acquisitions")
                if (part["value_nat"] < 0).any():
                    reasons.append("Credit notes reduce the VAT return but are not in Intrastat")
                if part["value_nat"].isna().any():
                    reasons.append("Lines without exchange rate")
                if part["process"].eq("RET").any() or part["nature_of_transaction"].eq("21").any():
                    reasons.append("Returns (RET / NoT 21) are Intrastat movements but not intra-EU supplies/acquisitions")
                if part.duplicated(["document_id", "line_no", "cn8", "invoice_value", "flow"]).any():
                    reasons.append("Duplicate lines in the Intrastat extract")
                if diff < 0:
                    reasons.append("VAT return higher: missing Intrastat lines, flows below threshold, chain transactions "
                                   "without physical movement, or timing")
                elif not reasons:
                    reasons.append("Intrastat higher: lines without VAT posting, stock transfers not declared in the VAT return, or timing")
            rows.append({"reporting_country": country, "period": period, "flow": flow, "intrastat_value": round(intra, 2),
                         "vat_return_value": round(vat_value, 2), "difference": diff,
                         "status": "Match" if not reasons else "Difference", "likely_reasons": "; ".join(reasons)})
    return pd.DataFrame(rows, columns=VAT_COLUMNS)
