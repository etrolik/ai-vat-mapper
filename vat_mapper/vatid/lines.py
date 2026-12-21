"""VAT ID checks on VAT report lines (v3.11.0): the mapper results and the VAT register of the VAT-Intrastat sync.

Reuses the offline check (format + national check digits, checksum.py) and the VIES result shape (vies.py).
For every line where the counterparty VAT ID matters the offline check always runs; a live VIES result can be
passed in (dict vat_id -> ViesResult or its dict). Nothing here calls the network by itself.
"""

from __future__ import annotations

from typing import Iterable

import pandas as pd

from vat_mapper.vatid.checksum import CHECKSUM_ERROR, FORMAT_ERROR, UNKNOWN, VALID_FORMAT, normalize, validate

ERROR, WARNING, INFO, OK = "ERROR", "WARNING", "INFO", "OK"

# treatment (mapper rule engine) -> severity of an invalid / missing VAT ID
MAPPER_RELEVANT = {
    "wdt": ERROR,                      # zero-rated intra-EU supply of goods
    "triangulation": ERROR,            # zero-rated intra-EU supply (Art. 141)
    "wnt": WARNING,                    # intra-EU acquisition
    "art_28b_sale": WARNING,           # B2B services to another EU country, general rule
    "import_services_28b": WARNING,    # services received from an EU supplier, reverse charge
    "domestic_reverse_charge": WARNING,
}
# kind (sync VAT register) -> severity
SYNC_RELEVANT = {
    "goods_supply": ERROR,
    "call_off_supply": ERROR,
    "triangulation": ERROR,
    "goods_acquisition": WARNING,
    "service_supply": WARNING,
    "service_acquisition": WARNING,
}

ROOT_CAUSE = {
    "en": "Customer / vendor master VAT registration number (SAP KNA1/LFA1-STCEG; Oracle tax registration)",
    "pl": "Numer rejestracji VAT w kartotece klienta / dostawcy (SAP KNA1/LFA1-STCEG; rejestracja podatkowa w Oracle)",
}

# result codes
NOT_RELEVANT = "NOT_RELEVANT"
NOT_EU_PARTNER = "NOT_EU_PARTNER"
MISSING = "MISSING"
FMT = "FORMAT_ERROR"
CHK = "CHECKSUM_ERROR"
VIES_INVALID = "VIES_INVALID"
VIES_UNAVAILABLE = "VIES_UNAVAILABLE"
VALID_OFFLINE = "VALID_OFFLINE"
VALID_VIES = "VALID_VIES"

TEXT = {
    "en": {
        NOT_RELEVANT: "VAT ID not relevant for this treatment",
        NOT_EU_PARTNER: "Partner outside the EU – VIES does not apply",
        MISSING: "VAT ID missing on a line where it is required",
        FMT: "VAT ID format not valid for its country",
        CHK: "VAT ID fails the national check digit (likely typo)",
        VIES_INVALID: "VAT ID not valid (not active) in VIES",
        VIES_UNAVAILABLE: "Format and check digit OK; VIES could not confirm the VAT ID (service unavailable)",
        VALID_OFFLINE: "Format and check digit OK (not checked in VIES)",
        VALID_VIES: "Valid in VIES",
        "fix_missing": "Maintain the partner's EU VAT ID in the master data and check it in VIES; for a zero-rated intra-EU supply the zero rate and the EC Sales List line are at risk without it.",
        "fix_bad": "Correct the VAT ID in the master data (typo?) and check it in VIES again.",
        "fix_vies": "Ask the partner for its current valid EU VAT ID; without a valid ID the zero rate of the intra-EU supply is at risk. Document the VIES answer.",
        "fix_later": "Repeat the VIES check later; keep the format / check-digit result until then.",
        "fix_ok": "",
        "offline": {FORMAT_ERROR: "Format error", CHECKSUM_ERROR: "Check-digit error", VALID_FORMAT: "Format OK", UNKNOWN: "Unknown partner (QV999999999999)", "": ""},
        "vies": {"VALID": "Valid", "INVALID": "Not valid", "ERROR": "Unavailable", "SKIPPED": "Not sent (offline check failed)", "": "Not checked"},
        "sev": {ERROR: "Error", WARNING: "Warning", INFO: "Info", OK: "OK", "": ""},
    },
    "pl": {
        NOT_RELEVANT: "Numer VAT nieistotny dla tego traktowania",
        NOT_EU_PARTNER: "Kontrahent spoza UE – VIES nie ma zastosowania",
        MISSING: "Brak numeru VAT na linii, na której jest wymagany",
        FMT: "Format numeru VAT nieprawidłowy dla danego kraju",
        CHK: "Numer VAT ma błędną cyfrę kontrolną (prawdopodobnie literówka)",
        VIES_INVALID: "Numer VAT nieaktywny w VIES",
        VIES_UNAVAILABLE: "Format i cyfra kontrolna poprawne; VIES nie potwierdził numeru (usługa niedostępna)",
        VALID_OFFLINE: "Format i cyfra kontrolna poprawne (bez sprawdzenia w VIES)",
        VALID_VIES: "Aktywny w VIES",
        "fix_missing": "Uzupełnij unijny numer VAT kontrahenta w kartotece i sprawdź go w VIES; bez niego zagrożona jest stawka 0% dla WDT i pozycja w informacji podsumowującej.",
        "fix_bad": "Popraw numer VAT w kartotece (literówka?) i sprawdź go ponownie w VIES.",
        "fix_vies": "Poproś kontrahenta o aktualny, ważny numer VAT UE; bez ważnego numeru zagrożona jest stawka 0% dla WDT. Zachowaj odpowiedź VIES.",
        "fix_later": "Powtórz sprawdzenie w VIES później; do tego czasu obowiązuje wynik kontroli formatu i cyfry kontrolnej.",
        "fix_ok": "",
        "offline": {FORMAT_ERROR: "Błąd formatu", CHECKSUM_ERROR: "Błąd cyfry kontrolnej", VALID_FORMAT: "Format poprawny", UNKNOWN: "Nieznany kontrahent (QV999999999999)", "": ""},
        "vies": {"VALID": "Aktywny", "INVALID": "Nieaktywny", "ERROR": "Niedostępny", "SKIPPED": "Nie wysłano (błąd kontroli offline)", "": "Nie sprawdzono"},
        "sev": {ERROR: "Błąd", WARNING: "Ostrzeżenie", INFO: "Informacja", OK: "OK", "": ""},
    },
}

