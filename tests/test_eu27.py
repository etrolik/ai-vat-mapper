"""EU-27 coverage: every country module is consistent, matches the official TEDB
snapshot, runs end to end in mock mode, and handles the 2025-2026 rate changes.

Run from the project root:   pytest -q
"""

from __future__ import annotations

import csv
import json
import sys
from datetime import date
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from vat_mapper.catalog import load_catalog
from vat_mapper.countries import GENERIC_SAMPLE, get_country, list_countries
from vat_mapper.io_utils import load_invoices, resolve_placeholders
from vat_mapper.models import LlmSuggestion
from vat_mapper.pipeline import map_invoices
from vat_mapper.rules import apply_rules
from vat_mapper.validate import STATUS_OK, validate_suggestion

EU27 = sorted([
    "AT", "BE", "BG", "CY", "CZ", "DE", "DK", "EE", "ES", "FI", "FR", "GR", "HR", "HU",
    "IE", "IT", "LT", "LU", "LV", "MT", "NL", "PL", "PT", "RO", "SE", "SI", "SK",
])
HAND_BUILT = {"PL", "DE", "IE"}
# Return boxes checked against the official national return form/guidance (v3.1, 2026-12-06).
VERIFIED_GENERATED = {
    "AT", "BE", "BG", "CY", "CZ", "DK", "EE", "ES", "FI", "FR", "GR", "HR",
    "HU", "IT", "LT", "LU", "LV", "NL", "PT", "RO", "SE", "SI", "SK",
}
DETAILED = HAND_BUILT | VERIFIED_GENERATED
INDICATIVE = set(EU27) - DETAILED  # MT – no current official box-level guidance
TREATMENTS = {
    "domestic", "domestic_zero", "wdt", "export", "art_28b_sale", "oss", "exempt", "wnt",
    "import_services_28b", "import_services_third", "import_goods", "domestic_reverse_charge", "no_vat",
}
REQUIRED = {
    "sale": {"domestic", "wdt", "export", "art_28b_sale", "oss", "exempt"},
    "purchase": {"domestic", "wnt", "import_services_28b", "import_services_third", "import_goods"},
}
SNAPSHOT = json.loads((PROJECT_ROOT / "countries" / "_sources" / "tedb_2026-12-06.json").read_text(encoding="utf-8"))
REGIONAL = "Special reduced rate for specific regions"


def _tedb(cc: str) -> tuple[float, set[float]]:
    """Standard rate and non-regional reduced/super-reduced/parking rates from TEDB."""
    rows = SNAPSHOT["countries"]["EL" if cc == "GR" else cc]
    standard = None
    reduced: set[float] = set()
    for row in rows:
        if row["type"] == "DEFAULT":
            if not any("Canary" in c for c in row["comments"]):
                standard = row["rate"]
        elif row["type"] in {"REDUCED_RATE", "SUPER_REDUCED_RATE", "PARKING_RATE"}:
            if [c for c in row["categories"] if not c.startswith(REGIONAL)]:
                reduced.add(row["rate"])
    return standard, reduced


def _results(cc: str):
    results, _, _ = map_invoices(PROJECT_ROOT / GENERIC_SAMPLE, country=cc, mode="mock", write=False)
    return {item.invoice.invoice_id: item for item in results}


# ---------------------------------------------------------------------------
# Structure
# ---------------------------------------------------------------------------

def test_all_27_member_states_have_a_module():
    assert list_countries() == EU27


@pytest.mark.parametrize("cc", EU27)
def test_country_config_schema(cc):
    country = get_country(cc)
    assert country.code == cc
    assert country.name_en and country.name_pl and country.currency
    assert country.standard_rate in country.valid_rates
    assert 0.0 in country.valid_rates, "0% is needed for exports / intra-EU supplies"
    source = country.rates_source
    assert source.get("url", "").startswith("https://")
    assert source.get("checked_on") == "2026-12-06"
    assert "before" in country.check_before_use.lower() or "verify" in country.check_before_use.lower()
    assert isinstance(country.return_boxes_verified, bool)
    assert country.return_boxes_verified == (cc in DETAILED)
    assert country.return_boxes_note
    for item in country.rates:
        for key in ("valid_from", "valid_to"):
            if item.get(key):
                date.fromisoformat(item[key])


