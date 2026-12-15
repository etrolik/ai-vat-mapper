"""v3.8.0: automatic diagnosis of the VAT <-> Intrastat differences, resolution log and the new Excel sheets."""

from __future__ import annotations

import io

import pandas as pd
import pytest
from openpyxl import load_workbook

from vat_mapper.sync import diagnose as D
from vat_mapper.sync import engine, report, sample, schema
from vat_mapper.sync import resolution as R


def _frames():
    v, i, f = sample.load("invoice")
    V = schema.apply(v, schema.propose(list(v.columns), "vat"), "vat")
    I = schema.apply(i, schema.propose(list(i.columns), "intrastat"), "intrastat")
    F = schema.apply(f, schema.propose(list(f.columns), "docflow"), "docflow")
    return V, I, F


def _run(V=None, I=None, F=None, exempt=(("CZ01", "A"),), period=sample.PERIOD):
    v0, i0, f0 = _frames()
    return engine.reconcile(v0 if V is None else V, i0 if I is None else I, f0 if F is None else F, period=period, exempt=set(exempt))


@pytest.fixture(scope="module")
def raw():
    return sample.load("invoice")


@pytest.fixture(scope="module")
def res():
    return _run()


@pytest.fixture(scope="module")
def diag(res):
    return D.diagnose(res)


def _by_scenario(res, diag, raw, prefix):
    """Diagnosis rows whose VAT or Intrastat lines belong to the sample scenario."""
    v_ids = set(res.vat.loc[raw[0]["SCENARIO"].str.startswith(prefix).values, "row_id"])
    i_keys = set(res.intrastat.loc[raw[1]["SCENARIO"].str.startswith(prefix).values, "line_key"])
    groups = set(res.vat.loc[res.vat["row_id"].isin(v_ids), "group_id"]) | set(res.intrastat.loc[res.intrastat["line_key"].isin(i_keys), "group_id"])
    srcs = {f"V{x}" for x in v_ids} | i_keys | (groups - {""})
    return diag[diag["source"].isin(srcs)]


# --- every rule on the sample -------------------------------------------------------------------------------------
@pytest.mark.parametrize("prefix,code,decision,conf", [
    ("Missing in VAT - billing document posted with a domestic", "MV_DOMESTIC_CODE", D.VAT_CORR, "high"),
    ("Missing in VAT - billing document not released", "MV_NOT_POSTED", D.VAT_CORR, "high"),
    ("No document link", "PAIR_NO_KEY", D.CORRECT, "medium"),
    ("Missing in Intrastat - plant PL30", "MI_PLANT_NOT_RELEVANT", D.MD_FIX, "high"),
    ("Missing in Intrastat - billing type", "MI_BILLING_TYPE", D.INT_CORR, "high"),
    ("Value mismatch - statistical value", "VD_STAT_VALUE", D.CORRECT, "high"),
    ("Value difference - quantity", "VD_QUANTITY", D.INT_CORR, "high"),
    ("Value difference - price", "VD_PRICE", D.INT_CORR, "high"),
    ("Value difference - FX rate", "VD_FX_RATE", D.INT_CORR, "medium"),
    ("Missing line - material without commodity code", "VD_ITEM_MISSING", D.MD_FIX, "high"),
    ("Flow difference - sales invoice F2", "FD_TAX_CODE", D.VAT_CORR, "high"),
    ("Country difference", "CD_SHIP_TO", D.CORRECT, "medium"),
    ("Period difference", "PD_POSTING_PERIOD", D.VAT_CORR, "medium"),
    ("Pro-forma F8 - goods sent for repair", "RP_NATURE_MISSING", D.INT_CORR, "medium"),
    ("Master data - CN8 and net mass empty", "MD_CN8_MASS", D.MD_FIX, "high"),
])
def test_sample_rule(res, diag, raw, prefix, code, decision, conf):
    rows = _by_scenario(res, diag, raw, prefix)
    assert len(rows) >= 1, prefix
    assert set(rows["diagnosis"]) == {code}, (prefix, set(rows["diagnosis"]))
    assert set(rows["decision"]) == {decision} and set(rows["confidence"]) == {conf}
    for r in rows.to_dict("records"):
        assert r["reason_en"] and r["reason_pl"] and r["reason_en"] != r["reason_pl"]
        assert r["actions_en"].startswith("1) ") and r["actions_pl"].startswith("1) ")
        assert r["evidence"] and r["owner"] in D.OWNERS
        assert r["deadline_en"].startswith("Hint") and r["deadline_pl"].startswith("Wskazówka")


