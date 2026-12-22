"""Comprehensive tests for EC Sales List (ESL / VAT-UE) & 3-Way Reconciliation (v3.12.0)."""

from __future__ import annotations

import io
from pathlib import Path
import pandas as pd
import pytest
from openpyxl import load_workbook
from streamlit.testing.v1 import AppTest

from vat_mapper import __version__
from vat_mapper.esl import engine, report, rules, sample, texts
from vat_mapper.vatid.vies import ViesClient


# ---------------------------------------------------------------------------
# 1. Classification & EU-27 form names
# ---------------------------------------------------------------------------
def test_eu27_form_names_complete():
    assert len(rules.EU27_COUNTRIES) == 27
    for cc in rules.EU27_COUNTRIES:
        assert cc in rules.ESL_FORM_NAMES
        assert rules.form_name_for(cc)
    assert rules.form_name_for("PL") == "VAT-UE"
    assert "ZM" in rules.form_name_for("DE")
    assert "ICP" in rules.form_name_for("NL")
    assert "VIES" in rules.form_name_for("IE")


@pytest.mark.parametrize("row,rep_cc,expected_cat,expected_excl", [
    ({"customer_country": "FR", "customer_type": "B2B", "transaction_type": "goods"}, "DE", "G", ""),
    ({"customer_country": "NL", "customer_type": "B2B", "transaction_type": "services"}, "DE", "S", ""),
    ({"customer_country": "IT", "customer_type": "B2B", "transaction_type": "triangulation"}, "DE", "T", ""),
    ({"customer_country": "DE", "customer_type": "B2B", "transaction_type": "goods"}, "DE", "EXCLUDED", "DOMESTIC_SUPPLY"),
    ({"customer_country": "CH", "customer_type": "B2B", "transaction_type": "goods"}, "DE", "EXCLUDED", "NON_EU_EXPORT"),
    ({"customer_country": "FR", "customer_type": "B2C", "transaction_type": "goods"}, "DE", "EXCLUDED", "B2C_SUPPLY"),
    ({"customer_country": "FR", "customer_type": "B2B", "transaction_type": "goods", "flow": "purchase"}, "DE", "EXCLUDED", "NON_SALES_FLOW"),
    ({"customer_country": "XI", "customer_type": "B2B", "transaction_type": "goods"}, "DE", "G", ""),
    ({"customer_country": "XI", "customer_type": "B2B", "transaction_type": "services"}, "DE", "EXCLUDED", "NON_EU_EXPORT"),
])
def test_classify_line(row, rep_cc, expected_cat, expected_excl):
    cat, excl = rules.classify_line(row, rep_cc)
    assert cat == expected_cat
    assert excl == expected_excl


# ---------------------------------------------------------------------------
# 2. Aggregation & offline VAT ID validation / blockers
# ---------------------------------------------------------------------------
def test_aggregation_and_vat_id_blockers():
    df = pd.DataFrame([
        # Two lines to same French customer -> should aggregate to 1 row (127,000 EUR)
        {"document_number": "D1", "period": "2026-11", "customer_country": "FR", "customer_vat_id": "FR 11123456782", "transaction_type": "goods", "net_amount": 85000},
        {"document_number": "D2", "period": "2026-11", "customer_country": "FR", "customer_vat_id": "FR11123456782", "transaction_type": "goods", "net_amount": 42000},
        # Missing VAT ID -> blocker
        {"document_number": "D3", "period": "2026-11", "customer_country": "NL", "customer_vat_id": "", "transaction_type": "goods", "net_amount": 10000},
        # Domestic VAT ID on cross-border supply -> blocker
        {"document_number": "D4", "period": "2026-11", "customer_country": "AT", "customer_vat_id": "DE123456788", "transaction_type": "goods", "net_amount": 15000},
        # Bad format -> blocker
        {"document_number": "D5", "period": "2026-11", "customer_country": "FR", "customer_vat_id": "FR123", "transaction_type": "services", "net_amount": 5000},
        # Bad checksum -> blocker
        {"document_number": "D6", "period": "2026-11", "customer_country": "PL", "customer_vat_id": "PL5260009991", "transaction_type": "goods", "net_amount": 20000},
    ])
    res = engine.run_esl_check(df, reporting_country="DE")
    # Aggregated FR goods row
    fr_row = res.esl_summary.loc[(res.esl_summary["customer_vat_id"] == "FR11123456782") & (res.esl_summary["esl_category"] == "G")]
    assert len(fr_row) == 1
    assert fr_row.iloc[0]["line_count"] == 2
    assert fr_row.iloc[0]["net_amount"] == 127000.0
    assert fr_row.iloc[0]["vat_id_status"] == "OFFLINE_OK"
    assert not fr_row.iloc[0]["filing_blocker"]

    # Check individual blocker statuses
    by_doc = res.lines.set_index("document_number")
    assert by_doc.loc["D3", "vat_id_status"] == "MISSING_VAT_ID"
    assert by_doc.loc["D4", "vat_id_status"] == "DOMESTIC_VAT_ID"
    assert by_doc.loc["D5", "vat_id_status"] == "INVALID_FORMAT"
    assert by_doc.loc["D6", "vat_id_status"] == "INVALID_CHECKSUM"
    assert res.kpis["blocker_lines"] == 4


