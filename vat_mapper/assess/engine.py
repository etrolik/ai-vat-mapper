"""Company-code comparison, gap list and effort estimate for an Intrastat assessment (v3.9.0).

Works only on extracted data. Customizing and authorization conclusions are *inferred* from what reaches Intrastat in a
working reference company code versus the problematic one - hypotheses to verify in the system (SPRO, roles), never
read from SAP directly. All texts are rendered later per language (vat_mapper.assess.texts), so results can be shown
in English or Polish without recomputing.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import date

import numpy as np
import pandas as pd

EU = {"AT", "BE", "BG", "CY", "CZ", "DE", "DK", "EE", "ES", "FI", "FR", "GR", "HR", "HU", "IE", "IT", "LT", "LU", "LV", "MT",
      "NL", "PL", "PT", "RO", "SE", "SI", "SK", "XI"}
SERVICE_ITEM_CATS = {"TAD", "TADS", "TATX", "TAX"}
VALUE_ONLY_BILLING = {"G2", "L2", "S1", "S2"}
RETURN_BILLING = {"RE"}
RETURN_ITEM_CATS = {"REN", "RENN"}
GOODS_MOVEMENTS = {"101", "102", "122", "123", "161", "162"}
STP_DISPATCH_MOVEMENTS = {"122", "161"}
# CN8 prefixes that need a supplementary unit (small demo list - the full list is in the CN annex)
SUPP_REQUIRED = {"8471": "p/st", "8517": "p/st", "8528": "p/st", "8418": "p/st", "8450": "p/st", "6403": "pa", "6402": "pa", "2204": "l", "2203": "l"}
# demo list of Member States that ask for a region of origin / destination on the declaration (check national rules)
REGION_COUNTRIES = {"DE", "FR", "IT", "ES"}
DEFAULT_TAX_KINDS = {"A1": "intra_eu", "V1": "intra_eu", "A0": "domestic", "V0": "domestic", "S1": "service", "": "none"}

CATEGORIES = ["MD", "TX", "FLD", "CUST", "AUTH"]
# rule -> (category, base effort in person-days, priority, owner role, volume counted in: docs / materials / partners)
RULES: dict[str, tuple[str, float, str, str, str]] = {
    "CUST_PLANT": ("CUST", 2.0, "high", "consultant", "docs"),
    "CUST_DOC_TYPE": ("CUST", 1.5, "high", "consultant", "docs"),
    "CUST_ITEM_CAT": ("CUST", 1.5, "high", "consultant", "docs"),
    "CUST_NATURE": ("CUST", 1.0, "high", "consultant", "docs"),
    "MD_CN8": ("MD", 1.0, "high", "master_data", "materials"),
    "MD_MASS": ("MD", 0.5, "high", "master_data", "materials"),
    "MD_SUPP": ("MD", 0.5, "medium", "master_data", "materials"),
    "MD_ORIGIN": ("MD", 0.5, "medium", "master_data", "materials"),
    "MD_PARTNER_VAT": ("MD", 0.5, "high", "master_data", "partners"),
    "MD_PARTNER_MISSING": ("MD", 0.5, "medium", "master_data", "partners"),
    "TX_TAX_CODE": ("TX", 1.0, "high", "key_users", "docs"),
    "TX_TRANSPORT": ("TX", 0.5, "medium", "key_users", "docs"),
    "TX_INCOTERMS": ("TX", 0.5, "low", "key_users", "docs"),
    "TX_NOT_SELECTED": ("TX", 1.5, "medium", "key_users", "docs"),
    "FLD_REGION": ("FLD", 1.0, "high", "consultant_tax", "docs"),
    "FLD_PARTNER_VAT": ("FLD", 1.0, "high", "consultant_tax", "docs"),
    "FLD_NATURE": ("FLD", 0.5, "medium", "consultant_tax", "docs"),
    "FLD_MODE": ("FLD", 0.5, "medium", "consultant_tax", "docs"),
    "AUTH_FLOW": ("AUTH", 1.0, "high", "security", "docs"),
    "AUTH_CHECKLIST": ("AUTH", 1.0, "medium", "security", "docs"),
    "SYNC": ("TX", 0.5, "medium", "key_users", "docs"),
}
PRIORITY_ORDER = {"high": 0, "medium": 1, "low": 2}
DEFAULT_VOLUME = [(10, 1.0), (50, 1.25), (200, 1.5), (1000, 2.0), (math.inf, 3.0)]
PHASES = ["ASSESS", "FIX_CUST", "FIX_MD", "FIX_DATA", "SIT", "UAT", "GOLIVE"]
PHASE_OF_CATEGORY = {"CUST": "FIX_CUST", "AUTH": "FIX_CUST", "MD": "FIX_MD", "TX": "FIX_DATA", "FLD": "FIX_DATA"}
DEFAULT_PLAN = dict(assess_days=5.0, sit_pct=25.0, sit_min=2.0, uat_pct=20.0, uat_min=2.0, golive_days=2.0, correction_days_per_month=0.5, fte=1.0)
# VAT <-> Intrastat sync diagnosis -> gap category
SYNC_CATEGORY = {
    "MI_PLANT_NOT_RELEVANT": "CUST", "MI_BILLING_TYPE": "CUST", "MI_COMPANY_NO_REPORT": "CUST", "FD_RETURN_NOT_FLAGGED": "CUST", "UT_MAP": "CUST",
    "MD_CN8_MASS": "MD", "CD_SHIP_TO": "MD",
    "VD_STAT_VALUE": "FLD", "RP_NATURE_MISSING": "FLD", "FD_INTRASTAT_FLOW": "FLD", "PAIR_NO_KEY": "FLD",
}
DIMENSIONS = ["plant", "doc_type", "item_category", "tax_code", "shipping_point", "partner_country"]
FIELD_CHECKS = ["md_cn8", "md_mass", "md_supp", "md_origin", "md_partner_vat", "tx_incoterms", "tx_mode", "tx_region",
                "int_cn8", "int_vat", "int_nature", "int_mode", "int_region", "int_origin"]


@dataclass
class Assessment:
    ref: str
    prob: str
    home: dict
    lines: pd.DataFrame
    kpis: pd.DataFrame
    coverage: dict
    fields: pd.DataFrame
    nature: pd.DataFrame
    gaps: list = field(default_factory=list)
    months: list = field(default_factory=list)


def _s(x) -> str:
    return "" if x is None or (isinstance(x, float) and pd.isna(x)) else str(x).strip()


def home_country(cc: str, lines: pd.DataFrame | None = None) -> str:
    """Company-code country: the first two letters when they are an EU country code, else the most common domestic partner country."""
    if cc[:2].upper() in EU:
        return cc[:2].upper()
    if lines is not None and len(lines):
        c = lines.loc[lines["company_code"] == cc, "plant"].astype(str).str[:2].str.upper()
        c = c[c.isin(EU)]
        if len(c):
            return c.mode().iloc[0]
    return ""


def _lookup_materials(mat: pd.DataFrame) -> tuple[dict, dict]:
    by_plant, by_mat = {}, {}
    for r in mat.to_dict("records"):
        key = (r["material"], r.get("plant", ""))
        by_plant.setdefault(key, r)
        if not r.get("plant") or r["material"] not in by_mat:
            by_mat[r["material"]] = r
    return by_plant, by_mat


def build_lines(frames: dict[str, pd.DataFrame], home: dict, tax_kinds: dict | None = None) -> pd.DataFrame:
    """One row per OTC billing item / STP goods movement with candidate flag, Intrastat line, material and partner master."""
    tax_kinds = DEFAULT_TAX_KINDS if tax_kinds is None else tax_kinds
    otc, stp, ist = frames.get("otc"), frames.get("stp"), frames.get("intrastat")
    parts = []
    if otc is not None and len(otc):
        o = pd.DataFrame({
            "side": "OTC", "company_code": otc["company_code"], "doc": otc["billing_doc"], "item": otc["billing_item"],
            "doc_type": otc["billing_type"], "item_category": otc["item_category"], "plant": otc["plant"], "shipping_point": otc["shipping_point"],
            "material": otc["material"], "partner": otc["partner"], "partner_country": otc["partner_country"], "tax_code": otc["tax_code"],
            "value": otc["value"], "quantity": otc["quantity"], "incoterms": otc["incoterms"], "nature": otc["nature"],
            "transport_mode": otc["transport_mode"], "region": otc["region"], "date": otc["billing_date"]})
        ret = otc["billing_type"].isin(RETURN_BILLING) | otc["item_category"].isin(RETURN_ITEM_CATS)
        o["flow"] = np.where(ret, "A", "D")
        o["excl"] = np.select([otc["item_category"].isin(SERVICE_ITEM_CATS), otc["billing_type"].isin(VALUE_ONLY_BILLING)], ["service", "value_only"], "")
        parts.append(o)
    if stp is not None and len(stp):
        p = pd.DataFrame({
            "side": "STP", "company_code": stp["company_code"], "doc": stp["material_doc"], "item": stp["material_doc_item"],
            "doc_type": stp["movement_type"], "item_category": stp["item_category"], "plant": stp["plant"], "shipping_point": "",
            "material": stp["material"], "partner": stp["partner"], "partner_country": stp["partner_country"], "tax_code": stp["tax_code"],
            "value": stp["value"], "quantity": stp["quantity"], "incoterms": stp["incoterms"], "nature": stp["nature"],
            "transport_mode": stp["transport_mode"], "region": stp["region"], "date": stp["posting_date"]})
        p["flow"] = np.where(stp["movement_type"].isin(STP_DISPATCH_MOVEMENTS), "D", "A")
        p["excl"] = np.where(stp["movement_type"].isin(GOODS_MOVEMENTS), "", "movement")
        parts.append(p)
    cols = ["side", "company_code", "doc", "item", "doc_type", "item_category", "plant", "shipping_point", "material", "partner",
            "partner_country", "tax_code", "value", "quantity", "incoterms", "nature", "transport_mode", "region", "date", "flow", "excl"]
    lines = pd.concat(parts, ignore_index=True) if parts else pd.DataFrame(columns=cols)
    for c in cols:
        if c not in ("value", "quantity", "date"):
            lines[c] = lines[c].fillna("").astype(str)
    lines["month"] = pd.to_datetime(lines["date"], errors="coerce").dt.strftime("%Y-%m").fillna("")
    lines["home"] = lines["company_code"].map(lambda c: home.get(c, home_country(c)))
    cross = lines["partner_country"].isin(EU) & (lines["partner_country"] != lines["home"])
    lines.loc[(lines["excl"] == "") & ~cross & (lines["partner_country"] == lines["home"]), "excl"] = "domestic"
    lines.loc[(lines["excl"] == "") & ~cross, "excl"] = "non_eu"
    lines["candidate"] = lines["excl"] == ""
    lines["tax_kind"] = lines["tax_code"].map(lambda c: tax_kinds.get(c, "unknown"))
    # ------------- Intrastat lines (exact doc + item, then doc only)
    icols = ["cn8", "partner_vat", "origin", "net_mass", "supp_qty", "nature", "transport_mode", "region", "value", "flow", "period"]
    if ist is not None and len(ist):
        I = ist.copy()
        I["k"] = I["company_code"] + "|" + I["ref_doc"] + "|" + I["ref_item"].astype(str).str.lstrip("0")
        I["kd"] = I["company_code"] + "|" + I["ref_doc"]
        ex = I.drop_duplicates("k").set_index("k")
        dd = I.drop_duplicates("kd").set_index("kd")
        k = lines["company_code"] + "|" + lines["doc"] + "|" + lines["item"].astype(str).str.lstrip("0")
        kd = lines["company_code"] + "|" + lines["doc"]
        hit = k.isin(ex.index)
        hit_d = ~hit & kd.isin(dd.index)
        lines["reached"] = hit | hit_d
        for c in icols:
            v = pd.Series("" if c not in ("net_mass", "supp_qty", "value") else 0.0, index=lines.index, dtype=object)
            v[hit] = ex.loc[k[hit], c].values
            v[hit_d] = dd.loc[kd[hit_d], c].values
            lines["i_" + c] = v
    else:
        lines["reached"] = False
        for c in icols:
            lines["i_" + c] = 0.0 if c in ("net_mass", "supp_qty", "value") else ""
    for c in ("i_net_mass", "i_supp_qty", "i_value"):
        lines[c] = pd.to_numeric(lines[c], errors="coerce").fillna(0.0)
    for c in ("i_cn8", "i_partner_vat", "i_origin", "i_nature", "i_transport_mode", "i_region"):
        lines[c] = lines[c].fillna("").astype(str)
    # ------------- material and partner master
    mat = frames.get("materials")
    by_plant, by_mat = _lookup_materials(mat) if mat is not None and len(mat) else ({}, {})

    def m(r, f):
        rec = by_plant.get((r["material"], r["plant"])) or by_mat.get(r["material"])
        return None if rec is None else rec.get(f)

    recs = lines[["material", "plant"]].to_dict("records")
    lines["m_found"] = [m(r, "material") is not None for r in recs]
    lines["m_cn8"] = [_s(m(r, "cn8")) for r in recs]
    lines["m_mass"] = [float(m(r, "net_mass") or 0.0) for r in recs]
    lines["m_supp"] = [_s(m(r, "supp_unit")) for r in recs]
    lines["m_origin"] = [_s(m(r, "origin")) for r in recs]
    par = frames.get("partners")
    pm = {r["partner"]: r for r in par.to_dict("records")} if par is not None and len(par) else {}
    lines["p_found"] = lines["partner"].map(lambda p: p in pm)
    lines["p_vat"] = lines["partner"].map(lambda p: _s(pm.get(p, {}).get("vat_id")))
    lines["p_country"] = lines["partner"].map(lambda p: _s(pm.get(p, {}).get("country")))
    lines["supp_needed"] = lines["m_cn8"].map(lambda c: SUPP_REQUIRED.get(c[:4], ""))
    lines["region_needed"] = lines["home"].isin(REGION_COUNTRIES)
    return lines


def _cov_frame(c: pd.DataFrame) -> pd.Series:
    n, r = int(len(c)), int(c["reached"].sum())
    v, rv = float(c["value"].sum()), float(c.loc[c["reached"], "value"].sum())
    return pd.Series({"lines": n, "reached": r, "value": round(v, 2), "reached_value": round(rv, 2),
                      "line_cov": round(100 * r / n, 1) if n else 0.0, "value_cov": round(100 * rv / v, 1) if v else 0.0})


def kpis(lines: pd.DataFrame, codes: list[str]) -> pd.DataFrame:
    rows = []
    for cc in codes:
        c = lines[(lines["company_code"] == cc) & lines["candidate"]]
        s = _cov_frame(c)
        r = c[c["reached"]]
        complete = _complete(r)
        s["lines"], s["reached"] = int(s["lines"]), int(s["reached"])
        rows.append(dict(company_code=cc, home=lines.loc[lines["company_code"] == cc, "home"].iloc[0] if (lines["company_code"] == cc).any() else "",
                         **s.to_dict(), complete_lines=int(complete.sum()), complete_pct=round(100 * complete.mean(), 1) if len(r) else 0.0,
                         otc_cov=_cov_frame(c[c["side"] == "OTC"])["value_cov"], stp_cov=_cov_frame(c[c["side"] == "STP"])["value_cov"]))
    return pd.DataFrame(rows)


def _complete(r: pd.DataFrame) -> pd.Series:
    if not len(r):
        return pd.Series([], dtype=bool)
    ok = r["i_cn8"].str.fullmatch(r"\d{8}") & (r["i_net_mass"] > 0) & (r["i_origin"] != "") & (r["i_nature"] != "") & (r["i_transport_mode"] != "")
    ok &= (r["supp_needed"] == "") | (r["i_supp_qty"] > 0)
    ok &= (r["i_flow"] != "D") | (r["i_partner_vat"] != "")
    ok &= ~r["region_needed"] | (r["i_region"] != "")
    return ok


def coverage(lines: pd.DataFrame, ref: str, prob: str, dim: str) -> pd.DataFrame:
    """Side-by-side coverage of the Intrastat candidates by one dimension, with a finding code per value."""
    c = lines[lines["candidate"] & lines["company_code"].isin([ref, prob])]
    if dim == "shipping_point":
        c = c[c["side"] == "OTC"]
    out = []
    for (side, val), g in c.groupby(["side", dim], sort=True):
        a, b = g[g["company_code"] == ref], g[g["company_code"] == prob]
        ra, rb = _cov_frame(a), _cov_frame(b)
        out.append(dict(side=side, value=val, ref_lines=int(ra["lines"]), ref_reached=int(ra["reached"]), ref_value=ra["value"], ref_cov=ra["value_cov"],
                        prob_lines=int(rb["lines"]), prob_reached=int(rb["reached"]), prob_value=rb["value"], prob_cov=rb["value_cov"]))
    df = pd.DataFrame(out, columns=["side", "value", "ref_lines", "ref_reached", "ref_value", "ref_cov", "prob_lines", "prob_reached", "prob_value", "prob_cov"])
    if not len(df):
        df["finding"] = []
        return df
    prob_side_cov = {s: _cov_frame(c[(c["company_code"] == prob) & (c["side"] == s)])["value_cov"] for s in ("OTC", "STP")}

    def finding(r):
        if r["prob_lines"] == 0:
            return "ref_only"
        if r["prob_reached"] == 0:
            if r["ref_reached"] > 0:
                return "zero_vs_ref"
            if prob_side_cov.get(r["side"], 0) > 0 and r["ref_lines"] == 0:
                return "zero_new"
            return "zero_both" if r["ref_lines"] else "zero_new"
        if r["prob_cov"] < 95 and (r["ref_lines"] == 0 or r["prob_cov"] < r["ref_cov"] - 5):
            return "partial"
        return "ok"
    df["finding"] = df.apply(finding, axis=1)
    return df


def field_completeness(lines: pd.DataFrame, codes: list[str]) -> pd.DataFrame:
    rows = []
    for chk in FIELD_CHECKS:
        row = {"check": chk}
        for cc in codes:
            c = lines[(lines["company_code"] == cc) & lines["candidate"]]
            r = c[c["reached"]]
            mats = c.drop_duplicates(["material", "plant"])
            parts = c.drop_duplicates("partner")
            if chk == "md_cn8":
                n, ok = len(mats), int(mats["m_cn8"].str.fullmatch(r"\d{8}").sum())
            elif chk == "md_mass":
                n, ok = len(mats), int((mats["m_mass"] > 0).sum())
            elif chk == "md_supp":
                need = mats[mats["supp_needed"] != ""]
                n, ok = len(need), int((need["m_supp"] != "").sum())
            elif chk == "md_origin":
                n, ok = len(mats), int((mats["m_origin"] != "").sum())
            elif chk == "md_partner_vat":
                d = c[c["flow"] == "D"].drop_duplicates("partner")
                n, ok = len(d), int((d["p_vat"] != "").sum())
            elif chk == "tx_incoterms":
                n, ok = len(c), int((c["incoterms"] != "").sum())
            elif chk == "tx_mode":
                n, ok = len(c), int((c["transport_mode"] != "").sum())
            elif chk == "tx_region":
                need = c[c["region_needed"]]
                n, ok = len(need), int((need["region"] != "").sum())
            elif chk == "int_cn8":
                n, ok = len(r), int(r["i_cn8"].str.fullmatch(r"\d{8}").sum())
            elif chk == "int_vat":
                d = r[r["i_flow"] == "D"]
                n, ok = len(d), int((d["i_partner_vat"] != "").sum())
            elif chk == "int_nature":
                n, ok = len(r), int((r["i_nature"] != "").sum())
            elif chk == "int_mode":
                n, ok = len(r), int((r["i_transport_mode"] != "").sum())
            elif chk == "int_region":
                need = r[r["region_needed"]]
                n, ok = len(need), int((need["i_region"] != "").sum())
            else:  # int_origin
                n, ok = len(r), int((r["i_origin"] != "").sum())
            _ = parts
            row[f"{cc}_n"] = n
            row[f"{cc}_ok"] = ok
            row[f"{cc}_pct"] = round(100 * ok / n, 1) if n else None
        rows.append(row)
    return pd.DataFrame(rows)


def _mode(s: pd.Series) -> str:
    s = s[s != ""]
    return s.mode().iloc[0] if len(s) else ""


def nature_defaults(lines: pd.DataFrame, ref: str, prob: str) -> pd.DataFrame:
    r = lines[lines["reached"] & lines["company_code"].isin([ref, prob])]
    out = []
    for (side, dt, ic), g in r.groupby(["side", "doc_type", "item_category"]):
        a, b = g[g["company_code"] == ref], g[g["company_code"] == prob]
        na, nb = _mode(a["i_nature"]), _mode(b["i_nature"])
        src = _mode(b["nature"]) if len(b) else _mode(a["nature"])
        status = "ok" if (na == nb or not len(a) or not len(b)) else "differs"
        if len(b) and not nb:
            status = "empty"
        out.append(dict(side=side, doc_type=dt, item_category=ic, ref_nature=na, prob_nature=nb, doc_nature=src,
                        ref_lines=len(a), prob_lines=len(b), status=status))
    return pd.DataFrame(out, columns=["side", "doc_type", "item_category", "ref_nature", "prob_nature", "doc_nature", "ref_lines", "prob_lines", "status"])


def _gap(rule, side, sub: pd.DataFrame, params: dict | None = None, objects: int | None = None, inferred: bool = False) -> dict:
    cat, base, prio, owner, unit = RULES[rule]
    docs = sorted(set(sub["doc"])) if len(sub) else []
    if objects is None:
        objects = len(docs)
    sides = sorted(set(sub["side"])) if len(sub) else [side] if side else []
    return dict(rule=rule, category=cat, side=" + ".join(sides) if sides else (side or ""), params=params or {}, docs=docs,
                n_docs=len(docs), n_objects=int(objects), value=round(float(sub["value"].sum()), 2) if len(sub) else 0.0,
                priority=prio, owner=owner, inferred=inferred, unit=unit, months=sorted(set(sub["month"])) if len(sub) else [])


def find_gaps(lines: pd.DataFrame, ref: str, prob: str) -> list[dict]:
    """Rule-based gap list for the problematic company code (each gap in exactly one job category)."""
    P = lines[(lines["company_code"] == prob) & lines["candidate"]]
    R = lines[(lines["company_code"] == ref) & lines["candidate"]]
    gaps: list[dict] = []
    remaining = P[~P["reached"]]
    # whole flow missing although the reference reports it -> selection set-up or authorization (hypothesis)
    for side in ("OTC", "STP"):
        ps, rs = P[P["side"] == side], R[R["side"] == side]
        if len(ps) and not ps["reached"].any() and rs["reached"].any():
            gaps.append(_gap("AUTH_FLOW", side, ps, {"side": side, "ref": ref, "prob": prob, "lines": len(ps)}, inferred=True))
            remaining = remaining[remaining["side"] != side]
    # customizing (inferred): dimension values that never reach Intrastat in the problematic company code
    for dim, rule in (("plant", "CUST_PLANT"), ("doc_type", "CUST_DOC_TYPE"), ("item_category", "CUST_ITEM_CAT")):
        cov = coverage(lines, ref, prob, dim)
        for r in cov[cov["finding"].isin(["zero_vs_ref", "zero_new"])].to_dict("records"):
            sub = remaining[(remaining["side"] == r["side"]) & (remaining[dim] == r["value"])]
            if not len(sub):
                continue
            if dim == "plant":
                others = cov[(cov["side"] == r["side"]) & (cov["prob_reached"] > 0)]["value"].tolist()
                params = {"value": r["value"], "others": ", ".join(others[:4]), "lines": len(sub)}
            else:
                params = {"value": r["value"], "ref": ref, "ref_lines": r["ref_reached"], "lines": len(sub), "new": r["finding"] == "zero_new"}
            params["side"] = r["side"]
            gaps.append(_gap(rule, r["side"], sub, params, inferred=True))
            remaining = remaining.drop(sub.index)
    if len(remaining):
        for side, sub in remaining.groupby("side"):
            gaps.append(_gap("TX_NOT_SELECTED", side, sub, {"lines": len(sub), "side": side}))
    # nature of transaction default differs from the reference
    nd = nature_defaults(lines, ref, prob)
    for r in nd[nd["status"] == "differs"].to_dict("records"):
        sub = P[P["reached"] & (P["side"] == r["side"]) & (P["doc_type"] == r["doc_type"]) & (P["item_category"] == r["item_category"])
                & (P["i_nature"] != r["ref_nature"])]
        if len(sub):
            gaps.append(_gap("CUST_NATURE", r["side"], sub, {"doc_type": r["doc_type"], "item_category": r["item_category"], "prob_nature": r["prob_nature"],
                                                              "ref_nature": r["ref_nature"], "doc_nature": r["doc_nature"], "ref": ref, "side": r["side"]}, inferred=True))
    # master data
    mats = P.drop_duplicates(["material", "plant"])
    bad = mats[~mats["m_cn8"].str.fullmatch(r"\d{8}")]
    if len(bad):
        sub = P[P.set_index(["material", "plant"]).index.isin(bad.set_index(["material", "plant"]).index)]
        gaps.append(_gap("MD_CN8", "", sub, {"items": _pairs(bad), "missing": int((~bad["m_found"]).sum())}, objects=len(bad)))
    for rule, cond in (("MD_MASS", mats["m_mass"] <= 0), ("MD_SUPP", (mats["supp_needed"] != "") & (mats["m_supp"] == "")),
                       ("MD_ORIGIN", mats["m_origin"] == "")):
        bad = mats[cond & mats["m_found"]]
        if len(bad):
            sub = P[P.set_index(["material", "plant"]).index.isin(bad.set_index(["material", "plant"]).index)]
            extra = {"units": ", ".join(sorted(set(bad["supp_needed"])))} if rule == "MD_SUPP" else {}
            gaps.append(_gap(rule, "", sub, {"items": _pairs(bad), **extra}, objects=len(bad)))
    d = P[(P["flow"] == "D") & P["p_found"] & (P["p_vat"] == "")]
    if len(d):
        gaps.append(_gap("MD_PARTNER_VAT", "", d, {"items": ", ".join(sorted(set(d["partner"])))}, objects=d["partner"].nunique()))
    d = P[~P["p_found"]]
    if len(d):
        gaps.append(_gap("MD_PARTNER_MISSING", "", d, {"items": ", ".join(sorted(set(d["partner"]))[:8])}, objects=d["partner"].nunique()))
    # transactional data
    d = P[P["tax_kind"] == "domestic"]
    if len(d):
        gaps.append(_gap("TX_TAX_CODE", "", d, {"codes": ", ".join(sorted(set(d["tax_code"]))), "countries": ", ".join(sorted(set(d["partner_country"])))}))
    d = P[P["transport_mode"] == ""]
    if len(d):
        gaps.append(_gap("TX_TRANSPORT", "", d, {"lines": len(d)}))
    d = P[P["incoterms"] == ""]
    if len(d):
        gaps.append(_gap("TX_INCOTERMS", "", d, {"lines": len(d)}))
    # relevant fields: value exists in the source, but the Intrastat line misses it (or the home country requires it)
    rr = P[P["reached"]]
    d = rr[rr["region_needed"] & (rr["i_region"] == "")]
    if len(d):
        gaps.append(_gap("FLD_REGION", "", d, {"lines": len(d), "with_source": int((d["region"] != "").sum()), "country": d["home"].iloc[0],
                                               "plants": ", ".join(sorted(set(d["plant"])))}))
    d = rr[(rr["i_flow"] == "D") & (rr["i_partner_vat"] == "") & (rr["p_vat"] != "")]
    if len(d):
        gaps.append(_gap("FLD_PARTNER_VAT", "", d, {"lines": len(d), "items": ", ".join(sorted(set(d["partner"])))}))
    d = rr[rr["i_nature"] == ""]
    if len(d):
        gaps.append(_gap("FLD_NATURE", "", d, {"lines": len(d)}))
    d = rr[(rr["i_transport_mode"] == "") & (rr["transport_mode"] != "")]
    if len(d):
        gaps.append(_gap("FLD_MODE", "", d, {"lines": len(d)}))
    gaps.append(checklist_gap())
    return sort_gaps(gaps)


def checklist_gap() -> dict:
    from vat_mapper.assess.texts import AUTH_CHECKLIST
    g = _gap("AUTH_CHECKLIST", "OTC + STP", pd.DataFrame(), {"items": len(AUTH_CHECKLIST)}, objects=1, inferred=True)
    g["side"] = "OTC + STP"
    return g


def _pairs(bad: pd.DataFrame) -> str:
    items = [f"{m} ({p})" if p else m for m, p in zip(bad["material"], bad["plant"])]
    return ", ".join(items[:8]) + (f" (+{len(items) - 8})" if len(items) > 8 else "")


def sort_gaps(gaps: list[dict]) -> list[dict]:
    order = {c: i for i, c in enumerate(["CUST", "AUTH", "MD", "FLD", "TX"])}
    gaps = sorted(gaps, key=lambda g: (PRIORITY_ORDER.get(g["priority"], 9), order.get(g["category"], 9), -g["value"]))
    for i, g in enumerate(gaps, 1):
        g["id"] = f"G{i:02d}"
    return gaps


def gaps_from_sync(diag: pd.DataFrame, company: str) -> list[dict]:
    """VAT <-> Intrastat sync diagnosis of one company code -> gaps (one per diagnosis code, 'correct' items skipped)."""
    if diag is None or not len(diag):
        return []
    d = diag[(diag["company_code"] == company) & (diag["decision"] != "CORRECT")]
    out = []
    for code, g in d.groupby("diagnosis"):
        cat = SYNC_CATEGORY.get(code, "TX")
        flows = set(", ".join(g["flow"].astype(str)).split(", "))
        side = " + ".join(s for s, f in (("OTC", "D"), ("STP", "A")) if f in flows) or "OTC"
        sub = pd.DataFrame({"doc": g["document"].astype(str), "side": side, "value": g["abs_amount"].astype(float), "month": g["month"].astype(str)})
        gap = _gap("SYNC", side, sub, {"code": code, "items": len(g), "company": company,
                                        "reason_en": str(g["reason_en"].iloc[0]), "reason_pl": str(g["reason_pl"].iloc[0]),
                                        "actions_en": str(g["actions_en"].iloc[0]), "actions_pl": str(g["actions_pl"].iloc[0])})
        gap.update(category=cat, side=side, owner={"tax": "tax", "logistics": "key_users", "master_data": "master_data", "ap_ar": "key_users"}.get(str(g["owner"].iloc[0]), "key_users"),
                   priority="high" if cat in ("CUST", "MD") else "medium", inferred=cat == "CUST")
        out.append(gap)
    return out


# ------------------------------------------------------------------------------------------------ effort and plan
def volume_factor(n: int, table=None) -> float:
    for up_to, f in (table or DEFAULT_VOLUME):
        if n <= float(up_to):
            return float(f)
    return float((table or DEFAULT_VOLUME)[-1][1])


def _half(x: float) -> float:
    return math.ceil(x * 2 - 1e-9) / 2


def estimate(gaps: list[dict], base: dict | None = None, volume=None) -> pd.DataFrame:
    """Effort per gap = base effort of the rule x volume factor (affected documents / materials / partners), rounded up to 0.5 day."""
    rows = []
    for g in gaps:
        b = float((base or {}).get(g["rule"], RULES[g["rule"]][1]))
        f = volume_factor(g["n_objects"], volume)
        rows.append(dict(id=g["id"], rule=g["rule"], category=g["category"], phase=PHASE_OF_CATEGORY[g["category"]], objects=g["n_objects"],
                         base=b, factor=f, days=_half(b * f)))
    return pd.DataFrame(rows, columns=["id", "rule", "category", "phase", "objects", "base", "factor", "days"])


def plan(effort: pd.DataFrame, months: int, start: date, params: dict | None = None) -> pd.DataFrame:
    """Phased remediation plan: assessment -> fixes (parallel per stream) -> SIT -> UAT -> first compliant declaration."""
    p = {**DEFAULT_PLAN, **(params or {})}
    fte = max(float(p["fte"]), 0.1)
    fix = {ph: float(effort.loc[effort["phase"] == ph, "days"].sum()) for ph in ("FIX_CUST", "FIX_MD", "FIX_DATA")}
    fix_total = sum(fix.values())
    days = {"ASSESS": float(p["assess_days"]), **fix,
            "SIT": max(float(p["sit_min"]), _half(fix_total * float(p["sit_pct"]) / 100)),
            "UAT": max(float(p["uat_min"]), _half(fix_total * float(p["uat_pct"]) / 100)),
            "GOLIVE": float(p["golive_days"]) + _half(months * float(p["correction_days_per_month"]))}
    start = np.busday_offset(np.datetime64(start, "D"), 0, roll="forward")

    def span(s, d):
        n = max(1, math.ceil(d / fte)) if d > 0 else 0
        e = np.busday_offset(s, max(n - 1, 0), roll="forward")
        return s, e, n

    rows = []
    s, e, n = span(start, days["ASSESS"])
    rows.append(("ASSESS", s, e, days["ASSESS"], n))
    fix_start = np.busday_offset(e, 1, roll="forward")
    ends = [e]
    for ph in ("FIX_CUST", "FIX_MD", "FIX_DATA"):
        if days[ph] <= 0:
            continue
        s, e2, n = span(fix_start, days[ph])
        rows.append((ph, s, e2, days[ph], n))
        ends.append(e2)
    nxt = np.busday_offset(max(ends), 1, roll="forward")
    for ph in ("SIT", "UAT", "GOLIVE"):
        s, e, n = span(nxt, days[ph])
        rows.append((ph, s, e, days[ph], n))
        nxt = np.busday_offset(e, 1, roll="forward")
    df = pd.DataFrame(rows, columns=["phase", "start", "end", "effort_days", "duration_days"])
    df["start"] = pd.to_datetime(df["start"]).dt.date
    df["end"] = pd.to_datetime(df["end"]).dt.date
    return df


def assess(frames: dict[str, pd.DataFrame], ref: str, prob: str, home: dict | None = None, tax_kinds: dict | None = None) -> Assessment:
    codes = sorted(set(frames["otc"]["company_code"]) | set(frames["stp"]["company_code"])) if "otc" in frames and "stp" in frames else [ref, prob]
    home = {cc: (home or {}).get(cc) or home_country(cc) for cc in set(codes) | {ref, prob}}
    lines = build_lines(frames, home, tax_kinds)
    cov = {d: coverage(lines, ref, prob, d) for d in DIMENSIONS}
    a = Assessment(ref=ref, prob=prob, home=home, lines=lines, kpis=kpis(lines, [ref, prob]), coverage=cov,
                   fields=field_completeness(lines, [ref, prob]), nature=nature_defaults(lines, ref, prob))
    a.gaps = find_gaps(lines, ref, prob)
    a.months = sorted(m for m in set(lines.loc[lines["company_code"] == prob, "month"]) if m)
    return a


def company_codes(frames: dict[str, pd.DataFrame]) -> list[str]:
    cc = set()
    for k in ("otc", "stp", "intrastat"):
        f = frames.get(k)
        if f is not None and "company_code" in f:
            cc |= set(f["company_code"].astype(str))
    return sorted(c for c in cc if c)