COLUMNS = ["vat_id_relevant", "vat_id_offline", "vat_id_vies", "vat_id_vies_date", "vat_id_consultation",
           "vat_id_result", "vat_id_severity", "vat_id_explanation", "vat_id_root_cause", "vat_id_fix"]


def _lg(lang: str) -> str:
    return "pl" if str(lang or "").lower().startswith("pl") else "en"


def _vies_get(vies: dict | None, vat: str) -> tuple[str, str, str]:
    if not vies:
        return "", "", ""
    r = vies.get(vat)
    if r is None:
        return "", "", ""
    d = r.to_dict() if hasattr(r, "to_dict") else dict(r)
    return str(d.get("status") or ""), str(d.get("request_date") or "")[:10], str(d.get("consultation_number") or "")


def check_one(vat_id, severity_if_bad: str | None, vies: dict | None = None, eu_partner: bool = True) -> dict:
    """Raw (language-neutral) result for one VAT ID. severity_if_bad None = VAT ID not relevant on this line."""
    out = {"relevant": severity_if_bad is not None, "offline": "", "vies": "", "vies_date": "", "consultation": "",
           "result": NOT_RELEVANT, "severity": ""}
    if severity_if_bad is None:
        return out
    if not eu_partner:
        out.update(result=NOT_EU_PARTNER)
        return out
    vat = normalize(vat_id)
    if not vat:
        out.update(result=MISSING, severity=severity_if_bad)
        return out
    off = validate(vat)
    out["offline"] = off.status
    if off.status in (FORMAT_ERROR, UNKNOWN):
        out.update(result=FMT, severity=severity_if_bad)
        return out
    if off.status == CHECKSUM_ERROR:
        out.update(result=CHK, severity=severity_if_bad)
        return out
    st, date, cons = _vies_get(vies, off.vat_id)
    out.update(vies=st, vies_date=date, consultation=cons)
    if st == "INVALID":
        out.update(result=VIES_INVALID, severity=severity_if_bad)
    elif st == "VALID":
        out.update(result=VALID_VIES, severity=OK)
    elif st == "ERROR":
        out.update(result=VIES_UNAVAILABLE, severity=INFO)
    else:
        out.update(result=VALID_OFFLINE, severity=OK)
    return out


