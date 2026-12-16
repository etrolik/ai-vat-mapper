"""v3.6.1: per-line Intrastat decision, flow derivation, net mass / UoM, invoice completeness and kg reconciliation."""

from __future__ import annotations

import ast
import io
from collections import Counter
from pathlib import Path

import pandas as pd
import pytest
from openpyxl import load_workbook

from vat_mapper.intrastat import completeness as cmp
from vat_mapper.intrastat import decision as dec
from vat_mapper.intrastat import erp_fields as ef
from vat_mapper.intrastat import mass
from vat_mapper.intrastat.pipeline import SAMPLE_PRIOR_YEAR, run_intrastat, run_sample
from vat_mapper.intrastat.report import write_intrastat_report
from vat_mapper.intrastat.schema import normalize_lines

BASE = {
    "document_id": "D1", "line_no": "10", "flow": "dispatch", "document_date": "2026-11-05", "reporting_country": "DE",
    "partner_country": "FR", "partner_vat_id": "FR11123456782", "cn8": "84713000", "description": "Laptop",
    "net_mass_kg": "22", "supplementary_qty": "10", "invoice_value": "9800", "currency": "EUR",
    "nature_of_transaction": "11", "delivery_terms": "DAP", "mode_of_transport": "3", "country_of_origin": "CN",
    "material_id": "M-1", "partner_id": "C-1", "process": "OTC", "vat_tax_code": "A1", "esl_flag": "Y",
}
OBLIGED = {("DE", "dispatch"): 5e6, ("DE", "arrival"): 5e6}


def run(*overrides, drop=(), prior=OBLIGED, **kw):
    rows = [{**BASE, "document_id": f"D{i + 1}", **o} for i, o in enumerate(overrides or ({},))]
    frame = pd.DataFrame(rows).drop(columns=list(drop))
    return run_intrastat(frame, prior_year=prior, **kw)


def decision_of(result, i=0):
    row = result.lines.iloc[i]
    return row["intrastat_decision"], row["decision_reason"]


@pytest.fixture(scope="module")
def sample():
    return run_sample()[0]


# ---------------------------------------------------------------- flow derivation
@pytest.mark.parametrize("value,kind", [
    ("F2", "sale"), ("Billing (F2)", "sale"), ("Outbound delivery", "sale"), ("Goods receipt (101)", "purchase"),
    ("Vendor invoice", "purchase"), ("641", "transfer_out"), ("Stock transfer in (101)", "transfer_in"),
    ("Customer return (651)", "return_in"), ("Return to vendor (122)", "return_out"), ("RMA", "return_in"),
    ("Service", "service"), ("Faktura sprzedaży", "sale"), ("Przyjęcie towaru PZ", "purchase"), ("IO", "transfer"), ("", ""),
])
def test_doc_kind(value, kind):
    assert dec.doc_kind(value) == kind


def test_flow_derived_from_document_type_when_column_missing():
    r = run({"document_type": "Goods receipt (101)", "process": ""}, drop=("flow",))
    assert r.ok, r.input_errors
    row = r.lines.iloc[0]
    assert row["flow"] == "arrival" and row["flow_source"] == "document_type"
    assert row["intrastat_decision"] == "ARRIVAL_REQUIRED"
    assert "derived from the document type" in row["decision_reason_text"]


def test_flow_derived_from_ship_countries_and_process():
    r = run({"flow": "", "process": "", "ship_from_country": "FR", "ship_to_country": "DE"}, {"flow": "", "process": "STP"})
    assert list(r.lines["flow"]) == ["arrival", "arrival"]
    assert list(r.lines["flow_source"]) == ["ship", "process"]


def test_flow_required_when_not_derivable():
    r = run({"process": ""}, drop=("flow", "process"))
    assert not r.ok and any("flow" in e for e in r.input_errors)


