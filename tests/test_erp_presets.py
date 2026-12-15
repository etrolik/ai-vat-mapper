"""ERP presets, description rows, robust parsing, smart auto-mapping and the field check (v3.5)."""

from __future__ import annotations

import io
import json
import time
from pathlib import Path

import pandas as pd
import pytest
from openpyxl import load_workbook

from vat_mapper.automap import (
    load_mapping_file, mapping_to_excel, mapping_to_json, name_score, profile_column, propose_mapping,
    suggest_with_llm,
)
from vat_mapper.erp_presets import (
    FOUND, FOUND_ALIAS, MAPPED, MISSING_OPTIONAL, MISSING_REQUIRED, OTHER_KEY, PRESETS, describe, detect_preset,
    field_check, field_check_excel, frame_to_csv, input_template_excel, mapping_table, read_table, to_external,
    to_internal,
)
from vat_mapper.io_utils import load_invoices
from vat_mapper.pipeline import map_invoices
from vat_mapper.regression import (
    PASS, compare_results, generate_pack, load_actual, normalize_actual, sample_actual_results, scenario_pack_csv,
    scenario_pack_excel, write_test_report,
)
from vat_mapper.tabular import FileProblem, parse_date, parse_number

DATA = Path(__file__).resolve().parent.parent / "data"
ERP = ["sap_ecc", "sap_s4", "oracle_11i", "oracle_r12"]
SUFFIX = {"sap_ecc": "sap_ecc", "sap_s4": "sap_s4", "oracle_11i": "oracle_11i", "oracle_r12": "oracle_fusion"}


@pytest.fixture(scope="module")
def generic_frame():
    return pd.read_csv(DATA / "sample_invoices_generic.csv", dtype=str).fillna("")


@pytest.fixture(scope="module")
def pl_pack():
    return generate_pack(["PL"])


def _key(lines):
    return [(l.invoice_id, l.line_no, l.transaction_type, l.document_date, l.supplier_country, l.customer_country,
             l.ship_from_country, l.ship_to_country, l.b2b_b2c, l.goods_or_services, l.description, l.net_amount,
             l.currency, l.counterparty_vat_id) for l in lines]


# ---------------------------------------------------------------------------
# Presets: real field names, one data structure
# ---------------------------------------------------------------------------
def test_preset_field_names_are_the_standard_ones():
    ecc, s4, o11, r12 = (PRESETS[k] for k in ERP)
    assert (ecc.code("invoice_id"), ecc.code("line_no"), ecc.code("suggested_tax_code"), ecc.code("counterparty_vat_id")) == (
        "BELNR", "BUZEI", "MWSKZ", "STCEG")
    assert ecc.code("ship_to_country") == "EGBLD" and ecc.code("ship_from_country") == "EGLLD"
    assert (s4.code("line_no"), s4.code("net_amount"), s4.code("currency")) == ("DOCLN", "WSL", "RWCUR")
    assert (o11.code("invoice_id"), o11.code("net_amount"), o11.code("currency"), o11.code("suggested_tax_code")) == (
        "TRX_NUMBER", "EXTENDED_AMOUNT", "INVOICE_CURRENCY_CODE", "TAX_CODE")
    assert (r12.code("suggested_tax_code"), r12.code("actual_reverse_charge"), r12.code("line_no")) == (
        "TAX_RATE_CODE", "SELF_ASSESSED_FLAG", "TRX_LINE_NUMBER")
    # concepts without a standard field keep the generic name and say why
    for p in (ecc, s4, o11, r12):
        assert p.code("b2b_b2c") == "b2b_b2c" and "b2b_b2c" in p.no_standard_field


def test_mapping_table_has_every_preset():
    table = mapping_table()
    assert list(table.columns) == ["description", "generic", *ERP]
    row = table[table["generic"] == "suggested_tax_code"].iloc[0]
    assert (row["sap_ecc"], row["oracle_11i"], row["oracle_r12"]) == ("MWSKZ", "TAX_CODE", "TAX_RATE_CODE")


