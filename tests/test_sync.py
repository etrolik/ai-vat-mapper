"""VAT register <-> Intrastat sync, goods-movement based Intrastat source (v3.7.0 behaviour): schema, matching cascade, categories, bridge, views, report, templates."""

from __future__ import annotations

import io

import pandas as pd
import pytest
from openpyxl import load_workbook

from vat_mapper.sync import engine, report, sample, schema
from vat_mapper.sync.texts import BRIDGE_ORDER, CATS, CLASS_TEXT, LINK_TEXT, STATUS_TEXT, UI, cat_class, cat_label


def _frames(vat=None, intr=None, flow=None):
    v, i, f = sample.load("goods")
    v, i, f = (vat if vat is not None else v), (intr if intr is not None else i), (flow if flow is not None else f)
    V = schema.apply(v, schema.propose(list(v.columns), "vat"), "vat")
    I = schema.apply(i, schema.propose(list(i.columns), "intrastat"), "intrastat")
    F = schema.apply(f, schema.propose(list(f.columns), "docflow"), "docflow") if f is not None else None
    return V, I, F


def _run(**kw):
    V, I, F = _frames()
    args = dict(period=sample.PERIOD, exempt={("CZ01", "A")}, source="goods")
    args.update(kw)
    if "no_flow" in args:
        args.pop("no_flow")
        F = None
    return engine.reconcile(V, I, F, **args)


@pytest.fixture(scope="module")
def res():
    return _run()


@pytest.fixture(scope="module")
def raw():
    return sample.load("goods")


def _cats_by_scenario(res, raw):
    v = res.vat.assign(SC=raw[0]["SCENARIO"].values)
    i = res.intrastat.assign(SC=raw[1]["SCENARIO"].values)
    out = {}
    for frame in (v, i):
        for sc, cat in zip(frame["SC"], frame["category"]):
            out.setdefault(sc, set()).add(cat)
    return out


# --- sample data ---------------------------------------------------------------------------------------------
def test_sample_files_match_the_generator(raw):
    v, i, f = sample.build_mode("goods")
    assert len(v) == len(raw[0]) and len(i) == len(raw[1]) and len(f) == len(raw[2])
    assert list(raw[0].columns) == sample.VAT_COLS and list(raw[1].columns) == sample.INT_COLS and list(raw[2].columns) == sample.FLOW_COLS


def test_sample_is_sap_like(raw):
    v, i, _ = raw
    assert {"BUKRS", "BELNR", "GJAHR", "XBLNR", "VBELN", "MWSKZ", "HWBAS"} <= set(v.columns)
    assert {"VBELN_VL", "POSNR_VL", "MBLNR", "BWART", "WADAT_IST", "STAWN", "NTGEW", "STAT_VALUE"} <= set(i.columns)
    assert v["BELNR"].str.len().eq(10).all()
    assert set(v["LAND1"]) >= {"DE", "FR", "CZ", "NL", "IT", "SK", "AT"}
    assert set(v["BUKRS"]) == {"PL01", "CZ01"}
    months = set(v["BUDAT"].str[:7]) | set(i["WADAT_IST"].str[:7])
    assert {"2026-09", "2026-10", "2026-11", "2026-12", "2027-01"} <= months


def test_sample_has_invoice_number_different_from_document_numbers(raw):
    v = raw[0]
    sales = v[v["BLART"] == "RV"]
    assert (sales["XBLNR"] != sales["BELNR"]).all() and (sales["XBLNR"] != sales["VBELN"]).all()


# --- schema ---------------------------------------------------------------------------------------------------
def test_propose_maps_every_sample_column(raw):
    for frame, kind in zip(raw, ("vat", "intrastat", "docflow")):
        m = schema.propose(list(frame.columns), kind)
        assert schema.missing(m, kind) == []
        assert len(set(m.values())) == len(m)
    assert schema.propose(list(raw[0].columns), "vat")["billing_doc"] == "VBELN"
    assert schema.propose(list(raw[1].columns), "intrastat")["billing_ref"] == "VBELN_VF"


def test_propose_understands_oracle_and_polish_names():
    m = schema.propose(["GL_DATE", "TRX_NUMBER", "TAX_RATE_CODE", "COUNTRY", "TAXABLE_AMT", "CUSTOMER_TRX_ID"], "vat")
    assert m == {"posting_date": "GL_DATE", "reference": "TRX_NUMBER", "tax_code": "TAX_RATE_CODE", "partner_country": "COUNTRY",
                 "net_value": "TAXABLE_AMT", "billing_doc": "CUSTOMER_TRX_ID"}
    m = schema.propose(["Data wydania", "Kierunek", "Kraj", "Wartość", "Dostawa"], "intrastat")
    assert schema.missing(m, "intrastat") == [] and m["delivery"] == "Dostawa"


