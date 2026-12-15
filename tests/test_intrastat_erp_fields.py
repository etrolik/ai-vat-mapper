"""Intrastat ERP presets (v3.6): field check, auto-mapping, templates and reading ERP headers."""

from __future__ import annotations

import io

import pandas as pd
import pytest
from openpyxl import load_workbook

from vat_mapper.intrastat import erp_fields as ef
from vat_mapper.intrastat.pipeline import SAMPLE_LINES, run_intrastat
from vat_mapper.intrastat.schema import read_any

PRESETS = ["generic", "sap_ecc", "sap_s4", "oracle_11i", "oracle_r12"]


def _sample():
    return read_any(str(SAMPLE_LINES))


@pytest.mark.parametrize("preset", PRESETS)
def test_sample_in_preset_layout_passes_field_check(preset):
    external = ef.sample_for(preset, _sample())
    check = ef.field_check(list(external.columns), preset)
    assert check["ok"], check["missing_why"]
    assert check["detected_preset"] in (preset, None) or preset.startswith(check["detected_preset"][:3])


@pytest.mark.parametrize("preset", ["sap_ecc", "oracle_r12"])
def test_detect_preset_from_headers(preset):
    external = ef.sample_for(preset, _sample())
    assert ef.detect_preset(list(external.columns))[:3] == preset[:3]


@pytest.mark.parametrize("preset", PRESETS)
def test_template_has_description_row_above_field_names(preset):
    data = ef.template_excel(preset, "en")
    ws = load_workbook(io.BytesIO(data)).worksheets[0]
    descriptions = [c.value for c in ws[1]]
    names = [c.value for c in ws[2]]
    assert all(descriptions) and all(names)
    assert any(str(d).endswith("*") or "*" in str(d) for d in descriptions)
    back = read_any(_NamedBytes(data, "template.xlsx"))
    assert list(back.columns) == names


class _NamedBytes(io.BytesIO):
    def __init__(self, data: bytes, name: str):
        super().__init__(data)
        self.name = name


def test_template_round_trip_runs_the_analysis():
    data = ef.template_excel("sap_s4", "pl", example=ef.sample_for("sap_s4", _sample()))
    frame = read_any(_NamedBytes(data, "t.xlsx"))
    check = ef.field_check(list(frame.columns), "sap_s4")
    assert check["ok"]
    result = run_intrastat(ef.apply_mapping(frame, check["mapping"]))
    assert len(result.lines) == len(frame) > 0


def test_missing_required_field_is_reported_with_reason():
    external = ef.sample_for("sap_ecc", _sample()).drop(columns=["STAWN"])
    check = ef.field_check(list(external.columns), "sap_ecc")
    assert not check["ok"] and check["missing_why"]


def test_auto_mapping_for_unknown_headers():
    frame = _sample().rename(columns=lambda c: f"My {c.replace('_', ' ').title()}")
    proposals = ef.propose_mapping(frame)
    assert proposals and all({"internal_field", "file_column"} <= set(p) for p in proposals)
    mapped = {p["internal_field"] for p in proposals if p.get("file_column")}
    assert {"cn8", "partner_country"} & mapped


def test_polish_descriptions_exist():
    assert ef.describe("cn8", "pl") != ef.describe("cn8", "en")


def test_read_any_skips_description_row_for_oracle_headers():
    external = ef.sample_for("oracle_r12", _sample())
    header = list(external.columns)
    buf = io.StringIO()
    buf.write(";".join(f"desc {i}" for i in range(len(header))) + "\n")
    external.to_csv(buf, sep=";", index=False)
    frame = read_any(_NamedBytes(buf.getvalue().encode(), "oracle.csv"))
    assert list(frame.columns) == header
    assert len(frame) == len(external)
