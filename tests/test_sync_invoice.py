"""VAT register <-> Intrastat sync, invoice-based Intrastat source (SAP standard, default since v3.7.1)."""

from __future__ import annotations

import io

import pandas as pd
import pytest
from openpyxl import load_workbook

from vat_mapper.sync import engine, report, sample, schema


def _frames(mode="invoice"):
    v, i, f = sample.load(mode)
    V = schema.apply(v, schema.propose(list(v.columns), "vat"), "vat")
    I = schema.apply(i, schema.propose(list(i.columns), "intrastat"), "intrastat")
    F = schema.apply(f, schema.propose(list(f.columns), "docflow"), "docflow")
    return V, I, F


@pytest.fixture(scope="module")
def raw():
    return sample.load()


@pytest.fixture(scope="module")
def res():
    return engine.reconcile(*_frames(), period=sample.PERIOD, exempt={("CZ01", "A")})


def _cats(res, raw):
    out = {}
    for frame, r in ((res.vat, raw[0]), (res.intrastat, raw[1])):
        for sc, cat in zip(r["SCENARIO"], frame["category"]):
            out.setdefault(sc, set()).add(cat)
    return out


def test_default_mode_is_invoice_and_files_match_generator(raw):
    assert engine.SOURCES[0] == "invoice" and sample.MODES[0] == "invoice"
    v, i, f = sample.build_mode("invoice")
    assert (len(v), len(i), len(f)) == tuple(len(x) for x in raw)
    assert list(raw[1].columns) == sample.INV_INT_COLS
    assert sample.load("goods")[1].columns.tolist() == sample.INT_COLS


def test_invoice_report_lines_reference_billing_documents(raw):
    i = raw[1]
    no_bill = i[i["VBELN_VF"] == ""]
    # only arrivals (vendor invoices -> EBELN / XBLNR) and the manual line have no billing document
    assert set(no_bill["FLOW"]) <= {"A"}
    assert (no_bill["EBELN"].ne("") | no_bill["XBLNR"].ne("") | no_bill["SCENARIO"].str.startswith("No document link")).all()
    disp = i[i["FLOW"] == "D"]
    assert (disp["VBELN_VF"] != "").all() and (disp["FKART"] != "").all()


def test_propose_maps_invoice_columns(raw):
    m = schema.propose(list(raw[1].columns), "intrastat")
    assert m["billing_ref"] == "VBELN_VF" and m["movement_date"] == "FKDAT"
    assert m["billing_type"] == "FKART" and m["billing_item"] == "POSNR_VF"


def test_same_period_no_timing_and_no_not_invoiced(res):
    cats = set(res.vat["category"]) | set(res.intrastat["category"])
    assert not cats & {"TIMING", "NOT_YET_INVOICED", "OWN_TRANSFER"}
    assert {"PERIOD_DIFF", "MASTER_DATA"} <= cats
    assert res.settings["source"] == "invoice"


EXPECTED = {
    "Matched": {"MATCHED"},
    "Matched - rounding": {"ROUNDING"},
    "Matched - one invoice covering two deliveries": {"MATCHED"},
    "Matched - own-goods transfer": {"MATCHED"},
    "Matched - goods line of a mixed": {"MATCHED"},
    "Only in VAT - services": {"SERVICES"},
    "Only in VAT - service line": {"SERVICES"},
    "Only in VAT - repair service": {"SERVICES"},
    "Only in VAT - triangulation": {"TRIANGULATION"},
    "Only in VAT - price correction": {"PRICE_CORRECTION"},
    "Only in VAT - call-off": {"CALL_OFF_STOCK"},
    "Return": {"RETURN"},
    "Pro-forma F8 - goods sent for repair": {"REPAIR"},
    "Pro-forma F8 - transfer to call-off": {"CALL_OFF_STOCK"},
    "Below threshold": {"BELOW_THRESHOLD"},
    "Value mismatch": {"VALUE_DIFF"},
    "Country difference": {"COUNTRY_DIFF"},
    "Missing line": {"VALUE_DIFF"},
    "Master data": {"MASTER_DATA"},
    "Missing in Intrastat": {"MISSING_IN_INTRASTAT"},
    "Missing in VAT": {"MISSING_IN_VAT"},
    "Period difference": {"PERIOD_DIFF"},
    "No document link": {"MISSING_IN_VAT", "MISSING_IN_INTRASTAT"},
    # v3.8.0 diagnosis scenarios
    "Domestic tax code": {"EXCLUDED"},
    "Value difference": {"VALUE_DIFF"},
    "Flow difference": {"FLOW_DIFF"},
}