def test_missing_reports_required_and_key_fields():
    assert "net_value" in schema.missing({"posting_date": "a", "partner_country": "b", "tax_code": "c", "fi_document": "d"}, "vat")
    miss = schema.missing({"posting_date": "a", "partner_country": "b", "net_value": "c"}, "vat")
    assert "tax_code" in miss and any("fi_document" in x for x in miss)
    assert any("delivery" in x for x in schema.missing({"movement_date": "a", "flow": "b", "partner_country": "c", "stat_value": "d"}, "intrastat"))


def test_number_and_date_parsing():
    s = schema.to_num(pd.Series(["1 234,56", "1,234.56", "100-", "", "abc", "-5.5"]))
    assert s.tolist() == [1234.56, 1234.56, -100.0, 0.0, 0.0, -5.5]
    d = schema.to_date(pd.Series(["2026-12-30", "30.12.2026", "20261230", ""]))
    assert d.iloc[0] == d.iloc[1] == d.iloc[2] == pd.Timestamp("2026-12-30") and pd.isna(d.iloc[3])


def test_apply_normalises_flow_country_and_codes():
    raw = pd.DataFrame({"d": ["2026-10-01"] * 4, "f": ["1", "2", "Arrival", "wywóz"], "c": ["el", "de", "DE", "AT"], "v": ["1", "2", "3", "4"], "x": ["a"] * 4})
    out = schema.apply(raw, {"movement_date": "d", "flow": "f", "partner_country": "c", "stat_value": "v", "delivery": "x"}, "intrastat")
    assert out["flow"].tolist() == ["A", "D", "A", "D"]
    assert out["partner_country"].tolist() == ["GR", "DE", "DE", "AT"]
    assert out["row_id"].tolist() == [1, 2, 3, 4]


@pytest.mark.parametrize("kind", ["vat", "intrastat", "docflow"])
@pytest.mark.parametrize("lang", ["en", "pl"])
def test_templates_have_description_row_and_sap_names(kind, lang, raw):
    ex = dict(zip(("vat", "intrastat", "docflow"), raw))[kind]
    wb = load_workbook(io.BytesIO(schema.template_excel(kind, lang, ex)))
    ws = wb.worksheets[0]
    heads = [c.value for c in ws[2]]
    assert schema.missing(schema.propose(heads, kind), kind) == []
    desc = [c.value for c in ws[1]]
    assert any(str(d).startswith("* ") for d in desc)
    if lang == "pl":
        assert any("Data" in str(d) or "Dokument" in str(d) for d in desc)
    assert ws.cell(3, 1).value is not None and "About" in wb.sheetnames


# --- matching -------------------------------------------------------------------------------------------------
def test_every_matching_key_is_used(res):
    assert set(res.links["level"]) == {"billing_ref", "docflow", "purchase_order", "reference"}
    assert set(res.vat["match_key"]) >= {"billing_ref", "docflow", "purchase_order", "reference", ""}


def test_cascade_keeps_the_most_precise_key():
    V, I, F = _frames()
    # put the billing document on every Intrastat line that docflow can link: billing_ref (level 1) must win
    dl = F[F["subsequent_type"] == "M"].drop_duplicates("preceding_doc").set_index("preceding_doc")["subsequent_doc"]
    I = I.assign(billing_ref=I["billing_ref"].where(I["billing_ref"] != "", I["delivery"].map(dl).fillna("")))
    r = engine.reconcile(V, I, F, period=sample.PERIOD, exempt={("CZ01", "A")}, source="goods")
    assert (r.vat["match_key"] == "docflow").sum() == 2  # 2nd invoice of the delivery billed twice + returns credit memo (VBTYP O)
    assert (r.vat["match_key"] == "billing_ref").sum() > 20


