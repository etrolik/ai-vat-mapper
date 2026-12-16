"""v3.10.0: offline VAT ID check digits, VIES client (network mocked) and the Intrastat hook."""

from __future__ import annotations

import io

import pandas as pd
import pytest
from openpyxl import load_workbook

from vat_mapper.intrastat.checks import validate_lines
from vat_mapper.intrastat.schema import normalize_lines
from vat_mapper.vatid import report, texts
from vat_mapper.vatid.checksum import (CHECKSUM_COUNTRIES, CHECKSUM_ERROR, FORMAT_ERROR, FULL, PARTIAL, UNKNOWN,
                                       VALID_FORMAT, normalize, validate)
from vat_mapper.vatid.vies import ERROR, INVALID, SKIPPED, VALID, ViesClient, offline_only

# Numbers with a correct check digit (published company numbers or synthetic numbers that satisfy the algorithm).
VALID_IDS = [
    "ATU12345675", "BE0123456749", "BG175074752", "BG7523169263", "CY10259033P", "CZ12345679", "CZ640903068",
    "DE123456788", "DE811115368", "DK13585628", "EE100931558", "EL094259216", "ESA28015865", "ESX1234567L",
    "ES12345678Z", "FI20774740", "FR11123456782", "FR40303265045", "HR33392005961", "HU12892312", "IE6388047V",
    "IE8Z49289F", "IE3628739UA", "IT00743110157", "LT119511515", "LT100001919017", "LU26375245", "LV40003521600",
    "MT11679112", "NL123456782B01", "NL004495445B01", "PL5260250995", "PL5260001200", "PT501964843", "RO18547290",
    "SE556188840401", "SI50223054", "SK2020273893", "XI980780684",
]


@pytest.mark.parametrize("vat", VALID_IDS)
def test_valid_check_digits(vat):
    r = validate(vat)
    assert r.status == VALID_FORMAT and r.checksum_applied, r


@pytest.mark.parametrize("vat", [v for v in VALID_IDS if v[-1].isdigit() and not v.startswith(("BE", "IE", "NL", "SE"))])
def test_changed_last_digit_is_a_checksum_error(vat):
    """A typo in the check digit is caught (BE / IE / NL / SE: check digit elsewhere - tested in test_offline_statuses)."""
    wrong = vat[:-1] + str((int(vat[-1]) + 1) % 10)
    assert validate(wrong).status == CHECKSUM_ERROR, wrong


@pytest.mark.parametrize("vat,status,reason", [
    ("", FORMAT_ERROR, "empty"), ("XX123", FORMAT_ERROR, "unknown_prefix"), ("FR123", FORMAT_ERROR, "bad_format"),
    ("DE12345678", FORMAT_ERROR, "bad_format"), ("PL5260250996", CHECKSUM_ERROR, "check_digit"),
    ("BE0123456748", CHECKSUM_ERROR, "check_digit"), ("IE6388047W", CHECKSUM_ERROR, "check_digit"),
    ("NL123456783B01", CHECKSUM_ERROR, "check_digit"), ("SE556188840501", CHECKSUM_ERROR, "check_digit"),
    ("QV999999999999", UNKNOWN, "unknown_partner"), ("CZ490101123", VALID_FORMAT, "no_check_digit"),
    ("LV01018012345", VALID_FORMAT, "no_check_digit"),
])
def test_offline_statuses(vat, status, reason):
    r = validate(vat)
    assert (r.status, r.reason) == (status, reason)


def test_normalize_and_greece_prefix():
    assert normalize(" pl 526-025-09.95 ") == "PL5260250995"
    assert validate("GR094259216").vat_id == "EL094259216"


def test_checksum_coverage_documented():
    assert len(CHECKSUM_COUNTRIES) == 28 and set(PARTIAL) == {"CZ", "LV"} and "FR" in FULL


# ------------------------------------------------------------------------------------------------ VIES client (mocked)
class FakeVies:
    """Transport stub: answers per vatNumber; a list of answers is consumed one call at a time."""

    def __init__(self, answers: dict):
        self.answers = {k: (list(v) if isinstance(v, list) else v) for k, v in answers.items()}
        self.calls: list[dict | None] = []

    def __call__(self, url, payload, timeout):
        self.calls.append(payload)
        if payload is None:
            return 200, {"vow": {"available": True}, "countries": [{"countryCode": "DE", "availability": "Available"}]}
        ans = self.answers.get(payload["vatNumber"], (200, {"valid": False, "requestDate": "2026-12-16T09:00:00Z"}))
        if isinstance(ans, list):
            ans = ans.pop(0) if len(ans) > 1 else ans[0]
        if isinstance(ans, BaseException):
            raise ans
        return ans


def ok(name="ACME SA", addr="MAIN STREET 1\n00-001 CITY", ident=""):
    return 200, {"valid": True, "name": name, "address": addr, "requestDate": "2026-12-16T09:00:00.000Z", "requestIdentifier": ident}