def test_live_vies_mocked_valid_invalid_and_error():
    df = pd.DataFrame([
        {"document_number": "V1", "period": "2026-11", "customer_country": "FR", "customer_vat_id": "FR11123456782", "transaction_type": "goods", "net_amount": 50000},
        {"document_number": "V2", "period": "2026-11", "customer_country": "NL", "customer_vat_id": "NL123456782B01", "transaction_type": "services", "net_amount": 12000},
        {"document_number": "V3", "period": "2026-11", "customer_country": "AT", "customer_vat_id": "ATU12345675", "transaction_type": "goods", "net_amount": 8000},
    ])

    def fake_transport(url, payload, timeout):
        cc = payload["countryCode"]
        if cc == "FR":
            return 200, {"valid": True, "name": "ATELIER LYON SAS", "address": "LYON", "requestDate": "2026-12-22T10:00:00Z", "requestIdentifier": "WAPIAAAA123456"}
        if cc == "NL":
            return 200, {"valid": False, "requestDate": "2026-12-22T10:00:01Z", "requestIdentifier": "WAPIAAAA654321"}
        return 200, {"actionSucceed": False, "errorWrappers": [{"error": "MS_UNAVAILABLE", "message": "Service down"}]}

    client = ViesClient(transport=fake_transport, min_interval=0.0, max_retries=0, sleep=lambda _: None)
    res = engine.run_esl_check(df, reporting_country="DE", live_vies=True, requester_vat_id="DE123456788", vies_client=client)
    by_doc = res.lines.set_index("document_number")
    assert by_doc.loc["V1", "vat_id_status"] == "VIES_VALID"
    assert by_doc.loc["V1", "vies_consultation_number"] == "WAPIAAAA123456"
    assert not by_doc.loc["V1", "filing_blocker"]

    assert by_doc.loc["V2", "vat_id_status"] == "VIES_INVALID"
    assert bool(by_doc.loc["V2", "filing_blocker"]) is True

    assert by_doc.loc["V3", "vat_id_status"] == "VIES_ERROR"
    assert not by_doc.loc["V3", "filing_blocker"]


# ---------------------------------------------------------------------------
# 3. 3-Way Reconciliation scenarios
# ---------------------------------------------------------------------------
def _clean_sales():
    return pd.DataFrame([
        {"document_number": "G1", "period": "2026-11", "customer_country": "FR", "customer_vat_id": "FR11123456782", "transaction_type": "goods", "net_amount": 100000.0},
        {"document_number": "S1", "period": "2026-11", "customer_country": "NL", "customer_vat_id": "NL123456782B01", "transaction_type": "services", "net_amount": 25000.0},
        {"document_number": "T1", "period": "2026-11", "customer_country": "IT", "customer_vat_id": "IT01234560157", "transaction_type": "triangulation", "net_amount": 40000.0},
    ])


def test_three_way_clean_match():
    sales = _clean_sales()
    vat_ret = {"G": 100000.0, "S": 25000.0, "T": 40000.0}
    intrastat = pd.DataFrame([
        {"document_number": "G1", "period": "2026-11", "partner_vat_id": "FR11123456782", "destination_country": "FR", "supply_type": "goods", "invoice_value": 100000.0},
    ])
    res = engine.run_esl_check(sales, reporting_country="DE", vat_return=vat_ret, intrastat_df=intrastat)
    assert all(res.recon_table["status"] == "MATCH")
    assert res.findings == []


def test_three_way_services_and_triangulation_leaked_into_intrastat():
    sales = _clean_sales()
    vat_ret = {"G": 100000.0, "S": 25000.0, "T": 40000.0}
    intrastat = pd.DataFrame([
        {"document_number": "G1", "supply_type": "goods", "invoice_value": 100000.0},
        {"document_number": "S1", "supply_type": "services", "invoice_value": 25000.0},
        {"document_number": "T1", "supply_type": "triangulation", "invoice_value": 40000.0},
    ])
    res = engine.run_esl_check(sales, reporting_country="DE", vat_return=vat_ret, intrastat_df=intrastat)
    codes = {f.code for f in res.findings}
    assert "SERVICES_IN_INTRASTAT" in codes
    assert "TRIANGULATION_IN_INTRASTAT" in codes
    rec = res.recon_table.set_index("category")
    assert rec.loc["G", "status"] == "MATCH"
    assert rec.loc["S", "status"] == "MISMATCH"
    assert rec.loc["T", "status"] == "MISMATCH"


