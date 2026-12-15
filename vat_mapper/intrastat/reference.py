"""Reference data for Intrastat: country rules (EU-27), codes, CN8 sample, VAT ID formats."""

from __future__ import annotations

import csv
import json
import re
from functools import lru_cache
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parents[2] / "data" / "intrastat"

# VIES VAT number formats (after the 2-letter prefix). Format check only - not a VIES validity check.
VAT_ID_PATTERNS: dict[str, str] = {
    "AT": r"U\d{8}",
    "BE": r"[01]\d{9}",
    "BG": r"\d{9,10}",
    "CY": r"\d{8}[A-Z]",
    "CZ": r"\d{8,10}",
    "DE": r"\d{9}",
    "DK": r"\d{8}",
    "EE": r"\d{9}",
    "EL": r"\d{9}",
    "ES": r"[A-Z0-9]\d{7}[A-Z0-9]",
    "FI": r"\d{8}",
    "FR": r"[A-HJ-NP-Z0-9]{2}\d{9}",
    "HR": r"\d{11}",
    "HU": r"\d{8}",
    "IE": r"\d{7}[A-W][A-I]?|\d[A-Z+*]\d{5}[A-W]",
    "IT": r"\d{11}",
    "LT": r"\d{9}|\d{12}",
    "LU": r"\d{8}",
    "LV": r"\d{11}",
    "MT": r"\d{8}",
    "NL": r"\d{9}B\d{2}",
    "PL": r"\d{10}",
    "PT": r"\d{9}",
    "RO": r"\d{2,10}",
    "SE": r"\d{10}01",
    "SI": r"\d{8}",
    "SK": r"\d{10}",
    "XI": r"\d{9}|\d{12}|GD\d{3}|HA\d{3}",
}
_VAT_RE = {k: re.compile(rf"^(?:{v})$") for k, v in VAT_ID_PATTERNS.items()}


@lru_cache(maxsize=1)
def reference() -> dict:
    return json.loads((DATA_DIR / "reference.json").read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def country_rules_doc() -> dict:
    return json.loads((DATA_DIR / "country_rules.json").read_text(encoding="utf-8"))


def country_rules() -> dict[str, dict]:
    return {c["code"]: c for c in country_rules_doc()["countries"]}


def country_rule(code: str) -> dict | None:
    return country_rules().get(str(code or "").upper())


@lru_cache(maxsize=1)
def cn8_sample() -> dict[str, dict]:
    with open(DATA_DIR / "cn8_sample.csv", encoding="utf-8") as fh:
        rows = csv.DictReader(line for line in fh if not line.startswith("#"))
        return {r["cn8"]: r for r in rows}


EU27 = frozenset(reference()["eu27_country_codes"])
VALID_PARTNERS = EU27 | {"XI"}
NATURE_CODES = frozenset(reference()["nature_of_transaction"]["codes"])
TRANSPORT_CODES = frozenset(reference()["mode_of_transport"]["codes"])
INCOTERMS = frozenset(reference()["incoterms"]["codes"])
LEGACY_INCOTERMS = frozenset(reference()["incoterms"]["legacy"])
UNKNOWN_VAT_ID = reference()["unknown_partner_vat_id"]


def vat_prefix(country: str) -> str:
    country = str(country or "").upper()
    return reference()["vat_prefix_overrides"].get(country, country)


def national_currency(country: str) -> str | None:
    rule = country_rule(country)
    return rule["currency"] if rule else None


def check_vat_id(vat_id: str) -> tuple[bool, str]:
    """Format check of a VAT ID with country prefix. Returns (ok, reason)."""
    vat = re.sub(r"[\s.\-]", "", str(vat_id or "")).upper()
    if not vat:
        return False, "empty"
    if vat == UNKNOWN_VAT_ID:
        return True, "unknown partner (QV999999999999)"
    prefix, body = vat[:2], vat[2:]
    if prefix not in _VAT_RE:
        return False, f"unknown country prefix '{prefix}'"
    if not _VAT_RE[prefix].match(body):
        return False, f"does not match {prefix} format"
    return True, "format ok"
