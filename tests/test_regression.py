"""Tax Engine Regression Testing: scenario generator and expected-vs-actual comparison (v3.4)."""

from __future__ import annotations

import io

import pandas as pd
import pytest

from vat_mapper.catalog import load_catalog
from vat_mapper.countries import PROJECT_ROOT, get_country, list_countries
from vat_mapper.models import InvoiceLine
from vat_mapper.regression import (
    CAUSE_MISSING,
    CAUSE_OSS,
    CAUSE_OUTDATED,
    CAUSE_POS,
    CAUSE_PRODUCT,
    CAUSE_RC_MISSING,
    CAUSE_RC_WRONG,
    CAUSE_UNKNOWN_CODE,
    FAIL,
    MISSING,
    PASS,
    SCENARIO_COLUMNS,
    cause_counts,
    compare_results,
    generate_pack,
    generate_scenarios,
    load_actual,
    normalize_actual,
    rules_snapshot,
    sample_actual_results,
    scenario_pack_csv,
    scenario_pack_excel,
    summarize,
    write_test_report,
)
from vat_mapper.rules import apply_rules

ALL = list_countries()
CORE = [
    "DOM-STD", "DOM-EXM", "DOM-B2C-SRV", "DOM-PUR", "ICS-GOODS", "ICS-NOVATID", "ICA-GOODS", "B2B-SRV-OUT",
    "B2B-SRV-IN-EU", "B2B-SRV-IN-NONEU", "B2C-SRV-EU", "OSS-GOODS", "EXPORT", "IMPORT", "TRIANG", "CALL-OFF",
]
SAMPLE_FILE = PROJECT_ROOT / "data" / "sample_tax_engine_results.csv"


@pytest.fixture(scope="module")
def pack() -> pd.DataFrame:
    return generate_pack()


def _short(scenario_id: str) -> str:
    return scenario_id.split("-", 2)[-1]


def _perfect_actual(pack: pd.DataFrame) -> pd.DataFrame:
    return pd.DataFrame(
        {
            "scenario_id": pack["scenario_id"],
            "actual_tax_code": pack["expected_tax_code"],
            "actual_rate": pack["expected_rate"],
            "actual_reverse_charge": pack["expected_reverse_charge"].map(lambda v: "Y" if v else "N"),
        }
    )


def _row(pack: pd.DataFrame, cc: str, short: str) -> pd.Series:
    rows = pack[(pack["reporting_country"] == cc) & (pack["scenario_id"].map(_short) == short)]
    assert len(rows) == 1, (cc, short)
    return rows.iloc[0]


# ---------------------------------------------------------------------------
# Generator
# ---------------------------------------------------------------------------
def test_pack_covers_all_eu27_countries(pack):
    assert len(ALL) == 27
    assert sorted(pack["reporting_country"].unique()) == ALL
    assert list(pack.columns) == SCENARIO_COLUMNS


def test_scenario_ids_are_unique_and_stable(pack):
    assert pack["scenario_id"].is_unique
    again = generate_pack()
    assert list(again["scenario_id"]) == list(pack["scenario_id"])


@pytest.mark.parametrize("cc", ALL)
def test_every_country_has_the_core_scenarios(pack, cc):
    shorts = set(pack.loc[pack["reporting_country"] == cc, "scenario_id"].map(_short))
    missing = [s for s in CORE if s not in shorts]
    assert not missing, (cc, missing)


@pytest.mark.parametrize("cc", ALL)
def test_expected_codes_and_rates_come_from_the_catalog(cc):
    country = get_country(cc)
    catalog = load_catalog(country.catalog_path)
    for s in generate_scenarios(cc):
        if s.expected_tax_code == "":
            assert s.category == "Triangulation"
            continue
        code = catalog[s.expected_tax_code]
        assert code.treatment == s.expected_treatment or s.scenario_id.endswith(("ICS-NOVATID", "B2C-SRV-EU"))
        if s.category == "Distance sales – OSS":
            # Destination rate taken from the partner country's module, not invented.
            partner = get_country(s.ship_to_country)
            assert s.expected_rate == partner.standard_rate_on(s.document_date)
        else:
            assert s.expected_rate == code.rate, s.scenario_id
            assert s.expected_return_boxes == code.return_boxes


@pytest.mark.parametrize("cc", ALL)
def test_rates_are_valid_on_the_snapshot_date(cc):
    country = get_country(cc)
    for s in generate_scenarios(cc):
        if s.category == "Distance sales – OSS" or s.expected_rate == 0:
            continue
        assert s.expected_rate in country.rates_on(s.document_date), s.scenario_id