def err(code, status=200):
    return status, {"actionSucceed": False, "errorWrappers": [{"error": code}]}


def client(fake, **kw):
    sleeps = []
    c = ViesClient(fake, sleep=sleeps.append, **kw)
    c.sleeps = sleeps
    return c


def test_valid_with_consultation_number_and_requester_payload():
    fake = FakeVies({"5260250995": ok(ident="WAPI123")})
    r = client(fake).check("PL5260250995", requester="DE 811115368")
    assert r.status == VALID and r.consultation_number == "WAPI123" and r.name == "ACME SA" and r.address == "MAIN STREET 1 00-001 CITY"
    assert fake.calls[0] == {"countryCode": "PL", "vatNumber": "5260250995", "requesterMemberStateCode": "DE", "requesterNumber": "811115368"}


def test_invalid_and_dashes_cleaned():
    fake = FakeVies({"123456788": (200, {"valid": False, "name": "---", "address": "---", "requestDate": "2026-12-16T09:00:00Z"})})
    r = client(fake).check("DE123456788")
    assert r.status == INVALID and r.name == "" and r.address == "" and r.request_date.startswith("2026-12-16")


def test_offline_errors_are_not_sent():
    fake = FakeVies({})
    res = client(fake).check_many(["PL5260250996", "FR123", "QV999999999999"])
    assert [r.status for r in res] == [SKIPPED] * 3 and fake.calls == []


def test_retry_with_backoff_then_success():
    fake = FakeVies({"5260250995": [err("MS_UNAVAILABLE"), err("MS_MAX_CONCURRENT_REQ"), ok()]})
    c = client(fake, backoff=1.0, min_interval=0)
    r = c.check("PL5260250995")
    assert r.status == VALID and r.attempts == 3 and c.sleeps[:2] == [1.0, 2.0]


def test_gives_up_after_retries_without_crashing():
    fake = FakeVies({"5260250995": [err("MS_UNAVAILABLE")]})
    c = client(fake, max_retries=2, min_interval=0)
    r = c.check("PL5260250995")
    assert r.status == ERROR and r.error_code == "MS_UNAVAILABLE" and r.attempts == 3 and r.offline_status == VALID_FORMAT


@pytest.mark.parametrize("failure,code", [(TimeoutError("timed out"), "TIMEOUT"), (OSError("connection refused"), "NETWORK_ERROR"),
                                          ((429, None), "HTTP_429"), ((503, None), "HTTP_5XX"), (RuntimeError("boom"), "NETWORK_ERROR")])
def test_network_failures_become_error_states(failure, code):
    fake = FakeVies({"5260250995": [failure]})
    r = client(fake, max_retries=1, min_interval=0).check("PL5260250995")
    assert r.status == ERROR and r.error_code == code


def test_non_transient_error_is_not_retried():
    fake = FakeVies({"5260250995": [err("INVALID_REQUESTER_INFO")]})
    r = client(fake, min_interval=0).check("PL5260250995", requester="DE811115368")
    assert r.status == ERROR and r.error_code == "INVALID_REQUESTER_INFO" and len(fake.calls) == 1


def test_cache_and_ttl():
    now = [0.0]
    fake = FakeVies({"5260250995": ok()})
    c = ViesClient(fake, sleep=lambda s: None, clock=lambda: now[0], cache_ttl=100, min_interval=0)
    assert c.check("PL5260250995").source == "live"
    assert c.check("PL 5260250995").source == "cache" and len(fake.calls) == 1
    now[0] = 1000.0
    assert c.check("PL5260250995").source == "live" and len(fake.calls) == 2


def test_errors_are_not_cached():
    fake = FakeVies({"5260250995": [err("MS_UNAVAILABLE"), ok()]})
    c = client(fake, max_retries=0, min_interval=0)
    assert c.check("PL5260250995").status == ERROR
    assert c.check("PL5260250995").status == VALID


def test_throttle_waits_between_calls():
    now = [0.0]
    sleeps = []

    def sleep(s):
        sleeps.append(s)
        now[0] += s

    fake = FakeVies({})
    c = ViesClient(fake, sleep=sleep, clock=lambda: now[0], min_interval=0.5)
    c.check_many(["DE123456788", "DE811115368"])
    assert sleeps and sleeps[-1] == pytest.approx(0.5)


def test_batch_dedup_limit_and_progress():
    fake = FakeVies({})
    seen = []
    res = client(fake, min_interval=0).check_many(["DE123456788", "de 123456788", "DE811115368", "PL5260250995"],
                                                  progress=lambda d, t: seen.append((d, t)), limit=2)
    assert [r.vat_id for r in res] == ["DE123456788", "DE811115368"] and seen == [(1, 2), (2, 2)]


