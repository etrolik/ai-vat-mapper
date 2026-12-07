"""Tests for the multi-country architecture (EU core + country modules).

Run from the project root:   pytest -q
"""

from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from vat_mapper import countries as countries_module
from vat_mapper.catalog import load_catalog
from vat_mapper.countries import RateRule, get_country, list_countries
from vat_mapper.llm import MockLlmClient, _build_user_prompt, build_system_prompt
from vat_mapper.models import InvoiceLine, LlmSuggestion
from vat_mapper.pipeline import map_invoices
from vat_mapper.rules import apply_rules
from vat_mapper.validate import STATUS_OK, STATUS_REVIEW, validate_suggestion

# The hand-built, "detailed" modules (verified return boxes, bespoke samples).
ALL = ["DE", "IE", "PL"]
# All 27 EU Member States (Greece uses the folder GR; TEDB and VAT numbers use EL).
EU27 = sorted([
    "AT", "BE", "BG", "CY", "CZ", "DE", "DK", "EE", "ES", "FI", "FR", "GR", "HR", "HU",
    "IE", "IT", "LT", "LU", "LV", "MT", "NL", "PL", "PT", "RO", "SE", "SI", "SK",
])


def _run(country: str):
    results, path, client = map_invoices(country=country, mode="mock", write=False)
    return {item.invoice.invoice_id: item for item in results}


def _line(**overrides) -> InvoiceLine:
    data = dict(
        invoice_id="T-1", line_no=1, transaction_type="sale", document_date="2026-11-01",
        supplier_country="DE", customer_country="DE", ship_from_country="DE", ship_to_country="DE",
        b2b_b2c="B2B", goods_or_services="services", description="Beratung für einen Kunden",
        net_amount=1000.0, currency="EUR", counterparty_vat_id="DE000000001", is_example_data="YES",
    )
    data.update(overrides)
    return InvoiceLine(**data)


# ---------------------------------------------------------------------------
# Country modules: structure and data integrity
# ---------------------------------------------------------------------------

def test_country_modules_are_discovered():
    assert list_countries() == EU27


def test_unknown_country_gives_clear_error():
    with pytest.raises(ValueError, match="Unknown country"):
        get_country("XX")


@pytest.mark.parametrize("cc", ALL)
def test_catalog_is_consistent_with_country_config(cc):
    country = get_country(cc)
    catalog = load_catalog(country.catalog_path)
    assert catalog, "catalog must not be empty"
    # Every rate used in the catalog must be a rate the country config declares.
    assert {item.rate for item in catalog.values()} <= set(country.valid_rates)
    # The standard rate must be declared and used.
    assert country.standard_rate in country.valid_rates
    # The core needs these treatments on both sides to work.
    sides = {(item.side, item.treatment) for item in catalog.values()}
    for needed in [("sale", "domestic"), ("purchase", "domestic"), ("sale", "wdt"), ("sale", "export"),
                   ("sale", "art_28b_sale"), ("purchase", "wnt"), ("purchase", "import_services_28b"),
                   ("purchase", "import_services_third"), ("sale", "exempt"), ("sale", "oss")]:
        assert needed in sides, f"{cc} catalog lacks {needed}"


@pytest.mark.parametrize("cc", ALL)
def test_every_country_documents_source_and_check_before_use(cc):
    country = get_country(cc)
    assert country.rates_source.get("url", "").startswith("https://")
    assert country.rates_source.get("checked_on")
    assert "check" in country.check_before_use.lower() or "verify" in country.check_before_use.lower()


def test_verified_rates_of_germany_and_ireland():
    # Source: gesetze-im-internet.de (§ 12 UStG) and revenue.ie (current VAT rates), checked 2026-12-06.
    assert sorted(get_country("DE").valid_rates) == [0, 7, 19]
    assert sorted(get_country("IE").valid_rates) == [0, 4.8, 9, 13.5, 23]
    assert get_country("DE").standard_rate == 19
    assert get_country("IE").standard_rate == 23


def test_return_boxes_in_catalogs_look_right():
    de = load_catalog(get_country("DE").catalog_path)
    ie = load_catalog(get_country("IE").catalog_path)
    assert "KZ 41" in de["UAIGL"].return_boxes and "KZ 81" in de["UA19"].return_boxes
    assert "E1" in ie["IEE1"].return_boxes and "ES1" in ie["IEES1"].return_boxes
    assert "ES2" in ie["IERCEU"].return_boxes and "T1" in ie["IEPRCT"].return_boxes


