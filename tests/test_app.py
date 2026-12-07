"""Smoke test of the Streamlit demo, using Streamlit's built-in AppTest (no browser needed)."""

from __future__ import annotations

from pathlib import Path

import pytest

pytest.importorskip("streamlit")
from streamlit.testing.v1 import AppTest  # noqa: E402

APP = str(Path(__file__).resolve().parent.parent / "app.py")


def _open_app():
    return AppTest.from_file(APP, default_timeout=60).run()


def _open_country(at, country: str):
    """Dashboard → country view via the country card button (label: 'Open PL')."""
    matches = [b for b in at.button if b.label.endswith(f" {country}") or b.label == f"Open {country}"]
    assert matches, f"No card button for {country}; labels={ [b.label for b in at.button] }"
    return matches[0].click().run()


def _use_sample(at, generic: bool = False):
    labels = [b.label for b in at.button]
    if generic:
        matches = [b for b in at.button if "generic EU sample" in b.label or "ogólnego przykładu UE" in b.label]
        assert matches, labels
        return matches[0].click().run()
    matches = [b for b in at.button if b.label in {"Use sample data", "Użyj danych przykładowych"}]
    assert matches, labels
    return matches[0].click().run()


def _map_codes(at):
    matches = [b for b in at.button if "Map tax codes" in b.label or "Mapuj kody VAT" in b.label]
    assert matches, [b.label for b in at.button]
    return matches[0].click().run()


def test_dashboard_is_the_landing_page():
    at = _open_app()
    assert not at.exception
    assert any("not tax advice" in w.value.lower() for w in at.warning)
    metrics = {m.label: m.value for m in at.metric}
    assert metrics["Countries"] == "27"
    assert metrics["Verified return forms"] == "26"
    assert int(metrics["Rate-change dates (2025–2026)"]) >= 1
    # Country jump list is on the dashboard; mapping has not started yet.
    assert len(at.selectbox[0].options) == 27
    assert not any("Map tax codes" in b.label or "Mapuj kody VAT" in b.label for b in at.button)


def test_app_shows_disclaimer():
    at = _open_app()
    assert any("not tax advice" in w.value.lower() for w in at.warning)


def test_app_lists_all_27_countries():
    at = _open_app()
    assert len(at.selectbox[0].options) == 27
    # Cards for every member state, plus the jump-list Open button.
    card_labels = [b.label for b in at.button if b.label.startswith("Open ")]
    assert len(card_labels) >= 27


@pytest.mark.parametrize("country, lines", [("PL", "21"), ("DE", "22"), ("IE", "25")])
def test_app_runs_mock_mode_for_each_country(country, lines):
    at = _open_app()
    at = _open_country(at, country)
    assert not at.exception
    at = _use_sample(at)
    at = _map_codes(at)
    assert not at.exception and not at.error
    metrics = {m.label: m.value for m in at.metric}
    assert metrics["Lines"] == lines
    assert "Accepted (OK)" in metrics
    assert "For review" in metrics
    assert "Total net" in metrics


@pytest.mark.parametrize("country, boxes", [("SE", "verified"), ("GR", "verified"), ("PL", "verified"), ("MT", "indicative")])
def test_app_generic_sample_and_return_box_badge(country, boxes):
    at = _open_app()
    at = _open_country(at, country)
    # SE/GR/MT have no bespoke sample, so "Use sample data" is already the generic file.
    at = _use_sample(at, generic=(country == "PL"))
    at = _map_codes(at)
    assert not at.exception and not at.error
    metrics = {m.label: m.value for m in at.metric}
    assert metrics["Lines"] == "24"
    frame = at.session_state["run"]["frame"]
    assert str(frame["return_boxes_status"].iloc[0]).startswith(boxes)


def test_back_to_dashboard():
    at = _open_app()
    at = _open_country(at, "FR")
    back = [b for b in at.button if "Back to dashboard" in b.label or "Powrót do pulpitu" in b.label]
    assert back
    at = back[0].click().run()
    assert not at.exception
    metrics = {m.label: m.value for m in at.metric}
    assert metrics["Countries"] == "27"


def test_language_toggle_to_polish():
    at = _open_app()
    radios = [r for r in at.radio if set(r.options) == {"EN", "PL"}]
    assert radios
    at = radios[0].set_value("PL").run()
    assert not at.exception
    metrics = {m.label: m.value for m in at.metric}
    assert "Kraje" in metrics
    assert metrics["Kraje"] == "27"