# ---------------------------------------------------------------------------
# Round trip export -> import per preset (invoice lines and engine results)
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("preset", ["generic", *ERP])
@pytest.mark.parametrize("descriptions", [True, False])
@pytest.mark.parametrize("fmt", ["xlsx", "csv"])
def test_invoice_round_trip(tmp_path, generic_frame, preset, descriptions, fmt):
    expected = _key(load_invoices(DATA / "sample_invoices_generic.csv"))
    if fmt == "xlsx":
        path = tmp_path / "inv.xlsx"
        path.write_bytes(input_template_excel("invoice", preset, rows=generic_frame) if descriptions else b"")
        if not descriptions:
            to_external(generic_frame, preset).to_excel(path, index=False)
    else:
        path = tmp_path / "inv.csv"
        path.write_bytes(frame_to_csv(generic_frame, preset, descriptions=descriptions))
    frame, info = read_table(path)
    assert info["description_row"] is descriptions
    assert detect_preset(list(frame.columns), "invoice") == preset
    assert _key(load_invoices(path)) == expected  # auto-detect
    assert _key(load_invoices(path, preset=preset)) == expected


def test_value_maps_are_applied_both_ways(generic_frame):
    ecc = to_external(generic_frame, "sap_ecc")
    assert set(ecc["KOART"]) == {"D", "K"}
    r12 = to_external(generic_frame, "oracle_r12")
    assert set(r12["APPLICATION_ID"]) == {"222", "200"} and set(r12["PRODUCT_TYPE"]) == {"GOODS", "SERVICES"}
    back, check = to_internal(r12, "oracle_r12", "invoice")
    assert check["ok"] and set(back["transaction_type"]) == {"sale", "purchase"}
    assert set(back["goods_or_services"]) == {"goods", "services"}


@pytest.mark.parametrize("preset", ERP)
def test_engine_results_round_trip(tmp_path, pl_pack, preset):
    actual = sample_actual_results(pl_pack)
    expected = compare_results(pl_pack, actual)["status"].tolist()
    xlsx = tmp_path / "actual.xlsx"
    with pd.ExcelWriter(xlsx, engine="openpyxl") as writer:
        from vat_mapper.erp_presets import frame_to_sheet

        frame_to_sheet(writer, actual, "Actual_results", preset, descriptions=True)
    loaded = load_actual(xlsx)
    assert compare_results(pl_pack, loaded)["status"].tolist() == expected
    assert compare_results(pl_pack, load_actual(xlsx, preset=preset))["status"].tolist() == expected


@pytest.mark.parametrize("preset", ERP)
def test_scenario_pack_and_report_in_erp_names(pl_pack, preset):
    data = scenario_pack_excel(pl_pack, preset)
    wb = load_workbook(io.BytesIO(data))
    ws = wb["Actual_results"]
    descriptions = [c.value for c in ws[1]]
    codes = [c.value for c in ws[2]]
    assert descriptions[0] == describe("scenario_id") and codes[0] == PRESETS[preset].code("scenario_id")
    assert codes[1] == PRESETS[preset].code("actual_tax_code")
    assert wb["Scenarios"]["A3"].value == pl_pack["scenario_id"].iloc[0]
    # filling the template's own layout comes back in
    filled = pd.read_excel(io.BytesIO(data), sheet_name="Actual_results", header=1, dtype=str)
    assert len(filled) == len(pl_pack)
    csv = pd.read_csv(io.BytesIO(scenario_pack_csv(pl_pack, preset)), encoding="utf-8-sig")
    assert len(csv) == len(pl_pack)
    results = compare_results(pl_pack, sample_actual_results(pl_pack))
    report = load_workbook(io.BytesIO(write_test_report(results, None, preset)))
    header = [c.value for c in report["Results"][2]]
    assert PRESETS[preset].code("actual_tax_code") in header and "status" in header
    assert report["Results"]["A1"].value == describe("scenario_id")