def test_rate_rule_date_window():
    rule = RateRule(rate=9, keywords=["restaurant"], valid_from="2026-07-01")
    assert rule.applies_on("2026-07-01") and rule.applies_on("2026-12-31")
    assert not rule.applies_on("2026-06-30")
    old = RateRule(rate=13.5, keywords=["restaurant"], valid_to="2026-06-30")
    assert old.applies_on("2026-06-30") and not old.applies_on("2026-07-01")


def test_adding_a_country_needs_only_a_folder(tmp_path, monkeypatch):
    """Copy DE as a fake country 'ZZ': the core runs without any code change."""
    fake_root = tmp_path / "countries"
    shutil.copytree(PROJECT_ROOT / "countries" / "DE", fake_root / "ZZ")
    config_path = fake_root / "ZZ" / "country.json"
    config = json.loads(config_path.read_text(encoding="utf-8"))
    config["code"] = "ZZ"
    config["name_en"] = "Testland"
    config_path.write_text(json.dumps(config), encoding="utf-8")
    monkeypatch.setattr(countries_module, "COUNTRIES_DIR", fake_root)

    assert countries_module.list_countries() == ["ZZ"]
    results, _, _ = map_invoices(
        invoices_path=PROJECT_ROOT / "data" / "sample_invoices_de.csv",
        country="ZZ", mode="mock", write=False,
    )
    # Home country is now ZZ, so the German 'domestic' lines are no longer domestic for this entity.
    assert len(results) == 22
    assert all(item.rule.treatment != "domestic" or item.invoice.supplier_country != "DE" for item in results)


# ---------------------------------------------------------------------------
# Poland keeps working exactly as before (regression)
# ---------------------------------------------------------------------------

def test_poland_results_unchanged_from_version_1():
    expected = {
        "INV-1001": ("AO23", "OK"), "INV-1002": ("AO05", "OK"), "INV-1003": ("AO08", "OK"),
        "INV-1004": ("AWDT", "OK"), "INV-1005": ("AWDT", "OK"), "INV-1006": ("AEXP", "OK"),
        "INV-1007": ("A28B", "OK"), "INV-1008": ("AO23", "OK"), "INV-1009": ("AEX", STATUS_REVIEW),
        "INV-1010": ("AOSS", STATUS_REVIEW), "INV-1011": ("AO05", "OK"), "INV-1012": ("AO08", "OK"),
        "INV-2001": ("EWNT", "OK"), "INV-2002": ("E28B", "OK"), "INV-2003": ("AI23", "OK"),
        "INV-2004": ("EIMP", "OK"), "INV-2005": ("EWNT", "OK"), "INV-2006": ("AI23", "OK"),
        "INV-3001": ("AWDT", STATUS_REVIEW), "INV-3002": ("A28B", STATUS_REVIEW),
        "INV-3003": ("AO23", STATUS_REVIEW),
    }
    by_id = _run("PL")
    assert {k: (v.final_code, v.status) for k, v in by_id.items()} == expected


# ---------------------------------------------------------------------------
# Germany
# ---------------------------------------------------------------------------

def test_germany_mock_results():
    r = _run("DE")
    assert (r["DE-1001"].final_code, r["DE-1001"].status) == ("UA19", STATUS_OK)
    assert r["DE-1002"].final_code == "UA07"            # Fachbücher 7%
    assert r["DE-1004"].final_code == "UA07"            # restaurant/catering food 7% from 1 Jan 2026
    assert r["DE-1005"].final_code == "UAIGL"           # ig. Lieferung, Kz 41
    assert r["DE-1007"].final_code == "UAEXP"           # Switzerland = export
    assert r["DE-1008"].final_code == "UA21"            # B2B service to NL, Kz 21
    assert r["DE-2002"].final_code == "VSIGE19"         # ig. Erwerb 19%
    assert r["DE-2003"].final_code == "VSIGE07"         # ig. Erwerb food 7%
    assert r["DE-2004"].final_code == "VS13BEU"         # § 13b Abs. 1
    assert r["DE-2005"].final_code == "VS13BNE"


def test_germany_domestic_reverse_charge_construction_is_flagged():
    item = _run("DE")["DE-1012"]
    assert item.rule.treatment == "domestic_reverse_charge"
    assert item.final_code == "UA13B"
    assert item.status == STATUS_REVIEW
    assert any("13b" in flag for flag in item.flags)


def test_germany_drinks_rule_flags_buffet_with_drinks():
    item = _run("DE")["DE-1013"]
    assert item.status == STATUS_REVIEW
    assert any("Getränke" in flag for flag in item.flags)


def test_germany_catering_before_2026_is_standard_rate():
    country = get_country("DE")
    catalog = load_catalog(country.catalog_path)
    line = _line(description="Catering Betriebsfeier – nur Speisen", document_date="2025-06-01")
    rule = apply_rules(line, catalog, country)
    suggestion = MockLlmClient().suggest(line, rule, catalog, country)
    assert suggestion.tax_code == "UA19"   # 19% before the 1 Jan 2026 change


