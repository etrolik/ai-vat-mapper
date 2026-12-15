"""AppTest smoke tests for the Intrastat page (v3.6) and the dashboard heading fix."""

from __future__ import annotations

from pathlib import Path

import pytest

pytest.importorskip("streamlit")
from streamlit.testing.v1 import AppTest  # noqa: E402

APP = str(Path(__file__).resolve().parent.parent / "app.py")


def _open_intrastat(lang: str = "en"):
    at = AppTest.from_file(APP, default_timeout=90).run()
    if lang == "pl":
        at.radio[0].set_value("PL").run()
    btn = [b for b in at.button if b.key == "open_intrastat"]
    assert btn, [b.label for b in at.button]
    return btn[0].click().run()


def _run(at):
    btn = [b for b in at.button if b.key == "is_run_btn"]
    assert btn, [b.label for b in at.button]
    return btn[0].click().run()


def test_dashboard_map_heading_is_the_map_title():
    at = AppTest.from_file(APP, default_timeout=60).run()
    subheaders = [s.value for s in at.subheader]
    assert "Standard VAT rates across the EU" in subheaders
    assert not any("Proposed column mapping" in s for s in subheaders)
    assert any(b.key == "open_intrastat" for b in at.button)


def test_intrastat_sample_run():
    at = _open_intrastat()
    assert not at.exception
    assert any("example data" in i.value for i in at.info)
    assert any("required fields found" in s.value.lower() for s in at.success)
    at = _run(at)
    assert not at.exception
    metrics = {m.label: m.value for m in at.metric}
    assert metrics["Lines"] == "58" and int(metrics["ERROR"]) > 0 and int(metrics["Declaration lines"]) > 0
    assert int(metrics["Lines requiring Intrastat"].replace(",", "")) > 0
    assert metrics["Coverage of required value"].endswith("%")
    assert metrics["Invoices with kg difference"].startswith(("1", "2", "3", "4", "5"))
    labels = [b.label for b in at.get("download_button")] if hasattr(at, "get") else []
    assert any("Excel report" in str(x) for x in labels) or labels == []


@pytest.mark.parametrize("preset", ["sap_ecc", "sap_s4", "oracle_11i", "oracle_r12", "other"])
def test_intrastat_presets_with_sample(preset):
    at = _open_intrastat()
    sel = [s for s in at.selectbox if s.key == "is_preset"][0]
    at = sel.set_value(preset).run()
    assert not at.exception
    assert any("required fields found" in s.value.lower() for s in at.success), [e.value for e in at.error]
    at = _run(at)
    assert not at.exception
    assert {m.label: m.value for m in at.metric}["Lines"] == "58"


def test_intrastat_results_in_polish():
    at = _run(_open_intrastat())
    radios = [r for r in at.radio if set(r.options) == {"EN", "PL"}]
    at = radios[0].set_value("PL").run()
    assert not at.exception
    assert any("Intrastat" in t.value for t in at.title)
    assert "Pozycje" in {m.label for m in at.metric}
    assert any("nie są zapisywane" in c.value for c in at.caption)


def test_intrastat_back_to_dashboard():
    at = _open_intrastat()
    back = [b for b in at.button if b.key == "back_dash_is"][0]
    at = back.click().run()
    assert any(b.key == "open_intrastat" for b in at.button)
