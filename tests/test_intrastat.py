"""Tests for the Intrastat module (vat_mapper.intrastat)."""

from __future__ import annotations

import io
import json

import pandas as pd
import pytest
from openpyxl import load_workbook

from vat_mapper.intrastat import (
    CHECKS, ROOT_CAUSES, build_declaration, check_thresholds, declaration_csv, normalize_lines, reconcile_esl,
    reconcile_vat_return, run_intrastat, run_sample, validate_lines, write_intrastat_report,
)
from vat_mapper.intrastat.reference import (
    DATA_DIR, EU27, NATURE_CODES, TRANSPORT_CODES, check_vat_id, cn8_sample, country_rules, country_rules_doc,
)
from vat_mapper.intrastat.schema import read_any, to_number

BASE = {
    "document_id": "D1", "line_no": "10", "flow": "dispatch", "document_date": "2026-11-05", "reporting_country": "DE",
    "partner_country": "FR", "partner_vat_id": "FR11123456782", "cn8": "84713000", "description": "Laptop",
    "net_mass_kg": "22", "supplementary_qty": "10", "invoice_value": "9800", "currency": "EUR",
    "nature_of_transaction": "11", "delivery_terms": "DAP", "mode_of_transport": "3", "country_of_origin": "CN",
    "material_id": "M-1", "partner_id": "C-1", "process": "OTC", "vat_tax_code": "A1", "esl_flag": "Y",
}


def lines(*overrides: dict) -> pd.DataFrame:
    rows = []
    for i, o in enumerate(overrides or ({},)):
        row = {**BASE, "document_id": f"D{i + 1}", **o}
        rows.append(row)
    return normalize_lines(pd.DataFrame(rows)).frame


def ids(frame: pd.DataFrame) -> set[str]:
    return set(validate_lines(frame)["check_id"])


# ---------------------------------------------------------------- reference data
def test_country_rules_cover_eu27_with_sources():
    rules = country_rules()
    assert set(rules) == set(EU27) and len(rules) == 27
    doc = country_rules_doc()
    assert doc["snapshot_date"] and doc["threshold_year"] == 2026
    for code, rule in rules.items():
        assert rule["sources"], code
        assert rule["threshold_status"] in {"verified_official", "verified_official_notification", "to_verify_secondary_only"}
        if rule["threshold_status"] == "verified_official":
            assert any(s["type"] == "official" for s in rule["sources"]), code
        assert rule["partner_vat_id_required_dispatches"] is True
        assert rule["country_of_origin_required_dispatches"] is True


def test_known_thresholds_from_official_sources():
    rules = country_rules()
    assert (rules["DE"]["arrivals_threshold"], rules["DE"]["dispatches_threshold"]) == (3_000_000, 1_000_000)
    assert (rules["PL"]["arrivals_threshold"], rules["PL"]["dispatches_threshold"]) == (6_000_000, 2_800_000)
    assert rules["PL"]["currency"] == "PLN" and rules["BG"]["currency"] == "EUR"
    assert rules["EE"]["arrivals_collected"] is False and rules["FI"]["arrivals_collected"] is False
    assert rules["FR"]["threshold_basis"] == rules["NL"]["threshold_basis"] == "selection_by_notification"


def test_reference_codes():
    assert {"11", "12", "21", "31", "32", "41", "51", "71", "80", "91", "99"} <= NATURE_CODES
    assert "1" not in NATURE_CODES and "6" not in TRANSPORT_CODES and "9" in TRANSPORT_CODES
    sample = cn8_sample()
    assert all(len(c) == 8 and c.isdigit() for c in sample)
    assert sample["85171300"]["supplementary_unit"] == "p/st"
    assert sample["72083900"]["supplementary_unit"] == ""


@pytest.mark.parametrize("vat,ok", [
    ("FR11123456782", True), ("ATU12345675", True), ("NL123456782B01", True), ("EL123456783", True),
    ("PL5260001200", True), ("XI123456782", True), ("QV999999999999", True), ("FR123", False),
    ("GR123456789", False), ("DE12345678", False), ("", False), ("SE556677889901", True),
])
def test_vat_id_format(vat, ok):
    assert check_vat_id(vat)[0] is ok