def test_verified_and_indicative_sets():
    assert INDICATIVE == {"MT"}
    assert len(DETAILED) == 26


@pytest.mark.parametrize("cc", sorted(INDICATIVE))
def test_indicative_modules_are_honest_about_what_is_not_verified(cc):
    country = get_country(cc)
    assert country.coverage == "indicative"
    assert any("Return boxes" in item and "Reason:" in item for item in country.unverified)
    assert country.return_boxes_source.get("reason_not_verified")
    catalog = load_catalog(country.catalog_path)
    for item in catalog.values():
        assert item.return_boxes.startswith("[generic]") or item.return_boxes.startswith("OSS"), item.code


@pytest.mark.parametrize("cc", EU27)
def test_catalog_is_valid(cc):
    country = get_country(cc)
    catalog = load_catalog(country.catalog_path)
    with country.catalog_path.open(encoding="utf-8") as handle:
        raw_codes = [row["code"] for row in csv.DictReader(handle)]
    assert len(raw_codes) == len(set(raw_codes)), "duplicate tax codes"
    present = {"sale": set(), "purchase": set()}
    for item in catalog.values():
        assert item.side in present, item.code
        assert item.treatment in TREATMENTS, item.code
        assert item.rate in country.valid_rates, f"{item.code}: {item.rate} not in {country.valid_rates}"
        assert item.description_en and item.description_pl and item.return_boxes
        present[item.side].add(item.treatment)
    for side, needed in REQUIRED.items():
        assert needed <= present[side], f"{cc} {side} misses {needed - present[side]}"
    has_drc = "domestic_reverse_charge" in present["sale"] or "domestic_reverse_charge" in present["purchase"]
    assert has_drc == country.reverse_charge_enabled
    # Every current positive rate can be used on a domestic sale.
    domestic_sale_rates = {i.rate for i in catalog.values() if i.side == "sale" and i.treatment == "domestic"}
    for rate in country.rates_on("2026-12-06"):
        if rate > 0:
            assert rate in domestic_sale_rates, f"{cc}: no domestic sale code for {rate}%"


@pytest.mark.parametrize("cc", EU27)
def test_rate_rules_point_to_existing_rates_and_codes(cc):
    country = get_country(cc)
    catalog = load_catalog(country.catalog_path)
    domestic_sale_rates = {i.rate for i in catalog.values() if i.side == "sale" and i.treatment == "domestic"}
    for rule in country.rate_rules:
        assert rule.rate in country.valid_rates
        assert rule.rate in domestic_sale_rates or rule.rate == 0
        assert rule.keywords
        if rule.valid_from and rule.valid_to:
            assert date.fromisoformat(rule.valid_from) <= date.fromisoformat(rule.valid_to)


@pytest.mark.parametrize("cc", EU27)
def test_rates_match_the_official_tedb_snapshot(cc):
    """Standard rate of every module (incl. the hand-built PL/DE/IE) equals TEDB on 2026-12-06."""
    standard, reduced = _tedb(cc)
    country = get_country(cc)
    assert country.standard_rate == standard
    if cc not in HAND_BUILT:
        current = {r for r in country.rates_on("2026-12-06") if r not in (0.0, country.standard_rate)}
        assert current == reduced


# ---------------------------------------------------------------------------
# End to end with the generic sample
# ---------------------------------------------------------------------------

def test_generic_sample_is_labelled_example_data():
    lines = load_invoices(PROJECT_ROOT / GENERIC_SAMPLE)
    assert lines and all(line.is_example_data == "YES" for line in lines)