def test_flow_mismatch_finding_and_manual_check():
    r = run({"document_type": "Goods receipt (101)"})
    f = r.findings
    hit = f[f["check_id"] == "FLOW_DOC_TYPE_MISMATCH"]
    assert len(hit) == 1 and hit.iloc[0]["severity"] == "ERROR" and hit.iloc[0]["root_cause"] == "Customizing / mapping"
    assert "BWART" in hit.iloc[0]["where_to_fix"]
    assert decision_of(r) == ("CHECK_MANUALLY", "FLOW_CONFLICT")


def test_unrecognised_flow_is_not_overwritten():
    r = run({"flow": "sideways"})
    assert "FLOW_INVALID" in set(r.findings["check_id"])
    assert decision_of(r) == ("CHECK_MANUALLY", "FLOW_UNKNOWN")


# ---------------------------------------------------------------- decisions
@pytest.mark.parametrize("override,reason", [
    ({"document_type": "Service", "cn8": "", "net_mass_kg": "", "supplementary_qty": ""}, "SERVICE"),
    ({"partner_country": "DE"}, "DOMESTIC"),
    ({"partner_country": "GB"}, "NON_EU"),
    ({"ship_from_country": "FR", "ship_to_country": "IT"}, "NO_MOVEMENT"),
    ({"process": "REP"}, "REPAIR"),
    ({"description": "Laptop sent for repair"}, "REPAIR"),
])
def test_not_applicable(override, reason):
    assert decision_of(run(override)) == ("NOT_APPLICABLE", reason)


def test_required_dispatch_and_el_partner():
    r = run({}, {"partner_country": "EL", "partner_vat_id": "EL123456783"})
    assert decision_of(r, 0) == ("DISPATCH_REQUIRED", "REQUIRED")
    assert decision_of(r, 1)[0] == "DISPATCH_REQUIRED"
    assert r.lines.iloc[0]["decision_text"] == "Intrastat required – Dispatch (sale of goods to another EU country)"


def test_no_goods_without_doc_type_needs_manual_check():
    assert decision_of(run({"cn8": "", "net_mass_kg": "", "supplementary_qty": ""})) == ("CHECK_MANUALLY", "SERVICE_OR_MISSING_CN8")


def test_triangulation_without_ship_countries_needs_manual_check():
    assert decision_of(run({"triangulation": "Y"})) == ("CHECK_MANUALLY", "TRIANGULATION")


def test_threshold_below_and_prior_year():
    below = run({}, prior=None)  # 9 800 EUR is far below the DE threshold
    assert decision_of(below) == ("BELOW_THRESHOLD", "BELOW")
    assert below.lines.iloc[0]["decision_text"].startswith("Below threshold – no declaration required")
    assert decision_of(run({}))[0] == "DISPATCH_REQUIRED"


def test_threshold_triggered_month_splits_periods():
    r = run({"document_date": "2026-10-05", "invoice_value": "600000"}, {"document_date": "2026-11-05", "invoice_value": "600000"}, prior=None)
    assert decision_of(r, 0) == ("BELOW_THRESHOLD", "BEFORE_TRIGGER")
    assert decision_of(r, 1) == ("DISPATCH_REQUIRED", "REQUIRED")
    assert "2026-11" in r.lines.iloc[0]["decision_reason_text"]


def test_arrivals_not_collected_in_estonia():
    r = run({"flow": "arrival", "reporting_country": "EE", "partner_country": "FI", "process": "STP", "currency": "EUR"})
    assert decision_of(r) == ("NOT_APPLICABLE", "ARRIVALS_NOT_COLLECTED")


@pytest.mark.parametrize("ob,trigger,period,expected", [
    ("Obligated all year (prior-year value above threshold)", None, "2026-01", ("required", "REQUIRED")),
    ("Obligated (no exemption threshold)", None, "2026-01", ("required", "REQUIRED_NO_EXEMPTION")),
    ("Obligated from 2026-11", "2026-11", "2026-10", ("below", "BEFORE_TRIGGER")),
    ("Obligated next year (current-year value above threshold; threshold based on previous year)", "2026-05", "2026-06", ("below", "NEXT_YEAR")),
    ("Below threshold", None, "2026-06", ("below", "BELOW")),
    ("Selection by notification", None, "2026-06", ("check", "NOTIFICATION")),
    ("No threshold data - to verify", None, "2026-06", ("check", "THRESHOLD_UNKNOWN")),
    ("Monthly statistical list from the quarter after 2026Q2", "2026Q2", "2026-05", ("below", "BEFORE_TRIGGER")),
    ("Monthly statistical list from the quarter after 2026Q2", "2026Q2", "2026-08", ("required", "REQUIRED")),
])
def test_threshold_interplay(ob, trigger, period, expected):
    assert dec._from_threshold(ob, trigger, period)[:2] == expected