def test_standard_and_reduced_rates(pack):
    for cc in ALL:
        country = get_country(cc)
        std = _row(pack, cc, "DOM-STD")
        assert std["expected_rate"] == country.standard_rate_on(std["document_date"])
        reduced = pack[(pack["reporting_country"] == cc) & (pack["category"] == "Domestic supply – reduced rate")]
        assert reduced["expected_rate"].is_unique
        assert (reduced["expected_rate"] < std["expected_rate"]).all()
        assert (reduced["expected_rate"] > 0).all()
    # Spot checks against known 2026 rates.
    assert _row(pack, "PL", "DOM-STD")["expected_rate"] == 23
    assert _row(pack, "EE", "DOM-STD")["expected_rate"] == 24
    assert _row(pack, "FI", "DOM-STD")["expected_rate"] == 25.5
    assert set(pack.loc[(pack["reporting_country"] == "PL") & (pack["category"] == "Domestic supply – reduced rate"), "expected_rate"]) == {8, 5}
    assert _row(pack, "DK", "DOM-STD")["expected_rate"] == 25
    assert not ((pack["reporting_country"] == "DK") & (pack["category"] == "Domestic supply – reduced rate")).any()


def test_reverse_charge_flags(pack):
    rc = pack.set_index("scenario_id")["expected_reverse_charge"]
    for sid, flag in rc.items():
        short = _short(sid)
        if short in {"ICA-GOODS", "B2B-SRV-OUT", "B2B-SRV-IN-EU", "B2B-SRV-IN-NONEU", "TRIANG", "DRC-SALE", "DRC-PUR"}:
            assert flag, sid
        else:
            assert not flag, sid


def test_domestic_reverse_charge_only_where_the_module_supports_it(pack):
    for cc in ALL:
        country = get_country(cc)
        has = ((pack["reporting_country"] == cc) & (pack["category"] == "Domestic reverse charge")).any()
        if not country.reverse_charge_enabled:
            assert not has, cc
    # Poland abolished its domestic reverse charge (2019/2020): no scenario.
    assert not ((pack["reporting_country"] == "PL") & (pack["category"] == "Domestic reverse charge")).any()
    assert _row(pack, "DE", "DRC-SALE")["expected_tax_code"] == "UA13B"


def test_cross_border_parties_and_wording(pack):
    pl = pack[pack["reporting_country"] == "PL"].set_index(pack[pack["reporting_country"] == "PL"]["scenario_id"].map(_short))
    assert pl.loc["ICS-GOODS", "expected_tax_code"] == "AWDT"
    assert "Article 138" in pl.loc["ICS-GOODS", "expected_invoice_wording"]
    assert pl.loc["B2B-SRV-OUT", "expected_tax_code"] == "A28B"
    assert "Article 196" in pl.loc["B2B-SRV-OUT", "expected_invoice_wording"]
    assert pl.loc["EXPORT", "ship_to_country"] == "US"
    assert pl.loc["IMPORT", "ship_from_country"] == "CN"
    assert pl.loc["OSS-GOODS", "expected_rate"] == 19  # Germany as destination
    assert pl.loc["CALL-OFF", "expected_tax_code"] == "AWDT"
    assert "17a" in pl.loc["CALL-OFF", "expected_invoice_wording"]
    triang = pl.loc["TRIANG"]
    assert len({"PL", triang["ship_from_country"], triang["ship_to_country"]}) == 3
    assert "Article 141" in triang["expected_invoice_wording"]
    # Germany is never its own partner.
    de = _row(pack, "DE", "ICS-GOODS")
    assert de["ship_to_country"] != "DE"


RULE_ENGINE_SKIP = {"ICS-NOVATID", "TRIANG", "CALL-OFF", "DOM-ZERO"}