# ---------------------------------------------------------------- normalisation / messy input
def test_clean_line_has_no_findings():
    assert validate_lines(lines()).empty


def test_missing_required_columns_return_error_list():
    res = run_intrastat(pd.DataFrame({"foo": [1], "flow": ["D"]}))
    assert not res.ok
    assert any("document_id" in e for e in res.input_errors) and any("cn8" in e for e in res.input_errors)
    assert res.declaration.empty and res.findings.empty


def test_none_and_empty_input_do_not_crash():
    assert not run_intrastat(None).ok
    assert not normalize_lines(pd.DataFrame()).ok


def test_aliases_and_number_formats():
    raw = pd.DataFrame({"BELNR": ["1"], "Direction": ["V"], "BUDAT": ["2026-11-02"], "Reporting_Country": ["de"],
                        "Kraj partnera": ["fr"], "STCEG": ["FR 11 123 456 782"], "STAWN": ["8471 30 00"],
                        "Net weight": ["1.234,5"], "NETWR": ["1 000,50"], "WAERS": ["eur"]})
    norm = normalize_lines(raw)
    assert norm.ok, norm.errors
    row = norm.frame.iloc[0]
    assert row.flow == "dispatch" and row.reporting_country == "DE" and row.partner_vat_id == "FR11123456782"
    assert row.cn8 == "84713000" and row.net_mass_kg == pytest.approx(1234.5) and row.invoice_value == pytest.approx(1000.5)


@pytest.mark.parametrize("text,value", [("1 234,56", 1234.56), ("1.234,56", 1234.56), ("1,234.56", 1234.56),
                                        ("100-", -100.0), ("", None), ("abc", None), (5, 5.0)])
def test_to_number(text, value):
    assert to_number(text) == value


def test_cn8_leading_zero_restored():
    frame = lines({"cn8": "4069099", "supplementary_qty": "", "net_mass_kg": "10"})
    assert frame.iloc[0].cn8 == "04069099"


def test_read_any_semicolon_and_description_row():
    csv_text = "Readable doc;Readable flow;x;y;z;w\ndocument_id;flow;reporting_country;partner_country;cn8;invoice_value\n1;D;DE;FR;84713000;10,5\n"
    frame = read_any(io.BytesIO(csv_text.encode("cp1250")))
    assert list(frame.columns)[:2] == ["document_id", "flow"] and len(frame) == 1