def test_every_invoice_scenario_gets_its_category(res, raw):
    cats = _cats(res, raw)
    for sc, got in cats.items():
        keys = [k for k in EXPECTED if sc == k or sc.startswith(k + " ") or sc.startswith(k)]
        key = max(keys, key=len)
        assert got == EXPECTED[key], (sc, got)


def test_billing_ref_is_the_main_link_and_credit_memo_return(res, raw):
    m = res.intrastat[res.intrastat["status"] == "MATCHED"]
    assert (m["match_key"] == "billing_ref").mean() > 0.8
    ret = res.intrastat[raw[1]["SCENARIO"].str.startswith("Return").values]
    assert (ret["match_key"] == "billing_ref").all() and (ret["flow"] == "A").all()


def test_master_data_and_suggestion(res, raw):
    md = res.intrastat[raw[1]["SCENARIO"].str.startswith("Master data").values]
    assert md["hint"].str.contains("CN8").any()
    assert engine.kpis(res)["master_data"] == 1
    sug = res.vat[raw[0]["SCENARIO"].str.startswith("No document link").values]
    assert sug["possible_match"].str.contains("Intrastat line").all()


def test_master_data_check_ignores_unmapped_columns():
    V, I, F = _frames()
    I = I.assign(net_kg=0.0, cn8="")
    r = engine.reconcile(V, I, F, period=sample.PERIOD, exempt={("CZ01", "A")})
    assert "MASTER_DATA" not in set(r.intrastat["category"]) and (r.intrastat["dq"] == "").all()


@pytest.mark.parametrize("by", [("country", "month", "flow"), ("month",), ("company_code", "country")])
def test_bridge_exact_in_invoice_mode(res, by):
    s = engine.summary(res, by=by)
    assert ((s["difference"] - s["explained"] - s["to_check"] - s["unexplained"]).abs() < 0.01).all()


def test_waterfall_and_kpis(res):
    wf = engine.waterfall(res, ["2026-12"])
    assert abs(wf.iloc[0]["amount"] + wf[wf["kind"] == "step"]["amount"].sum() - wf.iloc[-1]["amount"]) < 0.01
    k = engine.kpis(res)
    assert k["matched_pct"] > 80 and k["int_linked_pct"] > 90
    assert "PERIOD_DIFF" in set(engine.timing(res)["category"]) if len(engine.timing(res)) else True


def test_invalid_source_raises():
    with pytest.raises(ValueError):
        engine.reconcile(*_frames(), period=sample.PERIOD, source="deliveries")


def test_goods_mode_still_has_timing_and_not_invoiced():
    r = engine.reconcile(*_frames("goods"), period=sample.PERIOD, exempt={("CZ01", "A")}, source="goods")
    cats = set(r.vat["category"]) | set(r.intrastat["category"])
    assert {"TIMING", "NOT_YET_INVOICED"} <= cats and "PERIOD_DIFF" not in cats


@pytest.mark.parametrize("lang", ["en", "pl"])
def test_excel_report_mentions_source(res, lang):
    wb = load_workbook(io.BytesIO(report.write_sync_report(res, lang)))
    about = " ".join(str(c.value) for c in wb["About"]["A"] if c.value)
    assert ("invoice-based" in about) if lang == "en" else ("z faktur" in about)
    from vat_mapper import __version__
    assert f"v{__version__}" in about