def test_germany_exempt_credit_brokerage_is_flagged():
    item = _run("DE")["DE-1010"]
    assert item.final_code == "UAFREI" and item.status == STATUS_REVIEW


# ---------------------------------------------------------------------------
# Ireland
# ---------------------------------------------------------------------------

def test_ireland_mock_results():
    r = _run("IE")
    assert (r["IE-1001"].final_code, r["IE-1001"].status) == ("IES23", STATUS_OK)
    assert r["IE-1002"].final_code == "IES00"           # children's clothing 0%
    assert r["IE-1003"].final_code == "IES00"           # bread and milk 0%
    assert r["IE-1010"].final_code == "IES48"           # livestock 4.8%
    assert r["IE-1011"].final_code == "IEE1"            # E1
    assert r["IE-1013"].final_code == "IEEXP"           # GB = export
    assert r["IE-1014"].final_code == "IEES1"           # ES1
    assert r["IE-2002"].final_code == "IEACQ23"
    assert r["IE-2003"].final_code == "IERCEU"          # ES2 + T1/T2
    assert r["IE-2004"].final_code == "IERCNE"          # non-EU services, no ES2


def test_ireland_restaurant_rate_depends_on_date():
    r = _run("IE")
    assert r["IE-1005"].final_code == "IES09"    # Nov 2026 -> 9% (since 1 July 2026)
    assert r["IE-1006"].final_code == "IES135"   # May 2026 -> 13.5%


def test_ireland_rct_construction_reverse_charge_both_sides_flagged():
    r = _run("IE")
    assert r["IE-1015"].final_code == "IESRCT" and r["IE-1015"].status == STATUS_REVIEW
    assert r["IE-2005"].final_code == "IEPRCT" and r["IE-2005"].status == STATUS_REVIEW
    assert r["IE-2005"].final_rate == 13.5


# ---------------------------------------------------------------------------
# Poland has no domestic reverse charge module -> same words are NOT treated as RC
# ---------------------------------------------------------------------------

def test_country_switch_changes_treatment_of_construction_services():
    de_line = _line(description="Bauleistungen: Trockenbauarbeiten als Subunternehmer")
    de = get_country("DE")
    pl = get_country("PL")
    assert apply_rules(de_line, load_catalog(de.catalog_path), de).treatment == "domestic_reverse_charge"
    pl_line = _line(supplier_country="PL", customer_country="PL", ship_from_country="PL", ship_to_country="PL",
                    description="Bauleistungen: Trockenbauarbeiten als Subunternehmer")
    assert apply_rules(pl_line, load_catalog(pl.catalog_path), pl).treatment == "domestic"


# ---------------------------------------------------------------------------
# LLM layer gets the country context; validation uses the country's catalog
# ---------------------------------------------------------------------------

def test_prompts_carry_country_context():
    country = get_country("DE")
    catalog = load_catalog(country.catalog_path)
    line = _line()
    rule = apply_rules(line, catalog, country)
    system = build_system_prompt(country, catalog)
    user = _build_user_prompt(line, rule, catalog, country)
    assert "Germany" in system and "DE" in system
    payload = json.loads(user[user.index("{"):])
    ctx = payload["country_context"]
    assert ctx["country_code"] == "DE" and ctx["standard_rate"] == 19
    assert {item["rate"] for item in ctx["valid_rates"]} == {19, 7, 0}
    assert all(row["code"] in catalog for row in payload["tax_code_catalog"])


def test_validation_rejects_a_polish_code_in_the_german_catalog():
    country = get_country("DE")
    catalog = load_catalog(country.catalog_path)
    line = _line(description="Laptops Dell Latitude – IT-Hardware", goods_or_services="goods")
    rule = apply_rules(line, catalog, country)
    bad = LlmSuggestion(tax_code="AO23", rate=23, confidence=0.99, justification="PL code", mode="MOCK")
    mapped = validate_suggestion(line, rule, bad, catalog, country=country)
    assert mapped.status == STATUS_REVIEW
    assert any("nie istnieje w katalogu" in flag for flag in mapped.flags)


def test_excel_report_names_the_country(tmp_path):
    from openpyxl import load_workbook

    out = tmp_path / "ie.xlsx"
    map_invoices(country="IE", mode="mock", output_path=out)
    wb = load_workbook(out)
    summary = {row[0].value: row[1].value for row in wb["Summary"].iter_rows(min_row=4, max_row=10)}
    assert "Ireland" in summary["Country module"]
    header = [c.value for c in wb["Mapped lines"][1]]
    assert "return_boxes" in header