EXPECTED = {
    "Matched": {"MATCHED"},
    "Matched - rounding 0.40 EUR": {"ROUNDING"},
    "Timing - invoice Dec, goods issue Jan": {"TIMING"},
    "Timing - goods issue Nov, invoice Dec": {"TIMING"},
    "Timing - goods issue Sep, invoice Oct": {"TIMING"},
    "Timing - goods issue Dec, invoice Jan": {"TIMING"},
    "Timing - goods received Nov, purchase invoice Dec": {"TIMING"},
    "Only in VAT - services (engineering / commissioning)": {"SERVICES"},
    "Only in VAT - service line on a mixed invoice (installation)": {"SERVICES"},
    "Matched - goods line of a mixed goods + service invoice": {"MATCHED"},
    "Only in VAT - services received (software support)": {"SERVICES"},
    "Only in VAT - triangulation (PL01 intermediary, goods go directly from DE)": {"TRIANGULATION"},
    "Only in VAT - price correction (credit memo, no goods movement)": {"PRICE_CORRECTION"},
    "Only in VAT - price correction (debit memo, no goods movement)": {"PRICE_CORRECTION"},
    "Return - credit memo for returned goods": {"RETURN"},
    "Return - returned goods reported as arrival (nature 21)": {"RETURN"},
    "Only in Intrastat - goods sent for repair (no sale invoice)": {"REPAIR"},
    "Only in VAT - repair service invoice": {"SERVICES"},
    "Only in Intrastat - transfer to call-off stock (VAT at call-off)": {"CALL_OFF_STOCK"},
    "Only in VAT - call-off from call-off stock (goods reported in Intrastat earlier)": {"CALL_OFF_STOCK"},
    "Only in Intrastat - own-goods transfer to own warehouse in DE (deemed supply not in VAT register)": {"OWN_TRANSFER"},
    "Matched - own-goods transfer with internal VAT document": {"MATCHED"},
    "Only in Intrastat - goods issued 30 Dec, not invoiced yet": {"NOT_YET_INVOICED"},
    "Below threshold - CZ01 arrivals not obliged": {"BELOW_THRESHOLD"},
    "Value mismatch - statistical value incl. freight / wrong price": {"VALUE_DIFF"},
    "Country difference - customer VAT ID DE, goods shipped to AT": {"COUNTRY_DIFF"},
    "Several deliveries to one invoice (goods issue Nov + Dec)": {"TIMING"},
    "One delivery billed in two invoices (Oct + Nov)": {"TIMING"},
    "Missing in Intrastat - delivery not picked up by the Intrastat report": {"MISSING_IN_INTRASTAT"},
    "Missing in VAT - billing document posted with a domestic tax code": {"MISSING_IN_VAT"},
    "No document link - suggested match on country, value and date": {"MISSING_IN_INTRASTAT", "MISSING_IN_VAT"},
}


def test_every_scenario_gets_its_category(res, raw):
    got = _cats_by_scenario(res, raw)
    assert set(got) == set(EXPECTED)
    for sc, cats in EXPECTED.items():
        assert got[sc] == cats, sc


def test_one_to_many_and_many_to_one_groups(res, raw):
    g = res.groups
    assert "1:2" in set(g["relation"]) and "2:1" in set(g["relation"])
    two = g[g["relation"] == "2:1"].iloc[0]
    assert two["vat_months"] == "2026-10, 2026-11" and two["int_months"] == "2026-10" and two["difference"] == 0


def test_timing_group_out_of_period_contributes_full_value(res):
    g = res.groups.set_index("group_id")
    jan = g[g["int_months"] == "2027-01"].iloc[0]
    assert jan["category"] == "TIMING" and jan["difference"] == 0 and jan["difference_period"] == -jan["vat_value"]


def test_return_compares_credit_memo_and_arrival(res):
    g = res.groups[res.groups["category"] == "RETURN"].iloc[0]
    assert g["vat_value"] == -3150.0 and g["int_value"] == 3150.0 and g["difference"] == 0


def test_hints_and_suggestions(res, raw):
    v = res.vat.assign(SC=raw[0]["SCENARIO"].values)
    i = res.intrastat.assign(SC=raw[1]["SCENARIO"].values)
    assert v.loc[v["SC"].str.startswith("Missing in Intrastat"), "hint"].iloc[0].startswith("delivery ")
    assert "not in the intra-EU VAT extract" in i.loc[i["SC"].str.startswith("Missing in VAT"), "hint"].iloc[0]
    sug_v = v.loc[v["SC"].str.startswith("No document link"), "possible_match"].iloc[0]
    sug_i = i.loc[i["SC"].str.startswith("No document link"), "possible_match"].iloc[0]
    assert "12,340.00" in sug_v and "2026-10-27" in sug_v and "NL-INV" in sug_i
    assert (v["possible_match"] != "").sum() == 1


def test_status_values(res):
    assert set(res.vat["status"]) <= set(STATUS_TEXT["en"]) and set(res.intrastat["status"]) <= set(STATUS_TEXT["en"])
    assert (res.vat.loc[res.vat["category"] == "MATCHED", "status"] == "MATCHED").all()
    assert (res.vat.loc[res.vat["category"] == "SERVICES", "status"] == "ONLY_VAT").all()


