"""VAT register <-> Intrastat report reconciliation engine (v3.7.0).

Intrastat is built from deliveries and goods movements, the VAT return from invoices. The control is therefore
VAT register (intra-EU supplies WDT / acquisitions WNT) vs Intrastat declaration, by country x month x flow.

1. Link each intra-EU goods VAT line to Intrastat lines through a cascade of document keys, most precise first:
   billing_ref (billing document on the Intrastat line) -> docflow (VBFA billing <-> delivery) ->
   purchase_order (EBELN / EKBE) -> reference (XBLNR / XABLN / delivery number). Each VAT line keeps the first
   level that finds a link.
2. Linked documents form match groups (connected components), so 1:n and n:1 (several deliveries per invoice,
   one delivery billed twice) are handled together.
3. Every in-period difference INT - VAT is split into categories (bridge rows); each category is explained,
   to check, or unexplained. sum(bridge) == Intrastat - VAT in every country x month x flow cell.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import pandas as pd

from vat_mapper.sync import schema
from vat_mapper.sync.texts import BRIDGE_ORDER, CATS, CHECK, EXPLAINED, UNEXPLAINED, cat_class

RETURN_MT = {"651", "653", "655", "657", "161", "122"}
REPAIR_MT = {"Y41", "Y42", "Z41", "Z42"}  # customer-specific movement types used for repair (sample convention)
OWN_MT = {"641", "643", "645", "647", "351"}
CALLOFF_MT = {"631", "633"}
BILL_TYPES = {"M", "N", "O", "P", "S", "U", "5", "6"}
DELIVERY_TYPES = {"J", "T", "7"}
LEVELS = ["billing_ref", "docflow", "purchase_order", "reference"]
DEFAULT_ABS = 5.0
DEFAULT_PCT = 0.5
SOURCES = ("invoice", "goods")  # invoice-based Intrastat report (SAP standard, billing documents) / goods-movement based
LAST_DAYS = 7  # goods moved in the last days of the period without invoice -> "not invoiced yet"


@dataclass
class SyncResult:
    vat: pd.DataFrame
    intrastat: pd.DataFrame
    groups: pd.DataFrame
    links: pd.DataFrame
    bridge: pd.DataFrame
    values: pd.DataFrame
    period: tuple[str, str]
    months: list[str]
    settings: dict = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)
    docflow: pd.DataFrame | None = None


def months_between(start: str, end: str) -> list[str]:
    return [p.strftime("%Y-%m") for p in pd.period_range(start, end, freq="M")]


def _month(s: pd.Series) -> pd.Series:
    return s.dt.strftime("%Y-%m").fillna("")


def _prepare_vat(vat: pd.DataFrame, tax_codes: dict[str, str], months: set[str]) -> pd.DataFrame:
    v = vat.copy()
    v["month"] = _month(v["posting_date"])
    given = v["vat_kind"].str.lower().where(v["vat_kind"].str.lower().isin(schema.KINDS), "")
    v["kind"] = given.where(given != "", v["tax_code"].map(lambda c: tax_codes.get(c, "unknown")))
    v["flow"] = v["kind"].map(schema.KIND_FLOW).fillna("")
    fallback = v["fi_document"].where(v["fi_document"] != "", v["reference"].where(v["reference"] != "", v["billing_doc"]))
    fallback = fallback.where(fallback != "", "row" + v["row_id"].astype(str))
    v["doc_key"] = v["company_code"] + "|" + fallback + "|" + v["fiscal_year"]
    v["is_credit"] = v["billing_type"].isin(schema.CREDIT_BILLING_TYPES) | (v["net_value"] < 0)
    v["is_debit"] = v["billing_type"].isin(schema.DEBIT_BILLING_TYPES)
    v["in_period"] = v["month"].isin(months)
    v["eligible"] = v["kind"].isin({"goods_supply", "goods_acquisition", "call_off_supply"})
    return v


def _prepare_int(intr: pd.DataFrame, months: set[str]) -> pd.DataFrame:
    i = intr.copy()
    i["month"] = _month(i["movement_date"])
    i["line_key"] = "I" + i["row_id"].astype(str)
    i["in_period"] = i["month"].isin(months)
    mt = i["movement_type"].str.upper()
    i["is_return"] = mt.isin(RETURN_MT) | i["transaction_nature"].str.startswith("2")
    i["is_repair"] = mt.isin(REPAIR_MT)
    i["is_own"] = mt.isin(OWN_MT)
    i["is_calloff"] = mt.isin(CALLOFF_MT)
    cn8_bad = ~i["cn8"].str.fullmatch(r"\d{8}") & (i["cn8"] != "").any()  # only when the file has CN8 / mass at all
    kg_bad = (i["net_kg"] <= 0) & (i["net_kg"] > 0).any()
    i["dq"] = (cn8_bad.map({True: "CN8 missing / invalid (material master MARC-STAWN); ", False: ""})
               + kg_bad.map({True: "net mass 0 (material master / delivery weight)", False: ""})).str.rstrip("; ")
    return i


def _neighbours(docflow: pd.DataFrame | None) -> pd.DataFrame:
    """Undirected doc <-> doc pairs from VBFA-like rows."""
    if docflow is None or docflow.empty:
        return pd.DataFrame(columns=["doc", "other", "other_type", "doc_type"])
    a = docflow[["preceding_doc", "subsequent_doc", "subsequent_type", "preceding_type"]].set_axis(["other", "doc", "doc_type", "other_type"], axis=1)
    b = docflow[["subsequent_doc", "preceding_doc", "preceding_type", "subsequent_type"]].set_axis(["other", "doc", "doc_type", "other_type"], axis=1)
    n = pd.concat([a, b], ignore_index=True)
    return n[(n["doc"] != "") & (n["other"] != "")].drop_duplicates()


def _links(v: pd.DataFrame, i: pd.DataFrame, nb: pd.DataFrame) -> pd.DataFrame:
    """(vat row_id, int line_key, level) after the cascade."""
    ev = v[v["eligible"]][["row_id", "billing_doc", "purchase_order", "reference", "company_code"]]
    ii = i[["line_key", "billing_ref", "delivery", "material_doc", "purchase_order", "reference", "company_code"]]
    parts = []

    def add(frame, level):
        if len(frame):
            parts.append(frame[["row_id", "line_key", "company_code_x", "company_code_y"]].assign(level=level))

    add(ev[ev["billing_doc"] != ""].merge(ii[ii["billing_ref"] != ""], left_on="billing_doc", right_on="billing_ref"), "billing_ref")
    if len(nb):
        hop = ev[ev["billing_doc"] != ""].merge(nb[["doc", "other"]], left_on="billing_doc", right_on="doc")
        add(hop.merge(ii[ii["delivery"] != ""], left_on="other", right_on="delivery"), "docflow")
    add(ev[ev["purchase_order"] != ""].merge(ii[ii["purchase_order"] != ""], on="purchase_order"), "purchase_order")
    ref = ev[ev["reference"] != ""]
    for col in ("reference", "billing_ref", "delivery", "material_doc"):
        add(ref.merge(ii[ii[col] != ""], left_on="reference", right_on=col), "reference")
    if not parts:
        return pd.DataFrame(columns=["row_id", "line_key", "level"])
    links = pd.concat(parts, ignore_index=True)
    cx, cy = links["company_code_x"], links["company_code_y"]
    links = links[(cx == "") | (cy == "") | (cx == cy)]
    links["rank"] = links["level"].map({lv: n for n, lv in enumerate(LEVELS)})
    best = links.groupby("row_id")["rank"].transform("min")
    links = links[links["rank"] == best]
    return links[["row_id", "line_key", "level"]].drop_duplicates(["row_id", "line_key"]).reset_index(drop=True)


def _components(v: pd.DataFrame, links: pd.DataFrame) -> dict[str, str]:
    parent: dict[str, str] = {}

    def find(x):
        parent.setdefault(x, x)
        root = x
        while parent[root] != root:
            root = parent[root]
        while parent[x] != root:
            parent[x], x = root, parent[x]
        return root

    doc_of = dict(zip(v["row_id"], v["doc_key"]))
    for rid, lk in zip(links["row_id"], links["line_key"]):
        a, b = find("V:" + doc_of[rid]), find("I:" + lk)
        if a != b:
            parent[a] = b
    roots = {n: find(n) for n in list(parent)}
    order = {r: f"G{k:04d}" for k, r in enumerate(sorted(set(roots.values())), start=1)}
    return {n: order[r] for n, r in roots.items()}


def reconcile(vat: pd.DataFrame, intr: pd.DataFrame, docflow: pd.DataFrame | None = None, period: tuple[str, str] | None = None,
              tax_codes: dict[str, str] | None = None, exempt: set[tuple[str, str]] | None = None,
              abs_tol: float = DEFAULT_ABS, pct_tol: float = DEFAULT_PCT, suggest_days: int = 10, source: str = "invoice") -> SyncResult:
    """vat / intr / docflow are internal frames (schema.apply). period = (YYYY-MM, YYYY-MM).

    source = "invoice" (default, SAP standard): the Intrastat report is built from invoiced billing documents, so VAT and
    Intrastat cover the same invoices in the same period; a month difference is a *period difference* to check and there is
    no "not invoiced yet". source = "goods": the report is built from deliveries / goods movements; month differences are
    timing differences and goods moved without an invoice are expected."""
    if source not in SOURCES:
        raise ValueError(f"source must be one of {SOURCES}")
    tax_codes = dict(schema.DEFAULT_TAX_CODES if tax_codes is None else tax_codes)
    exempt = set(exempt or ())
    warnings: list[str] = []
    if period is None:
        ms = sorted(set(_month(vat["posting_date"])) - {""})
        period = (ms[0], ms[-1]) if ms else ("2026-01", "2026-01")
    months = months_between(*period)
    mset = set(months)
    v = _prepare_vat(vat, tax_codes, mset)
    i = _prepare_int(intr, mset)
    unknown = sorted(set(v.loc[v["kind"] == "unknown", "tax_code"]))
    if unknown:
        warnings.append("unknown_tax_codes:" + ", ".join(c or "(blank)" for c in unknown))
    nb = _neighbours(docflow)
    links = _links(v, i, nb)
    comp = _components(v, links)
    v["group_id"] = ("V:" + v["doc_key"]).map(comp).where(v["eligible"], None).fillna("")
    i["group_id"] = ("I:" + i["line_key"]).map(comp).fillna("")
    lvl_vat = links.groupby("row_id")["level"].first()
    v["match_key"] = v["row_id"].map(lvl_vat).fillna("")
    lvl_int = links.sort_values("level", key=lambda s: s.map({lv: n for n, lv in enumerate(LEVELS)})).groupby("line_key")["level"].first()
    i["match_key"] = i["line_key"].map(lvl_int).fillna("")
    # a goods line on a linked document without its own link keeps the document's group (key "same document")
    v.loc[(v["group_id"] != "") & (v["match_key"] == ""), "match_key"] = "same_document"

    groups, bridge_g, cat_g = _groups(v, i, links, abs_tol, pct_tol, mset, source)
    v["category"] = v["group_id"].map(cat_g).fillna("")
    i["category"] = i["group_id"].map(cat_g).fillna("")
    v["hint"], i["hint"] = "", ""
    _classify_unlinked(v, i, nb, exempt, months, source)
    i["hint"] = (i["hint"] + "; " + i["dq"]).str.strip("; ")
    v["class"] = v["category"].map(cat_class)
    i["class"] = i["category"].map(cat_class)
    v.loc[v["category"] == "EXCLUDED", "class"] = ""
    v["status"] = _status(v, side="vat")
    i["status"] = _status(i, side="int")
    _suggest(v, i, abs_tol, suggest_days)

    # bridge rows for unlinked lines (in period)
    uv = v[(v["group_id"] == "") & v["in_period"] & (v["category"] != "EXCLUDED")]
    ui = i[(i["group_id"] == "") & i["in_period"]]
    rows = [pd.DataFrame({"source": "V" + uv["row_id"].astype(str), "company_code": uv["company_code"], "country": uv["partner_country"],
                          "month": uv["month"], "flow": uv["flow"], "category": uv["category"], "amount": -uv["net_value"]}),
            pd.DataFrame({"source": ui["line_key"], "company_code": ui["company_code"], "country": ui["partner_country"],
                          "month": ui["month"], "flow": ui["flow"], "category": ui["category"], "amount": ui["stat_value"]}),
            bridge_g]
    bridge = pd.concat([r for r in rows if len(r)], ignore_index=True) if any(len(r) for r in rows) else pd.DataFrame(
        columns=["source", "company_code", "country", "month", "flow", "category", "amount"])
    bridge = bridge[bridge["amount"].abs() > 0.004].reset_index(drop=True)
    bridge["class"] = bridge["category"].map(cat_class)

    vv = v[v["in_period"] & (v["category"] != "EXCLUDED")]
    ip = i[i["in_period"]]
    values = pd.concat([
        pd.DataFrame({"company_code": vv["company_code"], "country": vv["partner_country"], "month": vv["month"], "flow": vv["flow"],
                      "vat_value": vv["net_value"], "int_value": 0.0}),
        pd.DataFrame({"company_code": ip["company_code"], "country": ip["partner_country"], "month": ip["month"], "flow": ip["flow"],
                      "vat_value": 0.0, "int_value": ip["stat_value"]})], ignore_index=True)
    settings = dict(abs_tol=abs_tol, pct_tol=pct_tol, exempt=sorted(exempt), tax_codes=tax_codes, suggest_days=suggest_days, source=source)
    return SyncResult(vat=v, intrastat=i, groups=groups, links=links, bridge=bridge, values=values, period=period, months=months,
                      settings=settings, warnings=warnings, docflow=docflow)


def _groups(v, i, links, abs_tol, pct_tol, mset, source="invoice"):
    """Per match group: category, values and bridge rows. Pure-Python over column lists (fast for 100k+ lines)."""
    gv = v[v["group_id"] != ""]
    gi = i[i["group_id"] != ""]
    br_cols = ["source", "company_code", "country", "month", "flow", "category", "amount"]
    if gv.empty:
        cols = ["group_id", "category", "has_timing", "relation", "link_key", "vat_docs", "int_lines", "deliveries", "vat_countries",
                "int_countries", "vat_months", "int_months", "vat_value", "int_value", "difference", "vat_value_period", "int_value_period",
                "difference_period"]
        return pd.DataFrame(columns=cols), pd.DataFrame(columns=br_cols), {}
    key_rank = {lv: n for n, lv in enumerate(LEVELS)}
    lk = links.merge(v[["row_id", "group_id"]], on="row_id")
    best_key = lk.assign(r=lk["level"].map(key_rank)).sort_values("r").groupby("group_id")["level"].first().to_dict()
    A: dict[str, list] = {}
    for rec in zip(gv["group_id"], gv["doc_key"], gv["company_code"], gv["partner_country"], gv["month"], gv["flow"],
                   gv["net_value"].astype(float), gv["in_period"], gv["is_credit"], gv["reference"], gv["fi_document"]):
        A.setdefault(rec[0], []).append(rec)
    B: dict[str, list] = {}
    for rec in zip(gi["group_id"], gi["company_code"], gi["partner_country"], gi["month"], gi["flow"], gi["stat_value"].astype(float),
                   gi["in_period"], gi["is_return"], gi["delivery"].where(gi["delivery"] != "", gi["billing_ref"]), gi["material_doc"], gi["dq"]):
        B.setdefault(rec[0], []).append(rec)
    tcat = "TIMING" if source == "goods" else "PERIOD_DIFF"
    recs, bridge, cats = [], [], {}
    for gid in sorted(A):
        a, b = A[gid], B.get(gid, [])
        V = sum(r[6] for r in a)
        I = sum(r[5] for r in b)
        vc, ic = {r[3] for r in a}, {r[2] for r in b}
        vf, inf = {r[5] for r in a}, {r[4] for r in b}
        vm, im = {r[4] for r in a}, {r[3] for r in b}
        a_in, b_in = [r for r in a if r[7]], [r for r in b if r[6]]
        is_return = any(r[8] for r in a) and (any(r[7] for r in b) or bool(inf and inf != vf))
        tol = max(abs_tol, pct_tol / 100 * max(abs(V), abs(I)))
        vd = 0.0 if is_return else I - V
        timing = vm != im or len(a_in) != len(a) or len(b_in) != len(b)
        if is_return:
            cat = "RETURN"
        elif vc != ic:
            cat = "COUNTRY_DIFF"
        elif vf != inf:
            cat = "FLOW_DIFF"
        elif abs(vd) > tol:
            cat = "VALUE_DIFF"
        elif timing:
            cat = tcat
        elif any(r[10] for r in b):
            cat = "MASTER_DATA"
        elif abs(vd) > 0.004:
            cat = "ROUNDING"
        else:
            cat = "MATCHED"
        cats[gid] = cat
        dels = sorted({r[8] or r[9] for r in b})
        Vp, Ip = sum(r[6] for r in a_in), sum(r[5] for r in b_in)
        recs.append(dict(group_id=gid, category=cat, has_timing=timing, relation=f"{len({r[1] for r in a})}:{max(len(dels), 1)}",
                         link_key=best_key.get(gid, ""), vat_docs=", ".join(sorted({r[9] or r[10] for r in a})), int_lines=len(b),
                         deliveries=", ".join(dels), vat_countries=", ".join(sorted(vc)), int_countries=", ".join(sorted(ic)),
                         vat_months=", ".join(sorted(vm)), int_months=", ".join(sorted(im)), vat_value=round(V, 2), int_value=round(I, 2),
                         difference=round(I - abs(V) if is_return else I - V, 2), vat_value_period=round(Vp, 2),
                         int_value_period=round(Ip, 2), difference_period=round(Ip - Vp, 2)))
        cells: dict[tuple, float] = {}
        for r in a_in:
            k = (r[2], r[3], r[4], r[5])
            cells[k] = cells.get(k, 0.0) - r[6]
        for r in b_in:
            k = (r[1], r[2], r[3], r[4])
            cells[k] = cells.get(k, 0.0) + r[5]
        if cat in ("RETURN", "COUNTRY_DIFF", "FLOW_DIFF"):
            for k, d in cells.items():
                bridge.append((gid, *k, cat, d))
            continue
        main = max(a, key=lambda r: abs(r[6]))
        star = (main[2], main[3], main[4], main[5])
        if star not in cells and b_in:
            mb = max(b_in, key=lambda r: abs(r[5]))
            star = (mb[1], mb[2], mb[3], mb[4])
        vcat = "VALUE_DIFF" if abs(vd) > tol else "ROUNDING"
        for k, d in cells.items():
            if k == star and abs(vd) > 0.004:
                bridge.append((gid, *k, vcat, vd))
                d = d - vd
            if abs(d) > 0.004:
                bridge.append((gid, *k, tcat, d))
    return pd.DataFrame(recs), pd.DataFrame(bridge, columns=br_cols), cats



def _classify_unlinked(v, i, nb, exempt, months, source="invoice"):
    m = v["group_id"] == ""
    kind = v["kind"]
    exempt_v = pd.Series([(c, f) in exempt for c, f in zip(v["company_code"], v["flow"])], index=v.index, dtype=bool)
    cat = pd.Series("MISSING_IN_INTRASTAT", index=v.index)
    cat = cat.mask(v["is_credit"] | v["is_debit"], "PRICE_CORRECTION")
    cat = cat.mask(exempt_v, "BELOW_THRESHOLD")
    cat = cat.mask(kind == "call_off_supply", "CALL_OFF_STOCK")
    cat = cat.mask(kind.isin({"service_supply", "service_acquisition"}), "SERVICES")
    cat = cat.mask(kind == "triangulation", "TRIANGULATION")
    cat = cat.mask(kind == "unknown", "UNKNOWN_TAX_CODE")
    cat = cat.mask(kind == "exclude", "EXCLUDED")
    v.loc[m, "category"] = cat[m]
    # hint: deliveries known from the document flow but not in the Intrastat report
    if len(nb):
        dels = nb[nb["other_type"].isin(DELIVERY_TYPES)].groupby("doc")["other"].apply(lambda s: ", ".join(sorted(set(s))))
        miss = m & (v["category"] == "MISSING_IN_INTRASTAT")
        v.loc[miss, "hint"] = v.loc[miss, "billing_doc"].map(dels).fillna("").map(lambda d: f"delivery {d} not in the Intrastat report" if d else "")
    # Intrastat side
    mi = i["group_id"] == ""
    billed = set()
    if len(nb):
        billed = set(nb.loc[nb["other_type"].isin(BILL_TYPES), "doc"])
    in_flow = set(nb["doc"]) if len(nb) else set()
    last = pd.Period(months[-1], freq="M").to_timestamp(how="end").normalize()
    late = (last - i["movement_date"]).dt.days.between(0, LAST_DAYS - 1)
    no_bill_flow = i["delivery"].isin(in_flow) & ~i["delivery"].isin(billed)
    cat = pd.Series("MISSING_IN_VAT", index=i.index)
    if source == "goods":  # invoice-based reports contain invoiced documents only
        cat = cat.mask((i["billing_ref"] == "") & (no_bill_flow | (late & ~i["delivery"].isin(in_flow))), "NOT_YET_INVOICED")
    cat = cat.mask(i["is_calloff"], "CALL_OFF_STOCK")
    cat = cat.mask(i["is_own"], "OWN_TRANSFER")
    cat = cat.mask(i["is_return"], "RETURN")
    cat = cat.mask(i["is_repair"], "REPAIR")
    i.loc[mi, "category"] = cat[mi]
    hm = mi & (i["category"] == "MISSING_IN_VAT") & (i["billing_ref"] != "")
    i.loc[hm, "hint"] = "billing document " + i.loc[hm, "billing_ref"] + " not in the intra-EU VAT extract - check the tax code"


def _status(frame, side):
    linked = frame["group_id"] != ""
    st = pd.Series("ONLY_VAT" if side == "vat" else "ONLY_INTRASTAT", index=frame.index)
    st = st.mask(linked & frame["category"].isin({"MATCHED", "ROUNDING"}), "MATCHED")
    st = st.mask(linked & ~frame["category"].isin({"MATCHED", "ROUNDING"}), "LINKED_DIFF")
    if side == "vat":
        st = st.mask(frame["category"] == "EXCLUDED", "OUT_OF_SCOPE")
    return st


def _suggest(v, i, abs_tol, days):
    """Unlinked VAT line <-> unlinked Intrastat movement with the same country and flow, nearest value (within 1 %) and
    dates within the window: a suggestion only, the lines stay unexplained. O(n log n) with merge_asof, 1:1."""
    v["possible_match"], i["possible_match"] = "", ""
    a = v[(v["category"] == "MISSING_IN_INTRASTAT") & v["posting_date"].notna()][["row_id", "partner_country", "flow", "net_value", "posting_date", "reference", "fi_document"]]
    b = i[(i["category"] == "MISSING_IN_VAT") & i["movement_date"].notna()]
    if a.empty or b.empty:
        return
    alt = b["billing_ref"].where(b["billing_ref"] != "", b["material_doc"].where(b["material_doc"] != "", "Intrastat line " + b["row_id"].astype(str)))
    b = b.assign(doc=b["delivery"].where(b["delivery"] != "", alt))
    bg = b.groupby(["partner_country", "flow", "doc"]).agg(stat_value=("stat_value", "sum"), movement_date=("movement_date", "min")).reset_index()
    a = a.assign(val=a["net_value"].astype(float)).sort_values("val")
    bg = bg.assign(val=bg["stat_value"].astype(float)).sort_values("val")
    pairs = pd.merge_asof(a, bg, on="val", by=["partner_country", "flow"], direction="nearest")
    pairs = pairs[pairs["doc"].notna()]
    if pairs.empty:
        return
    tol = (pairs["net_value"].abs() * 0.01).clip(lower=abs_tol)
    ok = ((pairs["net_value"] - pairs["stat_value"]).abs() <= tol) & ((pairs["posting_date"] - pairs["movement_date"]).dt.days.abs() <= days)
    pairs = pairs[ok].drop_duplicates(["partner_country", "flow", "doc"])
    if pairs.empty:
        return
    v_txt = pairs["doc"] + " (" + pairs["movement_date"].dt.strftime("%Y-%m-%d") + ", " + pairs["stat_value"].map(lambda x: f"{x:,.2f}") + ")"
    v["possible_match"] = v["row_id"].map(dict(zip(pairs["row_id"], v_txt))).fillna("")
    ref = pairs["reference"].where(pairs["reference"] != "", pairs["fi_document"])
    i_txt = ref + " (" + pairs["posting_date"].dt.strftime("%Y-%m-%d") + ", " + pairs["net_value"].map(lambda x: f"{x:,.2f}") + ")"
    keymap = dict(zip(zip(pairs["partner_country"], pairs["flow"], pairs["doc"]), i_txt))
    bkeys = pd.Series(list(zip(b["partner_country"], b["flow"], b["doc"])), index=b.index).map(keymap)
    i.loc[b.index, "possible_match"] = bkeys.fillna("").values



# ---------------------------------------------------------------------------------------------------------------
# Views
# ---------------------------------------------------------------------------------------------------------------
def _filter(frame, months=None, flows=None, company=None):
    f = frame
    if months:
        f = f[f["month"].isin(months)]
    if flows:
        f = f[f["flow"].isin(flows)]
    if company:
        f = f[f["company_code"].isin(company)]
    return f


def summary(res: SyncResult, months=None, flows=None, company=None, by=("country", "month", "flow")) -> pd.DataFrame:
    """VAT vs Intrastat by the given keys, with the difference split into explained / to check / unexplained."""
    by = list(by)
    vals = _filter(res.values, months, flows, company).groupby(by, as_index=False)[["vat_value", "int_value"]].sum()
    br = _filter(res.bridge, months, flows, company)
    piv = br.pivot_table(index=by, columns="class", values="amount", aggfunc="sum", fill_value=0.0).reset_index() if len(br) else pd.DataFrame(columns=by)
    out = vals.merge(piv, on=by, how="outer").fillna(0.0)
    for c in (EXPLAINED, CHECK, UNEXPLAINED):
        if c not in out:
            out[c] = 0.0
    out["difference"] = out["int_value"] - out["vat_value"]
    out = out.rename(columns={EXPLAINED: "explained", CHECK: "to_check", UNEXPLAINED: "unexplained"})
    for c in ("vat_value", "int_value", "difference", "explained", "to_check", "unexplained"):
        out[c] = out[c].astype(float).round(2)
    return out[by + ["vat_value", "int_value", "difference", "explained", "to_check", "unexplained"]].sort_values(by).reset_index(drop=True)


def causes(res: SyncResult, months=None, flows=None, company=None) -> pd.DataFrame:
    br = _filter(res.bridge, months, flows, company)
    if br.empty:
        return pd.DataFrame(columns=["category", "class", "items", "amount", "abs_amount"])
    out = br.groupby("category").agg(items=("source", "nunique"), amount=("amount", "sum"), abs_amount=("amount", lambda s: s.abs().sum())).reset_index()
    out["class"] = out["category"].map(cat_class)
    out["order"] = out["category"].map({c: n for n, c in enumerate(BRIDGE_ORDER)})
    out = out.sort_values("order").drop(columns="order")
    out[["amount", "abs_amount"]] = out[["amount", "abs_amount"]].round(2)
    return out[["category", "class", "items", "amount", "abs_amount"]].reset_index(drop=True)


def waterfall(res: SyncResult, months=None, flows=None, company=None) -> pd.DataFrame:
    """Rows: start (VAT), one step per category, end (Intrastat). sum(steps) == end - start."""
    vals = _filter(res.values, months, flows, company)
    start, end = float(vals["vat_value"].sum()), float(vals["int_value"].sum())
    c = causes(res, months, flows, company)
    rows = [("VAT", "total", round(start, 2))]
    rows += [(r["category"], "step", r["amount"]) for r in c.to_dict("records") if abs(r["amount"]) > 0.004]
    rows.append(("INTRASTAT", "total", round(end, 2)))
    return pd.DataFrame(rows, columns=["step", "kind", "amount"])


def kpis(res: SyncResult, months=None, flows=None, company=None) -> dict:
    v = _filter(res.vat[res.vat["in_period"]], months, flows, company)
    i = _filter(res.intrastat[res.intrastat["in_period"]], months, flows, company)
    goods = v[v["eligible"]]
    linked = goods[goods["group_id"] != ""]
    br = _filter(res.bridge, months, flows, company)
    vals = _filter(res.values, months, flows, company)
    return dict(vat_docs=int(v["doc_key"].nunique()), vat_lines=len(v), int_lines=len(i),
                matched_pct=round(100.0 * len(linked) / len(goods), 1) if len(goods) else 0.0,
                matched_value_pct=round(float(100.0 * linked["net_value"].abs().sum() / goods["net_value"].abs().sum()), 1) if len(goods) else 0.0,
                int_linked_pct=round(float(100.0 * (i["group_id"] != "").sum() / len(i)), 1) if len(i) else 0.0,
                vat_value=round(float(vals["vat_value"].sum()), 2), int_value=round(float(vals["int_value"].sum()), 2),
                difference=round(float(vals["int_value"].sum() - vals["vat_value"].sum()), 2),
                explained=round(float(br.loc[br["class"] == EXPLAINED, "amount"].sum()), 2),
                to_check_abs=round(float(br.loc[br["class"] == CHECK, "amount"].abs().sum()), 2),
                unexplained_abs=round(float(br.loc[br["class"] == UNEXPLAINED, "amount"].abs().sum()), 2),
                unexplained=round(float(br.loc[br["class"] == UNEXPLAINED, "amount"].sum()), 2),
                master_data=int(i.loc[i["dq"] != "", "group_id"].replace("", None).dropna().nunique() + ((i["dq"] != "") & (i["group_id"] == "")).sum()))


VAT_VIEW = ["status", "category", "group_id", "match_key", "company_code", "fi_document", "fiscal_year", "line_item", "doc_type", "posting_date",
            "month", "reference", "billing_doc", "purchase_order", "billing_type", "tax_code", "kind", "flow", "partner_country", "vat_id",
            "net_value", "hint", "possible_match"]
INT_VIEW = ["status", "category", "group_id", "match_key", "company_code", "billing_ref", "billing_item", "billing_type", "delivery", "delivery_item", "material_doc", "movement_type",
            "movement_date", "month", "material", "cn8", "net_kg", "stat_value", "flow", "partner_country", "transaction_nature",
            "purchase_order", "reference", "hint", "possible_match"]


def only_in_vat(res: SyncResult, months=None) -> pd.DataFrame:
    v = res.vat[(res.vat["status"] == "ONLY_VAT") & res.vat["in_period"]]
    return _filter(v, months)[VAT_VIEW].reset_index(drop=True)


def only_in_intrastat(res: SyncResult, months=None) -> pd.DataFrame:
    i = res.intrastat[(res.intrastat["status"] == "ONLY_INTRASTAT") & res.intrastat["in_period"]]
    return _filter(i, months)[INT_VIEW].reset_index(drop=True)


def timing(res: SyncResult) -> pd.DataFrame:
    g = res.groups
    if g.empty:
        return g
    t = g[g["has_timing"] | g["category"].isin(["TIMING", "PERIOD_DIFF"])]
    return t.reset_index(drop=True)


def doc_flow_dot(res: SyncResult, group_id: str | None = None, vat_row: int | None = None, int_key: str | None = None, lang: str = "en") -> str:
    """Graphviz DOT: invoice -> delivery / goods movement -> Intrastat line, edges labelled with the matching key."""
    from vat_mapper.sync.texts import LINK_TEXT, cat_label

    v, i = res.vat, res.intrastat
    if group_id:
        a, b = v[v["group_id"] == group_id], i[i["group_id"] == group_id]
    elif vat_row is not None:
        a, b = v[v["row_id"] == vat_row], i.iloc[0:0]
    else:
        a, b = v.iloc[0:0], i[i["line_key"] == int_key]
    pl = lang == "pl"
    lines = ["digraph G {", "rankdir=LR;", 'node [shape=box, style="rounded,filled", fontname="Helvetica", fontsize=10];',
             'edge [fontname="Helvetica", fontsize=9, color="#4A5568"];']

    def q(s):
        return str(s).replace('"', "'")

    for r in a.to_dict("records"):
        title = ("Faktura / dokument VAT" if pl else "Invoice / VAT document")
        lbl = f"{title}\\nXBLNR {r['reference'] or '-'}\\nBELNR {r['fi_document'] or '-'} · VBELN {r['billing_doc'] or '-'}\\n{r['posting_date']:%Y-%m-%d} · {r['tax_code']} · {r['partner_country']}\\n{r['net_value']:,.2f} EUR"
        lines.append(f'"V{r["row_id"]}" [label="{q(lbl)}", fillcolor="#DDEBF7"];')
    dels = {}
    for r in b.to_dict("records"):
        dkey = r["delivery"] or r["material_doc"] or r["line_key"]
        if dkey not in dels:
            kind = ("Dostawa" if pl else "Delivery") if r["delivery"] else ("Ruch towaru" if pl else "Goods movement")
            dl = f"{kind} {dkey}\\nBWART {r['movement_type'] or '-'} · {r['movement_date']:%Y-%m-%d}\\nMBLNR {r['material_doc'] or '-'}"
            lines.append(f'"D{q(dkey)}" [label="{q(dl)}", fillcolor="#FFF2CC"];')
            dels[dkey] = r
        il = f"Intrastat {r['flow']} · {r['partner_country']}\\nCN8 {r['cn8']} · {r['net_kg']:,.1f} kg\\n{r['stat_value']:,.2f} EUR"
        lines.append(f'"{r["line_key"]}" [label="{q(il)}", fillcolor="#E2F0D9"];')
        lines.append(f'"D{q(dkey)}" -> "{r["line_key"]}";')
    lk = res.links
    edges = set()
    for rid, key, level in zip(lk["row_id"], lk["line_key"], lk["level"]):
        if rid in set(a["row_id"]) and key in set(b["line_key"]):
            r = b[b["line_key"] == key].iloc[0]
            dkey = r["delivery"] or r["material_doc"] or r["line_key"]
            if (rid, dkey) not in edges:
                edges.add((rid, dkey))
                lines.append(f'"V{rid}" -> "D{q(dkey)}" [label="{q(LINK_TEXT["pl" if pl else "en"].get(level, level).split(" (")[0])}"];')
    cat = (a["category"].iloc[0] if len(a) else (b["category"].iloc[0] if len(b) else ""))
    if cat:
        lines.append(f'labelloc="t"; label="{q(cat_label(cat, lang))}";')
    lines.append("}")
    return "\n".join(lines)