def test_domestic_code_names_the_invoice_and_the_right_code(res, diag, raw):
    r = _by_scenario(res, diag, raw, "Missing in VAT - billing document posted with a domestic").iloc[0]
    assert "MWSKZ A1" in r["evidence"] and "9,900.00" in r["evidence"]
    assert "code E1" in r["reason_en"] and "A1 -> E1" in r["actions_en"] and "JPK_V7 for 2026-12" in r["actions_en"]
    assert r["month"] == "2026-12" and r["amount"] == 9900.0


def test_value_rules_compute_the_components(res, diag, raw):
    stat = _by_scenario(res, diag, raw, "Value mismatch").iloc[0]
    assert "3,250.00" in stat["reason_en"] and "EXW" in stat["reason_en"] and stat["final_class"] == "explained"
    q = _by_scenario(res, diag, raw, "Value difference - quantity").iloc[0]
    assert "quantity 8 vs billed quantity 10" in q["reason_en"] and "-1,780.00" in q["reason_en"]
    p = _by_scenario(res, diag, raw, "Value difference - price").iloc[0]
    assert "2,340.00" in p["reason_en"] and "2,246.40" in p["reason_en"]
    fx = _by_scenario(res, diag, raw, "Value difference - FX rate").iloc[0]
    assert "0.921" in fx["reason_en"] and "0.9265" in fx["reason_en"] and "330.00" in fx["reason_en"]
    gap = _by_scenario(res, diag, raw, "Missing line").iloc[0]
    assert "000020" in gap["reason_en"]


def test_plant_and_billing_type_evidence(res, diag, raw):
    pl = _by_scenario(res, diag, raw, "Missing in Intrastat - plant").iloc[0]
    assert "PL30" in pl["reason_en"] and "PL10" in pl["reason_en"]
    bt = _by_scenario(res, diag, raw, "Missing in Intrastat - billing type").iloc[0]
    assert "ZF2" in bt["reason_en"] and "F2" in bt["reason_en"]


# --- rules on modified data -------------------------------------------------------------------------------------
def _diag_of(r, src_filter):
    d = D.diagnose(r)
    return d[d["source"].map(src_filter)]


def test_service_code_and_unmapped_code():
    V, I, F = _frames()
    dom = V["tax_code"] == "A1"
    r = _run(V.assign(tax_code=V["tax_code"].mask(dom, "S1")))
    d = D.diagnose(r, ["2026-12"])
    assert "MV_SERVICE_CODE" in set(d["diagnosis"])
    r = _run(V.assign(tax_code=V["tax_code"].mask(dom, "ZZ")))
    d = D.diagnose(r, ["2026-12"])
    assert set(d.loc[d["category"].isin(["MISSING_IN_VAT", "UNKNOWN_TAX_CODE"]), "diagnosis"]) == {"UT_MAP"}
    assert set(d.loc[d["diagnosis"] == "UT_MAP", "decision"]) == {D.MD_FIX}


def test_vendor_invoice_missing_for_an_arrival():
    V, I, F = _frames()
    first_po = V.loc[(V["doc_type"] == "RE") & (V["tax_code"] == "V1") & (V["month"] if "month" in V else V["posting_date"].dt.strftime("%Y-%m")).eq("2026-12"), "purchase_order"].iloc[0]
    r = _run(V[V["purchase_order"] != first_po].reset_index(drop=True))
    d = D.diagnose(r, ["2026-12"])
    assert "MV_VENDOR_INVOICE" in set(d["diagnosis"]) or "PAIR_NO_KEY" in set(d["diagnosis"])
    assert set(d.loc[d["diagnosis"] == "MV_VENDOR_INVOICE", "owner"]) <= {"ap_ar"}


def test_company_without_intrastat_report():
    d = D.diagnose(_run(exempt=()))
    rows = d[d["diagnosis"] == "MI_COMPANY_NO_REPORT"]
    assert len(rows) == 3 and set(rows["company_code"]) == {"CZ01"} and set(rows["confidence"]) == {"low"}


def test_delivery_not_reported_when_plant_and_billing_type_are_fine():
    V, I, F = _frames()
    r = _run(V.assign(billing_type=V["billing_type"].replace("ZF2", "F2")))
    d = D.diagnose(r, ["2026-11"])
    assert "MI_DELIVERY_NOT_REPORTED" in set(d["diagnosis"])