def test_decision_summary_and_polish(sample):
    summ = dec.decision_summary(sample.lines, "pl")
    assert {"Przywóz wymagany", "Wywóz wymagany", "Poniżej progu", "Nie dotyczy", "Do sprawdzenia"} <= set(summ.columns)
    assert int(summ["total"].sum()) == len(sample.lines)
    pl = dec.localize(sample.lines, "pl")
    assert pl["decision_text"].str.startswith("Intrastat wymagany").any()
    assert (pl["decision_reason_text"] != sample.lines["decision_reason_text"]).all()


# ---------------------------------------------------------------- texts EN / PL
@pytest.mark.parametrize("texts", [dec.TEXTS, mass.TEXTS, cmp.TEXTS])
def test_texts_have_full_polish_translation(texts):
    assert set(texts["en"]) == set(texts["pl"])
    same = [k for k in texts["en"] if texts["en"][k] == texts["pl"][k] and k not in ("short_NOT_APPLICABLE",)]
    assert not [k for k in same if len(texts["en"][k]) > 4 and k not in ("kg_MATCH",)], same


def test_new_checks_have_polish_texts():
    from vat_mapper.intrastat.checks import CHECK_TEXT_PL
    for spec in list(mass.MASS_CHECKS.values()) + list(cmp.CMP_CHECKS.values()):
        assert spec[1] and spec[5] and spec[1] != spec[0] and spec[5] != spec[4]
    assert {"FLOW_DOC_TYPE_MISMATCH", "SERVICE_LINE"} <= set(CHECK_TEXT_PL)  # v3.10.0 added the CN8 / VAT ID checks


def _app_update_keys(lang: str) -> list[str]:
    tree = ast.parse(Path(__file__).resolve().parent.parent.joinpath("app.py").read_text(encoding="utf-8"))
    keys = []
    for node in ast.walk(tree):
        if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "update"
                and isinstance(node.func.value, ast.Subscript) and getattr(node.func.value.slice, "value", None) == lang
                and node.args and isinstance(node.args[0], ast.Dict)):
            keys += [k.value for k in node.args[0].keys if isinstance(k, ast.Constant)]
        if isinstance(node, ast.Assign) and any(getattr(t, "id", "") == "T" for t in node.targets) and isinstance(node.value, ast.Dict):
            for k, v in zip(node.value.keys, node.value.values):
                if isinstance(k, ast.Constant) and k.value == lang and isinstance(v, ast.Dict):
                    keys += [kk.value for kk in v.keys if isinstance(kk, ast.Constant)]
    return keys


def test_app_translation_keys_unique_and_bilingual():
    en, pl = _app_update_keys("en"), _app_update_keys("pl")
    for keys in (en, pl):
        dup = [k for k, n in Counter(keys).items() if n > 1 and (k.startswith("is") or "map_title" in k)]
        assert not dup, dup
    new_en = {k for k in en if k.startswith("isd_")}
    assert len(new_en) > 30 and new_en == {k for k in pl if k.startswith("isd_")}


def test_app_injects_module_texts():
    src = Path(__file__).resolve().parent.parent.joinpath("app.py").read_text(encoding="utf-8")
    for prefix in ('f"isx_{k}"', 'f"ism_{k}"', 'f"isc_{k}"', 'f"isk_{_cid}"'):
        assert prefix in src


