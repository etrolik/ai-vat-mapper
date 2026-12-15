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


# ---------------------------------------------------------------------------
# Tax Engine Regression Testing page (v3.4)
# ---------------------------------------------------------------------------
def _open_regression(at):
    matches = [b for b in at.button if b.label == "Open regression testing"]
    assert matches, [b.label for b in at.button]
    return matches[0].click().run()


def _click(at, label: str):
    matches = [b for b in at.button if b.label == label]
    assert matches, [b.label for b in at.button]
    return matches[0].click().run()


def test_dashboard_links_to_regression_testing():
    at = _open_app()
    at = _open_regression(at)
    assert not at.exception
    assert any("Tax Engine Regression Testing" in t.value for t in at.title)
    metrics = {m.label: m.value for m in at.metric}
    assert metrics["Countries"] == "27"
    assert int(metrics["Scenarios"]) > 400
    assert any("Rules snapshot: 2026-12-06" in i.value for i in at.info)
    # Nothing to compare yet.
    run = [b for b in at.button if b.label == "Run regression test"][0]
    assert run.disabled


def test_regression_sample_run_all_eu27():
    at = _open_regression(_open_app())
    at = _click(at, "Use sample engine results (with deliberate errors)")
    at = _click(at, "Run regression test")
    assert not at.exception
    metrics = {m.label: m.value for m in at.metric}
    assert float(metrics["Pass rate"].rstrip("%")) < 100
    assert int(metrics["Failed"]) > 0
    assert int(metrics["Passed"]) + int(metrics["Failed"]) + int(metrics["Not run"]) == int(metrics["Scenarios"])


def test_regression_single_country_and_back():
    at = _open_regression(_open_app())
    at.selectbox(key="rt_scope").select("PL").run()
    metrics = {m.label: m.value for m in at.metric}
    assert metrics["Countries"] == "1"
    at = _click(at, "Use sample engine results (with deliberate errors)")
    at = _click(at, "Run regression test")
    assert not at.exception
    at = _click(at, "← Back to dashboard")
    assert not at.exception
    assert {m.label: m.value for m in at.metric}["Countries"] == "27"


# ---------------------------------------------------------------------------
# Source / target system presets and smart auto-mapping (v3.5)
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("preset", ["sap_ecc", "sap_s4", "oracle_11i", "oracle_r12", "other"])
def test_mapper_with_system_preset_sample(preset):
    at = _open_country(_open_app(), "DE")
    at.selectbox(key="map_preset").select(preset).run()
    assert not at.exception
    # the system's sample loads automatically and passes the field check
    assert any("loaded automatically" in s.value for s in at.success)
    assert any("ready for analysis" in s.value for s in at.success)
    at = _map_codes(at)
    assert not at.exception and not at.error
    metrics = {m.label: m.value for m in at.metric}
    assert metrics["Lines"] == "24"
    assert at.session_state["run"]["preset"] == preset


def test_regression_with_oracle_preset_sample():
    at = _open_regression(_open_app())
    at.selectbox(key="rt_preset").select("oracle_r12").run()
    assert not at.exception
    run = [b for b in at.button if b.label == "Run regression test"][0]
    assert not run.disabled  # Oracle sample results loaded automatically
    at = _click(at, "Run regression test")
    assert not at.exception and not at.error
    metrics = {m.label: m.value for m in at.metric}
    assert int(metrics["Failed"]) > 0
    assert at.session_state["rt_result"]["preset"] == "oracle_r12"


def test_privacy_note_and_system_selector_in_polish():
    at = _open_country(_open_app(), "PL")
    radios = [r for r in at.radio if set(r.options) == {"EN", "PL"}]
    at = radios[0].set_value("PL").run()
    assert not at.exception
    assert any("nie są zapisywane" in c.value for c in at.caption)
    assert len(at.selectbox(key="map_preset").options) == 6