def test_three_way_missing_goods_and_vat_esl_mismatch():
    sales = _clean_sales()
    vat_ret = {"G": 115000.0, "S": 25000.0, "T": 40000.0}  # +15k vs ESL
    intrastat = pd.DataFrame([
        {"document_number": "G1", "supply_type": "goods", "invoice_value": 80000.0},  # -20k vs ESL
    ])
    res = engine.run_esl_check(sales, reporting_country="DE", vat_return=vat_ret, intrastat_df=intrastat)
    codes = {f.code for f in res.findings}
    assert "VAT_ESL_MISMATCH" in codes
    assert "GOODS_MISSING_FROM_INTRASTAT" in codes


def test_three_way_within_tolerance():
    sales = _clean_sales()
    vat_ret = {"G": 100000.0, "S": 25000.0, "T": 40000.0}
    intrastat = pd.DataFrame([
        {"document_number": "G1", "supply_type": "goods", "invoice_value": 100400.0},  # 0.4% freight
    ])
    res = engine.run_esl_check(sales, reporting_country="DE", vat_return=vat_ret, intrastat_df=intrastat, tolerance_abs=1.0, tolerance_pct=0.005)
    rec = res.recon_table.set_index("category")
    assert rec.loc["G", "status"] == "TOLERANCE"
    assert any(f.code == "TOLERANCE_VARIANCE" and f.severity == "INFO" for f in res.findings)


# ---------------------------------------------------------------------------
# 4. Sample dataset & Excel report (EN / PL) & i18n
# ---------------------------------------------------------------------------
def test_sample_dataset_catches_all_three_deliberate_defects():
    res = engine.run_esl_check(
        sample.sample_sales_lines(),
        reporting_country="DE",
        vat_return=sample.sample_vat_return_totals(),
        intrastat_df=sample.sample_intrastat_dispatches(),
        tolerance_abs=1.0,
        tolerance_pct=0.005,
    )
    assert res.kpis["total_input_lines"] == 11
    assert res.kpis["excluded_lines"] == 3
    assert res.kpis["blocker_lines"] == 1
    codes = {f.code for f in res.findings}
    assert {"ESL_VAT_ID_BLOCKER", "SERVICES_IN_INTRASTAT", "INTRASTAT_EXCEEDS_VAT_ESL"} <= codes


@pytest.mark.parametrize("lang", ["en", "pl"])
def test_excel_report_sheets_and_version(lang):
    res = engine.run_esl_check(
        sample.sample_sales_lines(),
        reporting_country="DE",
        vat_return=sample.sample_vat_return_totals(),
        intrastat_df=sample.sample_intrastat_dispatches(),
    )
    raw = report.write_excel(res, lang=lang)
    wb = load_workbook(io.BytesIO(raw))
    assert len(wb.sheetnames) == 5
    about_sheet = wb[texts.ui("sheet_about", lang)]
    about_text = " ".join(str(c.value) for row in about_sheet.iter_rows() for c in row if c.value)
    assert f"v{__version__}" in about_text


def test_esl_english_texts_have_no_polish():
    from tests.i18n_scan import polish_hits
    en_strings = (
        list(texts.UI["en"].values())
        + list(texts.CATEGORY_LABELS["en"].values())
        + list(texts.EXCLUSION_LABELS["en"].values())
        + list(texts.VAT_STATUS_LABELS["en"].values())
        + list(texts.RECON_STATUS_LABELS["en"].values())
        + list(texts.SEVERITY_LABELS["en"].values())
    )
    bad = [s for s in en_strings if polish_hits(s)]
    assert bad == []


# ---------------------------------------------------------------------------
# 5. Streamlit AppTest smoke test (EN & PL)
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("lang", ["en", "pl"])
def test_app_esl_page_smoke(lang):
    at = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "app.py"), default_timeout=30)
    at.session_state["lang"] = lang
    at.session_state["view"] = "esl"
    at.run()
    assert not at.exception
    assert len(at.metric) >= 4
    assert any(b.key == "esl_dl" for b in at.get("download_button"))
    assert any(f"v{__version__}" in c.value for c in at.caption)
