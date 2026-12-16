"""v3.9.0 Intrastat assessment: company-code comparison, gap categories, effort estimate, plan, exports and i18n."""

from __future__ import annotations

import io
from datetime import date
from pathlib import Path

import pandas as pd
import pytest

from vat_mapper.assess import engine as E
from vat_mapper.assess import report as R
from vat_mapper.assess import sample, schema
from vat_mapper.assess import texts as T
from vat_mapper import __version__

from tests.i18n_scan import collect, polish_hits

ROOT = Path(__file__).resolve().parents[1]
APP = str(ROOT / "app.py")
# proper names of the fictional partners (input data)
NAMES = {p[4] for p in sample.PARTNERS}


def _frames(raw=None):
    raw = raw or sample.load()
    return {k: schema.apply(v, schema.propose(list(v.columns), k), k) for k, v in raw.items()}


@pytest.fixture(scope="module")
def a():
    return E.assess(_frames(), sample.REFERENCE, sample.PROBLEM)


def _by_rule(gaps):
    out = {}
    for g in gaps:
        out.setdefault(g["rule"], []).append(g)
    return out


# ------------------------------------------------------------------------------------------- schema
def test_sample_columns_map_without_gaps():
    raw = sample.load()
    for kind, df in raw.items():
        m = schema.propose(list(df.columns), kind)
        assert schema.missing(m, kind) == [], kind


def test_aliases_and_types():
    df = pd.DataFrame({"Company code": ["de01"], "Flow": ["Dispatch"], "Month": ["2026-11-03"], "Reference document": ["90500001"],
                       "Invoice value": ["1.234,50"]})
    m = schema.propose(list(df.columns), "intrastat")
    out = schema.apply(df, m, "intrastat")
    assert out.loc[0, "company_code"] == "DE01" and out.loc[0, "flow"] == "D" and out.loc[0, "period"] == "2026-11"
    assert out.loc[0, "value"] == pytest.approx(1234.5)


# ------------------------------------------------------------------------------------------- comparison
def test_kpis_reference_full_problem_partial(a):
    k = a.kpis.set_index("company_code")
    assert k.loc["NL01", "value_cov"] == 100.0 and k.loc["NL01", "complete_pct"] == 100.0
    assert 50 < k.loc["DE01", "value_cov"] < 80
    assert k.loc["DE01", "complete_pct"] == 0.0  # region empty on every DE01 line
    assert a.home == {"NL01": "NL", "DE01": "DE"} or {a.home["NL01"], a.home["DE01"]} == {"NL", "DE"}


def test_candidates_exclude_services_value_only_domestic(a):
    L = a.lines
    assert not L[(L["item_category"] == "TAD")]["candidate"].any()
    assert not L[(L["doc_type"] == "G2")]["candidate"].any()
    assert not L[(L["partner"].isin(["C-DE09", "C-NL09", "V-DE09", "V-NL09"]))]["candidate"].any()
    assert (L.loc[L["candidate"], "partner_country"] != L.loc[L["candidate"], "home"]).all()


def test_coverage_findings(a):
    bt = a.coverage["doc_type"].set_index(["side", "value"])["finding"]
    assert bt[("OTC", "ZF2")] == "zero_vs_ref" and bt[("STP", "161")] == "zero_vs_ref" and bt[("OTC", "F8")] == "ok"
    pl = a.coverage["plant"].set_index(["side", "value"])["finding"]
    assert pl[("OTC", "DE20")] == "zero_new" and pl[("OTC", "NL10")] == "ref_only"
    ic = a.coverage["item_category"].set_index(["side", "value"])["finding"]
    assert ic[("OTC", "ZTAN")] == "zero_new"


def test_nature_default_difference(a):
    n = a.nature.set_index(["doc_type", "item_category"])
    assert n.loc[("RE", "REN"), "status"] == "differs"
    assert n.loc[("RE", "REN"), "prob_nature"] == "11" and n.loc[("RE", "REN"), "ref_nature"] == "21" and n.loc[("RE", "REN"), "doc_nature"] == "21"


def test_field_completeness(a):
    f = a.fields.set_index("check")
    assert f.loc["int_region", "DE01_pct"] == 0.0 and f.loc["md_cn8", "NL01_pct"] == 100.0
    assert f.loc["md_cn8", "DE01_pct"] < 100 and f.loc["int_vat", "DE01_pct"] < 100


