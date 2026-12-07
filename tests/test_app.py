"""Smoke test of the Streamlit demo, using Streamlit's built-in AppTest (no browser needed)."""

from __future__ import annotations

from pathlib import Path

import pytest

pytest.importorskip("streamlit")
from streamlit.testing.v1 import AppTest  # noqa: E402

APP = str(Path(__file__).resolve().parent.parent / "app.py")


@pytest.mark.parametrize("country, lines", [("PL", "21"), ("DE", "22"), ("IE", "25")])
def test_app_runs_mock_mode_for_each_country(country, lines):
    at = AppTest.from_file(APP, default_timeout=60).run()
    assert not at.exception
    at.selectbox[0].select(country).run()
    [b for b in at.button if "Map tax codes" in b.label][0].click().run()
    assert not at.exception and not at.error
    metrics = {m.label: m.value for m in at.metric}
    assert metrics["Country"] == country and metrics["Lines"] == lines


def test_app_shows_disclaimer():
    at = AppTest.from_file(APP, default_timeout=60).run()
    assert any("not tax advice" in w.value.lower() for w in at.warning)


@pytest.mark.parametrize("country, boxes", [("SE", "verified"), ("GR", "verified"), ("PL", "verified"), ("MT", "indicative")])
def test_app_generic_sample_and_return_box_badge(country, boxes):
    at = AppTest.from_file(APP, default_timeout=60).run()
    at.selectbox[0].select(country).run()
    source = [r for r in at.radio if r.label == "Data source"][0]
    generic = [o for o in source.options if "generic EU sample" in o][0]
    source.set_value(generic).run()
    [b for b in at.button if "Map tax codes" in b.label][0].click().run()
    assert not at.exception and not at.error
    metrics = {m.label: m.value for m in at.metric}
    assert metrics["Country"] == country and metrics["Lines"] == "24"
    assert metrics["Return boxes"] == boxes


def test_app_lists_all_27_countries():
    at = AppTest.from_file(APP, default_timeout=60).run()
    assert len(at.selectbox[0].options) == 27
    assert at.selectbox[0].value == "PL"