# --- settings -------------------------------------------------------------------------------------------------
def test_without_exempt_the_cz01_arrivals_are_missing():
    r = _run(exempt=set())
    cz = r.vat[r.vat["company_code"] == "CZ01"]
    assert set(cz["category"]) == {"MISSING_IN_INTRASTAT"}


def test_tolerance_turns_value_difference_into_rounding():
    r = _run(abs_tol=5000.0)
    assert "VALUE_DIFF" not in set(r.groups["category"])
    assert "ROUNDING" in set(r.groups["category"])


def test_unknown_tax_code_is_reported():
    codes = dict(schema.DEFAULT_TAX_CODES)
    codes.pop("T1")
    r = _run(tax_codes=codes)
    assert r.warnings and "T1" in r.warnings[0]
    assert set(r.vat.loc[r.vat["tax_code"] == "T1", "category"]) == {"UNKNOWN_TAX_CODE"}


def test_vat_kind_column_overrides_the_tax_code_map():
    V, I, F = _frames()
    V.loc[V["tax_code"] == "T1", "vat_kind"] = "exclude"
    r = engine.reconcile(V, I, F, period=sample.PERIOD, exempt={("CZ01", "A")}, source="goods")
    t1 = r.vat[r.vat["tax_code"] == "T1"]
    assert set(t1["category"]) == {"EXCLUDED"} and set(t1["status"]) == {"OUT_OF_SCOPE"}
    assert not r.bridge["source"].isin("V" + t1["row_id"].astype(str)).any()


def test_without_document_flow_references_still_link():
    r = _run(no_flow=True)
    assert "docflow" not in set(r.links["level"])
    assert {"billing_ref", "purchase_order", "reference"} <= set(r.links["level"])
    assert (r.vat["status"] == "ONLY_VAT").sum() > (_run().vat["status"] == "ONLY_VAT").sum()
    s = engine.summary(r)
    assert ((s["difference"] - s["explained"] - s["to_check"] - s["unexplained"]).abs() < 0.01).all()


def test_period_filter():
    r = _run(period=("2026-12", "2026-12"))
    assert r.months == ["2026-12"]
    assert set(r.bridge["month"]) == {"2026-12"} and set(r.values["month"]) == {"2026-12"}


# --- bridge and views -----------------------------------------------------------------------------------------
@pytest.mark.parametrize("by", [("country", "month", "flow"), ("country",), ("month",), ("flow",), ("company_code", "country")])
def test_bridge_explains_every_cell_exactly(res, by):
    s = engine.summary(res, by=by)
    assert ((s["difference"] - s["explained"] - s["to_check"] - s["unexplained"]).abs() < 0.01).all()


@pytest.mark.parametrize("flows", [None, ["D"], ["A"]])
@pytest.mark.parametrize("months", [None, ["2026-12"], ["2026-10", "2026-11"]])
def test_waterfall_reconciles(res, flows, months):
    wf = engine.waterfall(res, months, flows)
    assert wf.iloc[0]["step"] == "VAT" and wf.iloc[-1]["step"] == "INTRASTAT"
    steps = wf[wf["kind"] == "step"]["amount"].sum()
    assert abs(wf.iloc[0]["amount"] + steps - wf.iloc[-1]["amount"]) < 0.01
    order = [s for s in wf["step"] if s not in ("VAT", "INTRASTAT")]
    assert order == [s for s in BRIDGE_ORDER if s in order]


def test_kpis(res):
    k = engine.kpis(res)
    assert k["vat_docs"] == 68 and k["vat_lines"] == 69 and k["int_lines"] == 107
    assert 80 < k["matched_pct"] < 95 and k["unexplained_abs"] > 0 and k["to_check_abs"] > 0
    assert abs(k["int_value"] - k["vat_value"] - k["difference"]) < 0.01
    assert all(isinstance(x, (int, float)) and not hasattr(x, "dtype") for x in k.values())
    kd = engine.kpis(res, ["2026-12"])
    assert kd["unexplained_abs"] == 9900.0 and kd["to_check_abs"] == 6800.0


def test_causes_classes(res):
    c = engine.causes(res)
    assert set(c["class"]) == {"explained", "check", "unexplained"}
    assert c.set_index("category").loc["TIMING", "class"] == "explained"
    assert c.set_index("category").loc["VALUE_DIFF", "amount"] == 3250.0


