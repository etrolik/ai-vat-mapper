"""AppTest: VAT ID check on the mapper results and on the VAT register of the sync (v3.11.0), VIES mocked."""

from __future__ import annotations

from pathlib import Path

import pytest

pytest.importorskip("streamlit")
import streamlit as st  # noqa: E402
from streamlit.testing.v1 import AppTest  # noqa: E402

from tests.i18n_scan import polish_hits  # noqa: E402
from tests.test_app_v310 import fake_transport  # noqa: E402

APP = str(Path(__file__).resolve().parent.parent / "app.py")


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    monkeypatch.setattr("vat_mapper.vatid.vies.urllib_transport", fake_transport)
    st.cache_resource.clear()
    yield
    st.cache_resource.clear()


def _mapper(lang="en"):
    at = AppTest.from_file(APP, default_timeout=120).run()
    if lang == "pl":
        at.radio[0].set_value("PL").run()
    [b for b in at.button if b.label.endswith(" PL")][0].click().run()
    [b for b in at.button if b.label in {"Use sample data", "Użyj danych przykładowych"}][0].click().run()
    return [b for b in at.button if "Map tax codes" in b.label or "Mapuj kody VAT" in b.label][0].click().run()


@pytest.mark.parametrize("lang", ["en", "pl"])
def test_mapper_shows_vat_id_check(lang):
    at = _mapper(lang)
    assert not at.exception, [e.value for e in at.exception]
    labels = [e.label for e in at.expander]
    want = "VAT ID check on the mapped lines" if lang == "en" else "Kontrola numerów VAT na zmapowanych liniach"
    assert want in labels, labels
    assert any(c.key == "map_vies_on" for c in at.checkbox)
    if lang == "en":  # the PL sample invoices have Polish descriptions (data); check only the new UI texts
        exp = [e for e in at.expander if e.label == want][0]
        bad = [m.value for m in exp.caption if polish_hits(m.value)] + [m.value for m in exp.markdown if polish_hits(m.value)]
        assert not bad, bad[:10]


def test_mapper_live_vies_checkbox():
    at = _mapper("en")
    [c for c in at.checkbox if c.key == "map_vies_on"][0].check().run()
    assert not at.exception, [e.value for e in at.exception]
    assert any("Live VIES check included." in c.value for c in at.caption)


@pytest.mark.parametrize("lang", ["en", "pl"])
def test_sync_shows_vat_id_check(lang):
    at = AppTest.from_file(APP, default_timeout=120).run()
    if lang == "pl":
        at.radio[0].set_value("PL").run()
    at = [b for b in at.button if b.key == "open_sync"][0].click().run()
    assert not at.exception, [e.value for e in at.exception]
    labels = [e.label for e in at.expander]
    want = "VAT ID check on the VAT register (STCEG)" if lang == "en" else "Kontrola numerów VAT w rejestrze VAT (STCEG)"
    assert want in labels, labels
    [c for c in at.checkbox if c.key == "sy_vid_vies"][0].check().run()
    assert not at.exception, [e.value for e in at.exception]