def test_generic_exports_unchanged_by_default(pl_pack):
    wb = load_workbook(io.BytesIO(scenario_pack_excel(pl_pack)))
    assert wb["Actual_results"]["A1"].value == "scenario_id"


@pytest.mark.parametrize("preset", ERP)
def test_mapper_report_in_erp_names(tmp_path, preset):
    out = tmp_path / "r.xlsx"
    sample = DATA / f"sample_invoices_{SUFFIX[preset]}.csv"
    results, path, _ = map_invoices(sample, country="DE", mode="mock", output_path=out, preset=preset)
    wb = load_workbook(path)
    ws = wb["Mapped lines"]
    assert ws["A1"].value == describe("invoice_id") and ws["A2"].value == PRESETS[preset].code("invoice_id")
    header = [c.value for c in ws[2]]
    assert PRESETS[preset].code("suggested_tax_code") in header
    assert len(results) == 24
    summary = {r[0].value: r[1].value for r in wb["Summary"].iter_rows(min_row=4, max_row=11)}
    assert PRESETS[preset].label in summary["Field names / source system"]


# ---------------------------------------------------------------------------
# Bundled samples
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("preset", ERP)
def test_bundled_erp_samples(preset):
    inv = DATA / f"sample_invoices_{SUFFIX[preset]}.csv"
    frame, _ = read_table(inv)
    assert detect_preset(list(frame.columns), "invoice") == preset
    assert set(frame["is_example_data"]) == {"YES"}
    assert _key(load_invoices(inv)) == _key(load_invoices(DATA / "sample_invoices_generic.csv"))
    res = DATA / f"sample_tax_engine_results_{SUFFIX[preset]}.csv"
    pack = generate_pack()
    base = compare_results(pack, load_actual(DATA / "sample_tax_engine_results.csv"))["status"].tolist()
    assert compare_results(pack, load_actual(res))["status"].tolist() == base


def test_dynamics_like_sample_is_auto_mapped():
    path = DATA / "sample_invoices_dynamics_like.csv"
    frame, info = read_table(path)
    assert info["encoding"] == "cp1250" and info["delimiter"] == ";"
    assert detect_preset(list(frame.columns), "invoice") == OTHER_KEY
    _, check = to_internal(frame, "auto", "invoice")
    assert check["ok"] and check["extra_columns"] == ["DataAreaId"]
    assert _key(load_invoices(path)) == _key(load_invoices(DATA / "sample_invoices_generic.csv"))


# ---------------------------------------------------------------------------
# Field check
# ---------------------------------------------------------------------------
def test_field_check_missing_required_and_aliases(generic_frame):
    ecc = to_external(generic_frame, "sap_ecc").drop(columns=["KOART", "SGTXT"]).rename(columns={"BLDAT": "BUDAT"})
    ecc["BUKRS"] = "1000"
    ecc["ZZ_CUSTOM"] = "x"
    check = field_check(list(ecc.columns), "sap_ecc", "invoice")
    status = dict(zip(check["rows"]["internal_field"], check["rows"]["status"]))
    assert status["transaction_type"] == MISSING_REQUIRED and status["description"] == MISSING_REQUIRED
    assert status["document_date"] == FOUND_ALIAS  # BUDAT accepted for BLDAT
    assert status["invoice_id"] == FOUND
    assert not check["ok"] and any("KOART" in m for m in check["missing"])
    assert "sale vs purchase" in check["missing_why"]["transaction_type"]
    assert check["extra_columns"] == ["ZZ_CUSTOM"] and check["context_columns"] == ["BUKRS"]
    with pytest.raises(ValueError, match="missing required columns"):
        load_invoices(frame_to_csv(ecc, "generic"), filename="x.csv", preset="sap_ecc")
    xls = load_workbook(io.BytesIO(field_check_excel(check, "SAP ECC")))
    assert {"Field check", "Extra columns", "About"} <= set(xls.sheetnames)


