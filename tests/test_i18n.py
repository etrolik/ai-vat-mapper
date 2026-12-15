"""v3.8.1 i18n audit: with English selected no Polish text may appear (and switching the language re-renders the texts)."""

from __future__ import annotations

import io
from pathlib import Path

import pandas as pd
import pytest
from openpyxl import load_workbook

from tests.i18n_scan import collect, polish_hits
from vat_mapper.countries import get_country, list_countries
from vat_mapper.i18n import TEMPLATES, tr, tr_reasons
from vat_mapper.llm import MockLlmClient, build_llm_client, build_system_prompt
from vat_mapper.catalog import load_catalog
from vat_mapper.pipeline import map_invoices
from vat_mapper.report import write_report
from vat_mapper.sync import diagnose as D
from vat_mapper.sync import engine, report, sample, schema
from vat_mapper.sync import resolution as R
from vat_mapper.sync import texts as X

ROOT = Path(__file__).resolve().parent.parent
APP = str(ROOT / "app.py")

# Proper names and native legal terms that legitimately contain Polish-looking letters or words, and input data.
ALLOW = (
    "JPK_VAT z", "PUESC (Platforma Usług", "Złóż zgłoszenie", "inversión del sujeto", "autoliquidación", "Ministerstwo",
    "Kod VAT", "kod vat", "Modelo 303", "Declaração", "Instrucciones", "Instruções", "Általános", "bevallás",
)


def _input_texts() -> set[str]:
    """Invoice descriptions etc. of the sample files: user data, shown as it is."""
    out: set[str] = set()
    for p in list((ROOT / "data").glob("sample_invoices*.csv")) + list((ROOT / "countries").glob("*/sample_invoices*.csv")):
        try:
            df = pd.read_csv(p, dtype=str, comment="#").fillna("")
        except Exception:
            continue
        for col in df.columns:
            out.update(v for v in df[col] if isinstance(v, str))
    return out


INPUT = _input_texts()


def _polish(texts) -> list[str]:
    bad = []
    for t in dict.fromkeys(texts):
        if not isinstance(t, str) or not t or any(a in t for a in ALLOW):
            continue
        core = t
        for prefix in ("**Description:** ",):
            if core.startswith(prefix):
                core = core[len(prefix):]
        if core in INPUT:
            continue
        if polish_hits(t):
            bad.append(t)
    return bad


# --------------------------------------------------------------------------------------------- dictionaries and templates
def test_detector_finds_polish():
    assert polish_hits("Proponuję kod AT-S20")
    assert polish_hits("brak słów kluczowych")
    assert not polish_hits("Suggested code AT-S20 – the standard rate of 20% is used")


def test_english_dictionaries_have_no_polish():
    texts = list(X.UI["en"].values())
    for code in X.CATS:
        texts += [X.cat_label(code, "en"), X.cat_reason(code, "en"), X.cat_action(code, "en")]
    for d in (X.CLASS_TEXT, X.STATUS_TEXT, X.LINK_TEXT, X.FLOW_TEXT, D.DECISION_TEXT, D.OWNER_TEXT, D.CONF_TEXT, R.STATUS_TEXT):
        texts += [str(v) for v in d["en"].values()]
    texts += [v[0] for v in D.DEADLINE.values()] + [v[0] for v in D.DEADLINE_OVERRIDE.values()]
    texts += [D.diag_label(c, "en") for c in D.DIAG_TEXT]
    for steps in list(D.CHECKLIST.values()) + [D.CHECKLIST_DEFAULT]:
        texts += list(steps[0])
    texts += list(report.DESC["en"].values()) + [report.SHEET_NOTE["en"]]
    texts += [en for _pl, en in TEMPLATES]
    for fields in schema.SCHEMAS.values():
        texts += [spec[0] for spec in fields.values()]
    assert _polish(texts) == []


def test_every_template_round_trips():
    for pl, en in TEMPLATES:
        if "{" in pl:
            continue
        assert tr(pl, "en") == en and tr(en, "pl") == pl


# --------------------------------------------------------------------------------------------- tax-code mapper
@pytest.fixture(scope="module")
def mapped():
    out = {}
    for cc in list_countries():
        cfg = get_country(cc)
        res = []
        for path in {cfg.sample_invoices_path, ROOT / "data" / "sample_invoices_generic.csv"}:
            res += map_invoices(invoices_path=path, country=cc, llm_client=MockLlmClient(), write=False)[0]
        out[cc] = res
    return out


