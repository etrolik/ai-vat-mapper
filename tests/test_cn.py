"""v3.10.0: CN8 validation against the bundled Combined Nomenclature 2026 / 2027."""

from __future__ import annotations

import io

import pandas as pd
import pytest
from openpyxl import load_workbook

from vat_mapper.cn import nomenclature as N
from vat_mapper.cn import report, texts
from vat_mapper.intrastat.reference import cn8_sample


def test_bundled_data_complete():
    assert len(N.codes(2026)) == 9791 and len(N.codes(2027)) == 9809
    su = {r["su"] for r in N.codes(2026).values()} - {""}
    assert su <= set(N.units()), su - set(N.units())
    assert all(r["desc_en"] and r["desc_pl"] for r in N.codes(2026).values())
    assert len(N.correlation(2025)) == 29 and len(N.correlation(2026)) >= 40


def test_previous_sample_codes_exist_with_same_unit():
    for code, row in cn8_sample().items():
        res = N.check_code(code, 2026)
        assert res.status == N.VALID and res.su == row["supplementary_unit"], code


@pytest.mark.parametrize("code,year,status", [
    ("84713000", 2026, N.VALID), ("8471 30 00", 2026, N.VALID), ("8471.30.00", 2027, N.VALID),
    ("28419085", 2026, N.EXPIRED), ("02013000", 2027, N.EXPIRED), ("02013010", 2026, N.NOT_YET_VALID),
    ("73181599", 2026, N.NOT_IN_CN), ("847130", 2026, N.FORMAT), ("84713000", 2024, N.YEAR_NOT_BUNDLED),
])
def test_statuses(code, year, status):
    assert N.check_code(code, year).status == status


def test_successors_and_predecessors():
    assert N.check_code("28419085", 2026).successors == [("28419040", False), ("28419070", False)]
    assert N.check_code("02013010", 2026).predecessors == [("02013000", False)]
    res = N.check_code("02013000", 2026)
    assert res.status == N.VALID and res.next_year_successors == [("02013010", False), ("02013090", False)]
    partial = N.check_code("85044085", 2026)
    assert partial.status == N.EXPIRED and ("85044084", True) in partial.successors


def test_supplementary_unit_checks():
    assert N.check_code("84713000", 2026, 5).supp_status == N.SUPP_OK
    assert N.check_code("84713000", 2026, "").supp_status == N.SUPP_MISSING
    assert N.check_code("72083900", 2026, "3").supp_status == N.SUPP_NOT_EXPECTED
    assert N.check_code("84713000", 2026).supp_status == N.SUPP_NA
    assert N.check_code("64041100", 2026).su == "pa" and N.check_code("22030001", 2026).su == "l"


def test_similar_codes_for_typos():
    res = N.check_code("73181599", 2026)
    assert res.similar and all(c.startswith("731815") for c in res.similar)


def test_leading_zero_and_float_input():
    assert N.normalize_code("4069099") == "04069099" and N.normalize_code("84713000.0") == "84713000"


def test_descriptions_in_both_languages():
    res = N.check_code("84713000", 2026)
    assert "Portable automatic data-processing machines" in res.desc("en")
    assert "Przenośne maszyny do automatycznego przetwarzania danych" in res.desc("pl")
    assert N.unit_label("p/st", "pl") == "szt. (liczba sztuk)" and N.unit_label("p/st", "en") == "p/st (number of items)"


def test_find_by_prefix_and_words():
    assert set(N.find("847130", 2026)["cn8"]) == {"84713000"}
    assert "84713000" in set(N.find("portable data-processing", 2026, "en")["cn8"])
    assert "84713000" in set(N.find("przenośne maszyny", 2026, "pl")["cn8"])


def test_check_frame_with_dates_and_quantities():
    frame = pd.DataFrame({"cn8": ["02013000", "02013000", "84713000"], "date": ["2026-12-20", "2027-01-10", "2026-05-01"], "q": ["", "", ""]})
    out = N.check_frame(frame, date_col="date", qty_col="q")
    assert list(out["status"]) == ["VALID", "EXPIRED", "VALID"] and list(out["cn_year"]) == [2026, 2027, 2026]
    assert out.loc[2, "supplementary_check"] == "MISSING" and out.loc[1, "successors"] == "02013010, 02013090"


@pytest.mark.parametrize("lang", ["en", "pl"])
def test_excel_export(lang):
    checked = N.check_frame(pd.DataFrame({"cn8": ["84713000", "28419085", "73181599"]}))
    wb = load_workbook(io.BytesIO(report.write_excel(checked, lang)))
    ws = wb[texts.ui("sheet_results", lang)]
    rows = list(ws.values)
    assert rows[0][0] == texts.ui("c_input", lang) and len(rows) == 4
    assert texts.STATUS[lang]["EXPIRED"] in {c for r in rows for c in r}
    assert texts.ui("sheet_about", lang) in wb.sheetnames


def test_kpis():
    checked = N.check_frame(pd.DataFrame({"cn8": ["84713000", "28419085", "847130"], "q": ["", "", ""]}), qty_col="q")
    assert report.kpis(checked) == {"total": 3, "valid": 1, "problem": 2, "supp": 1}


def test_texts_complete_in_both_languages():
    for table in (texts.UI, texts.STATUS, texts.SUPP, texts.CAUSE):
        assert set(table["en"]) == set(table["pl"])


def test_intrastat_sample_cn8_all_valid_in_cn2026():
    """The bundled Intrastat example uses real CN 2026 codes (except the intended HS6-only scenario)."""
    from vat_mapper.intrastat.pipeline import load_sample
    lines = load_sample()[0]
    bad = {c for c in lines["cn8"].dropna() if len(str(c)) == 8 and N.check_code(c, 2026).status != N.VALID}
    assert bad == set()