def localize_row(r: dict, lang: str = "en") -> dict:
    T = TEXT[_lg(lang)]
    res = r["result"]
    fix = {MISSING: "fix_missing", FMT: "fix_bad", CHK: "fix_bad", VIES_INVALID: "fix_vies",
           VIES_UNAVAILABLE: "fix_later"}.get(res, "fix_ok")
    bad = r["severity"] in (ERROR, WARNING, INFO)
    return {
        "vat_id_relevant": (("Tak" if r["relevant"] else "Nie") if _lg(lang) == "pl" else ("Yes" if r["relevant"] else "No")),
        "vat_id_offline": T["offline"].get(r["offline"], r["offline"]),
        "vat_id_vies": T["vies"].get(r["vies"], r["vies"]),
        "vat_id_vies_date": r["vies_date"],
        "vat_id_consultation": r["consultation"],
        "vat_id_result": res,
        "vat_id_severity": T["sev"].get(r["severity"], r["severity"]),
        "vat_id_explanation": T[res],
        "vat_id_root_cause": ROOT_CAUSE[_lg(lang)] if bad else "",
        "vat_id_fix": T[fix],
    }


def _is_eu(code: str) -> bool:
    from vat_mapper.intrastat.reference import VAT_ID_PATTERNS
    c = str(code or "").strip().upper()
    c = "EL" if c == "GR" else c
    return c in VAT_ID_PATTERNS


def mapper_partner_country(inv) -> str:
    if inv.transaction_type == "purchase":
        return (inv.supplier_country or "").upper()
    return (inv.customer_country or inv.ship_to_country or "").upper()


def mapper_checks(results: Iterable, vies: dict | None = None, lang: str = "en") -> pd.DataFrame:
    """One row per mapped line (same order), localized."""
    rows = []
    for item in results:
        inv = item.invoice
        sev = MAPPER_RELEVANT.get(item.rule.treatment)
        pc = mapper_partner_country(inv)
        eu = True
        if item.rule.treatment == "art_28b_sale":
            # general B2B rule also covers customers outside the EU: VIES applies only to EU VAT IDs
            vat = normalize(inv.counterparty_vat_id)
            eu = _is_eu(pc) if pc else (bool(vat) and _is_eu(vat[:2]))
        raw = check_one(inv.counterparty_vat_id, sev, vies, eu_partner=eu)
        rows.append({"invoice_id": inv.invoice_id, "line_no": inv.line_no, "counterparty_vat_id": inv.counterparty_vat_id,
                     "rule_treatment": item.rule.treatment, **localize_row(raw, lang), "_severity": raw["severity"],
                     "_relevant": raw["relevant"]})
    return pd.DataFrame(rows)


def mapper_vies_candidates(results: Iterable) -> list[str]:
    ids = []
    for item in results:
        if item.rule.treatment in MAPPER_RELEVANT:
            v = normalize(item.invoice.counterparty_vat_id)
            if v and validate(v).status == VALID_FORMAT:
                ids.append(v)
    return list(dict.fromkeys(ids))


def sync_checks(vat: pd.DataFrame, vies: dict | None = None, lang: str = "en") -> pd.DataFrame:
    """VAT register lines of a sync result (needs kind, vat_id). One row per line."""
    rows = []
    for r in vat.to_dict("records"):
        kind = str(r.get("kind") or "")
        sev = SYNC_RELEVANT.get(kind)
        raw = check_one(r.get("vat_id"), sev, vies)
        rows.append({"row_id": r.get("row_id"), "company_code": r.get("company_code", ""), "fi_document": r.get("fi_document", ""),
                     "reference": r.get("reference", ""), "month": r.get("month", ""), "tax_code": r.get("tax_code", ""),
                     "kind": kind, "partner_country": r.get("partner_country", ""), "vat_id": r.get("vat_id", ""),
                     "net_value": r.get("net_value"), **localize_row(raw, lang), "_severity": raw["severity"],
                     "_relevant": raw["relevant"]})
    return pd.DataFrame(rows)


def sync_vies_candidates(vat: pd.DataFrame) -> list[str]:
    ids = []
    for r in vat.to_dict("records"):
        if str(r.get("kind") or "") in SYNC_RELEVANT:
            v = normalize(r.get("vat_id"))
            if v and validate(v).status == VALID_FORMAT:
                ids.append(v)
    return list(dict.fromkeys(ids))


def counts(frame: pd.DataFrame) -> dict[str, int]:
    if frame is None or frame.empty:
        return {"relevant": 0, "errors": 0, "warnings": 0, "info": 0, "ok": 0}
    rel = frame[frame["_relevant"]]
    return {"relevant": len(rel), "errors": int((rel["_severity"] == ERROR).sum()),
            "warnings": int((rel["_severity"] == WARNING).sum()), "info": int((rel["_severity"] == INFO).sum()),
            "ok": int((rel["_severity"] == OK).sum())}
