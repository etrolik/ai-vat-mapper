"""AppTest smoke tests for the VAT <-> Intrastat sync page (v3.7.0, invoice-based default since v3.7.1)."""

from __future__ import annotations

from pathlib import Path

import pytest

pytest.importorskip("streamlit")
from streamlit.testing.v1 import AppTest  # noqa: E402

APP = str(Path(__file__).resolve().parent.parent / "app.py")


def _open(lang: str = "en"):
    at = AppTest.from_file(APP, default_timeout=120).run()
    if lang == "pl":
        at.radio[0].set_value("PL").run()
    btn = [b for b in at.button if b.key == "open_sync"]
    assert btn, [b.label for b in at.button]
    return btn[0].click().run()


def test_dashboard_has_sync_card():
    at = AppTest.from_file(APP, default_timeout=60).run()
    assert any(b.key == "open_sync" and b.label == "Open VAT ↔ Intrastat" for b in at.button)


def test_sync_dashboard_sample():
    at = _open()
    assert not at.exception
    assert at.title[0].value.endswith("VAT ↔ Intrastat sync")
    m = {x.label: x.value for x in at.metric}
    assert m["Invoices / VAT documents analysed"] == "70"
    assert m["Lines analysed (VAT · Intrastat)"] == "71 · 105"
    assert m["Intra-EU goods lines matched"].endswith("%")
    assert m["Unexplained difference"].endswith("EUR")
    assert len(at.get("plotly_chart")) >= 5
    assert any(b.key == "sy_dl" for b in at.get("download_button"))
    from vat_mapper import __version__
    assert any(f"v{__version__}" in c.value for c in at.caption)


def test_sync_filters_dispatch_only():
    at = _open()
    r = [x for x in at.radio if x.key == "sy_d_flow"][0]
    at = r.set_value("D").run()
    assert not at.exception
    m = {x.label: x.value for x in at.metric}
    assert m["Lines analysed (VAT · Intrastat)"] != "71 · 105"


def test_sync_simulation_walkthrough():
    at = _open()
    at = at.button_group[0].set_value("simulation").run()
    assert not at.exception
    seen = []
    for _ in range(5):
        seen.append(at.subheader[-1].value)
        nxt = [b for b in at.button if b.key == "sy_next"][0]
        if nxt.disabled:
            break
        at = nxt.click().run()
        assert not at.exception
    assert seen[0] == "1. SAP extracts"
    assert seen == ["1. SAP extracts", "2. Document matching", "3. Differences", "4. Explanation", "5. Result"]
    m = {x.label: x.value for x in at.metric}
    assert m["Unexplained difference"] == "9 900 EUR"
    at = [b for b in at.button if b.key == "sy_restart"][0].click().run()
    assert at.subheader[-1].value == "1. SAP extracts"


def test_sync_polish():
    at = _open("pl")
    assert not at.exception
    assert at.title[0].value.endswith("Synchronizacja VAT ↔ Intrastat")
    m = {x.label: x.value for x in at.metric}
    assert "Różnica niewyjaśniona" in m and "Przeanalizowane faktury / dokumenty VAT" in m
    at = at.button_group[0].set_value("simulation").run()
    assert not at.exception and at.subheader[-1].value == "1. Wyciągi z SAP"


def test_sync_upload_mode_asks_for_files():
    at = _open()
    at = [x for x in at.radio if x.key == "sy_src"][0].set_value("upload").run()
    assert not at.exception
    assert any("Upload at least" in w.value for w in at.warning)


def test_intrastat_page_links_to_sync():
    at = AppTest.from_file(APP, default_timeout=90).run()
    at = [b for b in at.button if b.key == "open_intrastat"][0].click().run()
    at = [b for b in at.button if b.key == "open_sync_is"][0].click().run()
    assert not at.exception and at.title[0].value.endswith("VAT ↔ Intrastat sync")


def test_sync_source_default_invoice_and_switch_to_goods():
    at = _open()
    src = [x for x in at.radio if x.key == "sy_source"][0]
    assert src.value == "invoice"
    assert any("invoiced billing documents" in i.value for i in at.info)
    at = at.button_group[0].set_value("simulation").run()
    assert any("invoiced billing documents" in md.value for md in at.markdown)
    at = [x for x in at.radio if x.key == "sy_source"][0].set_value("goods").run()
    assert not at.exception
    assert any("goods movements" in md.value for md in at.markdown)
    at = at.button_group[0].set_value("dashboard").run()
    m = {x.label: x.value for x in at.metric}
    assert m["Invoices / VAT documents analysed"] == "68" and m["Lines analysed (VAT · Intrastat)"] == "69 · 107"


def test_sync_source_polish_labels():
    at = _open("pl")
    src = [x for x in at.radio if x.key == "sy_source"][0]
    assert src.label == "Źródło Intrastat" and "Z faktur (standard SAP" in src.options[0]



def test_sync_diagnosis_kpis_tabs_and_log():
    at = _open()
    assert not at.exception
    m = {x.label: x.value for x in at.metric}
    assert m["Unexplained without action"] == "0 EUR"
    assert m["Unexplained – no diagnosis"] == "0 EUR"
    assert m["Unexplained – diagnosed with action"].endswith("EUR") and m["Unexplained – diagnosed with action"] != "0 EUR"
    labels = [tb.label for tb in at.tabs]
    assert labels[:2] == ["🩺 Diagnosis & actions", "📝 Resolution log"]
    assert any(b.key == "sy_log_dl" for b in at.get("download_button"))
    assert any(s.key == "sy_dg_pick" for s in at.selectbox)


def test_sync_simulation_result_has_diagnosis():
    at = _open()
    at = at.button_group[0].set_value("simulation").run()
    for _ in range(4):
        at = [b for b in at.button if b.key == "sy_next"][0].click().run()
        assert not at.exception
    assert at.subheader[-1].value == "5. Result"
    m = {x.label: x.value for x in at.metric}
    assert m["Unexplained – diagnosed with action"] == "9 900 EUR"
    assert m["Unexplained without action"] == "0 EUR"
    assert any("Every item in 2026-12 has a diagnosis and a decision" in s.value for s in at.success)
    assert any(s.key == "sy_sim_pick" for s in at.selectbox)


def test_sync_diagnosis_polish():
    at = _open("pl")
    assert not at.exception
    m = {x.label: x.value for x in at.metric}
    assert m["Niewyjaśnione bez działania"] == "0 EUR"
    assert "🩺 Diagnoza i działania" in [tb.label for tb in at.tabs]