# ---------------------------------------------------------------- net mass
def m(**kw):
    row = {"quantity": 10, "quantity_uom": "PC", "base_uom": "PC", "uom_numerator": None, "uom_denominator": None,
           "net_weight_per_unit": 2.0, "gross_weight_per_unit": 2.5, "weight_unit": "KG", "net_mass_kg": 20.0, **kw}
    return mass.classify(row, mass.expected_mass(row))


@pytest.mark.parametrize("kw,cause", [
    ({}, "OK"), ({"net_mass_kg": 25.0}, "GROSS_USED"), ({"net_mass_kg": 20000.0}, "WEIGHT_UNIT"),
    ({"net_weight_per_unit": 2000.0, "gross_weight_per_unit": 2500.0, "weight_unit": "G", "net_mass_kg": 20000.0}, "WEIGHT_UNIT"),
    ({"weight_unit": "LB", "net_weight_per_unit": 2.0, "gross_weight_per_unit": None, "net_mass_kg": 20.0}, "WEIGHT_UNIT"),
    ({"quantity": 5, "quantity_uom": "BOX", "uom_numerator": 2, "net_mass_kg": 5.0}, "UOM_CONVERSION"),
    ({"quantity": 5, "quantity_uom": "BOX", "uom_numerator": 2, "net_mass_kg": 10.0, "gross_weight_per_unit": None}, "UOM_CONVERSION"),
    ({"quantity": 5, "quantity_uom": "BOX", "net_mass_kg": 5.0}, "UOM_CONVERSION"),
    ({"net_mass_kg": 10.0, "gross_weight_per_unit": None}, "QTY_AS_KG"),
    ({"net_weight_per_unit": 0.0, "gross_weight_per_unit": None, "net_mass_kg": 0.0}, "NET_WEIGHT_MISSING"),
    ({"net_mass_kg": 20.6}, "ROUNDING"), ({"net_mass_kg": 33.0, "gross_weight_per_unit": None}, "OTHER"),
    ({"quantity": None}, "NOT_COMPUTABLE"),
])
def test_mass_cause(kw, cause):
    assert m(**kw) == cause


def test_expected_mass_box_conversion_and_tolerance():
    row = {"quantity": 5, "quantity_uom": "BOX", "base_uom": "PC", "uom_numerator": 4, "uom_denominator": 1,
           "net_weight_per_unit": 180, "weight_unit": "G"}
    exp = mass.expected_mass(row)
    assert exp["qty_base"] == 20 and exp["expected_net_kg"] == pytest.approx(3.6)
    assert mass.classify({**row, "net_mass_kg": 3.9}, exp, abs_kg=0.5, pct=2) == "OK"
    assert mass.classify({**row, "net_mass_kg": 3.9}, exp, abs_kg=0.1, pct=1) == "ROUNDING"


def test_sample_mass_findings_and_summary(sample):
    f = sample.findings
    got = set(f.loc[f["document_id"] == "9000140", "check_id"])
    assert {"MASS_UOM_CONVERSION", "MASS_WEIGHT_UNIT", "MASS_GROSS_USED", "SUPP_UNIT_WRONG_UOM"} <= got
    s = sample.mass.set_index(["reporting_country", "flow"]).loc[("DE", "dispatch")]
    assert s["over_reported_kg"] > 17000 and s["under_reported_kg"] == pytest.approx(-39.0)


def test_kg_per_unit_outlier():
    rows = [{"document_id": f"D{i}", "quantity": "10", "quantity_uom": "PC", "base_uom": "PC", "net_mass_kg": "20",
             "material_id": "M-9"} for i in range(4)]
    rows.append({"document_id": "D9", "quantity": "10", "quantity_uom": "PC", "base_uom": "PC", "net_mass_kg": "200", "material_id": "M-9"})
    lines = normalize_lines(pd.DataFrame([{**BASE, **r} for r in rows])).frame
    lines = mass.derive_mass(lines)
    lines["mass_cause"] = "OK"
    ids = {f["document_id"] for f in mass.mass_findings(lines) if f["check_id"] == "MASS_KG_PER_UNIT_OUTLIER"}
    assert ids == {"D9"}