def test_field_check_optional_missing(generic_frame):
    check = field_check(list(generic_frame.drop(columns=["currency"]).columns), "generic", "invoice")
    assert check["ok"]
    assert dict(zip(check["rows"]["internal_field"], check["rows"]["status"]))["currency"] == MISSING_OPTIONAL


def test_system_auto_detect():
    assert detect_preset(["BUKRS", "BELNR", "BUZEI", "MWSKZ", "WRBTR", "WAERS"]) == "sap_ecc"
    assert detect_preset(["RBUKRS", "BELNR", "DOCLN", "WSL", "RWCUR"]) == "sap_s4"
    assert detect_preset(["TRX_NUMBER", "LINE_NUMBER", "EXTENDED_AMOUNT", "INVOICE_CURRENCY_CODE"]) == "oracle_11i"
    assert detect_preset(["TRX_NUMBER", "TRX_LINE_NUMBER", "TAX_RATE_CODE", "SELF_ASSESSED_FLAG"]) == "oracle_r12"
    assert detect_preset(["invoice_id", "line_no", "net_amount"]) == "generic"
    assert detect_preset(["Foo", "Bar"]) == OTHER_KEY
    # a field check reports a mismatch between the selected and the detected system
    assert field_check(["XBLNR", "MWSKZ", "KBETR"], "oracle_r12", "actual")["detected_preset"] in {"sap_ecc", "sap_s4"}


# ---------------------------------------------------------------------------
# Description rows and messy files
# ---------------------------------------------------------------------------
def test_description_row_detection_with_and_without(tmp_path, generic_frame):
    with_desc = frame_to_csv(generic_frame, "sap_s4", descriptions=True)
    without = frame_to_csv(generic_frame, "sap_s4")
    f1, i1 = read_table(with_desc, "a.csv")
    f2, i2 = read_table(without, "b.csv")
    assert i1["description_row"] and not i2["description_row"]
    assert list(f1.columns) == list(f2.columns) and len(f1) == len(f2) == len(generic_frame)


def test_unknown_system_description_row_is_skipped():
    text = "Doc number;Posting text;Value\nDOCNO;TXT;VAL\nA1;Something long here;12,50\nA2;Other text here;7,00\n"
    frame, info = read_table(text.encode(), "x.csv")
    assert info["description_row"] and list(frame.columns) == ["DOCNO", "TXT", "VAL"]


def test_messy_csv_semicolon_decimal_comma_cp1250_title_and_empty_columns(generic_frame):
    messy = generic_frame.rename(columns={"description": "Opis pozycji – nazwa", "net_amount": "Kwota netto"}).copy()
    messy["Kwota netto"] = messy["Kwota netto"].map(lambda v: f"{float(v):,.2f}".replace(",", " ").replace(".", ","))
    messy["document_date"] = pd.to_datetime(messy["document_date"]).dt.strftime("%d.%m.%Y")
    messy.insert(3, "Unnamed", "")
    body = messy.to_csv(index=False, sep=";")
    text = "Zestawienie faktur – eksport z systemu\n\n" + body.replace("Laptops", "Laptopy żółte")
    data = text.encode("cp1250")
    frame, info = read_table(data, "messy.csv")
    assert info["encoding"] == "cp1250" and info["delimiter"] == ";" and info["title_rows"] == 1
    lines = load_invoices(data, preset="other", filename="messy.csv")
    assert lines[0].description.startswith("Laptopy żółte")
    assert lines[0].net_amount == 12000.0 and lines[0].document_date == "2026-11-02"


def test_excel_with_several_sheets_and_header_rows(tmp_path, generic_frame):
    path = tmp_path / "book.xlsx"
    with pd.ExcelWriter(path, engine="openpyxl") as writer:
        pd.DataFrame({"info": ["cover sheet"]}).to_excel(writer, sheet_name="Cover", index=False)
        to_external(generic_frame, "oracle_11i").to_excel(writer, sheet_name="Data", index=False, startrow=2)
    frame, info = read_table(path)
    assert info["sheet"] == "Data" and info["sheets"] == ["Cover", "Data"]
    assert detect_preset(list(frame.columns), "invoice") == "oracle_11i"
    assert len(load_invoices(path)) == len(generic_frame)
    frame_cover, _ = read_table(path, sheet="Cover")
    assert list(frame_cover.columns) == ["info"]