@pytest.mark.parametrize("cc", ALL)
def test_expected_treatment_agrees_with_the_app_rule_engine(cc):
    """The generator and the mapper's deterministic rules must tell the same story."""
    country = get_country(cc)
    catalog = load_catalog(country.catalog_path)
    for s in generate_scenarios(cc):
        if _short(s.scenario_id) in RULE_ENGINE_SKIP:
            continue
        line = InvoiceLine(
            invoice_id=s.scenario_id, line_no=1, transaction_type=s.transaction_type, document_date=s.document_date,
            supplier_country=s.supplier_country, customer_country=s.customer_country,
            ship_from_country=s.ship_from_country, ship_to_country=s.ship_to_country, b2b_b2c=s.customer_type,
            goods_or_services=s.goods_or_services, description=s.description, net_amount=1000.0, currency="EUR",
            counterparty_vat_id=f"{s.customer_country}123456789" if s.customer_vat_id == "valid" else "",
        )
        rule = apply_rules(line, catalog, country)
        assert rule.treatment == s.expected_treatment, (s.scenario_id, rule.treatment)
        assert s.expected_tax_code in rule.allowed_codes, (s.scenario_id, rule.allowed_codes)


def test_snapshot_date_is_shown():
    snap = rules_snapshot()
    assert snap["date"] == "2026-12-06"
    assert snap["countries"] == 27
    assert "TEDB" in snap["source"]


# ---------------------------------------------------------------------------
# Comparison
# ---------------------------------------------------------------------------
def test_perfect_engine_passes_everything(pack):
    results = compare_results(pack, _perfect_actual(pack))
    assert (results["status"] == PASS).all()
    assert (summarize(results)["pass_rate"] == 100).all()
    assert cause_counts(results).empty


def _with_change(pack, sid, **changes):
    actual = _perfect_actual(pack)
    for key, value in changes.items():
        actual.loc[actual["scenario_id"] == sid, key] = value
    return compare_results(pack, actual).set_index("scenario_id").loc[sid]


def test_cause_missing_reverse_charge(pack):
    sid = _row(pack, "PL", "B2B-SRV-IN-EU")["scenario_id"]
    res = _with_change(pack, sid, actual_reverse_charge="N")
    assert res["status"] == FAIL and not res["rc_ok"]
    assert CAUSE_RC_MISSING in res["likely_cause"]


def test_cause_reverse_charge_applied_wrongly(pack):
    sid = _row(pack, "PL", "DOM-STD")["scenario_id"]
    res = _with_change(pack, sid, actual_reverse_charge="Y")
    assert CAUSE_RC_WRONG in res["likely_cause"]


def test_cause_outdated_rate_from_module_history(pack):
    sid = _row(pack, "EE", "DOM-STD")["scenario_id"]
    res = _with_change(pack, sid, actual_rate=22.0)  # Estonia: 22% until 30.6.2025
    assert res["status"] == FAIL
    assert CAUSE_OUTDATED in res["likely_cause"]


def test_cause_reduced_rate_product_not_mapped(pack):
    row = _row(pack, "PL", "DOM-RED8")
    res = _with_change(pack, row["scenario_id"], actual_tax_code="AO23", actual_rate=23)
    assert res["likely_cause"] == CAUSE_PRODUCT


def test_cause_wrong_place_of_supply_for_intra_eu_supply(pack):
    sid = _row(pack, "PL", "ICS-GOODS")["scenario_id"]
    res = _with_change(pack, sid, actual_tax_code="AO23", actual_rate=23)
    assert CAUSE_POS in res["likely_cause"]
    assert "Wrong tax code mapping" in res["likely_cause"]


def test_cause_oss_home_rate(pack):
    sid = _row(pack, "PL", "OSS-GOODS")["scenario_id"]
    res = _with_change(pack, sid, actual_rate=23)
    assert res["likely_cause"] == CAUSE_OSS


def test_cause_wrong_and_unknown_code(pack):
    sid = _row(pack, "PL", "EXPORT")["scenario_id"]
    res = _with_change(pack, sid, actual_tax_code="AWDT")
    assert res["rate_ok"] and res["rc_ok"] and not res["code_ok"]
    assert "AWDT is a 'wdt' code" in res["likely_cause"]
    res = _with_change(pack, sid, actual_tax_code="ZZ99")
    assert CAUSE_UNKNOWN_CODE in res["likely_cause"]


def test_triangulation_checks_rate_and_flag_only(pack):
    sid = _row(pack, "PL", "TRIANG")["scenario_id"]
    assert _with_change(pack, sid, actual_tax_code="ANY-ENGINE-CODE")["status"] == PASS
    assert _with_change(pack, sid, actual_reverse_charge="N")["status"] == FAIL


def test_missing_rows_are_not_run(pack):
    actual = _perfect_actual(pack).iloc[1:]
    results = compare_results(pack, actual)
    first = results.iloc[0]
    assert first["status"] == MISSING and first["likely_cause"] == CAUSE_MISSING
    assert int((results["status"] == MISSING).sum()) == 1