def test_placeholders_are_resolved():
    lines = resolve_placeholders(load_invoices(PROJECT_ROOT / GENERIC_SAMPLE), "GR", "EUR")
    wdt = next(line for line in lines if line.invoice_id == "GEN-1006")
    assert wdt.supplier_country == "GR" and wdt.ship_to_country == "DE"
    first = next(line for line in lines if line.invoice_id == "GEN-1001")
    assert first.counterparty_vat_id.startswith("EL") and first.currency == "EUR"
    lines_de = resolve_placeholders(load_invoices(PROJECT_ROOT / GENERIC_SAMPLE), "DE", "EUR")
    assert next(line for line in lines_de if line.invoice_id == "GEN-1006").ship_to_country == "FR"


@pytest.mark.parametrize("cc", EU27)
def test_generic_sample_runs_in_mock_mode_for_every_country(cc):
    country = get_country(cc)
    catalog = load_catalog(country.catalog_path)
    results = _results(cc)
    assert len(results) == 24
    for item in results.values():
        assert item.final_code in catalog, f"{cc} {item.invoice.invoice_id}: {item.final_code}"
        assert item.suggestion.mode == "MOCK"
    assert results["GEN-1006"].rule.treatment == "wdt" and results["GEN-1006"].status == STATUS_OK
    assert results["GEN-1007"].rule.treatment == "export"
    assert results["GEN-1008"].rule.treatment == "art_28b_sale" and results["GEN-1008"].status == STATUS_OK
    assert results["GEN-1009"].rule.treatment == "oss" and results["GEN-1009"].status != STATUS_OK
    assert results["GEN-1015"].status != STATUS_OK  # vague description
    assert results["GEN-2002"].rule.treatment == "wnt"
    assert results["GEN-2003"].rule.treatment == "import_services_28b"
    assert results["GEN-2004"].rule.treatment == "import_services_third"
    assert results["GEN-2005"].status != STATUS_OK  # import of goods is always reviewed
    assert results["GEN-1011"].status != STATUS_OK  # construction: domestic RC or review


# ---------------------------------------------------------------------------
# 2025-2026 rate changes (TEDB + national tax authority)
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    "cc, invoice_id, expected_rate",
    [
        ("EE", "GEN-1016", 22.0),   # standard 22% until 30.6.2025 (EMTA)
        ("EE", "GEN-1001", 24.0),   # 24% from 1.7.2025
        ("RO", "GEN-1016", 19.0),   # 19% until 31.7.2025 (ANAF, Law 141/2025)
        ("RO", "GEN-1001", 21.0),
        ("FI", "GEN-1017", 14.0),   # food 14% until 31.12.2025 (vero.fi)
        ("FI", "GEN-1005", 13.5),   # 13.5% from 1.1.2026
        ("SE", "GEN-1017", 12.0),   # food 12% until 31.3.2026
        ("SE", "GEN-1005", 6.0),    # 6% from 1.4.2026 (temporary, Skatteverket)
        ("LT", "GEN-1003", 12.0),   # accommodation 12% from 1.1.2026 (VMI)
        ("BE", "GEN-1003", 12.0),   # accommodation 12% from 1.3.2026
    ],
)
def test_date_dependent_rates(cc, invoice_id, expected_rate):
    assert _results(cc)[invoice_id].final_rate == expected_rate


def test_standard_rate_history():
    assert get_country("EE").standard_rate_on("2025-06-30") == 22.0
    assert get_country("EE").standard_rate_on("2025-07-01") == 24.0
    assert get_country("RO").standard_rate_on("2025-07-31") == 19.0
    assert get_country("PL").standard_rate_on("2020-01-01") == 23.0  # no history -> current


def test_belgian_accommodation_before_march_2026_is_6_percent():
    from vat_mapper.llm import MockLlmClient
    from tests.test_countries import _line

    country = get_country("BE")
    catalog = load_catalog(country.catalog_path)
    line = _line(supplier_country="BE", customer_country="BE", ship_from_country="", ship_to_country="",
                 b2b_b2c="B2C", description="Hotel accommodation – 2 nights", document_date="2026-02-15",
                 counterparty_vat_id="")
    rule = apply_rules(line, catalog, country)
    suggestion = MockLlmClient().suggest(line, rule, catalog, country)
    assert suggestion.rate == 6.0


