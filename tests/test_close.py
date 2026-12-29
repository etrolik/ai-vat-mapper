"""v3.13.0 month-end close assistant: engine, governance, SQL, AI routing, i18n and UI."""

from __future__ import annotations

import io
import json
import os
import re
import subprocess
import sys
import zipfile
from pathlib import Path

import pandas as pd
import pytest

from tests.i18n_scan import collect, leaks
from vat_mapper import __version__, erp_presets
from vat_mapper.close import ai as AI, engine as E, fields as FL, governance as G, guide as GD, report as R, sample as SM, sql as Q
from vat_mapper.close.texts import TEXTS, ui

APP = str(Path(__file__).resolve().parents[1] / "app.py")
PITCH = ("Hi, I'm the assistant for the EU Indirect Tax Engine, built by Arek Wasik, a Senior Indirect Tax Technology Specialist. "
         "Arek connects EU VAT, Intrastat and EC Sales reporting with ERP systems and tax engines, and automates the manual work in between. "
         "This project shows how he approaches tax data, controls and AI-assisted automation. Want a quick tour?")


@pytest.fixture(autouse=True)
def _no_key(monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.setattr(AI, "GLOBAL", AI.GlobalLimiter())


@pytest.fixture
def run():
    return E.run_close(preset="sap_ecc")


@pytest.fixture(scope="module")
def shared():
    return E.run_close(preset="sap_s4")


def _approve_all(run):
    for p in run.workflow.proposals:
        run.workflow.approve(p.id, "Anna")
        if p.status == G.AWAITING_SECOND:
            run.workflow.approve(p.id, "Tom")


# ---------------------------------------------------------------- engine
def test_sample_runs_every_step(shared):
    assert shared.companies == ["DE01", "NL01"]
    assert [s.key for s in shared.steps if s.company_code == "DE01"] == list(E.STEPS)
    assert all(s.status == "DONE" for s in shared.steps)
    panel = {r["company_code"]: r for r in shared.panel()}
    assert all(panel["DE01"][a] == "BLOCKED" for a in E.AREAS)
    assert panel["NL01"]["overall"] == "READY"


def test_proposals_have_evidence_and_erp_field(shared):
    for p in shared.workflow.proposals:
        assert p.evidence and p.issue[0] and p.issue[1] and p.fix[0] and p.fix[1]
    assert any(shared.fname(p.field_kind, p.field) == "STCEG" for p in shared.workflow.proposals)
    assert any("RACCT" in R.col_label(shared, "gl_account", "en") for _ in [0])


def test_missing_data_skips_steps():
    r = E.run_close({"vat": SM.vat_report()})
    st = {s.key: s for s in r.steps if s.company_code == "DE01"}
    assert st["sync"].status == "SKIPPED" and st["sync"].reason == "skip_no_int"
    assert st["cn8"].status == "SKIPPED" and st["gl"].status == "SKIPPED"
    assert st["esl"].status == "PARTIAL"
    assert not any(p.rule in E.ESL_INTRASTAT_CODES for p in r.workflow.proposals)


def test_missing_columns_skip_steps():
    present = {"vat": set(FL.VAT) - {"vat_amount", "vat_id"}, "gl": set(FL.GL)}
    r = E.run_close({"vat": SM.vat_report(), "gl": SM.gl_postings()}, present)
    reasons = {s.reason for s in r.steps}
    assert {"skip_no_vat_amount", "skip_no_vatid"} <= reasons


def test_only_intrastat_or_gl():
    for k in ("intrastat", "gl"):
        r = E.run_close({k: SM.load()[k]})
        assert r.panel()
        for tool, args in GD.PROMPTS.values():
            GD.call(r, tool, args, "en")
        R.excel(r)


def test_existing_sync_sample_can_be_uploaded():
    from vat_mapper.sync import sample as ss
    v, i, _ = ss.load("invoice")
    frames, present = {}, {}
    for k, raw in (("vat", v), ("intrastat", i)):
        m = FL.propose(raw, k, "sap_ecc")
        assert not FL.missing(m, k)
        frames[k], present[k] = FL.normalize(raw, k, m), set(m)
    r = E.run_close(frames, present)
    assert any(s.key == "sync" and s.status == "DONE" for s in r.steps)


def test_unknown_country_and_default():
    v = SM.vat_report().assign(company_code="1000", reporting_country="")
    r = E.run_close({"vat": v})
    assert any(s.reason == "skip_no_country" for s in r.steps)
    r = E.run_close({"vat": v}, default_country="DE")
    assert r.countries["1000"] == "DE"


def test_legal_refs_come_from_existing_rules(shared):
    from vat_mapper.countries import get_country
    allowed = set(get_country("DE").legal_refs.values()) | set(get_country("NL").legal_refs.values()) | {"Art. 138", "Art. 44/196", "Art. 141", ""}
    refs = {d["legal"][0] for d in shared.decisions}
    assert refs <= allowed and len(refs) > 3
    assert all(d["rule"] and d["fields"] for d in shared.decisions)


# ---------------------------------------------------------------- fields
@pytest.mark.parametrize("preset", FL.PRESET_KEYS)
def test_round_trip_per_preset(preset):
    for k, df in SM.load().items():
        df = SM.localize(df, "en")
        ext = FL.to_external(df, k, preset)
        raw, _ = erp_presets.read_table(ext.to_csv(index=False).encode(), "f.csv")
        m = FL.propose(raw, k, preset)
        back = FL.normalize(raw, k, m)
        for c in df.columns:
            if c != "posting_type":
                assert back[c].tolist() == df[c].tolist(), (preset, k, c)


def test_universal_import():
    raw, _ = erp_presets.read_table(Path(APP).parent / "data" / "sample_invoices_dynamics_like.csv")
    m = FL.propose(raw, "vat", "other")
    assert not FL.missing(m, "vat") and "net_amount" in m and "vat_id" in m
    df = FL.normalize(raw, "vat", m)
    assert set(df["side"]) <= {"sale", "purchase"} and (df["partner_country"] != "").all()


# ---------------------------------------------------------------- GL
def test_gl_reconciliation(shared):
    ws = shared.workspace()
    s = ws.named("gl_summary").set_index(["company_code", "vat_side"])
    assert s.loc[("DE01", "input"), "unexplained_difference"] == -950
    assert s.loc[("DE01", "output"), "unexplained_difference"] == 0
    d = ws.named("gl_documents")
    assert d[d["match_status"] != "MATCHED"]["document_no"].tolist() == ["AP-2026-2202"]
    items = shared.open_items()
    assert len(items) == 4 and "GL-100150" not in set(items["document_no"])
    assert {"amount", "age_days", "owner", "status", "explanation"} <= set(items.columns)
    assert items.iloc[0]["age_days"] == 108


def test_missing_explanation_blocks_close(run):
    _approve_all(run)
    bl = run.blockers("DE01")
    assert len(bl) == 1 and bl[0]["kind"] == "item"
    with pytest.raises(G.GovernanceError):
        run.close_period("DE01", "Anna")
    run.workflow.edit_item(bl[0]["ref"], "DE01", "Anna", explanation="   ")
    assert run.blockers("DE01")
    run.workflow.edit_item(bl[0]["ref"], "DE01", "Anna", explanation="Timing item, cleared in December.")
    run.close_period("DE01", "Anna")
    assert run.panel()[0]["overall"] == "CLOSED"


# ---------------------------------------------------------------- governance
def test_agents_cannot_approve_or_change():
    G.authorize("mapping", "propose_fix")
    for a in G.FORBIDDEN + ("read:gl",):
        with pytest.raises(G.GovernanceError):
            G.authorize("mapping", a)


def test_four_eyes(run):
    wf = run.workflow
    big = next(p for p in wf.proposals if p.amount > wf.threshold and p.severity == "ERROR")
    small = next(p for p in wf.proposals if p.amount <= wf.threshold)
    assert wf.approve(small.id, "Anna") == G.APPROVED
    assert wf.approve(big.id, "Anna") == G.AWAITING_SECOND and big.blocking
    with pytest.raises(G.GovernanceError):
        wf.approve(big.id, " anna ")
    assert wf.approve(big.id, "Tom") == G.APPROVED and not big.blocking
    wf.reopen(big.id, "Tom")
    assert wf.reject(big.id, "Tom", "no") == G.REJECTED and big.blocking
    wf.set_threshold(100, "Tom")
    assert small.status == G.AWAITING_SECOND
    with pytest.raises(G.GovernanceError):
        wf.approve(small.id, "")


def test_audit_excel(run):
    p = run.workflow.proposals[0]
    run.workflow.approve(p.id, "Anna", "=1+1")
    book = pd.read_excel(io.BytesIO(R.excel(run, "en")), sheet_name=None)
    a = book["Audit trail"]
    assert {"Actor", "Data", "Rule", "Decision", "Approver"} <= set(a.columns)
    assert a.iloc[-1]["Approver"] == "Anna"
    assert "Ścieżka audytu" in pd.read_excel(io.BytesIO(R.excel(run, "pl")), sheet_name=None)


# ---------------------------------------------------------------- SQL
@pytest.mark.parametrize("key", list(Q.QUERIES))
def test_named_queries(shared, key):
    shared.workspace().named(key)


@pytest.mark.parametrize("sql", [
    "DROP TABLE vat_report", "DELETE FROM vat_report", "INSERT INTO close_params VALUES ('x', NULL, 1)",
    "UPDATE vat_report SET vat_amount = 0", "CREATE TABLE x AS SELECT 1", "SELECT 1; DROP TABLE vat_report",
    "SELECT * FROM read_csv('/etc/passwd')", "SELECT * FROM '/etc/passwd'", "SELECT * FROM information_schema.tables",
    "SELECT * FROM duckdb_settings()", "ATTACH 'x.db'", "COPY vat_report TO '/tmp/x.csv'", "SET enable_external_access=true",
    "SELECT getenv('HOME')", "WITH a AS (SELECT * FROM secrets) SELECT * FROM a", "SELECT * FROM glob('/*')",
])
def test_sql_rejected(shared, sql):
    with pytest.raises(Q.SqlRejected):
        shared.workspace().run(sql)


def test_duckdb_itself_is_locked(shared):
    con = shared.workspace().con
    with pytest.raises(Exception):
        con.execute("SELECT * FROM read_csv('/etc/hostname')")
    with pytest.raises(Exception):
        con.execute("SET enable_external_access=true")


def test_extract(shared):
    ws = shared.workspace()
    sql, df = Q.extract(ws, table="vat_report", columns=["document_no", "vat_amount"], filters=[{"column": "company_code", "op": "=", "value": "NL01"}], limit=2)
    assert len(df) == 2 and "'NL01'" in sql and "LIMIT 2" in sql
    _, df = Q.extract(ws, table="vat_report", columns=["document_no"], filters=[{"column": "company_code", "value": "x' OR '1'='1"}])
    assert df.empty
    _, df = Q.extract(ws, table="vat_report", columns=["company_code", "net_amount"], aggregate=True)
    assert len(df) == 2
    assert f"LIMIT {Q.ROW_LIMIT}" in Q.build_query("vat_report", [], limit=10**6)[0]
    for bad in ({"table": "x", "columns": []}, {"table": "vat_report", "columns": ["1; drop"]},
                {"table": "vat_report", "columns": [], "filters": [{"column": "side", "op": "; --", "value": 1}]}):
        with pytest.raises(Q.SqlRejected):
            Q.build_query(**bad)


def test_sql_pack_runs_locally(shared, tmp_path):
    zipfile.ZipFile(io.BytesIO(Q.sql_pack(shared.sql_tables("pl"), "pl"))).extractall(tmp_path)
    out = subprocess.run([sys.executable, "run_all.py"], cwd=tmp_path, capture_output=True, text=True)
    assert out.returncode == 0, out.stderr
    assert "BLOCKS_CLOSE" in out.stdout


# ---------------------------------------------------------------- guide & AI
def test_guide_without_key(shared):
    assert AI.load_config().key == ""
    for lang in ("en", "pl"):
        for tool, args in list(GD.PROMPTS.values()) + [("module", {"module": m}) for m in GD.MODULES]:
            a = GD.call(shared, tool, args, lang)
            assert a.title and a.text and a.tables and a.next
            assert GD.label(*a.next, lang)


def _cfg(**kw):
    return AI.Config(**{"key": "test-key", **kw})


def _fake(calls):
    return lambda cfg, system, user: json.dumps({"calls": calls})


def test_ai_routes_allowlisted(shared):
    seen = {}

    def t(cfg, system, user):
        seen["s"] = system
        return json.dumps({"calls": [{"tool": "close", "args": {"company": "DE01"}}, {"tool": "approve", "args": {}},
                                     {"tool": "extract", "args": {"table": "vat_report", "columns": ["document_no"]}}]})
    r = AI.route(shared, "is DE01 ready?", _cfg(), {}, transport=t)
    assert r.status == "ok" and [c[0] for c in r.calls] == ["close", "extract"]
    assert "INV-2026" not in seen["s"]  # no report contents in the prompt


@pytest.mark.parametrize("calls", [[], [{"tool": "shell"}], [{"tool": "module", "args": {"module": "x"}}],
                                   [{"tool": "extract", "args": {"table": "/etc/passwd"}}], [{"tool": "module", "args": {"module": ["a"]}}]])
def test_ai_unsupported(shared, calls):
    assert AI.route(shared, "hello", _cfg(), {}, transport=_fake(calls)).status == "unsupported"


def test_ai_limits_and_errors(shared):
    ok = _fake([{"tool": "tour"}])
    c = {}
    assert AI.route(shared, "a", _cfg(session_limit=1), c, transport=ok).status == "ok"
    assert AI.route(shared, "a", _cfg(session_limit=1), c, transport=ok).status == "limit"
    assert AI.route(shared, "a", _cfg(global_limit=1), {}, transport=ok).status == "limit"

    def boom(*a):
        raise RuntimeError("down")
    assert AI.route(shared, "a", _cfg(), {}, transport=boom).status == "error"


def test_ai_config(monkeypatch):
    cfg = AI.load_config("sk-guest")
    assert cfg.key == "sk-guest" and "OPENAI_API_KEY" not in os.environ and "sk-guest" not in repr(cfg)
    cfg = AI.load_config("", {"OPENAI_API_KEY": "srv", "ASSISTANT_MODEL": "m1", "ASSISTANT_SESSION_LIMIT": "3"})
    assert (cfg.key, cfg.model, cfg.session_limit) == ("srv", "m1", 3)
    monkeypatch.setenv("ASSISTANT_MODEL", "m2")
    assert AI.load_config().model == "m2"


# ---------------------------------------------------------------- i18n
def test_texts_complete():
    assert ui("pitch") == PITCH
    for k, (en, pl) in TEXTS.items():
        assert en and pl, k
        assert set(re.findall(r"{\w+}", en)) == set(re.findall(r"{\w+}", pl)), k
        assert not leaks([en]), k
    for q in Q.QUERIES.values():
        assert all(q["title"]) and all(q["explain"])
    for schema in FL.SCHEMAS.values():
        assert all(f.en and f.pl for f in schema.values())
    for cols in Q.TABLES.values():
        assert all("c_" + c in TEXTS for c in cols)


# ---------------------------------------------------------------- UI
def _app():
    from streamlit.testing.v1 import AppTest
    return AppTest.from_file(APP, default_timeout=90).run()


def _open(section="guide"):
    at = _app()
    at.button(key="open_assistant" if section == "guide" else "open_close").click().run()
    assert not at.exception
    return at


def _md(at):
    return "\n".join(m.value for m in at.markdown)


def test_ui_guide_without_key():
    at = _open()
    assert PITCH in _md(at) and _md(at).count("linkedin.com/in/arek-w-19761a96") >= 2
    assert any("No AI model" in c.value for c in at.caption)
    assert any(f"v{__version__}" in c.value for c in at.caption)
    at.button(key="cl_p_sync").click().run()
    assert not at.exception and at.metric
    at.button(key="cl_next_0").click().run()
    at.button(key="cl_open_0").click().run()
    assert not at.exception and at.session_state["view"] == "esl"


def test_ui_close_flow():
    at = _open("close")
    assert at.button(key="cl_close_DE01").disabled
    at.button(key="cl_approve").click().run()
    assert not at.exception
    run = at.session_state["cl_state"]["run"]
    assert any(e["event"] == "APPROVAL" for e in run.workflow.audit)
    at.button(key="cl_close_NL01").click().run()
    assert "NL01" in at.session_state["cl_state"]["run"].workflow.closed
    at.selectbox(key="cl_w_preset").set_value("oracle_r12").run()
    assert not at.exception
    at.radio(key="cl_w_src").set_value("upload").run()
    assert not at.exception


def test_ui_upload_state():
    at = _open("close")
    at.radio(key="cl_w_src").set_value("upload").run()
    raw, _ = erp_presets.read_table(FL.to_external(SM.localize(SM.vat_report(), "en"), "vat", "generic").to_csv(index=False).encode(), "v.csv")
    S = at.session_state["cl_state"]
    S["uploads"]["vat"], S["maps"]["vat"] = ("abc", raw), FL.propose(raw, "vat")
    at.run()
    assert not at.exception and not at.session_state["cl_state"]["run"].is_sample


def _sql_app():
    at = _open()
    at.button(key="cl_p_sql").click().run()
    at.button(key="cl_open_0").click().run()
    assert not at.exception
    return at


def test_ui_sql():
    at = _sql_app()
    at.selectbox(key="cl_x_f1_vat_report").set_value("company_code").run()
    at.text_input(key="cl_x_v1_vat_report").set_value("DE01").run()
    assert not at.exception and any("'DE01'" in c.value for c in at.code)


def test_ui_ai_fallback(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "dummy")

    def boom(*a):
        raise RuntimeError("down")
    monkeypatch.setattr(AI, "_openai", boom)
    at = _open()
    assert any("AI mode" in i.value for i in at.info)
    at.text_input(key="cl_ai_q").set_value("hello")
    [b for b in at.button if b.label == "Send"][0].click().run()
    assert not at.exception and any("unavailable" in w.value for w in at.warning)


def test_ui_no_polish_in_english():
    at = _open()
    at.button(key="cl_p_close").click().run()
    assert not leaks(collect(at))
    at = _open("close")
    assert not leaks(collect(at))


def test_ui_polish():
    at = _open()
    at.radio(key="lang_radio").set_value("PL").run()
    assert not at.exception and ui("pitch", "pl") in _md(at)
    at.button(key="cl_p_close").click().run()
    at.button(key="cl_open_0").click().run()
    assert not at.exception and any(m.label == "Problemy blokujące" for m in at.metric)