# ------------------------------------------------------------------------------------------- gaps
def test_every_gap_in_exactly_one_job_category(a):
    assert a.gaps
    for g in a.gaps:
        assert g["category"] in E.CATEGORIES
        assert g["id"].startswith("G")
    assert {g["category"] for g in a.gaps} == set(E.CATEGORIES)


def test_expected_gaps_of_the_sample(a):
    r = _by_rule(a.gaps)
    assert {g["params"]["value"] for g in r["CUST_DOC_TYPE"]} == {"ZF2", "161"}
    assert r["CUST_PLANT"][0]["params"]["value"] == "DE20" and r["CUST_ITEM_CAT"][0]["params"]["value"] == "ZTAN"
    assert all(g["inferred"] for g in a.gaps if g["category"] == "CUST")
    assert "M-1009 (DE10)" in r["MD_CN8"][0]["params"]["items"] and "M-1012 (DE10)" in r["MD_CN8"][0]["params"]["items"]
    assert r["MD_MASS"][0]["n_objects"] == 1 and r["MD_SUPP"][0]["params"]["units"] == "pa" and r["MD_ORIGIN"][0]["n_objects"] == 2
    assert r["MD_PARTNER_VAT"][0]["params"]["items"] == "C-FR02, C-IT02"
    assert r["FLD_PARTNER_VAT"][0]["params"]["items"] == "C-AT01"
    assert r["FLD_REGION"][0]["params"]["with_source"] == r["FLD_REGION"][0]["n_docs"]
    assert r["TX_TAX_CODE"][0]["params"]["codes"] == "A0" and r["TX_TAX_CODE"][0]["n_docs"] == 3
    assert r["TX_INCOTERMS"][0]["n_docs"] == 6 and r["TX_TRANSPORT"][0]["n_docs"] == 3
    assert len(r["AUTH_CHECKLIST"]) == 1 and r["AUTH_CHECKLIST"][0]["inferred"]
    assert "TX_NOT_SELECTED" not in r and "AUTH_FLOW" not in r  # every missing line is explained by a customizing pattern


def test_customizing_explains_all_missing_value(a):
    k = a.kpis.set_index("company_code")
    missing = k.loc["DE01", "value"] - k.loc["DE01", "reached_value"]
    cust = sum(g["value"] for g in a.gaps if g["rule"] in ("CUST_PLANT", "CUST_DOC_TYPE", "CUST_ITEM_CAT"))
    assert cust == pytest.approx(missing, abs=0.05)


def test_unexplained_lines_and_whole_flow():
    raw = sample.load()
    ist = raw["intrastat"]
    # drop one DE01 F2 line from Intrastat -> document-level gap; drop every DE01 arrival -> flow hypothesis (authorization / customizing)
    otc = raw["otc"]
    one = otc[(otc["BUKRS"] == "DE01") & (otc["FKART"] == "F2") & (otc["PSTYV"] == "TAN") & (otc["WERKS"] == "DE10") & (otc["MWSKZ"] == "A1")].iloc[0]["VBELN_VF"]
    stp_docs = set(raw["stp"].loc[raw["stp"]["BUKRS"] == "DE01", "MBLNR"])
    raw["intrastat"] = ist[(ist["REFDOC"] != one) & ~ist["REFDOC"].isin(stp_docs)]
    a2 = E.assess(_frames(raw), "NL01", "DE01")
    r = _by_rule(a2.gaps)
    assert r["TX_NOT_SELECTED"][0]["n_docs"] == 1
    assert r["AUTH_FLOW"][0]["side"] == "STP" and r["AUTH_FLOW"][0]["category"] == "AUTH"
    assert "CUST_DOC_TYPE" not in [g["rule"] for g in a2.gaps if g["side"] == "STP"]


