"""A small but meaningful test suite for the VAT mapper.

Run from the project root:

    pytest -q
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from vat_mapper.catalog import load_catalog
from vat_mapper.io_utils import load_invoices
from vat_mapper.llm import MockLlmClient, _parse_suggestion
from vat_mapper.models import InvoiceLine, LlmSuggestion, RuleResult
from vat_mapper.pipeline import map_invoices
from vat_mapper.rules import apply_rules, is_eu, is_third_country
from vat_mapper.validate import STATUS_OK, STATUS_REVIEW, validate_suggestion


@pytest.fixture(scope="module")
def catalog():
    return load_catalog()


def _line(**overrides) -> InvoiceLine:
    data = dict(
        invoice_id="T-1",
        line_no=1,
        transaction_type="sale",
        document_date="2026-11-01",
        supplier_country="PL",
        customer_country="PL",
        ship_from_country="PL",
        ship_to_country="PL",
        b2b_b2c="B2B",
        goods_or_services="goods",
        description="Laptopy Dell",
        net_amount=1000.0,
        currency="PLN",
        counterparty_vat_id="PL5260001246",
        is_example_data="YES",
    )
    data.update(overrides)
    return InvoiceLine(**data)


# ---------------------------------------------------------------------------
# Rules
# ---------------------------------------------------------------------------

def test_wdt_pl_to_de_b2b_goods_with_vat_id(catalog):
    line = _line(
        customer_country="DE",
        ship_to_country="DE",
        description="Części samochodowe wysłane do Niemiec",
        counterparty_vat_id="DE813159082",
    )
    result = apply_rules(line, catalog)
    assert result.treatment == "wdt"
    assert result.allowed_codes == ["AWDT"]
    assert result.needs_manual_review is False
    assert result.confidence >= 0.9


def test_domestic_sale_leaves_rate_open(catalog):
    result = apply_rules(_line(), catalog)
    assert result.treatment == "domestic"
    assert "AO23" in result.allowed_codes
    assert "AO08" in result.allowed_codes
    assert "AO05" in result.allowed_codes


def test_art_28b_outbound_b2b_services(catalog):
    line = _line(
        customer_country="NL",
        ship_to_country="NL",
        goods_or_services="services",
        description="Usługi doradztwa podatkowego dla klienta z Niderlandów",
        counterparty_vat_id="NL004495445B01",
    )
    result = apply_rules(line, catalog)
    assert result.treatment == "art_28b_sale"
    assert result.allowed_codes == ["A28B"]
    assert result.needs_manual_review is False


def test_import_services_28b_purchase(catalog):
    line = _line(
        transaction_type="purchase",
        supplier_country="NL",
        customer_country="PL",
        ship_from_country="NL",
        ship_to_country="PL",
        goods_or_services="services",
        description="Licencja oprogramowania SaaS",
        counterparty_vat_id="NL001249270B01",
    )
    result = apply_rules(line, catalog)
    assert result.treatment == "import_services_28b"
    assert result.allowed_codes == ["E28B"]


def test_export_to_uk_is_third_country(catalog):
    assert is_third_country("GB")
    assert is_eu("DE")
    assert not is_eu("GB")
    line = _line(
        customer_country="GB",
        ship_to_country="GB",
        description="Monitory komputerowe – wysyłka do Wielkiej Brytanii",
        counterparty_vat_id="GB123456789",
    )
    result = apply_rules(line, catalog)
    assert result.treatment == "export"
    assert result.allowed_codes == ["AEXP"]


def test_b2c_intra_eu_goods_flagged_as_oss(catalog):
    line = _line(
        customer_country="IT",
        ship_to_country="IT",
        b2b_b2c="B2C",
        description="Słuchawki Bluetooth – wysyłka do osoby fizycznej we Włoszech",
        counterparty_vat_id="",
    )
    result = apply_rules(line, catalog)
    assert result.treatment == "oss"
    assert result.needs_manual_review is True


def test_exempt_financial_services_flagged(catalog):
    line = _line(
        goods_or_services="services",
        description="Usługi udzielania kredytów (pośrednictwo finansowe zwolnione z VAT)",
    )
    result = apply_rules(line, catalog)
    assert result.treatment == "exempt"
    assert result.allowed_codes == ["AEX"]
    assert result.needs_manual_review is True


def test_installation_abroad_is_flagged_unclear(catalog):
    line = _line(
        customer_country="ES",
        ship_to_country="ES",
        goods_or_services="services",
        description="Instalacja i montaż maszyny u klienta w Hiszpanii",
        counterparty_vat_id="ESB12345678",
    )
    result = apply_rules(line, catalog)
    assert result.treatment == "unclear"
    assert result.needs_manual_review is True


# ---------------------------------------------------------------------------
# Validation
# ---------------------------------------------------------------------------

def _rule(treatment="domestic", allowed=None, review=False) -> RuleResult:
    return RuleResult(
        treatment=treatment,
        allowed_codes=allowed or ["AO23", "AO08", "AO05"],
        notes="test",
        confidence=0.8,
        needs_manual_review=review,
        review_reasons=["test reason"] if review else [],
    )


def test_validation_accepts_consistent_catalog_code(catalog):
    suggestion = LlmSuggestion(
        tax_code="AO23",
        rate=23,
        confidence=0.9,
        justification="Sprzedaż krajowa sprzętu komputerowego – stawka podstawowa.",
        mode="MOCK",
    )
    mapped = validate_suggestion(_line(), _rule(), suggestion, catalog)
    assert mapped.status == STATUS_OK
    assert mapped.flags == []
    assert mapped.final_rate == 23


def test_validation_flags_unknown_code(catalog):
    suggestion = LlmSuggestion(
        tax_code="DOES_NOT_EXIST",
        rate=23,
        confidence=0.99,
        justification="Zmyślony kod.",
        mode="MOCK",
    )
    mapped = validate_suggestion(_line(), _rule(), suggestion, catalog)
    assert mapped.status == STATUS_REVIEW
    assert any("nie istnieje w katalogu" in flag for flag in mapped.flags)


def test_validation_flags_rate_mismatch(catalog):
    suggestion = LlmSuggestion(
        tax_code="AO23",
        rate=8,  # catalog says 23
        confidence=0.99,
        justification="Błędna stawka.",
        mode="MOCK",
    )
    mapped = validate_suggestion(_line(), _rule(), suggestion, catalog)
    assert mapped.status == STATUS_REVIEW
    assert any("nie zgadza się z katalogiem" in flag for flag in mapped.flags)


def test_validation_flags_conflict_with_wdt_rules(catalog):
    suggestion = LlmSuggestion(
        tax_code="AO23",
        rate=23,
        confidence=0.99,
        justification="Model błędnie zaproponował stawkę krajową dla WDT.",
        mode="MOCK",
    )
    rule = _rule(treatment="wdt", allowed=["AWDT"])
    line = _line(customer_country="DE", ship_to_country="DE")
    mapped = validate_suggestion(line, rule, suggestion, catalog)
    assert mapped.status == STATUS_REVIEW
    assert any("Konflikt z regułami" in flag for flag in mapped.flags)


def test_validation_flags_low_confidence(catalog):
    suggestion = LlmSuggestion(
        tax_code="AO23",
        rate=23,
        confidence=0.4,
        justification="Nie jestem pewien.",
        mode="MOCK",
    )
    mapped = validate_suggestion(_line(), _rule(), suggestion, catalog)
    assert mapped.status == STATUS_REVIEW
    assert any("Niska pewność" in flag for flag in mapped.flags)


# ---------------------------------------------------------------------------
# LLM parsing and mock
# ---------------------------------------------------------------------------

def test_parse_suggestion_reads_json():
    raw = '{"tax_code": "awdt", "rate": 0, "confidence": 0.91, "justification": "WDT."}'
    parsed = _parse_suggestion(raw, mode="OPENAI")
    assert parsed.tax_code == "AWDT"
    assert parsed.rate == 0
    assert parsed.confidence == 0.91


def test_mock_picks_5_percent_for_bread(catalog):
    line = _line(
        b2b_b2c="B2C",
        description="Pieczywo świeże (chleb, bułki)",
        counterparty_vat_id="",
    )
    rule = apply_rules(line, catalog)
    suggestion = MockLlmClient().suggest(line, rule, catalog)
    assert suggestion.mode == "MOCK"
    assert suggestion.tax_code == "AO05"
    assert suggestion.rate == 5


# ---------------------------------------------------------------------------
# End-to-end pipeline on the sample file (mock mode, no API key needed)
# ---------------------------------------------------------------------------

def test_sample_file_loads_21_example_lines():
    lines = load_invoices(PROJECT_ROOT / "data" / "sample_invoices.csv")
    assert len(lines) == 21
    assert all(line.is_example_data == "YES" for line in lines)


def test_pipeline_mock_mode_writes_excel(tmp_path, catalog):
    output = tmp_path / "report.xlsx"
    results, report_path, client = map_invoices(
        invoices_path=PROJECT_ROOT / "data" / "sample_invoices.csv",
        output_path=output,
        mode="mock",
    )
    assert client.mode == "MOCK"
    assert report_path == output
    assert output.exists()
    assert len(results) == 21

    # A few well-known sample rows should land on the expected codes.
    by_id = {item.invoice.invoice_id: item for item in results}
    assert by_id["INV-1001"].final_code == "AO23"  # laptops 23%
    assert by_id["INV-1002"].final_code == "AO05"  # bread 5%
    assert by_id["INV-1004"].final_code == "AWDT"  # WDT to Germany
    assert by_id["INV-1006"].final_code == "AEXP"  # export to UK
    assert by_id["INV-1007"].final_code == "A28B"  # art. 28b services
    assert by_id["INV-2002"].final_code == "E28B"  # import of services
    assert by_id["INV-1010"].status == STATUS_REVIEW  # OSS B2C
    assert by_id["INV-3002"].status == STATUS_REVIEW  # installation in Spain
    assert by_id["INV-3003"].status == STATUS_REVIEW  # incomplete description

    # The workbook should have the three expected sheets.
    from openpyxl import load_workbook

    workbook = load_workbook(output)
    assert set(workbook.sheetnames) == {"Mapped lines", "Summary", "Disclaimer"}