def test_austrian_4_9_rate_only_from_july_2026_and_flagged_before():
    country = get_country("AT")
    catalog = load_catalog(country.catalog_path)
    assert catalog["AT-S4_9"].valid_from == "2026-07-01"
    assert 4.9 not in country.rates_on("2026-06-30") and 4.9 in country.rates_on("2026-07-01")
    from tests.test_countries import _line

    line = _line(supplier_country="AT", customer_country="AT", ship_from_country="AT", ship_to_country="AT",
                 goods_or_services="goods", description="Rice and pasta for retail", document_date="2026-05-10")
    rule = apply_rules(line, catalog, country)
    wrong = LlmSuggestion(tax_code="AT-S4_9", rate=4.9, confidence=0.95, justification="test", mode="MOCK")
    mapped = validate_suggestion(line, rule, wrong, catalog, country=country)
    assert mapped.status != STATUS_OK
    assert any("obowiązuje w okresie" in flag for flag in mapped.flags)


def test_split_categories_are_sent_to_review():
    """Austria: TEDB lists foodstuffs at 4.9/10/13% - the tool must not guess."""
    item = _results("AT")["GEN-1005"]
    assert item.status != STATUS_OK
    assert any("several rates" in flag for flag in item.flags)


# ---------------------------------------------------------------------------
# Verified return boxes (v3.1)
# ---------------------------------------------------------------------------

sys.path.insert(0, str(PROJECT_ROOT / "tools"))
from return_forms import FORMS, UNVERIFIABLE, verified_box  # noqa: E402


def test_return_forms_cover_exactly_the_verified_generated_countries():
    assert set(FORMS) == VERIFIED_GENERATED
    assert set(UNVERIFIABLE) == INDICATIVE


@pytest.mark.parametrize("cc", sorted(DETAILED))
def test_verified_modules_name_their_official_source(cc):
    country = get_country(cc)
    assert country.return_boxes_verified is True
    assert country.coverage == "detailed"
    source = country.return_boxes_source
    assert source.get("url", "").startswith("https://"), source
    assert "2026-12-06" in country.return_boxes_note
    if cc in VERIFIED_GENERATED:
        assert source["form"] and source["version"]
        assert source["checked_on"] == "2026-12-06"
        assert "generic" not in country.return_name.lower()
        assert "generic" not in country.check_before_use.lower()
        assert not any("generic mapping" in item for item in country.unverified)


@pytest.mark.parametrize("cc", sorted(VERIFIED_GENERATED))
def test_verified_modules_map_every_code_to_a_box_from_the_official_form(cc):
    """Every catalog code carries exactly the box text recorded from the official form."""
    country = get_country(cc)
    with country.catalog_path.open(encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    assert rows
    for row in rows:
        boxes = row["return_boxes"]
        assert boxes and "[generic]" not in boxes, row["code"]
        historical = bool(row["valid_to"])
        expected = verified_box(cc, row["side"], row["treatment"], float(row["rate"]), historical=historical)
        assert boxes == expected, row["code"]
        if historical:
            assert boxes.startswith("[historical"), row["code"]


@pytest.mark.parametrize("cc", sorted(VERIFIED_GENERATED))
def test_per_rate_boxes_match_current_rates(cc):
    """Per-rate box tables list exactly the current positive rates – no stale or invented rate lines."""
    country = get_country(cc)
    current = {r for r in country.rates_on("2026-12-06") if r > 0}
    future = {float(e["rate"]) for e in country.rates if e.get("valid_from", "") > "2026-12-06"}
    for key in ("S", "P", "ACQ"):
        table = FORMS[cc][key]
        if isinstance(table, dict):
            assert {float(r) for r in table} == current | future, f"{cc} {key}"


@pytest.mark.parametrize("cc", sorted(VERIFIED_GENERATED))
def test_domestic_zero_code_only_where_the_form_has_a_zero_line(cc):
    catalog = load_catalog(get_country(cc).catalog_path)
    has_s0 = any(item.treatment == "domestic_zero" for item in catalog.values())
    assert has_s0 == (FORMS[cc]["S0"] is not None)
