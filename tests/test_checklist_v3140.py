"""v3.14.0 close checklist: step states, rejected proposals, four-eyes, guide pointer and readable sources."""

from __future__ import annotations

from pathlib import Path

import pytest

from vat_mapper import __version__
from vat_mapper.close import ai as AI, checklist as CK, engine as E, fields as FL, governance as G
from vat_mapper.close import guide as GD
from vat_mapper.close.ui import _SOURCES as UI_SOURCES, _source_label

APP = str(Path(__file__).resolve().parents[1] / "app.py")
A, B = "Anna Berg", "Tom Keller"


@pytest.fixture(autouse=True)
def _no_key(monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.setattr(AI, "GLOBAL", AI.GlobalLimiter())


def _states(run, c):
    return {s["key"]: s["state"] for s in CK.company_checklist(run, c)["steps"]}


def _blocking(run, c, status=None):
    return [p for p in run.workflow.proposals if p.company_code == c and p.severity == "ERROR" and (status is None or p.status == status)]


def test_version():
    assert __version__ == "3.14.1"


def test_initial_sample():
    run = E.run_close()
    assert _states(run, "DE01") == {"approve": "next", "second": "todo", "explain": "todo", "close": "todo"}
    assert CK.company_checklist(run, "DE01")["steps"][0]["count"] == 6
    assert _states(run, "NL01")["close"] == "next"
    assert CK.companies_to_show(run) == ["DE01", "NL01"]


def test_full_flow_with_rejection_and_four_eyes():
    run = E.run_close()
    wf = run.workflow
    props = _blocking(run, "DE01")
    wf.reject(props[0].id, A)
    ck = CK.company_checklist(run, "DE01")
    assert ck["rejected"] == [props[0].id] and ck["next"] == "approve"
    for p in props[1:]:
        wf.approve(p.id, A)
    assert _states(run, "DE01")["approve"] == "next"  # rejected item still blocks
    wf.reopen(props[0].id, A)
    wf.approve(props[0].id, A)
    st = _states(run, "DE01")
    assert st["approve"] == "done" and st["second"] == "next"
    ck = CK.company_checklist(run, "DE01")
    assert ck["second"] and ck["first_approvers"] == [A]
    with pytest.raises(G.GovernanceError):
        wf.approve(ck["second"][0], A)  # four-eyes still enforced
    for pid in list(ck["second"]):
        wf.approve(pid, B)
    assert _states(run, "DE01")["second"] == "done"
    assert _states(run, "DE01")["explain"] == "next"
    for iid in CK.company_checklist(run, "DE01")["items"]:
        item = run.open_items()
        cc = item[item["item_id"] == iid]["company_code"].iloc[0]
        wf.edit_item(iid, cc, A, explanation="Bank fee, balance sheet item", status="explained")
    assert run.blockers("DE01") == []
    assert _states(run, "DE01")["close"] == "next"
    run.close_period("DE01", A)
    assert CK.company_checklist(run, "DE01")["closed"]
    assert "DE01" not in CK.companies_to_show(run)


PRESETS = list(FL.PRESET_KEYS)


def test_checklist_all_presets():
    for preset in PRESETS:
        run = E.run_close(preset=preset)
        for c in run.companies:
            ck = CK.company_checklist(run, c)
            assert len(ck["steps"]) == 4
            assert (ck["blockers"] > 0) == (ck["next"] != "close") or ck["ready"]


def test_guide_sources_readable_and_pointer():
    run = E.run_close()
    for tool, args in [("close", {"company": "DE01"}), ("governance", {}), ("open_items", {})] + [("module", {"module": m}) for m in GD.MODULES]:
        a = GD.call(run, tool, args, "en")
        if a.source:
            assert a.source in UI_SOURCES or a.source.startswith("DuckDB"), (tool, a.source)


def _app_close():
    from streamlit.testing.v1 import AppTest
    at = AppTest.from_file(APP, default_timeout=90).run()
    at.button(key="open_close").click().run()
    assert not at.exception
    return at


def _md(at):
    return "\n".join([m.value for m in at.markdown] + [e.label for e in at.expander])


def test_ui_checklist_and_queue_jump():
    at = _app_close()
    md = _md(at)
    assert "How to finish the month-end close" in md and "DE01 · 7 blocking" in md and "6 remaining" in md
    at.button(key="ck_q_DE01").click().run()
    assert not at.exception
    assert at.session_state["cl_tabs"] == "Approval queue"
    assert at.selectbox(key=[s.key for s in at.selectbox if s.key and s.key.startswith("cl_prop_")][0]).value.startswith("P002")


def test_ui_checklist_polish():
    at = _app_close()
    at.radio(key="lang_radio").set_value("PL").run()
    assert not at.exception and "Jak dokończyć zamknięcie miesiąca" in _md(at)


def test_ui_guide_close_pointer_and_source():
    from streamlit.testing.v1 import AppTest
    at = AppTest.from_file(APP, default_timeout=90).run()
    at.button(key="open_assistant").click().run()
    at.button(key="cl_p_close").click().run()
    assert not at.exception
    assert any("How to finish the month-end close” list" in i.value for i in at.info)
    caps = "\n".join(c.value for c in at.caption)
    assert "Month-end close engine" in caps and "vat_mapper.close.engine" not in caps


def _pick(at, pid):
    key = [s.key for s in at.selectbox if s.key and s.key.startswith("cl_prop_")][0]
    at.selectbox(key=key).set_value(pid).run()


def test_ui_checklist_updates_through_close():
    run = E.run_close()
    props = _blocking(run, "DE01")
    at = _app_close()
    # reject one proposal: step 1 stays open and names the rejected item
    _pick(at, props[0].id)
    at.button(key="cl_reject").click().run()
    assert "1 rejected" in _md(at)
    _pick(at, props[0].id)
    at.button(key="cl_reopen").click().run()
    for p in props:
        _pick(at, p.id)
        at.button(key="cl_approve").click().run()
    assert not at.exception
    md = _md(at)
    assert "3 remaining" in md  # three proposals above the threshold wait for the second person
    # same reviewer cannot give the second approval
    at.button(key="ck_q_DE01").click().run()
    second = [p.id for p in props if run.workflow.required(p) == 2]
    _pick(at, second[0])
    at.button(key="cl_approve").click().run()
    assert at.error
    at.button(key="ck_sw_DE01").click().run()
    assert at.session_state["cl_state"]["rev"] == "rev2"
    for pid in second:
        _pick(at, pid)
        at.button(key="cl_approve").click().run()
    assert not at.exception and "ck_gl_DE01" in [b.key for b in at.button]
    at.button(key="ck_gl_DE01").click().run()
    assert at.session_state["cl_tabs"] == "VAT GL reconciliation"