def test_intrastat_flow_and_return_rules():
    V, I, F = _frames()
    v1 = V["tax_code"].eq("V1") & V["doc_type"].eq("RV")
    bill = V.loc[v1, "billing_doc"].iloc[0]
    r = _run(V.assign(tax_code=V["tax_code"].mask(v1, "E1")), I.assign(flow=I["flow"].mask(I["billing_ref"] == bill, "A")))
    d = D.diagnose(r, ["2026-10"])
    assert set(d.loc[d["category"] == "FLOW_DIFF", "diagnosis"]) == {"FD_INTRASTAT_FLOW"}
    # credit memo with an Intrastat line in the original flow (defensive rule, called directly)
    ctx = D._Ctx(r)
    a = r.vat[r.vat["billing_doc"] == bill].assign(is_credit=True)
    b = r.intrastat[r.intrastat["billing_ref"] == bill]
    assert D._flow_diff(ctx, a, b)["diagnosis"] == "FD_RETURN_NOT_FLAGGED"


def test_own_transfer_without_vat_document_and_documented_repair():
    V, I, F = _frames()
    r = _run(V[V["doc_type"] != "SA"].reset_index(drop=True), I.assign(transaction_nature=I["transaction_nature"].mask(I["movement_type"] == "Y41", "61")))
    d = D.diagnose(r, ["2026-12"])
    assert set(d.loc[d["category"] == "OWN_TRANSFER", "diagnosis"]) == {"OT_NO_VAT_DOC"}
    assert set(d.loc[d["category"] == "REPAIR", "diagnosis"]) == {"RP_DOCUMENTED"}
    assert set(d.loc[d["category"] == "REPAIR", "final_class"]) == {"explained"}


def test_pair_in_another_month():
    V, I, F = _frames()
    manual = (I["billing_ref"] == "") & (I["purchase_order"] == "") & (I["reference"] == "")
    r = _run(None, I.assign(movement_date=I["movement_date"].mask(manual, pd.Timestamp("2026-11-03"))))
    d = D.diagnose(r)
    assert "PAIR_PERIOD" in set(d["diagnosis"])
    assert "2026-10" in d.loc[d["diagnosis"] == "PAIR_PERIOD", "reason_en"].iloc[0]


def test_mixed_value_difference():
    V, I, F = _frames()
    raw_i = sample.load("invoice")[1]
    q = pd.Series(raw_i["SCENARIO"].str.startswith("Value difference - quantity").values, index=I.index)
    assert q.sum() == 1
    r = _run(None, I.assign(stat_value=I["stat_value"].mask(q, 7500.0), invoice_value=I["invoice_value"].mask(q, 7500.0)))
    d = D.diagnose(r, ["2026-10"])
    bill = I.loc[q, "billing_ref"].iloc[0]
    row = d[d["evidence"].str.contains(bill)].iloc[0]
    assert row["diagnosis"] == "VD_MIXED" and row["confidence"] == "low" and "quantity" in row["reason_en"]


def test_manual_only_when_nothing_fits():
    V, I, F = _frames()
    manual = (I["billing_ref"] == "") & (I["purchase_order"] == "") & (I["reference"] == "")
    r = _run(None, I.assign(stat_value=I["stat_value"].mask(manual, 99999.0)))
    d = D.diagnose(r, ["2026-10"])
    row = d[d["diagnosis"] == "MANUAL"]
    assert len(row) >= 1 and set(row["decision"]) == {D.MANUAL}
    assert "1) " in row["actions_en"].iloc[0] and "VF03" in row["actions_en"].iloc[0]
    # the sample itself needs no manual investigation
    assert "MANUAL" not in set(D.diagnose(_run())["diagnosis"])


# --- totals ------------------------------------------------------------------------------------------------------
def test_december_everything_diagnosed(res):
    d = D.diagnose(res, ["2026-12"])
    s = D.summary(d)
    k = engine.kpis(res, ["2026-12"])
    assert k["unexplained_abs"] == 9900.0 and k["to_check_abs"] == 11600.0
    assert s["unexplained_abs"] == 9900.0 and s["unexplained_diagnosed"] == 9900.0 and s["unexplained_no_diagnosis"] == 0.0
    assert s["check_abs"] == 11600.0 and s["check_diagnosed"] == 11600.0
    assert s["by_decision"] == {"INTRASTAT_CORRECTION": 6800.0, "MASTER_DATA_FIX": 0.0, "VAT_CORRECTION": 14700.0}
    assert len(d) == 4 and (d["decision"] != D.MANUAL).all()


def test_full_period_matches_engine_kpis(res, diag):
    k = engine.kpis(res)
    s = D.summary(diag)
    assert abs(s["unexplained_abs"] - k["unexplained_abs"]) < 0.01 and abs(s["check_abs"] - k["to_check_abs"]) < 0.01
    assert s["unexplained_no_diagnosis"] == 0.0 and s["diagnosed_items"] == s["items"] == 16