# ---------------------------------------------------------------- line checks (one test per check)
CASES = [
    ("CN8_MISSING", {"cn8": ""}),
    ("CN8_FORMAT", {"cn8": "847130"}),
    ("CN8_NOT_IN_SAMPLE", {"cn8": "73181595", "supplementary_qty": "", "document_date": "2025-06-30"}),  # CN 2025 not bundled
    ("CN8_NOT_IN_CN", {"cn8": "73181599", "supplementary_qty": ""}),
    ("CN8_EXPIRED", {"cn8": "28419085", "supplementary_qty": ""}),
    ("CN8_NOT_YET_VALID", {"cn8": "02013010", "supplementary_qty": ""}),
    ("CN8_CHANGES_NEXT_YEAR", {"cn8": "02013000", "supplementary_qty": ""}),
    ("VAT_ID_CHECKSUM", {"partner_vat_id": "FR12123456782"}),
    ("SUPP_UNIT_MISSING", {"supplementary_qty": ""}),
    ("SUPP_UNIT_NOT_EXPECTED", {"cn8": "72083900", "supplementary_qty": "5"}),
    ("NET_MASS_MISSING", {"net_mass_kg": "0"}),
    ("VAT_ID_MISSING", {"partner_vat_id": ""}),
    ("VAT_ID_FORMAT", {"partner_vat_id": "FR123"}),
    ("VAT_ID_COUNTRY", {"partner_vat_id": "DE123456788"}),
    ("VAT_ID_UNKNOWN", {"partner_vat_id": "QV999999999999"}),
    ("PARTNER_SAME_AS_REPORTING", {"partner_country": "DE", "partner_vat_id": "DE123456788"}),
    ("PARTNER_NOT_EU", {"partner_country": "GB"}),
    ("PARTNER_CODE_EL", {"partner_country": "EL", "partner_vat_id": "EL123456783"}),
    ("ORIGIN_MISSING_DISPATCH", {"country_of_origin": ""}),
    ("ORIGIN_MISSING_ARRIVAL", {"flow": "arrival", "country_of_origin": "", "process": "STP"}),
    ("ORIGIN_FORMAT", {"country_of_origin": "CHN"}),
    ("NOT_MISSING", {"nature_of_transaction": ""}),
    ("NOT_INVALID", {"nature_of_transaction": "1"}),
    ("NOT_FLOW_MISMATCH", {"nature_of_transaction": "21"}),
    ("NOT_PRIVATE_WITH_VAT", {"nature_of_transaction": "12"}),
    ("STO_NOT", {"process": "STO", "nature_of_transaction": "21"}),
    ("STO_INTRA_ENTITY_11", {"process": "STO", "same_legal_entity": "Y"}),
    ("STO_ZERO_VALUE", {"process": "STO", "invoice_value": "0"}),
    ("DELIVERY_TERMS_MISSING", {"reporting_country": "PL", "currency": "PLN", "delivery_terms": ""}),
    ("DELIVERY_TERMS_INVALID", {"delivery_terms": "DDU"}),
    ("TRANSPORT_MISSING", {"mode_of_transport": ""}),
    ("TRANSPORT_INVALID", {"mode_of_transport": "6"}),
    ("VALUE_ZERO", {"invoice_value": "0"}),
    ("VALUE_NEGATIVE", {"invoice_value": "-100"}),
    ("CURRENCY_MISSING", {"currency": ""}),
    ("FX_MISSING", {"currency": "USD"}),
    ("DATE_MISSING", {"document_date": ""}),
    ("FLOW_INVALID", {"flow": "sideways"}),
    ("FLOW_DOC_TYPE_MISMATCH", {"document_type": "Goods receipt (101)"}),
    ("SERVICE_LINE", {"document_type": "Service", "cn8": ""}),
    ("NO_PHYSICAL_MOVEMENT", {"ship_from_country": "FR", "ship_to_country": "IT"}),
    ("TRIANGULATION_CHECK", {"triangulation": "Y"}),
    ("REPAIR_EXCLUDED", {"process": "REP"}),
    ("ESL_FLAG_MISMATCH", {"esl_flag": "N"}),
    ("VAT_CODE_MISSING", {"vat_tax_code": ""}),
    ("RETURN_PROCESS_NOT", {"flow": "arrival", "process": "RET"}),
]


@pytest.mark.parametrize("check_id,override", CASES, ids=[c[0] for c in CASES])
def test_line_check(check_id, override):
    found = validate_lines(lines(override))
    assert check_id in set(found["check_id"]), found[["check_id", "message"]].to_string()
    row = found[found["check_id"] == check_id].iloc[0]
    assert row["root_cause"] in ROOT_CAUSES and row["severity"] in {"ERROR", "WARNING", "INFO"} and row["where_to_fix"]


def test_every_check_is_tested():
    tested = {c[0] for c in CASES} | {"DUPLICATE_LINE", "NET_MASS_OUTLIER", "CN8_INCONSISTENT",
                                      "VAT_ID_VIES_INVALID", "VAT_ID_VIES_UNAVAILABLE"}  # VIES: tests/test_vatid.py
    assert tested == set(CHECKS)


def test_fx_rate_avoids_fx_finding():
    assert "FX_MISSING" not in ids(lines({"currency": "USD", "fx_rate": "0.86"}))


def test_arrival_without_vat_id_is_fine():
    assert ids(lines({"flow": "arrival", "partner_vat_id": "", "process": "STP"})) == set()


def test_mass_waived_to_warning_with_supplementary_unit():
    f = validate_lines(lines({"net_mass_kg": ""}))
    assert f.loc[f["check_id"] == "NET_MASS_MISSING", "severity"].iloc[0] == "WARNING"


def test_duplicate_line():
    frame = lines({"document_id": "X"}, {"document_id": "X"})
    assert (validate_lines(frame)["check_id"] == "DUPLICATE_LINE").sum() == 1