def test_sync_findings_become_gaps():
    from tests.test_i18n import _run
    from vat_mapper.sync import diagnose
    d = diagnose.diagnose(_run())
    gaps = E.gaps_from_sync(d, "PL01")
    assert gaps and all(g["rule"] == "SYNC" for g in gaps)
    cats = {g["params"]["code"]: g["category"] for g in gaps}
    if "MI_BILLING_TYPE" in cats:
        assert cats["MI_BILLING_TYPE"] == "CUST"
    if "MD_CN8_MASS" in cats:
        assert cats["MD_CN8_MASS"] == "MD"
    assert not any(c == "CORRECT" for c in d[d["company_code"] == "PL01"]["decision"]) or len(gaps) <= d["diagnosis"].nunique()
    for g in gaps:
        for lg in ("en", "pl"):
            r = T.render_gap(g, lg, "NL01", "PL01")
            assert r["title"] and "{" not in r["title"] + r["evidence"]


# ------------------------------------------------------------------------------------------- effort and plan
def test_volume_factor_and_effort_rule():
    assert E.volume_factor(1) == 1.0 and E.volume_factor(11) == 1.25 and E.volume_factor(5000) == 3.0
    g = [dict(id="G01", rule="CUST_PLANT", category="CUST", n_objects=60)]
    eff = E.estimate(g)
    assert eff.loc[0, "days"] == 3.0  # 2.0 x 1.5
    eff = E.estimate(g, base={"CUST_PLANT": 1.0}, volume=[(100, 2.0), (float("inf"), 4.0)])
    assert eff.loc[0, "days"] == 2.0
    eff = E.estimate([dict(id="G01", rule="MD_MASS", category="MD", n_objects=11)])
    assert eff.loc[0, "days"] == 1.0  # 0.5 x 1.25 = 0.625 -> rounded up to half a day


def test_plan_phases_and_order(a):
    eff = E.estimate(a.gaps)
    p = E.plan(eff, len(a.months), date(2027, 1, 4))
    assert list(p["phase"]) == ["ASSESS", "FIX_CUST", "FIX_MD", "FIX_DATA", "SIT", "UAT", "GOLIVE"]
    ph = p.set_index("phase")
    assert ph.loc["FIX_CUST", "start"] == ph.loc["FIX_MD", "start"] > ph.loc["ASSESS", "end"]
    assert ph.loc["SIT", "start"] > max(ph.loc["FIX_CUST", "end"], ph.loc["FIX_MD", "end"], ph.loc["FIX_DATA", "end"])
    assert ph.loc["UAT", "start"] > ph.loc["SIT", "end"] and ph.loc["GOLIVE", "start"] > ph.loc["UAT", "end"]
    assert all(pd.Timestamp(d).weekday() < 5 for d in list(p["start"]) + list(p["end"]))
    fixes = eff["days"].sum()
    assert ph.loc["FIX_CUST", "effort_days"] + ph.loc["FIX_MD", "effort_days"] + ph.loc["FIX_DATA", "effort_days"] == pytest.approx(fixes)
    assert ph.loc["SIT", "effort_days"] >= 2 and ph.loc["GOLIVE", "effort_days"] == 2.0 + 1.5
    p2 = E.plan(eff, 3, date(2027, 1, 4), {"fte": 2.0})
    assert p2["end"].max() < p["end"].max()


# ------------------------------------------------------------------------------------------- exports and i18n
def _report(a, lang):
    eff = E.estimate(a.gaps)
    p = E.plan(eff, len(a.months), date(2027, 1, 4))
    return eff, p, R.write_assessment_report(a, a.gaps, eff, p, lang)


def _xlsx_texts(data: bytes):
    from openpyxl import load_workbook
    wb = load_workbook(io.BytesIO(data))
    out = list(wb.sheetnames)
    for ws in wb.worksheets:
        for row in ws.iter_rows(values_only=True):
            out += [v for v in row if isinstance(v, str)]
    return wb, out


def _polish(texts):
    return [t for t in dict.fromkeys(texts) if isinstance(t, str) and polish_hits(t) and t not in NAMES]


def test_excel_report_sheets_and_english(a):
    _eff, _p, data = _report(a, "en")
    wb, texts = _xlsx_texts(data)
    assert wb.sheetnames == ["Summary", "Comparison", "Coverage", "Field completeness", "Nature of transaction", "Gap list", "Effort", "Plan",
                             "Authorization checklist", "Affected documents", "Assumptions & disclaimer"]
    assert _polish(texts) == []
    assert any("inferred" in t.lower() for t in texts) and any("Customizing" == t for t in texts)
    gl = wb["Gap list"]
    assert gl.max_row - 1 == len(a.gaps)