# ---------------------------------------------------------------- completeness
def test_sample_completeness_findings(sample):
    f = sample.findings
    def docs(cid):
        return set(f.loc[f["check_id"] == cid, "document_id"])
    assert "9000140" in docs("CMP_NOT_REPORTED")
    assert "9000199" in docs("CMP_NO_SOURCE")
    assert "9000106" in docs("CMP_CN8_DIFF")
    assert "9000110" in docs("CMP_WRONG_CN8_AGGREGATION")
    assert "9000107" in docs("CMP_VALUE_DIFF")
    assert "9000114" in docs("CMP_NOT_REQUIRED_REPORTED")
    assert "9000142" in docs("DOCKEY_LINK_MISSING")
    assert docs("DOCKEY_AMBIGUOUS")
    for cid in ("CMP_NOT_REPORTED", "CMP_NO_SOURCE", "CMP_WRONG_CN8_AGGREGATION"):
        row = f[f["check_id"] == cid].iloc[0]
        assert row["root_cause"] and row["where_to_fix"]


def test_sample_invoice_status_and_keys(sample):
    inv = sample.completeness["invoices"].set_index("invoice_key")
    assert inv.at["9000150", "status"] == "COMPLETE" and inv.at["9000150", "matched_by"] == "invoice_no_cn8"
    assert inv.at["9000150", "invoice_number"] == "DE-2026-004711"  # invoice number differs from the document number
    assert inv.at["9000140", "status"] == "PARTIAL"
    assert inv.at["9000114", "status"] == "OVER"
    assert inv.at["9000199", "status"] == "NO_SOURCE"
    assert inv.at["9000119", "matched_by"] == "delivery_item"
    assert inv.at["9000101", "status"] == "NOT_REQUIRED"


def test_coverage(sample):
    cov = sample.completeness["coverage"].set_index(["reporting_country", "flow"])
    assert cov.at[("DE", "dispatch"), "coverage_pct"] < 100
    assert cov.at[("PL", "arrival"), "coverage_pct"] == 100


def test_not_reported_invoice_and_no_reported_file():
    r = run({}, {"document_id": "D2"}, reported=pd.DataFrame([{"document_id": "D1", "line_no": "10", "cn8": "84713000",
                                                               "invoice_value": "9800", "net_mass_kg": "22", "supplementary_qty": "10"}]))
    inv = r.completeness["invoices"].set_index("invoice_key")
    assert inv.at["D1", "status"] == "COMPLETE" and inv.at["D2", "status"] == "NOT_REPORTED"
    plain = run({})
    assert plain.completeness["have_reported"] is False and plain.completeness["invoices"].empty
    assert "decision_text" in plain.lines


def test_reported_without_keys_is_rejected():
    r = run({}, reported=pd.DataFrame([{"cn8": "84713000", "invoice_value": "1"}]))
    assert any("document key" in w for w in r.input_warnings)


# ---------------------------------------------------------------- invoice kg reconciliation
def test_invoice_kg_match_and_difference(sample):
    kg = sample.completeness["kg_invoices"].set_index("invoice_key")
    assert kg.at["9000150", "status"] == "MATCH" and kg.at["9000150", "delivery_net_kg"] == 31
    assert kg.at["9000140", "status"] == "DIFFERENCE" and kg.at["9000140", "cn8_codes"] == 5
    assert set(kg.at["9000140", "causes"].split(", ")) == {"GROSS_USED", "MISSING_LINE", "UOM_CONVERSION", "WEIGHT_UNIT"}
    lines = sample.completeness["kg_lines"]
    assert lines.loc[(lines["invoice_key"] == "9000140") & (lines["line_no"] == "40"), "kg_cause"].item() == "MISSING_LINE"


def test_invoice_kg_tolerance():
    from vat_mapper.intrastat.pipeline import load_reported_sample, load_sample
    lines, _, _ = load_sample()
    r = run_intrastat(lines, prior_year=SAMPLE_PRIOR_YEAR, reported=load_reported_sample(), invoice_abs_kg=10.0, invoice_pct=0.0)
    kg = r.completeness["kg_invoices"].set_index("invoice_key")
    assert kg.at["9000150", "status"] == "MATCH"