def test_only_in_tables_and_timing(res):
    ov, oi = engine.only_in_vat(res), engine.only_in_intrastat(res)
    assert set(ov["category"]) >= {"SERVICES", "TRIANGULATION", "PRICE_CORRECTION", "BELOW_THRESHOLD", "CALL_OFF_STOCK", "MISSING_IN_INTRASTAT"}
    assert set(oi["category"]) >= {"REPAIR", "CALL_OFF_STOCK", "OWN_TRANSFER", "NOT_YET_INVOICED", "MISSING_IN_VAT"}
    assert list(ov.columns) == engine.VAT_VIEW and list(oi.columns) == engine.INT_VIEW
    tm = engine.timing(res)
    assert len(tm) >= 7 and (tm["has_timing"]).all()


def test_doc_flow_dot(res):
    gid = res.groups[res.groups["relation"] == "1:2"]["group_id"].iloc[0]
    dot = engine.doc_flow_dot(res, group_id=gid)
    assert dot.startswith("digraph") and dot.count("Delivery") == 2 and "Billing document" in dot
    assert "Dostawa" in engine.doc_flow_dot(res, group_id=gid, lang="pl")
    v = res.vat[res.vat["category"] == "SERVICES"].iloc[0]
    assert "Invoice" in engine.doc_flow_dot(res, vat_row=int(v["row_id"]))
    k = res.intrastat[res.intrastat["category"] == "REPAIR"]["line_key"].iloc[0]
    assert "Y41" in engine.doc_flow_dot(res, int_key=k)


def test_scales_to_large_files():
    import time

    v, i, f = sample.load("goods")
    parts_v, parts_i, parts_f = [], [], []
    for k in range(150):
        p = f"{k:03d}"
        a, b, c = v.copy(), i.copy(), f.copy()
        for col in ("BELNR", "XBLNR", "VBELN", "EBELN"):
            a[col] = a[col].where(a[col] == "", p + a[col])
        for col in ("VBELN_VL", "MBLNR", "VBELN_VF", "EBELN", "XBLNR"):
            b[col] = b[col].where(b[col] == "", p + b[col])
        for col in ("VBELV", "VBELN"):
            c[col] = p + c[col]
        parts_v.append(a)
        parts_i.append(b)
        parts_f.append(c)
    V, I, F = _frames(pd.concat(parts_v), pd.concat(parts_i), pd.concat(parts_f))
    t = time.time()
    r = engine.reconcile(V, I, F, period=sample.PERIOD, exempt={("CZ01", "A")}, source="goods")
    assert time.time() - t < 30
    assert len(r.vat) == 150 * 70 and (r.vat["category"] == "MATCHED").sum() == 150 * (res_matched := (_run().vat["category"] == "MATCHED").sum())
    assert res_matched > 0


# --- report and texts -----------------------------------------------------------------------------------------
@pytest.mark.parametrize("lang", ["en", "pl"])
def test_excel_report(res, lang):
    wb = load_workbook(io.BytesIO(report.write_sync_report(res, lang)))
    assert wb.sheetnames == ["About", "KPIs", "Country_month_flow", "Causes", "Diagnosis & actions", "Resolution log", "Bridge_VAT_to_Intrastat", "Only_in_VAT", "Only_in_Intrastat",
                             "Timing_differences", "Match_groups", "VAT_register", "VAT_ID_check", "Intrastat_report", "Bridge_rows", "Tax_code_map"]
    ws = wb["Causes"]
    assert ws.cell(2, 1).value == "category" and ws.cell(1, 1).value == ("Kod kategorii" if lang == "pl" else "Category code")
    assert wb["VAT_register"].max_row == len(res.vat) + 2
    labels = [ws.cell(r, 2).value for r in range(3, ws.max_row + 1)]
    assert (cat_label("TIMING", lang)) in labels
    if lang == "pl":
        assert "Wyjaśnione" in [ws.cell(r, 4).value for r in range(3, ws.max_row + 1)]


def test_category_texts_complete():
    for code in BRIDGE_ORDER + ["MATCHED"]:
        spec = CATS[code]
        assert spec[0] in ("explained", "check", "unexplained")
        assert all(s.strip() for s in spec[1:]), code
        assert spec[1] != spec[2], code
    assert cat_class("MISSING_IN_VAT") == "unexplained" and cat_class("OWN_TRANSFER") == "check"
    for d in (CLASS_TEXT, STATUS_TEXT, LINK_TEXT):
        assert set(d["en"]) == set(d["pl"])


def test_ui_texts_en_pl_parity_and_unique_prefix():
    assert set(UI["en"]) == set(UI["pl"])
    assert all(v.strip() for lg in UI for v in UI[lg].values())
    differs = [k for k in UI["en"] if UI["en"][k] != UI["pl"][k]]
    assert len(differs) > 0.9 * len(UI["en"])
    for k in ("kind_" + x for x in schema.KINDS + ["unknown"]):
        assert k in UI["en"]