def test_net_mass_outlier():
    frame = lines({}, {}, {}, {"net_mass_kg": "2200"})
    f = validate_lines(frame)
    assert set(f.loc[f["check_id"] == "NET_MASS_OUTLIER", "document_id"]) == {"D4"}


def test_cn8_inconsistent_flags_minority_code():
    frame = lines({}, {}, {"cn8": "85171300"})
    f = validate_lines(frame)
    assert set(f.loc[f["check_id"] == "CN8_INCONSISTENT", "document_id"]) == {"D3"}


def test_negative_line_skips_mass_and_unit_checks():
    found = ids(lines({"invoice_value": "-5", "net_mass_kg": "0", "supplementary_qty": "0"}))
    assert "VALUE_NEGATIVE" in found and not {"NET_MASS_MISSING", "SUPP_UNIT_MISSING"} & found


# ---------------------------------------------------------------- thresholds
def test_threshold_triggered_month():
    frame = lines({"document_date": "2026-01-10", "invoice_value": "600000"},
                  {"document_date": "2026-02-10", "invoice_value": "500000"})
    th = check_thresholds(frame)
    row = th.iloc[0]
    assert row.triggered_month == "2026-02" and row.obligation == "Obligated from 2026-02"
    assert "following year" in row.note


def test_threshold_prior_year_and_below():
    frame = lines({"invoice_value": "1000"})
    assert check_thresholds(frame, {("DE", "dispatch"): 2_000_000}).iloc[0].obligation.startswith("Obligated all year")
    assert check_thresholds(frame).iloc[0].obligation.startswith("Below threshold")


def test_threshold_special_countries():
    ee = check_thresholds(lines({"reporting_country": "EE", "partner_country": "FI", "partner_vat_id": "FI12345671", "flow": "arrival"}))
    assert ee.iloc[0].obligation == "Not collected"
    fr = check_thresholds(lines({"reporting_country": "FR", "partner_country": "DE", "partner_vat_id": "DE123456788"}))
    assert fr.iloc[0].obligation == "Selection by notification"
    it = check_thresholds(lines({"reporting_country": "IT", "partner_country": "DE", "partner_vat_id": "DE123456788"}))
    assert it.iloc[0].obligation.startswith("Obligated (no exemption")
    lt = check_thresholds(lines({"reporting_country": "LT", "partner_country": "DE", "partner_vat_id": "DE123456788", "invoice_value": "500000"}))
    assert lt.iloc[0].obligation.startswith("Obligated next year")
    pl = check_thresholds(lines({"reporting_country": "PL", "currency": "EUR", "fx_rate": "4.25", "invoice_value": "700000"}))
    assert pl.iloc[0].cumulative_value == pytest.approx(2_975_000) and pl.iloc[0].currency == "PLN"


# ---------------------------------------------------------------- reconciliation
def test_esl_match_and_differences():
    frame = lines({"partner_vat_id": "FR11123456782"},
                  {"partner_vat_id": "FR11123456782", "document_id": "C1", "invoice_value": "-800"},
                  {"partner_country": "IT", "partner_vat_id": "IT01234560157", "nature_of_transaction": "41"})
    esl = pd.DataFrame({"reporting_country": ["DE", "DE"], "period": ["2026-11", "2026-11"],
                        "partner_vat_id": ["FR11123456782", "BE0123456749"], "goods_value": ["9000", "0"],
                        "services_value": ["0", "5000"]})
    rec = reconcile_esl(frame, esl).set_index("partner_vat_id")
    assert rec.loc["FR11123456782", "difference"] == pytest.approx(800)
    assert "Credit notes" in rec.loc["FR11123456782", "likely_reasons"]
    assert "services" in rec.loc["BE0123456749", "likely_reasons"]
    assert "processing" in rec.loc["IT01234560157", "likely_reasons"]
    esl_ok = pd.DataFrame({"reporting_country": ["DE"], "period": ["2026-11"], "partner_vat_id": ["FR11123456782"], "goods_value": ["9800,00"]})
    assert reconcile_esl(lines(), esl_ok).iloc[0].status == "Match"