def test_sample_engine_results_have_deliberate_errors(pack):
    actual = sample_actual_results(pack)
    results = compare_results(pack, actual)
    counts = results["status"].value_counts()
    assert counts[PASS] > 0.85 * len(pack)
    assert counts[FAIL] >= 20 and counts.get(MISSING, 0) >= 1
    assert (results.loc[results["status"] != PASS, "likely_cause"].str.len() > 0).all()
    causes = set(cause_counts(results)["likely_cause"])
    assert {"Outdated rate", "Missing reverse charge", "Product category not mapped to the reduced rate"} <= causes
    assert any(c.startswith("Wrong place of supply") for c in causes)


def test_sample_file_is_in_sync_with_the_generator(pack):
    committed = pd.read_csv(SAMPLE_FILE, dtype=str).fillna("")
    fresh = sample_actual_results(pack).astype(str)
    fresh["actual_rate"] = fresh["actual_rate"].map(lambda v: f"{float(v):g}")
    committed["actual_rate"] = committed["actual_rate"].map(lambda v: f"{float(v):g}")
    assert committed[["scenario_id", "actual_tax_code", "actual_rate", "actual_reverse_charge"]].values.tolist() == \
        fresh[["scenario_id", "actual_tax_code", "actual_rate", "actual_reverse_charge"]].values.tolist()


def test_single_country_pack_with_sample():
    pack = generate_pack(["IE"])
    results = compare_results(pack, sample_actual_results(pack))
    summary = summarize(results)
    assert list(summary["reporting_country"]) == ["IE"]
    assert summary.loc[0, "scenarios"] == len(pack)
    assert 0 < summary.loc[0, "pass_rate"] < 100


# ---------------------------------------------------------------------------
# Input normalisation and files
# ---------------------------------------------------------------------------
def test_normalize_accepts_engine_column_names():
    raw = pd.DataFrame(
        {"Scenario ID": ["PL-001-DOM-STD", "PL-002-DOM-RED8"], "Tax Code": ["ao23", "AO08"],
         "Rate": ["23%", "8,0"], "RC flag": ["no", "x"]}
    )
    out = normalize_actual(raw)
    assert list(out.columns) == ["scenario_id", "actual_tax_code", "actual_rate", "actual_reverse_charge"]
    assert out["actual_tax_code"].tolist() == ["AO23", "AO08"]
    assert out["actual_rate"].tolist() == [23.0, 8.0]
    assert out["actual_reverse_charge"].tolist() == [False, True]


def test_normalize_requires_scenario_id():
    with pytest.raises(ValueError):
        normalize_actual(pd.DataFrame({"tax_code": ["AO23"]}))


def test_load_actual_csv_and_excel(tmp_path, pack):
    actual = _perfect_actual(pack)
    csv_path = tmp_path / "engine.csv"
    actual.to_csv(csv_path, index=False, sep=";")
    xlsx_path = tmp_path / "engine.xlsx"
    actual.to_excel(xlsx_path, index=False)
    for path in (csv_path, xlsx_path):
        loaded = load_actual(path)
        assert len(loaded) == len(pack)
        assert (compare_results(pack, loaded)["status"] == PASS).all()


def test_scenario_pack_exports(pack):
    data = scenario_pack_excel(pack)
    sheets = pd.read_excel(io.BytesIO(data), sheet_name=None)
    assert set(sheets) == {"Scenarios", "Actual_results", "About"}
    assert len(sheets["Scenarios"]) == len(pack)
    assert list(sheets["Actual_results"].columns) == ["scenario_id", "actual_tax_code", "actual_rate", "actual_reverse_charge"]
    assert "2026-12-06" in sheets["About"].to_string()
    csv = pd.read_csv(io.BytesIO(scenario_pack_csv(pack)), encoding="utf-8-sig")
    assert len(csv) == len(pack)


def test_test_report_excel(tmp_path, pack):
    results = compare_results(pack, sample_actual_results(pack))
    path = tmp_path / "report.xlsx"
    data = write_test_report(results, path)
    assert path.read_bytes() == data
    sheets = pd.read_excel(io.BytesIO(data), sheet_name=None)
    assert set(sheets) == {"Summary", "Results", "Failures", "Causes", "About"}
    assert len(sheets["Summary"]) == 27
    assert len(sheets["Failures"]) == int((results["status"] != PASS).sum())
