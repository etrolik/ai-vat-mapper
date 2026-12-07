"""Country modules: everything that differs per country lives in a config folder.

    countries/
      PL/country.json + tax_codes.csv     (detailed: verified return boxes)
      DE/ ... IE/ ...                     (detailed)
      AT/ BE/ ... SK/                     (EU-27 coverage: verified rates,
                                           indicative/generic return boxes)

The *core* (rules.py, llm.py, validate.py, report.py) never hard-codes a rate,
a tax code or a return box. It asks the CountryConfig. To add a country you add
a folder - you do not touch the core. This mirrors how tax-content products
(ONESOURCE, Vertex) separate a calculation engine from per-jurisdiction content.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
COUNTRIES_DIR = PROJECT_ROOT / "countries"
# Fictional sample that works with any country module (HOME / EU_OTHER placeholders).
GENERIC_SAMPLE = "data/sample_invoices_generic.csv"


@dataclass
class RateRule:
    """'If the description contains one of these words, the rate is X' (optionally date-limited)."""

    rate: float
    keywords: list[str]
    valid_from: str | None = None  # ISO date, inclusive
    valid_to: str | None = None  # ISO date, inclusive
    reason: str | None = None  # optional Polish explanation used by the mock justification

    def applies_on(self, document_date: str) -> bool:
        """True if the rule is valid on the document date (unknown date = always valid)."""
        parsed = _parse_date(document_date)
        if parsed is None:
            return not self.valid_from and not self.valid_to
        if self.valid_from and parsed < date.fromisoformat(self.valid_from):
            return False
        if self.valid_to and parsed > date.fromisoformat(self.valid_to):
            return False
        return True


@dataclass
class CountryConfig:
    """Parsed country.json plus the folder it came from."""

    code: str
    name_en: str
    name_pl: str
    adjective_en: str
    currency: str
    return_name: str
    standard_rate: float
    rates: list[dict]
    rates_source: dict
    check_before_use: str
    legal_refs: dict[str, str]
    b2b_services_rule_label: str
    exempt_patterns: list[str]
    exempt_message: str
    domestic_reverse_charge: dict
    local_review_rules: list[dict]
    rate_rules: list[RateRule]
    standard_rate_keywords: list[str]
    reduced_rate_hint_patterns: list[str]
    catalog_file: str
    sample_invoices_file: str
    folder: Path = field(default_factory=Path)
    # True only where the return boxes were checked against the official, public form.
    return_boxes_verified: bool = False
    return_boxes_note: str = ""
    # Official form behind the box mapping: {"form", "version", "url", "checked_on", ...}.
    return_boxes_source: dict = field(default_factory=dict)
    # Earlier standard rates, e.g. [{"rate": 22, "valid_to": "2025-06-30"}] for Estonia.
    standard_rate_history: list[dict] = field(default_factory=list)
    # Things we could not verify from an official source (shown in UI/report).
    unverified: list[str] = field(default_factory=list)
    coverage: str = "detailed"  # "detailed" or "indicative"

    @property
    def catalog_path(self) -> Path:
        return self.folder / self.catalog_file

    @property
    def sample_invoices_path(self) -> Path:
        return PROJECT_ROOT / self.sample_invoices_file

    @property
    def valid_rates(self) -> list[float]:
        """All rates the module knows, including historical ones (for validation)."""
        return [float(item["rate"]) for item in self.rates]

    def rates_on(self, document_date: str) -> list[float]:
        """Rates in force on a date (entries may carry valid_from / valid_to)."""
        parsed = _parse_date(document_date)
        result = []
        for item in self.rates:
            if parsed is not None:
                if item.get("valid_from") and parsed < date.fromisoformat(item["valid_from"]):
                    continue
                if item.get("valid_to") and parsed > date.fromisoformat(item["valid_to"]):
                    continue
            elif item.get("valid_to"):
                continue  # unknown date: only rates without an end date
            result.append(float(item["rate"]))
        return result

    def standard_rate_on(self, document_date: str) -> float:
        """Standard rate on a date (e.g. Estonia 22% until 30.6.2025, 24% from 1.7.2025)."""
        parsed = _parse_date(document_date)
        if parsed is not None:
            for item in self.standard_rate_history:
                start = item.get("valid_from")
                end = item.get("valid_to")
                if (not start or parsed >= date.fromisoformat(start)) and (
                    not end or parsed <= date.fromisoformat(end)
                ):
                    return float(item["rate"])
        return self.standard_rate

    @property
    def return_boxes_label(self) -> str:
        return "verified" if self.return_boxes_verified else "indicative (generic)"

    @property
    def reverse_charge_enabled(self) -> bool:
        return bool(self.domestic_reverse_charge.get("enabled", False))

    def prompt_context(self) -> dict:
        """A compact description of the country for the LLM prompt."""
        return {
            "country_code": self.code,
            "country": self.name_en,
            "return": self.return_name,
            "currency": self.currency,
            "standard_rate": self.standard_rate,
            "valid_rates": self.rates,
            "legal_references": self.legal_refs,
            "rates_source": self.rates_source.get("url", ""),
            "rates_checked_on": self.rates_source.get("checked_on", ""),
            "return_boxes_verified": self.return_boxes_verified,
            "local_rules": {
                "domestic_reverse_charge": self.domestic_reverse_charge.get("message", "not applied in this module"),
                "exemptions": self.exempt_message,
                "extra_review_rules": [rule.get("message", "") for rule in self.local_review_rules],
            },
        }


def _parse_date(value: str) -> date | None:
    try:
        return date.fromisoformat((value or "").strip()[:10])
    except ValueError:
        return None


def list_countries() -> list[str]:
    """Country codes that have a country.json in countries/."""
    if not COUNTRIES_DIR.exists():
        return []
    return sorted(p.parent.name for p in COUNTRIES_DIR.glob("*/country.json"))


def _as_source(value) -> dict:
    """return_boxes_source may be a plain URL (hand-built modules) or a dict (generated modules)."""
    if not value:
        return {}
    if isinstance(value, str):
        return {"url": value}
    return dict(value)


def get_country(code: str | None = "PL") -> CountryConfig:
    """Load the module for a country code (case-insensitive). Default: PL."""
    cc = (code or "PL").strip().upper()
    config_path = COUNTRIES_DIR / cc / "country.json"
    if not config_path.exists():
        available = ", ".join(list_countries()) or "none"
        raise ValueError(f"Unknown country '{cc}'. Available country modules: {available}.")

    raw = json.loads(config_path.read_text(encoding="utf-8"))
    required = ["code", "name_en", "standard_rate", "rates", "catalog"]
    missing = [key for key in required if key not in raw]
    if missing:
        raise ValueError(f"{config_path} is missing keys: {', '.join(missing)}")

    return CountryConfig(
        code=raw["code"].upper(),
        name_en=raw["name_en"],
        name_pl=raw.get("name_pl", raw["name_en"]),
        adjective_en=raw.get("adjective_en", raw["name_en"]),
        currency=raw.get("currency", "EUR"),
        return_name=raw.get("return_name", ""),
        standard_rate=float(raw["standard_rate"]),
        rates=raw["rates"],
        rates_source=raw.get("rates_source", {}),
        check_before_use=raw.get("check_before_use", "Check before use."),
        legal_refs=raw.get("legal_refs", {}),
        b2b_services_rule_label=raw.get("b2b_services_rule_label", "general B2B rule"),
        exempt_patterns=raw.get("exempt_patterns", []),
        exempt_message=raw.get("exempt_message", "Possible exempt supply - please confirm."),
        domestic_reverse_charge=raw.get("domestic_reverse_charge", {"enabled": False}),
        local_review_rules=raw.get("local_review_rules", []),
        rate_rules=[
            RateRule(
                rate=float(item["rate"]),
                keywords=list(item["keywords"]),
                valid_from=item.get("valid_from"),
                valid_to=item.get("valid_to"),
                reason=item.get("reason"),
            )
            for item in raw.get("rate_rules", [])
        ],
        standard_rate_keywords=raw.get("standard_rate_keywords", []),
        reduced_rate_hint_patterns=raw.get("reduced_rate_hint_patterns", []),
        catalog_file=raw["catalog"],
        sample_invoices_file=raw.get("sample_invoices", "") or GENERIC_SAMPLE,
        folder=config_path.parent,
        return_boxes_verified=bool(raw.get("return_boxes_verified", False)),
        return_boxes_note=raw.get("return_boxes_note", ""),
        return_boxes_source=_as_source(raw.get("return_boxes_source")),
        standard_rate_history=raw.get("standard_rate_history", []),
        unverified=raw.get("unverified", []),
        coverage=raw.get("coverage", "detailed" if raw.get("return_boxes_verified") else "indicative"),
    )