def test_kg_drilldown_levels_and_polish(sample):
    d = cmp.kg_drilldown(sample.completeness, "en")
    sub = d[d["invoice_key"] == "9000140"]
    assert list(sub["level"]).count("Invoice") == 1 and list(sub["level"]).count("CN8") == 5 and list(sub["level"]).count("Line") == 5
    pl = cmp.kg_drilldown(sample.completeness, "pl")
    assert "Faktura" in set(pl["level"]) and "Brak pozycji" not in "".join(pl["cause"]) and "Pozycja nie została wykazana" in "".join(pl["cause"])


# ---------------------------------------------------------------- Excel, templates, presets
def test_report_has_new_sheets_with_description_row(sample):
    wb = load_workbook(io.BytesIO(write_intrastat_report(sample, lang="pl")))
    for name in ("Line_decisions", "Decision_summary", "Net_mass", "Net_mass_summary", "Completeness_invoices",
                 "Completeness_lines", "Coverage", "Invoice_kg_recon"):
        assert name in wb.sheetnames, name
    ws = wb["Invoice_kg_recon"]
    assert ws.cell(1, 1).value.startswith("Level") and ws.cell(2, 1).value == "level"
    ws = wb["Line_decisions"]
    header = [c.value for c in ws[2]]
    col = header.index("decision_text") + 1
    assert any(str(ws.cell(r, col).value).startswith("Intrastat wymagany") for r in range(3, ws.max_row + 1))


def test_input_template_has_new_fields_and_reported_template():
    ws = load_workbook(io.BytesIO(ef.template_excel("sap_ecc", "en"))).worksheets[0]
    names = [c.value for c in ws[2]]
    for code in ("FKART", "XBLNR", "BELNR", "VBELN_VL", "MBLNR", "VRKME", "MEINS", "UMREZ", "GEWEI", "BRGEW", "LIKP-NTGEW"):
        assert code in names, code
    desc = dict(zip(names, [c.value for c in ws[1]]))
    assert "(*)" in desc["flow"] and "not necessarily the invoice number" in desc["VBELN"]
    rep = load_workbook(io.BytesIO(cmp.reported_template_excel("pl"))).worksheets[0]
    assert rep.cell(2, 1).value == "document_id" and rep.cell(1, 1).value.startswith("Numer dokumentu")


def test_sap_document_keys_kept_separate():
    cols = ["VBELN", "POSNR", "XBLNR", "BELNR", "BUKRS", "GJAHR", "VBELN_VL", "POSNR_VL", "MBLNR", "FKART", "FKDAT",
            "T001-LAND1", "LAND1", "STAWN", "NETWR"]
    check = ef.field_check(cols, "sap_ecc")
    assert check["ok"], check["missing_why"]  # flow derived from FKART
    mp = check["mapping"]
    assert (mp["document_id"], mp["invoice_number"], mp["fi_document"], mp["delivery_id"], mp["material_document"]) == \
           ("VBELN", "XBLNR", "BELNR", "VBELN_VL", "MBLNR")


def test_oracle_invoice_number_and_generic_aliases():
    check = ef.field_check(["CUSTOMER_TRX_ID", "TRX_NUMBER", "DOC_SEQUENCE_VALUE", "SHIPMENT_REFERENCE", "MOVEMENT_TYPE",
                            "ENTITY_COUNTRY", "DESTINATION_TERRITORY_CODE", "COMMODITY_CODE", "DOCUMENT_LINE_EXT_VALUE"], "oracle_r12")
    assert check["ok"] and check["mapping"]["invoice_number"] == "TRX_NUMBER"
    norm = normalize_lines(pd.DataFrame([{**{k: v for k, v in BASE.items() if k != "document_id"}, "Invoice No": "FV/1/2026"}]))
    assert norm.ok and norm.frame.iloc[0]["document_id"] == "FV/1/2026" and norm.frame.iloc[0]["invoice_number"] == "FV/1/2026"