@pytest.mark.parametrize("months", [None, ["2026-10"], ["2026-11"], ["2026-12"]])
def test_diagnosed_waterfall_reconciles(res, months):
    d = D.diagnose(res, months)
    wf = D.waterfall(res, d, months)
    assert abs(wf.iloc[0]["amount"] + wf.iloc[1:-1]["amount"].sum() - wf.iloc[-1]["amount"]) < 0.01
    assert set(wf.loc[wf["kind"] == "diagnosis", "step"]) <= set(d["diagnosis"])


def test_item_keys_unique_and_stable(res, diag):
    assert diag["item_key"].is_unique
    dec = D.diagnose(_run(period=("2026-12", "2026-12")))
    assert set(dec["item_key"]) <= set(diag["item_key"])


def test_localize_and_labels(diag):
    pl = D.localize(diag, "pl")
    assert "Korekta VAT" in set(pl["decision_text"]) and "wysoka" in set(pl["confidence_text"])
    assert set(D.DIAG_TEXT) >= set(diag["diagnosis"])
    for lg in ("en", "pl"):
        assert set(D.DECISION_TEXT[lg]) == set(D.DECISIONS) and set(D.OWNER_TEXT[lg]) == set(D.OWNERS)
    assert all(en != pl for en, pl in D.DIAG_TEXT.values())


def test_empty_selection():
    r = _run()
    d = D.diagnose(r, ["2026-09"])
    assert d.empty and list(d.columns) == D.DIAG_COLS and D.summary(d)["items"] == 0


# --- resolution log ----------------------------------------------------------------------------------------------
def test_log_prefilled_with_proposals(diag):
    log = R.build(diag, lang="pl", today="2026-12-31")
    assert len(log) == len(diag) and (log["status"] == R.OPEN).all()
    assert (log["decision"] == log["proposed_decision"]).all() and log["deadline"].str.startswith("Wskazówka").all()
    k = R.kpis(log)
    assert k["without_action"] == 0.0 and k["resolved_abs"] == 0.0 and k["open_abs"] == round(diag["abs_amount"].sum(), 2)


def test_log_csv_round_trip(diag):
    log = R.build(diag, today="2026-12-31")
    log.loc[0, ["status", "comment", "decision"]] = [R.RESOLVED, "Korekta JPK_V7, ok; \"quoted\"", D.VAT_CORR]
    back = R.from_csv(R.to_csv(log))
    pd.testing.assert_frame_equal(back, R.localize(R.normalise(log)))  # v3.8.1: deadline follows the decision
    semi = R.normalise(log).to_csv(index=False, sep=";").encode("utf-8")
    assert R.from_csv(semi)["comment"].iloc[0] == log.loc[0, "comment"]
    with pytest.raises(ValueError):
        R.from_csv(b"a,b\n1,2\n")


def test_carry_forward_between_months(res):
    nov = D.diagnose(res, ["2026-11"])
    log = R.build(nov, today="2026-11-30")
    log.loc[0, "status"], log.loc[0, "comment"] = R.RESOLVED, "fixed"
    log.loc[1, "status"], log.loc[1, "comment"] = R.CARRIED, "waiting for logistics"
    prev = R.from_csv(R.to_csv(log))
    dec = D.diagnose(res, ["2026-12"])
    new = R.build(dec, prev, today="2026-12-31")
    keys_nov = set(log["item_key"])
    carried = new[new["status"] == R.CARRIED]
    assert set(carried["item_key"]) == keys_nov - {log.loc[0, "item_key"]}  # resolved item does not come back
    assert carried["carried"].all() and log.loc[1, "item_key"] in set(carried["item_key"])
    assert carried.loc[carried["item_key"] == log.loc[1, "item_key"], "comment"].iloc[0] == "waiting for logistics"
    assert (new.loc[~new["item_key"].isin(keys_nov), "status"] == R.OPEN).all()
    k = R.kpis(new)
    assert k["carried_items"] == len(carried) and k["carried_abs"] > 0


def test_previous_decisions_are_kept_for_the_same_items(diag):
    log = R.build(diag, today="2026-12-31")
    log.loc[2, ["decision", "comment", "status"]] = [D.INT_CORR, "agreed with logistics", R.RESOLVED]
    log.loc[3, "status"] = R.CARRIED
    again = R.build(diag, R.from_csv(R.to_csv(log)), today="2027-01-05")
    assert again.loc[2, "decision"] == D.INT_CORR and again.loc[2, "status"] == R.RESOLVED and again.loc[2, "comment"] == "agreed with logistics"
    assert again.loc[3, "status"] == R.OPEN and bool(again.loc[3, "carried"])  # still in the data -> open again, flagged as carried
    assert len(again) == len(diag)