def test_status_endpoint():
    s = client(FakeVies({})).status()
    assert s["available"] and s["countries"] == {"DE": "Available"}


def test_offline_only_fallback():
    res = offline_only(["PL5260250995", "PL5260250996", "PL5260250995"])
    assert [(r.status, r.error_code) for r in res] == [(ERROR, "OFFLINE_MODE"), (SKIPPED, "OFFLINE_CHECKSUM_ERROR")]


# ------------------------------------------------------------------------------------------------ report / texts
def _results():
    fake = FakeVies({"5260250995": ok(ident="WAPI9"), "123456788": (200, {"valid": False, "requestDate": "2026-12-16T09:00:00Z"}),
                     "811115368": [err("MS_UNAVAILABLE")]})
    return client(fake, max_retries=0, min_interval=0).check_many(["PL5260250995", "DE123456788", "DE811115368", "PL5260250996", "FR123"])


@pytest.mark.parametrize("lang", ["en", "pl"])
def test_excel_with_evidence(lang):
    data = report.write_excel(_results(), lang)
    wb = load_workbook(io.BytesIO(data))
    assert wb.sheetnames == [texts.ui(k, lang) for k in ("sheet_results", "sheet_evidence", "sheet_about")]
    ev = list(wb[texts.ui("sheet_evidence", lang)].values)
    assert len(ev) == 3 and any("WAPI9" in str(c) for row in ev for c in row)


def test_kpis_and_localized_frame():
    res = _results()
    assert report.kpis(res) == {"total": 5, "valid": 1, "invalid": 1, "typo": 1, "format": 1, "error": 1}
    en = report.localized_frame(res, "en")
    pl = report.localized_frame(res, "pl")
    assert "VIES result" in en.columns and "Wynik VIES" in pl.columns
    assert set(en["VIES result"]) <= set(texts.STATUS["en"].values())


def test_texts_complete_in_both_languages():
    for table in (texts.UI, texts.STATUS, texts.OFFLINE, texts.REASON, texts.ERRORS, texts.SOURCE, texts.CAUSE):
        assert set(table["en"]) == set(table["pl"])


# ------------------------------------------------------------------------------------------------ Intrastat hook
def _line(**over):
    base = {"document_id": "D1", "line_no": "10", "flow": "dispatch", "document_date": "2026-11-10", "reporting_country": "DE",
            "partner_country": "FR", "partner_vat_id": "FR11123456782", "cn8": "84713000", "net_mass_kg": "20", "supplementary_qty": "10",
            "invoice_value": "9000", "currency": "EUR", "nature_of_transaction": "11", "delivery_terms": "DAP", "mode_of_transport": "3",
            "country_of_origin": "CN", "process": "OTC", "vat_tax_code": "E1", "esl_flag": "Y"}
    base.update(over)
    return normalize_lines(pd.DataFrame([base])).frame


def test_vies_invalid_is_error_on_dispatch():
    f = validate_lines(_line(), vies={"FR11123456782": {"status": "INVALID", "request_date": "2026-12-16T09:00:00Z"}})
    hit = f[f["check_id"] == "VAT_ID_VIES_INVALID"]
    assert len(hit) == 1 and hit.iloc[0]["severity"] == "ERROR" and hit.iloc[0]["root_cause"] == "Business partner master"
    assert "KNA1-STCEG" in hit.iloc[0]["where_to_fix"] and "2026-12-16" in hit.iloc[0]["message"]


def test_vies_invalid_is_warning_on_arrival_and_result_object_accepted():
    res = client(FakeVies({}), min_interval=0).check("FR11123456782")
    f = validate_lines(_line(flow="arrival", process="STP"), vies={res.vat_id: res})
    assert f.loc[f["check_id"] == "VAT_ID_VIES_INVALID", "severity"].tolist() == ["WARNING"]


def test_vies_unavailable_and_valid():
    f = validate_lines(_line(), vies={"FR11123456782": {"status": "ERROR"}})
    assert "VAT_ID_VIES_UNAVAILABLE" in set(f["check_id"])
    assert validate_lines(_line(), vies={"FR11123456782": {"status": "VALID"}}).empty


def test_checksum_error_takes_precedence_over_vies():
    f = validate_lines(_line(partner_vat_id="FR12123456782"), vies={"FR12123456782": {"status": "INVALID"}})
    assert set(f["check_id"]) == {"VAT_ID_CHECKSUM"}


def test_pipeline_passes_vies_results():
    from vat_mapper.intrastat.pipeline import load_sample, run_intrastat
    lines, esl, vat = load_sample()
    vies = {v: {"status": "INVALID"} for v in lines["partner_vat_id"].dropna().unique()}
    res = run_intrastat(lines, esl, vat, vies=vies)
    assert (res.findings["check_id"] == "VAT_ID_VIES_INVALID").sum() > 0