def test_parse_number_and_date():
    nums = parse_number(pd.Series(["1 234,56", "1.234,56", "1,234.56", "12,5", "(100)", "23%", "100.00-", "GEN-1", ""]))
    assert nums.tolist()[:7] == [1234.56, 1234.56, 1234.56, 12.5, -100.0, 23.0, -100.0]
    assert nums.isna().tolist()[7:] == [True, True]
    dates = parse_date(pd.Series(["2026-11-02", "02.11.2026", "20261102", "02-NOV-2026", "2026-11-02 00:00:00", "x"]))
    assert dates.tolist()[:5] == ["2026-11-02"] * 5 and pd.isna(dates.iloc[5])


def test_friendly_errors():
    with pytest.raises(FileProblem, match="Unsupported file type"):
        read_table(b"abc", "file.pdf")
    with pytest.raises(FileProblem, match="empty"):
        read_table(b"\n\n", "empty.csv")


# ---------------------------------------------------------------------------
# Smart auto-mapping
# ---------------------------------------------------------------------------
def test_automap_renamed_and_shuffled_headers(generic_frame):
    renamed = generic_frame.rename(columns={
        "invoice_id": "Rechnungsnummer", "line_no": "Pozycja", "transaction_type": "Direction",
        "document_date": "Invoice Date", "supplier_country": "Vendor Country", "customer_country": "Kraj nabywcy",
        "ship_from_country": "Dispatch country", "ship_to_country": "Bestimmungsland", "b2b_b2c": "Customer type",
        "goods_or_services": "Item type", "description": "Buchungstext", "net_amount": "Nettobetrag",
        "currency": "Waluta", "counterparty_vat_id": "USt-IdNr",
    })
    shuffled = renamed[list(reversed(renamed.columns))]
    proposals = {p["internal_field"]: p for p in propose_mapping(shuffled, "invoice")}
    expected = {"invoice_id": "Rechnungsnummer", "line_no": "Pozycja", "transaction_type": "Direction",
                "document_date": "Invoice Date", "supplier_country": "Vendor Country",
                "customer_country": "Kraj nabywcy", "ship_from_country": "Dispatch country",
                "ship_to_country": "Bestimmungsland", "b2b_b2c": "Customer type", "goods_or_services": "Item type",
                "description": "Buchungstext", "net_amount": "Nettobetrag", "currency": "Waluta",
                "counterparty_vat_id": "USt-IdNr"}
    assert {k: proposals[k]["file_column"] for k in expected} == expected
    assert all(proposals[k]["confidence"] >= 0.6 for k in expected)
    assert all(proposals[k]["reason"] for k in expected)


def test_automap_data_profiling_without_header_hints():
    frame = pd.read_csv(DATA / "sample_invoices.csv", dtype=str).fillna("")
    anon = frame.rename(columns={c: f"col{i}" for i, c in enumerate(frame.columns)})
    proposals = {p["internal_field"]: p for p in propose_mapping(anon, "invoice")}
    col = {c: f"col{i}" for i, c in enumerate(frame.columns)}
    for field in ("transaction_type", "document_date", "b2b_b2c", "goods_or_services", "description", "net_amount",
                  "currency", "counterparty_vat_id"):
        assert proposals[field]["file_column"] == col[field], field
    assert "VAT number" in proposals["counterparty_vat_id"]["reason"]
    # country columns are found by content but only with medium confidence (user confirms which is which)
    assert proposals["supplier_country"]["file_column"] in {col[c] for c in ("supplier_country", "customer_country", "ship_from_country", "ship_to_country")}
    assert proposals["supplier_country"]["confidence"] < 0.75 <= proposals["counterparty_vat_id"]["confidence"]