def test_mapper_texts_in_english_for_every_country(mapped):
    texts = []
    for res in mapped.values():
        for m in res:
            texts += [tr(m.suggestion.justification, "en"), tr(m.rule.notes, "en"), tr(m.status, "en"), tr(m.catalog_description, "en")]
            texts += [tr(f, "en") for f in m.flags]
    assert len(texts) > 3000
    assert _polish(texts) == []


def test_owner_example_justification_in_english():
    pl = "[MOCK] Sprzedaż/zakup krajowy: brak słów kluczowych dla stawki obniżonej, przyjmuję stawkę podstawową 20%. Proponuję kod AT-S20."
    assert tr(pl, "en") == "[MOCK] Domestic sale / purchase: no keywords for a reduced rate, so the standard rate of 20% is used. Suggested code AT-S20."
    assert tr(tr(pl, "en"), "pl") == pl


def test_mapper_texts_in_polish_where_templated(mapped):
    res = mapped["PL"]
    pl = [tr(m.suggestion.justification, "pl") for m in res]
    assert any("Proponuję kod" in j for j in pl)
    assert not any("Suggested code" in j for j in pl)
    notes = {tr(m.rule.notes, "pl") for m in res}
    assert any(n.startswith("Wewnątrzwspólnotowa dostawa towarów (WDT)") for n in notes)


def test_mock_and_llm_prompt_follow_the_language():
    cfg = get_country("AT")
    res = map_invoices(country="AT", llm_client=build_llm_client("mock", language="en"), write=False)[0]
    assert all(not polish_hits(m.suggestion.justification) for m in res)
    catalog = load_catalog(cfg.catalog_path)
    assert "in English" in build_system_prompt(cfg, catalog, "en") and "Polish" not in build_system_prompt(cfg, catalog, "en")
    assert "in Polish" in build_system_prompt(cfg, catalog, "pl")


def _xlsx_texts(data: bytes, skip_cols=()) -> list[str]:
    wb = load_workbook(io.BytesIO(data))
    out = []
    for ws in wb.worksheets:
        out.append(ws.title)
        headers = {}
        for row in ws.iter_rows():
            for c in row:
                if isinstance(c.value, str):
                    if c.value in skip_cols:
                        headers[c.column] = True
                    if c.column in headers:
                        continue
                    out.append(c.value)
    return out


def test_mapper_excel_report_in_english(mapped, tmp_path):
    for cc in ("PL", "DE", "ES"):
        path = write_report(mapped[cc], tmp_path / f"r_{cc}.xlsx", llm_mode="MOCK", country=get_country(cc), lang="en")
        texts = _xlsx_texts(path.read_bytes(), skip_cols=("description",))
        assert _polish(texts) == [], cc
    pl = write_report(mapped["PL"], tmp_path / "r_pl.xlsx", llm_mode="MOCK", country=get_country("PL"), lang="pl")
    wb = load_workbook(pl)
    assert wb["Summary"]["A1"].value == "Podsumowanie mapowania VAT"
    assert wb["Disclaimer"]["A1"].value == "Zastrzeżenie"


# --------------------------------------------------------------------------------------------- VAT <-> Intrastat sync
def _run(source="invoice"):
    v, i, f = sample.load(source)
    V = schema.apply(v, schema.propose(list(v.columns), "vat"), "vat")
    I = schema.apply(i, schema.propose(list(i.columns), "intrastat"), "intrastat")
    F = schema.apply(f, schema.propose(list(f.columns), "docflow"), "docflow")
    return engine.reconcile(V, I, F, period=sample.PERIOD, exempt={("CZ01", "A")}, source=source)


@pytest.fixture(scope="module")
def sync_res():
    return _run()


def test_diagnosis_outputs_in_english_for_every_rule(sync_res):
    diag = D.localize(D.diagnose(sync_res), "en")
    assert len(diag) >= 16
    cols = ["category_text", "diagnosis_text", "decision_text", "owner_text", "confidence_text", "reason", "actions", "deadline", "evidence"]
    assert _polish([str(v) for c in cols for v in diag[c]]) == []
    pl = D.localize(D.diagnose(sync_res), "pl")
    assert any("stat." in e and "wart. stat." in e for e in pl["evidence"])
    assert not any("stat. value" in e for e in pl["evidence"])


def test_engine_hints_follow_the_language(sync_res):
    oi = report.localize(engine.only_in_intrastat(sync_res), "pl")
    assert any("nie jest w wyciągu VAT" in h for h in oi["hint"])
    oi_en = report.localize(engine.only_in_intrastat(sync_res), "en")
    assert _polish(list(oi_en["hint"])) == []
    assert tr_reasons("delivery 80010143 not in the Intrastat report", "pl") == "dostawa 80010143 nie jest w raporcie Intrastat"