def test_esl_missing_columns_raise_clear_error():
    with pytest.raises(ValueError, match="goods_value"):
        reconcile_esl(lines(), pd.DataFrame({"period": ["2026-11"]}))
    res = run_intrastat(pd.DataFrame([BASE]), esl=pd.DataFrame({"period": ["2026-11"]}))
    assert any("EC Sales List" in e for e in res.input_errors) and res.esl_recon is None


def test_vat_return_reconciliation():
    frame = lines({}, {"flow": "arrival", "process": "STP", "invoice_value": "5000"})
    vat = pd.DataFrame({"reporting_country": ["DE"], "period": ["2026-11"], "intra_eu_supplies_goods": ["9800"],
                        "intra_eu_acquisitions_goods": ["6000"]})
    rec = reconcile_vat_return(frame, vat).set_index("flow")
    assert rec.loc["dispatch", "status"] == "Match"
    assert rec.loc["arrival", "difference"] == pytest.approx(-1000) and "VAT return higher" in rec.loc["arrival", "likely_reasons"]


# ---------------------------------------------------------------- declaration
def test_declaration_aggregation_and_exclusions():
    frame = lines({}, {"document_id": "D9", "net_mass_kg": "11", "supplementary_qty": "5", "invoice_value": "4900"},
                  {"partner_country": "GB"}, {"process": "REP"}, {"ship_from_country": "FR", "ship_to_country": "IT"},
                  {"flow": "arrival", "partner_vat_id": "FR11123456782", "process": "STP"})
    decl = build_declaration(frame, validate_lines(frame))
    disp = decl[decl["flow"] == "dispatch"]
    assert len(disp) == 1
    row = disp.iloc[0]
    assert row.net_mass_kg == pytest.approx(33) and row.supplementary_qty == 15 and row.invoice_value_national == pytest.approx(14700)
    assert row.source_lines == 2 and row.lines_with_errors == 0
    assert decl[decl["flow"] == "arrival"].iloc[0].partner_vat_id == ""


def test_declaration_exclude_errors_and_csv():
    frame = lines({}, {"cn8": "", "document_id": "E"})
    findings = validate_lines(frame)
    assert build_declaration(frame, findings)["lines_with_errors"].sum() == 1
    assert len(build_declaration(frame, findings, exclude_errors=True)) == 1
    text = declaration_csv(build_declaration(frame)).decode("utf-8-sig")
    assert text.splitlines()[0].startswith("reporting_country;period;flow;partner_country;cn8")


# ---------------------------------------------------------------- pipeline / sample / Excel
def test_sample_pipeline_covers_root_causes(tmp_path):
    res, path = run_sample(tmp_path)
    assert res.ok and len(res.lines) >= 40
    assert set(res.findings["root_cause"]) >= set(ROOT_CAUSES) - {"Threshold & obligation"}
    assert set(res.lines["reporting_country"]) == {"DE", "PL"}
    assert (res.esl_recon["status"] == "Difference").any() and (res.esl_recon["status"] == "Match").any()
    assert path.exists() and (tmp_path / "intrastat_sample_declaration.csv").exists()
    wb = load_workbook(path, read_only=True)
    for sheet in ("About", "Root_causes", "Findings", "Thresholds", "ESL_reconciliation", "VAT_return_recon",
                  "Declaration_all", "Decl_DE", "Decl_PL", "Lines", "Country_rules"):
        assert sheet in wb.sheetnames
    ws = wb["Findings"]
    first, second = [c.value for c in next(ws.iter_rows(min_row=1, max_row=1))], [c.value for c in next(ws.iter_rows(min_row=2, max_row=2))]
    assert second[0] == "check_id" and first[0] == "Check code"


def test_sample_files_marked_as_example():
    for name in ("sample_intrastat_lines.csv", "sample_esl.csv", "sample_vat_return.csv"):
        assert (DATA_DIR / name).read_text(encoding="utf-8").startswith("# EXAMPLE DATA ONLY")


def test_report_bytes_without_recon():
    res = run_intrastat(pd.DataFrame([BASE]))
    data = write_intrastat_report(res)
    assert data[:2] == b"PK"