def test_without_action_counts_open_items_with_no_diagnosis():
    V, I, F = _frames()
    manual = (I["billing_ref"] == "") & (I["purchase_order"] == "") & (I["reference"] == "")
    d = D.diagnose(_run(None, I.assign(stat_value=I["stat_value"].mask(manual, 99999.0))), ["2026-10"])
    log = R.build(d)
    k = R.kpis(log)
    # the Intrastat line (99,999) and its former VAT pair (12,340) have no diagnosis any more
    assert k["without_action"] == 112339.0 and k["unexplained_no_diagnosis"] == 112339.0
    log.loc[log["diagnosis"] == "MANUAL", "decision"] = D.INT_CORR
    assert R.kpis(log)["without_action"] == 0.0


# --- Excel -------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("lang", ["en", "pl"])
def test_excel_diagnosis_and_log_sheets(res, diag, lang):
    log = R.build(diag, lang=lang)
    log.loc[0, ["status", "comment"]] = [R.RESOLVED, "done"]
    wb = load_workbook(io.BytesIO(report.write_sync_report(res, lang, log=log)))
    assert {"Diagnosis & actions", "Resolution log"} <= set(wb.sheetnames)
    ws = wb["Diagnosis & actions"]
    head = [c.value for c in ws[2]]
    assert head == report.DIAG_SHEET_COLS and ws.max_row == 2 + len(diag)
    dcol = head.index("decision") + 1
    colours = {ws.cell(r, dcol).value: ws.cell(r, dcol).fill.fgColor.rgb for r in range(3, ws.max_row + 1)}
    assert colours["CORRECT"].endswith("C6EFCE") and colours["VAT_CORRECTION"].endswith("FFEB9C")
    ccol = head.index("class") + 1
    assert {ws.cell(r, ccol).fill.fgColor.rgb[-6:] for r in range(3, ws.max_row + 1)} <= {"FFC7CE", "FFEB9C"}
    texts = [ws.cell(r, head.index("decision_text") + 1).value for r in range(3, ws.max_row + 1)]
    assert ("Korekta VAT" if lang == "pl" else "VAT correction") in texts
    wl = wb["Resolution log"]
    lh = [c.value for c in wl[2]]
    assert lh == report.LOG_SHEET_COLS and wl.max_row == 2 + len(log)
    st_i = lh.index("status") + 1
    statuses = {wl.cell(r, st_i).value: wl.cell(r, st_i).fill.fgColor.rgb[-6:] for r in range(3, wl.max_row + 1)}
    assert statuses == {"OPEN": "FFC7CE", "RESOLVED": "C6EFCE"}
    assert "done" in [wl.cell(r, lh.index("comment") + 1).value for r in range(3, wl.max_row + 1)]
    kp = {wb["KPIs"].cell(r, 1).value: wb["KPIs"].cell(r, 2).value for r in range(3, wb["KPIs"].max_row + 1)}
    goal = [v for k_, v in kp.items() if "without action" in str(k_) or "bez działania" in str(k_)]
    assert goal == [0]


def test_excel_without_log_uses_the_proposals(res, diag):
    wb = load_workbook(io.BytesIO(report.write_sync_report(res, "en")))
    wl = wb["Resolution log"]
    lh = [c.value for c in wl[2]]
    assert wl.max_row == 2 + len(diag)
    assert {wl.cell(r, lh.index("status") + 1).value for r in range(3, wl.max_row + 1)} == {"OPEN"}


def test_sample_has_the_v380_fields(raw):
    v, i, _ = raw
    assert list(v.columns) == sample.INV_VAT_COLS and {"WERKS", "NETWR", "INCO1", "FKIMG", "WAERK", "KURRF"} <= set(i.columns)
    m = schema.propose(list(i.columns), "intrastat")
    assert m["invoice_value"] == "NETWR" and m["incoterms"] == "INCO1" and m["quantity"] == "FKIMG" and m["fx_rate"] == "KURRF"
    mv = schema.propose(list(v.columns), "vat")
    assert mv["plant"] == "WERKS" and mv["fx_rate"] == "KURSF" and mv["quantity"] == "MENGE"
    assert schema.DEFAULT_TAX_CODES["A1"] == "exclude"