def test_sync_excel_in_english_all_sheets(sync_res):
    log = R.build(D.diagnose(sync_res), lang="pl")  # a log built while Polish was selected
    texts = _xlsx_texts(report.write_sync_report(sync_res, "en", log=log))
    assert {"Diagnosis & actions", "Resolution log"} <= set(texts)
    assert _polish(texts) == []


def test_resolution_log_csv_follows_the_language(sync_res):
    diag = D.diagnose(sync_res)
    pl_csv = R.to_csv(R.build(diag, lang="pl"), "pl").decode("utf-8-sig")
    assert polish_hits(pl_csv)
    prev = R.from_csv(pl_csv.encode("utf-8"))
    prev.loc[0, "status"] = R.CARRIED
    prev.loc[0, "item_key"] = "OLD|item"  # not in the data any more -> carried forward with its old texts
    log = R.build(diag, prev, lang="en")
    en_csv = R.to_csv(log, "en").decode("utf-8-sig")
    assert _polish(en_csv.splitlines()[0:1] + [x for x in en_csv.splitlines()[1:]]) == []
    # the deadline follows a changed decision
    log.loc[0, "decision"] = D.MD_FIX
    assert R.localize(log, "en").loc[0, "deadline"] == D.DEADLINE[D.MD_FIX][0]


# --------------------------------------------------------------------------------------------- rendered app (AppTest)
st = pytest.importorskip("streamlit")
from streamlit.testing.v1 import AppTest  # noqa: E402


def _click(at, pred):
    b = [x for x in at.button if pred(x)]
    assert b, [x.label for x in at.button][:40]
    return b[0].click().run()


def _lang(at, code):
    r = [x for x in at.radio if set(x.options) == {"EN", "PL"}]
    assert r
    return r[0].set_value(code).run()


def test_app_mapper_english_then_switch_language():
    at = AppTest.from_file(APP, default_timeout=180).run()
    at = _click(at, lambda x: x.label == "Open AT")
    at = _click(at, lambda x: x.label == "Use sample data")
    at = _click(at, lambda x: "Map tax codes" in x.label)
    assert not at.exception
    assert _polish(collect(at)) == []
    just = [m.value for m in at.markdown if m.value.startswith("**Justification:**")]
    assert just and "Suggested code" in just[0] and "Proponuję" not in just[0]
    at = _lang(at, "PL")
    assert not at.exception
    just = [m.value for m in at.markdown if m.value.startswith("**Uzasadnienie:**")]
    assert just and "Proponuję kod" in just[0]
    at = _lang(at, "EN")
    just = [m.value for m in at.markdown if m.value.startswith("**Justification:**")]
    assert just and "Suggested code" in just[0]


def test_app_mapper_polish_country_english_texts():
    at = AppTest.from_file(APP, default_timeout=180).run()
    at = _click(at, lambda x: x.label == "Open PL")
    at = _click(at, lambda x: x.label == "Use sample data")
    at = _click(at, lambda x: "Map tax codes" in x.label)
    sb = at.selectbox(key="inspect_inv")
    for o in list(sb.options)[:8]:
        at = sb.set_value(o).run()
        sb = at.selectbox(key="inspect_inv")
        assert _polish(collect(at)) == [], o


def test_app_sync_english_then_switch_language():
    at = AppTest.from_file(APP, default_timeout=180).run()
    at = _click(at, lambda x: x.key == "open_sync")
    assert not at.exception
    assert _polish(collect(at)) == []
    sb = at.selectbox(key="sy_dg_pick")
    for o in list(sb.options)[1:]:
        at = sb.set_value(o).run()
        sb = at.selectbox(key="sy_dg_pick")
    assert _polish(collect(at)) == []
    en_info = [i.value for i in at.info if "🩺" in i.value]
    at = _lang(at, "PL")
    assert not at.exception
    texts = collect(at)
    assert any("Korekta VAT" in x for x in texts) and any("Wskazówka" in x for x in texts)
    at = _lang(at, "EN")
    assert _polish(collect(at)) == []
    at = at.button_group[0].set_value("simulation").run()
    for _ in range(4):
        at = [b for b in at.button if b.key == "sy_next"][0].click().run()
    assert at.subheader[-1].value == "5. Result"
    assert _polish(collect(at)) == []
