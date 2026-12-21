"""v3.11.0: VAT ID check on VAT report lines (mapper results + VAT register of the sync), reported-Intrastat CN8 check. VIES mocked."""

from __future__ import annotations

import io

import pandas as pd
import pytest
from openpyxl import load_workbook

from vat_mapper.pipeline import map_invoices
from vat_mapper.report import VAT_ID_HEADERS, write_report
from vat_mapper.vatid import lines as vid
from vat_mapper.vatid.vies import ViesClient


def fake_transport(url, payload, timeout):
    if payload is None:
        return 200, {"vow": {"available": True}}
    if payload["vatNumber"] == "004495445B01":
        return 200, {"valid": True, "name": "EXAMPLE BV", "address": "X", "requestDate": "2026-12-16T09:00:00.000Z",
                     "requestIdentifier": "CONS123" if payload.get("requesterNumber") else ""}
    if payload["vatNumber"] == "811115368":
        return 200, {"actionSucceed": False, "errorWrappers": [{"error": "MS_UNAVAILABLE"}]}
    return 200, {"valid": False, "requestDate": "2026-12-16T09:00:00.000Z"}


@pytest.fixture(scope="module")
def pl_results():
    res, _, _ = map_invoices(country="PL", mode="mock", write=False)
    return res


def test_offline_check_flags_bad_check_digits_on_wdt_as_error(pl_results):
    f = vid.mapper_checks(pl_results, None, "en")
    wdt = f[(f["rule_treatment"] == "wdt")]
    assert len(wdt) and (wdt["_relevant"]).all()
    bad = wdt[wdt["vat_id_result"] == "CHECKSUM_ERROR"]
    assert len(bad) and set(bad["_severity"]) == {"ERROR"}
    assert bad["vat_id_root_cause"].str.contains("KNA1/LFA1-STCEG").all()
    assert bad["vat_id_fix"].str.len().gt(0).all()


def test_acquisitions_and_services_are_warnings(pl_results):
    f = vid.mapper_checks(pl_results, None, "en")
    for tr_ in ("wnt", "import_services_28b"):
        sub = f[(f["rule_treatment"] == tr_) & f["vat_id_result"].isin(["CHECKSUM_ERROR", "FORMAT_ERROR", "MISSING"])]
        assert len(sub) and set(sub["_severity"]) == {"WARNING"}, tr_


def test_irrelevant_lines_not_flagged(pl_results):
    f = vid.mapper_checks(pl_results, None, "en")
    dom = f[f["rule_treatment"].isin(["domestic", "export", "oss"])]
    assert len(dom) and not dom["_relevant"].any() and set(dom["_severity"]) == {""}


def test_missing_vat_id_is_flagged():
    r = vid.check_one("", vid.ERROR)
    assert r["result"] == "MISSING" and r["severity"] == "ERROR"
    r = vid.check_one(None, vid.WARNING)
    assert r["result"] == "MISSING" and r["severity"] == "WARNING"


def test_live_vies_results_mocked():
    client = ViesClient(transport=fake_transport, sleep=lambda s: None, min_interval=0)
    ids = ["NL004495445B01", "DE811234565", "DE811115368"]
    vies = {r.vat_id: r.to_dict() for r in client.check_many(ids, requester="PL5260250995")}
    ok = vid.check_one("NL004495445B01", vid.WARNING, vies)
    assert ok["result"] == "VALID_VIES" and ok["consultation"] == "CONS123"
    bad = vid.check_one("DE811234565", vid.ERROR, vies)
    assert bad["result"] == "VIES_INVALID" and bad["severity"] == "ERROR"
    down = vid.check_one("DE811115368", vid.ERROR, vies)
    assert down["result"] == "VIES_UNAVAILABLE" and down["severity"] == "INFO"


def test_non_eu_customer_services_not_checked():
    r = vid.check_one("", vid.WARNING, None, eu_partner=False)
    assert r["result"] == "NOT_EU_PARTNER" and r["severity"] == ""


@pytest.mark.parametrize("lang", ["en", "pl"])
def test_mapper_excel_has_vat_id_columns(pl_results, tmp_path, lang):
    out = write_report(pl_results, tmp_path / "r.xlsx", llm_mode="MOCK", lang=lang, vat_ids=vid.mapper_checks(pl_results, None, lang))
    ws = load_workbook(out)["Mapped lines"]
    header = [c.value for c in ws[1]]
    for h in VAT_ID_HEADERS:
        assert h in header
    col = header.index("vat_id_severity") + 1
    vals = {ws.cell(r, col).value for r in range(2, ws.max_row + 1)}
    assert vals & ({"Error"} if lang == "en" else {"Błąd"})


def test_polish_texts_are_polish(pl_results):
    f = vid.mapper_checks(pl_results, None, "pl")
    rel = f[f["_relevant"]]
    assert set(rel["vat_id_severity"]) <= {"Błąd", "Ostrzeżenie", "Informacja", "OK"}
    assert not rel["vat_id_explanation"].str.contains("check digit|missing").any()


def _sync_res():
    from vat_mapper.sync import engine, sample, schema
    v, i, f = sample.load("invoice")
    V = schema.apply(v, schema.propose(list(v.columns), "vat"), "vat")
    I = schema.apply(i, schema.propose(list(i.columns), "intrastat"), "intrastat")
    F = schema.apply(f, schema.propose(list(f.columns), "docflow"), "docflow") if f is not None else None
    return engine.reconcile(V, I, F)


def test_sync_vat_register_checks():
    res = _sync_res()
    f = vid.sync_checks(res.vat, None, "en")
    assert len(f) == len(res.vat)
    rel = f[f["_relevant"]]
    assert len(rel) and set(rel["kind"]) <= set(vid.SYNC_RELEVANT)
    assert set(rel["_severity"]) <= {"ERROR", "WARNING", "INFO", "OK"}
    pl = vid.sync_checks(res.vat, None, "pl")
    assert set(pl[pl["_relevant"]]["vat_id_relevant"]) == {"Tak"}
    bad = vid.check_one("DE811234566", vid.SYNC_RELEVANT["goods_supply"])
    assert bad["severity"] in ("ERROR",)


def test_sync_excel_has_vat_id_sheet():
    from vat_mapper.sync import report
    wb = load_workbook(io.BytesIO(report.write_sync_report(_sync_res(), "pl")))
    ws = wb["VAT_ID_check"]
    header = [c.value for c in ws[2]]
    assert "vat_id_severity" in header
    desc = [c.value for c in ws[1]]
    assert "Flaga numeru VAT" in desc


def test_sync_excel_sheet():
    from vat_mapper.sync import report
    assert hasattr(report, "vid_sheet")


def test_reported_intrastat_cn8_checked():
    from vat_mapper.intrastat.pipeline import load_reported_sample, run_intrastat
    lines = pd.read_csv("data/intrastat/sample_intrastat_lines.csv", dtype=str, comment="#")
    res = run_intrastat(lines, reported=load_reported_sample())
    ids = set(res.findings["check_id"])
    assert {"REP_CN8_NOT_IN_CN", "REP_CN8_MISSING", "REP_CN8_FORMAT"} <= ids