def test_excel_report_polish(a):
    _eff, _p, data = _report(a, "pl")
    wb, texts = _xlsx_texts(data)
    assert "Lista luk" in wb.sheetnames and "Założenia i zastrzeżenia" in wb.sheetnames
    assert any("Dane podstawowe" == t for t in texts) and any("wniosek z danych" in t.lower() for t in texts)


def test_summaries_english_and_polish(a):
    eff, p, _ = _report(a, "en")
    md = R.summary_markdown(a, a.gaps, eff, p, "en")
    html = R.summary_html(a, a.gaps, eff, p, "en")
    assert md.startswith("# Intrastat assessment") and "<html" in html and "person-days" in md
    assert not [ln for ln in (md + html).splitlines() if polish_hits(ln)]
    assert "Rekomendacja" in R.summary_markdown(a, a.gaps, eff, p, "pl")


def test_every_rule_text_renders_in_both_languages(a):
    rules_seen = set()
    for g in a.gaps:
        rules_seen.add(g["rule"])
        en = T.render_gap(g, "en", a.ref, a.prob)
        pl = T.render_gap(g, "pl", a.ref, a.prob)
        assert all("{" not in v for v in list(en.values()) + list(pl.values()))
        assert not [v for v in en.values() if polish_hits(v)], en
        assert en != pl
    for rule, t in T.RULE_TEXT.items():
        assert len(t) == 8, rule
        for s in t[0::2]:
            assert not polish_hits(s.replace("{", "").replace("}", "")), (rule, s)


def test_english_dictionaries_of_the_module_have_no_polish():
    texts = list(T.UI["en"].values()) + list(T.CAT_TEXT["en"].values()) + list(T.FIELD_TEXT["en"].values()) + list(T.PHASE_TEXT["en"].values())
    texts += list(T.PHASE_NOTE["en"].values()) + list(T.FINDING_TEXT["en"].values()) + list(T.OWNER_TEXT["en"].values()) + T.DISCLAIMER["en"]
    texts += [x[1] for x in T.AUTH_CHECKLIST] + [x[3] for x in T.AUTH_CHECKLIST] + list(T.RULE_LABEL["en"].values())
    texts += [s[0] for s in schema.OTC_FIELDS.values()] + [s[0] for f in schema.SCHEMAS.values() for s in f.values()]
    assert [t for t in texts if polish_hits(t)] == []
    assert set(T.UI["en"]) == set(T.UI["pl"])


# ------------------------------------------------------------------------------------------- rendered app
st = pytest.importorskip("streamlit")
from streamlit.testing.v1 import AppTest  # noqa: E402


def _lang(at, code):
    return [x for x in at.radio if set(x.options) == {"EN", "PL"}][0].set_value(code).run()


def test_app_assessment_english_switch_and_sync():
    at = AppTest.from_file(APP, default_timeout=240).run()
    assert any(b.key == "open_assess" for b in at.button)
    at = [b for b in at.button if b.key == "open_assess"][0].click().run()
    assert not at.exception
    assert _polish(collect(at)) == []
    assert any("Gap list for DE01" in s.value for s in at.subheader)
    assert any(f"v{__version__}" in c.value for c in at.caption)
    sb = at.selectbox(key="as_gap_pick")
    for o in list(sb.options)[:6]:
        at = sb.set_value(o).run()
        sb = at.selectbox(key="as_gap_pick")
        assert _polish(collect(at)) == [], o
    picked = sb.value
    dim = at.selectbox(key="as_dim")
    for o in dim.options:
        at = dim.set_value(o).run()
        dim = at.selectbox(key="as_dim")
    assert _polish(collect(at)) == []
    at = _lang(at, "PL")
    assert not at.exception
    texts = collect(at)
    assert any("Lista luk dla DE01" in x for x in texts) and any("Dane podstawowe" in x for x in texts)
    assert at.selectbox(key="as_gap_pick").value.split(" · ")[0] == picked.split(" · ")[0]
    assert at.selectbox(key="as_gap_pick").value != picked  # same gap, title now in Polish
    at = _lang(at, "EN")
    assert not at.exception and _polish(collect(at)) == []
    at = at.checkbox(key="as_sync").check().run()
    assert not at.exception
    assert any("added from the VAT <-> Intrastat sync" in c.value for c in at.caption)
    assert _polish(collect(at)) == []