def test_profile_and_name_scores():
    p = profile_column(pd.Series(["PL5250001009", "DE123456789", "ATU12345678", "FR12345678901"]))
    assert p["vat_id"] == 1.0
    assert profile_column(pd.Series(["23", "8", "5", "0"]))["rate"] == 1.0
    assert profile_column(pd.Series(["Y", "N", "N"]))["flag"] == 1.0
    assert name_score("SellerCountryRegionId", "supplier_country")[0] >= 0.7
    assert name_score("Steuerkennzeichen", "actual_tax_code")[0] >= 0.9
    assert name_score("Foo", "net_amount")[0] == 0


def test_automap_engine_results_with_unusual_headers():
    path = DATA / "sample_tax_engine_results_dynamics_like.csv"
    frame, _ = read_table(path)
    proposals = {p["internal_field"]: p["file_column"] for p in propose_mapping(frame, "actual")}
    assert proposals == {"scenario_id": "TestCaseId", "actual_tax_code": "TaxCode", "actual_rate": "TaxPercentage",
                         "actual_reverse_charge": "ReverseCharge"}
    pack = generate_pack()
    base = compare_results(pack, load_actual(DATA / "sample_tax_engine_results.csv"))["status"].tolist()
    assert compare_results(pack, load_actual(path))["status"].tolist() == base


def test_confirmed_mapping_overrides_and_mapping_files(generic_frame):
    odd = generic_frame.rename(columns={"description": "Col A", "net_amount": "Col B"})
    mapping = {p["internal_field"]: p["file_column"] for p in propose_mapping(odd, "invoice")}
    mapping.update({"description": "Col A", "net_amount": "Col B"})
    check = field_check(list(odd.columns), OTHER_KEY, "invoice", mapping)
    assert check["ok"]
    assert dict(zip(check["rows"]["internal_field"], check["rows"]["status"]))["net_amount"] == MAPPED
    for blob, name in ((mapping_to_json(mapping, "invoice", "Dynamics 365 F&O"), "m.json"),
                       (mapping_to_excel(mapping, "invoice", "Dynamics 365 F&O"), "m.xlsx")):
        saved = load_mapping_file(blob, name)
        assert saved["fields"]["net_amount"] == "Col B" and saved["system"] == "Dynamics 365 F&O"
    lines = load_invoices(frame_to_csv(odd), preset=OTHER_KEY, mapping=saved["fields"], filename="odd.csv")
    assert len(lines) == len(generic_frame)
    with pytest.raises(ValueError, match="not a mapping file"):
        load_mapping_file(json.dumps({"x": 1}).encode(), "bad.json")
    # template in the user's own column names, descriptions above
    wb = load_workbook(io.BytesIO(input_template_excel("invoice", OTHER_KEY, mapping)))
    ws = wb["Template"]
    header = [c.value for c in ws[2]]
    assert "Col B" in header and ws.cell(1, header.index("Col B") + 1).value == describe("net_amount")


def test_llm_hint_is_optional_without_key(monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    assert suggest_with_llm(["a", "b"], "invoice", "SAP Business One") == {}


# ---------------------------------------------------------------------------
# Performance: large files stay fast (vectorised, profiling on a sample)
# ---------------------------------------------------------------------------
def test_50k_rows_read_mapped_and_checked_quickly():
    base = pd.read_csv(DATA / "sample_invoices_dynamics_like.csv", sep=";", encoding="cp1250", dtype=str)
    big = pd.concat([base] * 2100, ignore_index=True)
    data = big.to_csv(index=False, sep=";").encode("cp1250")
    start = time.perf_counter()
    frame, _ = read_table(data, "big.csv")
    out, check = to_internal(frame, "auto", "invoice")
    elapsed = time.perf_counter() - start
    assert len(out) == 50_400 and check["ok"]
    assert elapsed < 10, f"took {elapsed:.1f}s"
