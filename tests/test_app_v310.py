"""AppTest: VAT ID check (VIES) and CN8 check pages, EN / PL, VIES network mocked (v3.10.0)."""

from __future__ import annotations

from pathlib import Path

import pytest

pytest.importorskip("streamlit")
import streamlit as st  # noqa: E402
from streamlit.testing.v1 import AppTest  # noqa: E402

from tests.i18n_scan import collect, polish_hits  # noqa: E402

APP = str(Path(__file__).resolve().parent.parent / "app.py")


def fake_transport(url, payload, timeout):
    if payload is None:
        return 200, {"vow": {"available": True}, "countries": [{"countryCode": "PL", "availability": "Available"}]}
    if payload["vatNumber"] in ("5260250995", "6388047V", "26375245"):
        return 200, {"valid": True, "name": "EXAMPLE COMPANY", "address": "MAIN STREET 1", "requestDate": "2026-12-16T09:00:00.000Z",
                     "requestIdentifier": "WAPITEST" if payload.get("requesterNumber") else ""}
    if payload["vatNumber"] == "811115368":
        return 200, {"actionSucceed": False, "errorWrappers": [{"error": "MS_UNAVAILABLE"}]}
    return 200, {"valid": False, "requestDate": "2026-12-16T09:00:00.000Z"}


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    monkeypatch.setattr("vat_mapper.vatid.vies.urllib_transport", fake_transport)
    st.cache_resource.clear()
    yield
    st.cache_resource.clear()


def _open(view_key: str, lang: str = "en"):
    at = AppTest.from_file(APP, default_timeout=120).run()
    if lang == "pl":
        at.radio[0].set_value("PL").run()
    btn = [b for b in at.button if b.key == view_key]
    assert btn, [b.key for b in at.button]
    return btn[0].click().run()


def _click(at, key):
    return [b for b in at.button if b.key == key][0].click().run()


def _english_only(at, allow=("EXAMPLE COMPANY",)):
    bad = [s for s in collect(at) if polish_hits(s) and not any(a in s for a in allow)]
    assert not bad, bad[:10]


def test_dashboard_has_both_new_cards():
    at = AppTest.from_file(APP, default_timeout=120).run()
    keys = {b.key for b in at.button}
    assert {"open_vies", "open_cn"} <= keys


def test_vies_page_live_mocked_english():
    at = _open("open_vies")
    assert not at.exception and at.title[0].value.endswith("VAT ID check (VIES)")
    at = _click(at, "vi_run")
    assert not at.exception
    m = {x.label: x.value for x in at.metric}
    assert m["Checked"] == "6" and m["Valid in VIES"] == "3" and m["Check-digit errors"] == "1" and m["Format errors"] == "1"
    assert m["Not valid in VIES"] == "1"
    assert any(d.label == "Excel with evidence" for d in at.get("download_button"))
    _english_only(at)


def test_vies_page_offline_and_unreachable():
    at = _open("open_vies")
    at.text_area(key="vi_paste").set_value("DE811115368\nPL5260250995").run()
    at = _click(at, "vi_run")
    m = {x.label: x.value for x in at.metric}
    assert m["VIES not reachable"] == "1" and m["Valid in VIES"] == "1"
    assert any("offline result" in w.value for w in at.warning)
    at.toggle(key="vi_live").set_value(False).run()
    at = _click(at, "vi_run")
    assert {x.label: x.value for x in at.metric}["Valid in VIES"] == "0" and not at.exception


def test_vies_page_polish_and_language_switch():
    at = _click(_open("open_vies", "pl"), "vi_run")
    assert not at.exception and "Weryfikacja" in at.title[0].value
    assert "Aktywne w VIES" in {x.label for x in at.metric}
    radios = [r for r in at.radio if set(r.options) == {"EN", "PL"}]
    at = radios[0].set_value("EN").run()
    assert "Valid in VIES" in {x.label for x in at.metric}
    _english_only(at)


@pytest.mark.parametrize("src", ["intrastat", "sync"])
def test_vies_page_sources_from_extracts(src):
    at = _open("open_vies")
    at.radio(key="vi_src").set_value(src).run()
    assert not at.exception and at.info
    at = _click(at, "vi_run")
    assert int({x.label: x.value for x in at.metric}["Checked"]) > 3


def test_cn_page_lookup_and_bulk_english():
    at = _open("open_cn")
    assert not at.exception and any("Portable automatic data-processing" in m.value for m in at.markdown)
    at.text_input(key="cn_query").set_value("28419085").run()
    assert any("Expired" in e.value for e in at.error)
    at = _click(at, "cn_run")
    m = {x.label: x.value for x in at.metric}
    assert m["Codes checked"] == "8" and m["Valid"] == "4" and m["Not valid in the CN year"] == "4"
    _english_only(at)


def test_cn_page_polish_and_intrastat_source():
    at = _open("open_cn", "pl")
    assert "Kontrola kodów CN8" in at.title[0].value
    assert any("Przenośne maszyny" in m.value for m in at.markdown)
    at.radio(key="cn_src").set_value("intrastat").run()
    at = _click(at, "cn_run")
    assert not at.exception and "Sprawdzone kody" in {x.label for x in at.metric}


def test_intrastat_page_with_vies_check():
    at = AppTest.from_file(APP, default_timeout=180).run()
    at = _click(at, "open_intrastat")
    at.checkbox(key="is_vies_on").check().run()
    at = _click(at, "is_run_btn")
    assert not at.exception
    assert any(i.value.startswith("VIES:") for i in at.info)
