"""Tax-engine regression testing: expected-vs-actual checks for VAT determination.

The gap this closes
-------------------
ERP systems (SAP, Oracle) hand VAT determination to a tax engine (Vertex,
ONESOURCE, Avalara) through standard connectors. What is usually *not*
automated is proving that the answers are still right after a configuration
change, a rate update or an S/4HANA migration. Teams keep test cases in Excel
and compare the engine output line by line.

This module does that for all EU-27 country modules:

1. generate_scenarios() builds a pack of key VAT determination cases for a
   reporting country (domestic standard / reduced / zero rate, exempt, intra-EU
   supply and acquisition, B2B and B2C services, OSS distance sales, export,
   import, domestic reverse charge where the module has it, triangulation and
   call-off stock). Every expected tax code, rate and return box comes from the
   country module and its tax-code catalog - nothing is invented here.
2. compare_results() compares an "actual results" file exported from a tax
   engine or ERP (scenario id + returned tax code / rate / reverse-charge flag)
   with the expected outcome and gives each failure a likely cause.
3. write_test_report() / scenario_pack_excel() produce Excel files.

The rules are a *snapshot* of the country modules (rates from the EU TEDB
database on the date returned by rules_snapshot()). It is a portfolio demo,
not tax advice.
"""

from __future__ import annotations

import io
import re
from dataclasses import asdict, dataclass
from pathlib import Path

import pandas as pd

from vat_mapper.catalog import load_catalog
from vat_mapper.countries import CountryConfig, get_country, list_countries
from vat_mapper.erp_presets import (
    GENERIC_ALIASES, OTHER_KEY, PRESET_LABELS, default_descriptions, frame_to_csv, frame_to_sheet, read_table,
    style_header, to_internal,
)
from vat_mapper.models import TaxCode
from vat_mapper.rules import _matches_any

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------
PASS = "PASS"
FAIL = "FAIL"
MISSING = "NOT RUN"

# Partner countries used to build cross-border cases (first ones that are not home).
EU_PARTNERS = ["DE", "FR", "IT", "NL", "AT"]
EXPORT_COUNTRY = "US"  # third country for exports and services from outside the EU
IMPORT_COUNTRY = "CN"  # third country for imports of goods

DIRECTIVE = "Directive 2006/112/EC"
WORDING = {
    "wdt": f"Exempt intra-Community supply – Article 138 {DIRECTIVE}",
    "wdt_call_off": f"Exempt intra-Community supply – call-off stock, Articles 17a and 138 {DIRECTIVE}",
    "export": f"Exempt export – Article 146 {DIRECTIVE}",
    "art_28b_sale": f"Reverse charge – Article 196 {DIRECTIVE}",
    "domestic_reverse_charge": f"Reverse charge – customer liable for the VAT (domestic, Articles 199/199a {DIRECTIVE})",
    "triangulation": f"Triangular transaction – Article 141 {DIRECTIVE}; VAT payable by the customer (Article 197)",
    "oss": "Destination-country VAT charged; declared in the One-Stop Shop (Union scheme)",
    "exempt": f"Exempt supply – national exemption provision (Articles 132/135 {DIRECTIVE})",
}

# Columns of the scenario pack (also the Excel / CSV template).
SCENARIO_COLUMNS = [
    "scenario_id", "reporting_country", "category", "title", "transaction_type",
    "supplier_country", "customer_country", "ship_from_country", "ship_to_country",
    "customer_type", "customer_vat_id", "goods_or_services", "product_category",
    "description", "document_date", "expected_treatment", "expected_tax_code",
    "expected_rate", "expected_reverse_charge", "expected_return_boxes",
    "expected_invoice_wording", "notes",
]
# What a tax engine export must contain (aliases are accepted, see ACTUAL_ALIASES).
ACTUAL_COLUMNS = ["scenario_id", "actual_tax_code", "actual_rate", "actual_reverse_charge"]
ACTUAL_ALIASES = {
    "scenario_id": ["scenario_id", "scenario", "test_id", "id", "case_id"],
    "actual_tax_code": ["actual_tax_code", "tax_code", "returned_tax_code", "code", "taxcode", "mwskz"],
    "actual_rate": ["actual_rate", "rate", "tax_rate", "returned_rate", "vat_rate", "rate_%"],
    "actual_reverse_charge": [
        "actual_reverse_charge", "reverse_charge", "rc_flag", "rc", "reverse_charge_flag", "self_assessed",
    ],
}

CAUSE_MISSING = "No result returned (scenario not run or not mapped in the engine)"
CAUSE_RC_MISSING = "Missing reverse charge (customer self-assessment not triggered)"
CAUSE_RC_WRONG = "Reverse charge applied where it should not be"
CAUSE_OUTDATED = "Outdated rate (rate change not applied in the engine)"
CAUSE_PRODUCT = "Product category not mapped to the reduced rate (standard rate used)"
CAUSE_POS = "Wrong place of supply (taxed as a domestic supply)"
CAUSE_OSS = "Wrong place of supply (OSS: destination-country rate not applied)"
CAUSE_RATE = "Wrong rate"
CAUSE_MAPPING = "Wrong tax code mapping"
CAUSE_UNKNOWN_CODE = "Unknown tax code (not in the country catalog)"


@dataclass
class Scenario:
    """One regression test case: inputs + expected outcome."""

    scenario_id: str
    reporting_country: str
    category: str
    title: str
    transaction_type: str  # "sale" or "purchase" (seen from the reporting entity)
    supplier_country: str
    customer_country: str
    ship_from_country: str
    ship_to_country: str
    customer_type: str  # B2B / B2C
    customer_vat_id: str  # "valid" / "none" / "n/a"
    goods_or_services: str
    product_category: str
    description: str
    document_date: str
    expected_treatment: str
    expected_tax_code: str  # "" = the catalog has no dedicated code (rate + RC flag checked only)
    expected_rate: float
    expected_reverse_charge: bool
    expected_return_boxes: str
    expected_invoice_wording: str
    notes: str = ""


# ---------------------------------------------------------------------------
# Snapshot information (shown in the UI and the reports)
# ---------------------------------------------------------------------------
def snapshot_date(country: CountryConfig) -> str:
    """Date of the rule snapshot behind a country module (TEDB situation / checked-on date)."""
    src = country.rates_source or {}
    return str(src.get("tedb_situation_on") or src.get("checked_on") or "2026-12-06")[:10]


def rules_snapshot(codes: list[str] | None = None) -> dict:
    """Summary of the rule snapshot used for a set of countries."""
    configs = [get_country(cc) for cc in (codes or list_countries())]
    dates = sorted({snapshot_date(c) for c in configs})
    return {
        "date": dates[-1] if dates else "",
        "dates": dates,
        "countries": len(configs),
        "source": "EU TEDB (DG TAXUD) rates + official national return forms, via the country modules",
    }


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def _valid_on(code: TaxCode, on: str) -> bool:
    if code.valid_from and on < code.valid_from:
        return False
    if code.valid_to and on > code.valid_to:
        return False
    return True


def _pick(catalog: dict[str, TaxCode], side: str, treatment: str, on: str, rate: float | None = None) -> TaxCode | None:
    """First catalog code for side+treatment valid on a date (optionally with a given rate)."""
    matches = [
        c for c in catalog.values()
        if c.side == side and c.treatment == treatment and _valid_on(c, on)
        and (rate is None or abs(c.rate - rate) < 1e-9)
    ]
    return matches[0] if matches else None


def _pick_standard(catalog: dict[str, TaxCode], side: str, treatment: str, on: str, std: float) -> TaxCode | None:
    """Prefer the code carrying the standard rate (e.g. one WNT code per rate); else the first one."""
    return _pick(catalog, side, treatment, on, std) or _pick(catalog, side, treatment, on)


EXEMPT_CANDIDATES = [
    "insurance services", "financial services", "granting of credit", "medical treatment", "residential letting",
    "ubezpieczenie", "usługi finansowe", "versicherung", "assurance", "assicurazione", "seguro", "verzekering",
]
DRC_CANDIDATES = ["construction services", "construction work", "scrap metal", "subcontractor", "waste metal"]


def _matching_text(patterns: list[str], candidates: list[str]) -> str:
    """A readable description that the module's keyword patterns recognise (patterns may be regexes)."""
    plain = [p for p in patterns if re.escape(p).replace("\\ ", " ") == p]
    for text in candidates + plain:
        if _matches_any(text, patterns):
            return text
    return candidates[0]


def _partners(home: str) -> list[str]:
    return [cc for cc in EU_PARTNERS if cc != home]


def _reduced_cases(country: CountryConfig, catalog: dict[str, TaxCode], on: str) -> list[tuple[float, str, TaxCode]]:
    """One case per distinct reduced rate: (rate, product keyword, catalog code) from the module's rate rules."""
    std = country.standard_rate_on(on)
    seen: set[float] = set()
    cases = []
    for rule in country.rate_rules:
        if not rule.applies_on(on) or rule.rate <= 0 or rule.rate >= std or rule.rate in seen:
            continue
        code = _pick(catalog, "sale", "domestic", on, rule.rate)
        if code is None or not rule.keywords:
            continue
        seen.add(rule.rate)
        cases.append((rule.rate, rule.keywords[0], code))
    return sorted(cases, key=lambda item: -item[0])


# ---------------------------------------------------------------------------
# Scenario generator
# ---------------------------------------------------------------------------
def generate_scenarios(code: str, on: str | None = None) -> list[Scenario]:
    """Scenario pack for one reporting country (expected values from its module + catalog)."""
    country = get_country(code)
    catalog = load_catalog(country.catalog_path)
    home = country.code
    on = on or snapshot_date(country)
    std = country.standard_rate_on(on)
    partner, partner2 = _partners(home)[:2]
    partner_cfg = get_country(partner)
    scenarios: list[Scenario] = []

    def add(short: str, category: str, title: str, tc: TaxCode | None, *, expected_code: str | None = None,
            rate: float | None = None, rc: bool = False, wording: str = "", treatment: str | None = None,
            **inputs) -> None:
        if tc is None and expected_code is None:
            return  # the catalog has no code for this case -> the module does not support it
        base = {
            "transaction_type": "sale", "supplier_country": home, "customer_country": home,
            "ship_from_country": home, "ship_to_country": home, "customer_type": "B2B",
            "customer_vat_id": "valid", "goods_or_services": "goods", "product_category": "general goods",
            "description": title, "notes": "",
        }
        base.update(inputs)
        scenarios.append(
            Scenario(
                scenario_id=f"{home}-{len(scenarios) + 1:03d}-{short}",
                reporting_country=home,
                category=category,
                title=title,
                document_date=on,
                expected_treatment=treatment or (tc.treatment if tc else ""),
                expected_tax_code=expected_code if expected_code is not None else tc.code,
                expected_rate=float(rate if rate is not None else tc.rate),
                expected_reverse_charge=rc,
                expected_return_boxes=tc.return_boxes if tc else "",
                expected_invoice_wording=wording,
                **base,
            )
        )

    dom_std = _pick(catalog, "sale", "domestic", on, std)
    add("DOM-STD", "Domestic supply – standard rate", f"Domestic B2B sale of goods at the standard rate ({std:g}%)",
        dom_std, product_category="general goods (standard rate)", description="office furniture")

    for rate, keyword, tc in _reduced_cases(country, catalog, on):
        add(f"DOM-RED{rate:g}".replace(".", "_"), "Domestic supply – reduced rate",
            f"Domestic sale at the reduced rate {rate:g}% ({keyword})", tc,
            customer_type="B2C", customer_vat_id="none", product_category=keyword, description=keyword,
            notes="Reduced rate taken from the module's TEDB-based rate rules; the product category drives the rate.")

    zero = _pick(catalog, "sale", "domestic_zero", on)
    add("DOM-ZERO", "Domestic supply – zero rate", "Domestic zero-rated supply", zero,
        product_category=zero.description_en if zero else "", description=zero.description_en if zero else "",
        notes="Only where national law has a domestic 0% rule (see the catalog notes).")

    exempt_kw = _matching_text(country.exempt_patterns, EXEMPT_CANDIDATES)
    add("DOM-EXM", "Domestic supply – exempt", f"Exempt domestic supply of services ({exempt_kw})",
        _pick(catalog, "sale", "exempt", on), wording=WORDING["exempt"], goods_or_services="services",
        product_category=exempt_kw, description=exempt_kw)

    add("DOM-B2C-SRV", "Domestic supply – B2C services", f"Domestic B2C sale of services ({std:g}%)", dom_std,
        customer_type="B2C", customer_vat_id="none", goods_or_services="services",
        product_category="consulting services", description="software consulting services")

    add("DOM-PUR", "Domestic purchase", f"Domestic purchase of goods with input VAT ({std:g}%)",
        _pick(catalog, "purchase", "domestic", on, std), transaction_type="purchase",
        customer_vat_id="n/a", description="office furniture purchased from a local supplier")

    wdt = _pick(catalog, "sale", "wdt", on)
    add("ICS-GOODS", "Intra-EU supply of goods", f"Intra-EU B2B supply of goods {home} → {partner} (0%, exempt)", wdt,
        wording=WORDING["wdt"], customer_country=partner, ship_to_country=partner,
        description="industrial machine parts dispatched to an EU business customer",
        notes="Valid customer VAT ID (VIES) and transport evidence required; EC Sales List.")
    add("ICS-NOVATID", "Intra-EU supply of goods", f"Intra-EU B2B supply {home} → {partner} without a valid VAT ID",
        dom_std, treatment="domestic", customer_country=partner, ship_to_country=partner, customer_vat_id="none",
        description="industrial machine parts dispatched to an EU customer without a VAT ID",
        notes="Since the 2020 Quick Fixes a valid VAT ID is a substantive condition for the exemption: "
              "without it the supply is taxed in the country of dispatch.")

    add("ICA-GOODS", "Intra-EU acquisition of goods", f"Intra-EU acquisition of goods {partner} → {home} ({std:g}%, self-assessed)",
        _pick_standard(catalog, "purchase", "wnt", on, std), rc=True, transaction_type="purchase",
        supplier_country=partner, ship_from_country=partner, customer_vat_id="n/a",
        description="raw materials bought from an EU supplier",
        notes="Output VAT self-assessed by the acquirer and normally deducted as input VAT.")

    add("B2B-SRV-OUT", "B2B services – general rule", f"B2B services to a customer in {partner} (reverse charge)",
        _pick(catalog, "sale", "art_28b_sale", on), rc=True, wording=WORDING["art_28b_sale"],
        goods_or_services="services", customer_country=partner, ship_to_country=partner,
        product_category="consulting services", description="IT consulting services",
        notes="Article 44: place of supply where the customer is established; EC Sales List.")
    add("B2B-SRV-IN-EU", "B2B services – general rule", f"Services bought from a supplier in {partner} (reverse charge)",
        _pick(catalog, "purchase", "import_services_28b", on), rc=True, transaction_type="purchase",
        goods_or_services="services", supplier_country=partner, ship_from_country=partner, customer_vat_id="n/a",
        product_category="consulting services", description="marketing services from an EU agency")
    add("B2B-SRV-IN-NONEU", "B2B services – general rule", f"Services bought from a supplier in {EXPORT_COUNTRY} (reverse charge)",
        _pick(catalog, "purchase", "import_services_third", on), rc=True, transaction_type="purchase",
        goods_or_services="services", supplier_country=EXPORT_COUNTRY, ship_from_country=EXPORT_COUNTRY,
        customer_vat_id="n/a", product_category="software services", description="cloud software subscription")

    add("B2C-SRV-EU", "B2C services", f"B2C services to a private customer in {partner} (supplier's country, {std:g}%)",
        dom_std, treatment="domestic", goods_or_services="services", customer_country=partner,
        ship_to_country=partner, customer_type="B2C", customer_vat_id="none",
        product_category="consulting services", description="online coaching session",
        notes="Article 45 general B2C rule; exceptions (e.g. immovable property, events, e-services) not covered.")

    oss = _pick(catalog, "sale", "oss", on)
    dest_rate = partner_cfg.standard_rate_on(on)
    add("OSS-GOODS", "Distance sales – OSS", f"B2C distance sale of goods {home} → {partner} (destination VAT {dest_rate:g}% via OSS)",
        oss, rate=dest_rate, wording=WORDING["oss"], customer_country=partner, ship_to_country=partner,
        customer_type="B2C", customer_vat_id="none", description="consumer electronics shipped to a private buyer",
        notes=f"Assumes the EU-wide EUR 10,000 threshold is exceeded: {partner} standard rate {dest_rate:g}% from the {partner} module.")

    add("EXPORT", "Export of goods", f"Export of goods {home} → {EXPORT_COUNTRY} (0%)", _pick(catalog, "sale", "export", on),
        wording=WORDING["export"], customer_country=EXPORT_COUNTRY, ship_to_country=EXPORT_COUNTRY,
        description="industrial machine parts exported outside the EU", notes="Export evidence (customs exit) required.")

    add("IMPORT", "Import of goods", f"Import of goods {IMPORT_COUNTRY} → {home} (import VAT {std:g}%)",
        _pick_standard(catalog, "purchase", "import_goods", on, std), transaction_type="purchase",
        supplier_country=IMPORT_COUNTRY, ship_from_country=IMPORT_COUNTRY, customer_vat_id="n/a",
        description="electronic components imported from outside the EU",
        notes="Import VAT via customs or postponed accounting, depending on the country and authorisation.")

    if country.reverse_charge_enabled:
        keyword = _matching_text(country.domestic_reverse_charge.get("patterns") or [], DRC_CANDIDATES)
        add("DRC-SALE", "Domestic reverse charge", f"Domestic reverse charge – supplier side ({keyword})",
            _pick(catalog, "sale", "domestic_reverse_charge", on), rc=True, wording=WORDING["domestic_reverse_charge"],
            goods_or_services="services", product_category=keyword, description=keyword,
            notes="Indicative category from the module; national conditions apply.")
        add("DRC-PUR", "Domestic reverse charge", f"Domestic reverse charge – customer side ({keyword})",
            _pick_standard(catalog, "purchase", "domestic_reverse_charge", on, std), rc=True,
            transaction_type="purchase", goods_or_services="services", customer_vat_id="n/a",
            product_category=keyword, description=keyword)

    add("TRIANG", "Triangulation", f"Triangulation: {home} intermediary, goods {partner} → {partner2} (simplification)",
        None, expected_code="", rate=0.0, rc=True, wording=WORDING["triangulation"], treatment="triangulation",
        supplier_country=partner, ship_from_country=partner, customer_country=partner2, ship_to_country=partner2,
        description="goods bought in one EU country and shipped directly to a customer in another",
        notes="The catalog has no dedicated triangulation code: rate (0%) and reverse charge are checked. "
              "Reported in the EC Sales List with the triangulation indicator.")

    add("CALL-OFF", "Call-off stock", f"Call-off stock: goods {home} → {partner} for a known customer (Art. 17a)",
        wdt, wording=WORDING["wdt_call_off"], customer_country=partner, ship_to_country=partner,
        description="goods moved to call-off stock at the customer's warehouse",
        notes="Intra-EU supply when the customer calls off the goods (within 12 months); call-off stock register "
              "and EC Sales List.")
    return scenarios


def generate_pack(codes: list[str] | None = None) -> pd.DataFrame:
    """Scenario pack for several countries (default: all EU-27) as a DataFrame."""
    rows = []
    for cc in codes or list_countries():
        rows.extend(asdict(s) for s in generate_scenarios(cc))
    return pd.DataFrame(rows, columns=SCENARIO_COLUMNS)


# ---------------------------------------------------------------------------
# Actual results: load, normalise, sample with deliberate errors
# ---------------------------------------------------------------------------
def _is_blank(value) -> bool:
    return value is None or (isinstance(value, float) and pd.isna(value))


def _to_bool(value) -> bool | None:
    if _is_blank(value):
        return None
    if isinstance(value, bool):
        return value
    text = str(value).strip().lower()
    if text in {"y", "yes", "true", "1", "1.0", "x", "rc", "t", "tak", "ja", "j"}:
        return True
    if text in {"n", "no", "false", "0", "0.0", "-", "f", "nie", "nein"}:
        return False
    return None


def _to_rate(value) -> float | None:
    if _is_blank(value):
        return None
    text = str(value).strip().replace("%", "").replace(",", ".")
    if not text:
        return None
    try:
        return float(text)
    except ValueError:
        return None


def normalize_actual(frame: pd.DataFrame, preset: str = "auto", mapping: dict[str, str] | None = None) -> pd.DataFrame:
    """Map a tax-engine / ERP export to scenario_id / actual_tax_code / actual_rate / actual_reverse_charge.

    Accepts the generic names and their common aliases (tax_code, rate, rc_flag ...), the field names of the
    ERP presets (XBLNR + MWSKZ + KBETR, TRX_NUMBER + TAX_RATE_CODE + TAX_RATE + SELF_ASSESSED_FLAG ...),
    or any file via auto-mapping / a confirmed mapping.
    """
    frame = frame.copy()
    frame.columns = [str(c) for c in frame.columns]
    out, _check = to_internal(frame, preset, "actual", mapping)
    if "scenario_id" not in out.columns:
        raise ValueError(
            "The actual results file needs a 'scenario_id' column (plus actual_tax_code, actual_rate, "
            "actual_reverse_charge) - or the matching field of the selected system (e.g. XBLNR / TRX_NUMBER)."
        )
    for col in ACTUAL_COLUMNS:
        if col not in out.columns:
            out[col] = None
    out = out[ACTUAL_COLUMNS].copy()
    out["scenario_id"] = out["scenario_id"].astype(str).str.strip()
    out["actual_tax_code"] = out["actual_tax_code"].map(lambda v: "" if _is_blank(v) else str(v).strip().upper())
    out["actual_rate"] = out["actual_rate"].map(_to_rate).astype(object)
    out["actual_reverse_charge"] = out["actual_reverse_charge"].map(_to_bool).astype(object)
    out = out[out["scenario_id"] != ""]
    return out.drop_duplicates("scenario_id", keep="last").reset_index(drop=True)


def load_actual(path: str | Path | bytes, preset: str = "auto", mapping: dict[str, str] | None = None,
                *, filename: str | None = None, sheet: str | int | None = None) -> pd.DataFrame:
    """Read a CSV / Excel export from a tax engine or ERP (description row above the header is skipped)."""
    frame, _info = read_table(path, filename, sheet)
    return normalize_actual(frame, preset, mapping)


def _historical_rate(country: CountryConfig, scenario: pd.Series) -> float | None:
    """An earlier rate for the same case (from the module's dated history), used to simulate a missed update."""
    on = scenario["document_date"]
    if scenario["category"].startswith("Domestic supply – standard"):
        for item in country.standard_rate_history:
            if item.get("valid_to") and item["valid_to"] < on:
                return float(item["rate"])
    if scenario["category"].startswith("Domestic supply – reduced"):
        keyword = scenario["product_category"]
        for rule in country.rate_rules:
            if rule.valid_to and rule.valid_to < on and keyword in rule.keywords and rule.rate != scenario["expected_rate"]:
                return float(rule.rate)
    return None


def sample_actual_results(pack: pd.DataFrame) -> pd.DataFrame:
    """A simulated tax-engine export for a pack: mostly correct, with deliberate, realistic errors.

    Errors (deterministic): missed rate changes taken from the modules' dated history,
    missing reverse charge, OSS taxed at the home rate, intra-EU supply taxed as domestic,
    reduced-rate product mapped to standard, export mapped to the intra-EU code, a scenario not run.
    """
    rows = []
    codes = list(dict.fromkeys(pack["reporting_country"]))
    index = {cc: i for i, cc in enumerate(list_countries())}
    configs = {cc: get_country(cc) for cc in codes}
    catalogs = {cc: load_catalog(configs[cc].catalog_path) for cc in codes}
    first_reduced: set[str] = set()
    for _, s in pack.iterrows():
        cc = s["reporting_country"]
        i = index.get(cc, 0)
        cfg, catalog = configs[cc], catalogs[cc]
        on = s["document_date"]
        std = cfg.standard_rate_on(on)
        code, rate, rc = s["expected_tax_code"], float(s["expected_rate"]), bool(s["expected_reverse_charge"])
        short = s["scenario_id"].split("-", 2)[-1]

        old = _historical_rate(cfg, s)
        if old is not None:
            rate = old
        elif short == "B2B-SRV-IN-EU" and i % 4 == 1:
            rc = False
        elif short == "OSS-GOODS" and i % 5 == 2:
            rate = std
        elif short == "ICS-GOODS" and i % 6 == 3:
            dom = _pick(catalog, "sale", "domestic", on, std)
            code, rate = (dom.code if dom else code), std
        elif short.startswith("DOM-RED") and i % 7 == 4 and cc not in first_reduced:
            dom = _pick(catalog, "sale", "domestic", on, std)
            code, rate = (dom.code if dom else code), std
        elif short == "EXPORT" and i % 8 == 6:
            wdt = _pick(catalog, "sale", "wdt", on)
            code = wdt.code if wdt else code
        elif short == "TRIANG" and i % 9 == 5:
            continue  # not run in the engine
        if short.startswith("DOM-RED"):
            first_reduced.add(cc)
        rows.append(
            {
                "scenario_id": s["scenario_id"],
                "actual_tax_code": code,
                "actual_rate": rate,
                "actual_reverse_charge": "Y" if rc else "N",
                "engine": "Sample tax engine export (simulated)",
            }
        )
    return pd.DataFrame(rows)


# ---------------------------------------------------------------------------
# Comparison
# ---------------------------------------------------------------------------
def _likely_causes(s: pd.Series, a_code: str, a_rate: float | None, a_rc: bool | None,
                   cfg: CountryConfig, catalog: dict[str, TaxCode]) -> list[str]:
    causes: list[str] = []
    e_code = str(s["expected_tax_code"] or "").upper()
    e_rate = float(s["expected_rate"])
    e_rc = bool(s["expected_reverse_charge"])
    on = s["document_date"]
    std = cfg.standard_rate_on(on)
    category = s["category"]

    if a_rc is not None and a_rc != e_rc:
        causes.append(CAUSE_RC_MISSING if e_rc else CAUSE_RC_WRONG)

    if a_rate is not None and abs(a_rate - e_rate) > 0.005:
        historical = {float(r["rate"]) for r in cfg.rates if r.get("valid_to") and r["valid_to"] < on}
        historical |= {float(h["rate"]) for h in cfg.standard_rate_history if h.get("valid_to") and h["valid_to"] < on}
        historical |= {r.rate for r in cfg.rate_rules if r.valid_to and r.valid_to < on and s["product_category"] in r.keywords}
        if category.startswith("Distance sales") and abs(a_rate - std) < 0.005:
            causes.append(CAUSE_OSS)
        elif a_rate in historical:
            causes.append(CAUSE_OUTDATED)
        elif category.startswith("Domestic supply – reduced") and abs(a_rate - std) < 0.005:
            causes.append(CAUSE_PRODUCT)
        elif e_rate == 0 and abs(a_rate - std) < 0.005 and s["ship_to_country"] != s["reporting_country"]:
            causes.append(CAUSE_POS)
        else:
            causes.append(f"{CAUSE_RATE} ({a_rate:g}% instead of {e_rate:g}%)")

    if e_code and a_code and a_code != e_code:
        known = catalog.get(a_code)
        if known is None:
            causes.append(f"{CAUSE_UNKNOWN_CODE} ({a_code})")
        elif CAUSE_PRODUCT in causes and known.treatment == "domestic":
            pass  # same root cause: the standard-rate code was picked
        else:
            if known.treatment == "domestic" and s["expected_treatment"] in {"wdt", "export", "art_28b_sale", "oss"}:
                if CAUSE_POS not in causes:
                    causes.append(CAUSE_POS)
            causes.append(f"{CAUSE_MAPPING}: {a_code} is a '{known.treatment}' code, expected {e_code}")
    elif e_code and not a_code:
        causes.append(f"{CAUSE_MAPPING}: no tax code returned, expected {e_code}")
    return causes


def compare_results(pack: pd.DataFrame, actual: pd.DataFrame) -> pd.DataFrame:
    """Expected vs actual per scenario: status PASS / FAIL / NOT RUN plus checks and a likely cause."""
    actual = normalize_actual(actual)
    by_id = {row["scenario_id"]: row for row in actual.to_dict(orient="records")}
    configs: dict[str, CountryConfig] = {}
    catalogs: dict[str, dict[str, TaxCode]] = {}
    rows = []
    for _, s in pack.iterrows():
        cc = s["reporting_country"]
        if cc not in configs:
            configs[cc] = get_country(cc)
            catalogs[cc] = load_catalog(configs[cc].catalog_path)
        got = by_id.get(s["scenario_id"])
        base = {
            "scenario_id": s["scenario_id"], "reporting_country": cc, "category": s["category"],
            "title": s["title"], "expected_tax_code": s["expected_tax_code"],
            "expected_rate": float(s["expected_rate"]), "expected_reverse_charge": bool(s["expected_reverse_charge"]),
        }
        if got is None:
            rows.append({**base, "actual_tax_code": "", "actual_rate": None, "actual_reverse_charge": None,
                         "code_ok": False, "rate_ok": False, "rc_ok": False, "status": MISSING,
                         "likely_cause": CAUSE_MISSING})
            continue
        a_code = str(got.get("actual_tax_code") or "").upper()
        a_rate = None if _is_blank(got.get("actual_rate")) else float(got["actual_rate"])
        a_rc = None if _is_blank(got.get("actual_reverse_charge")) else bool(got["actual_reverse_charge"])
        e_code = str(s["expected_tax_code"] or "").upper()
        code_ok = (not e_code) or a_code == e_code
        rate_ok = a_rate is not None and abs(a_rate - float(s["expected_rate"])) <= 0.005
        rc_ok = a_rc is not None and a_rc == bool(s["expected_reverse_charge"])
        ok = code_ok and rate_ok and rc_ok
        causes = [] if ok else _likely_causes(s, a_code, a_rate, a_rc, configs[cc], catalogs[cc])
        if not ok and a_rate is None:
            causes.append("No rate returned")
        if not ok and a_rc is None:
            causes.append("No reverse-charge flag returned")
        rows.append({**base, "actual_tax_code": a_code, "actual_rate": a_rate, "actual_reverse_charge": a_rc,
                     "code_ok": code_ok, "rate_ok": rate_ok, "rc_ok": rc_ok,
                     "status": PASS if ok else FAIL, "likely_cause": "; ".join(dict.fromkeys(causes))})
    return pd.DataFrame(rows)


def summarize(results: pd.DataFrame) -> pd.DataFrame:
    """Per-country pass rate."""
    columns = ["reporting_country", "scenarios", "passed", "failed", "not_run", "pass_rate"]
    if results.empty:
        return pd.DataFrame(columns=columns)
    rows = []
    for cc, group in results.groupby("reporting_country", sort=True):
        passed = int((group["status"] == PASS).sum())
        rows.append({
            "reporting_country": cc,
            "scenarios": len(group),
            "passed": passed,
            "failed": int((group["status"] == FAIL).sum()),
            "not_run": int((group["status"] == MISSING).sum()),
            "pass_rate": round(passed / len(group) * 100, 1),
        })
    return pd.DataFrame(rows, columns=columns)


def short_cause(text: str) -> str:
    """First cause, without the details in brackets / after a colon (for charts)."""
    first = (text or "").split(";")[0]
    return first.split(":")[0].split(" (")[0].strip() if not first.startswith("Wrong place") else first.strip()


def cause_counts(results: pd.DataFrame) -> pd.DataFrame:
    """How often each likely cause occurs among the failures (first cause per scenario)."""
    failed = results[results["status"] != PASS]
    if failed.empty:
        return pd.DataFrame(columns=["likely_cause", "count"])
    first = failed["likely_cause"].fillna("").map(short_cause)
    return first.value_counts().rename_axis("likely_cause").reset_index(name="count")


# ---------------------------------------------------------------------------
# Excel output
# ---------------------------------------------------------------------------
DISCLAIMER = (
    "Portfolio demo – not tax advice. Expected outcomes are a snapshot of the app's EU-27 country modules "
    "(rates from the EU TEDB database, return boxes from official forms where verified). Check before use."
)


def _autofit(ws, max_width: int = 60) -> None:
    for column in ws.columns:
        width = max(len(str(cell.value or "")) for cell in column)
        ws.column_dimensions[column[0].column_letter].width = min(max(10, width + 2), max_width)
    ws.freeze_panes = "A2"


def scenario_pack_csv(pack: pd.DataFrame, preset: str = "generic", *, descriptions: bool = False,
                      mapping: dict[str, str] | None = None) -> bytes:
    """Scenario pack as CSV (input fields in the selected system's names; technical header only by default)."""
    return frame_to_csv(pack, preset, descriptions=descriptions, mapping=mapping)


def actual_template(pack: pd.DataFrame) -> pd.DataFrame:
    template = pack[["scenario_id"]].copy()
    for col in ACTUAL_COLUMNS[1:]:
        template[col] = ""
    return template


def scenario_pack_excel(pack: pd.DataFrame, preset: str = "generic", *, descriptions: bool | None = None,
                        mapping: dict[str, str] | None = None, lang: str = "en") -> bytes:
    """Scenario pack as an Excel workbook: Scenarios, an empty actual-results template, About.

    With an ERP preset the input and actual-result columns use that system's field names and a row of
    readable descriptions sits above the field names (descriptions=None: on for presets, off for generic).
    """
    with_desc = default_descriptions(preset, descriptions)
    snap = rules_snapshot(sorted(set(pack["reporting_country"])) or None)
    layout = ("Row 1 = readable description, row 2 = field name, data from row 3 (the app skips row 1 on upload)."
              if with_desc else "Row 1 = field name.")
    about = pd.DataFrame({"item": ["Purpose", "Rules snapshot", "Countries", "Scenarios", "Field names", "Layout",
                                   "How to use", "Disclaimer"],
                          "value": [
                              "Regression test cases for VAT determination in a tax engine (Vertex, ONESOURCE, Avalara) or ERP.",
                              f"{snap['date']} – {snap['source']}",
                              str(pack["reporting_country"].nunique()),
                              str(len(pack)),
                              PRESET_LABELS.get(preset, preset),
                              layout,
                              "Load the Scenarios sheet into your test harness, run the engine, fill the Actual_results "
                              "sheet (Y/N for reverse charge) and upload it back to the app.",
                              DISCLAIMER,
                          ]})
    buffer = io.BytesIO()
    with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
        frame_to_sheet(writer, pack, "Scenarios", preset, descriptions=with_desc, mapping=mapping, lang=lang)
        frame_to_sheet(writer, actual_template(pack), "Actual_results", preset, descriptions=with_desc,
                       mapping=mapping, lang=lang)
        about.to_excel(writer, sheet_name="About", index=False)
        _autofit(writer.book["About"])
    return buffer.getvalue()


def write_test_report(results: pd.DataFrame, path: str | Path | None = None, preset: str = "generic", *,
                      descriptions: bool | None = None, mapping: dict[str, str] | None = None,
                      system_label: str = "", lang: str = "en") -> bytes:
    """Regression test report (Summary, Results colour-coded, Failures, Causes, About). Returns the bytes.

    With an ERP preset the scenario / actual columns use the system's field names (XBLNR, MWSKZ, KBETR ...)
    and a row of readable descriptions sits above the field-name row.
    """
    from openpyxl.styles import PatternFill

    with_desc = default_descriptions(preset, descriptions)
    green = PatternFill("solid", fgColor="C6EFCE")
    red = PatternFill("solid", fgColor="FFC7CE")
    amber = PatternFill("solid", fgColor="FFEB9C")
    summary = summarize(results)
    snap = rules_snapshot(sorted(set(results["reporting_country"])) or None)
    total = len(results)
    passed = int((results["status"] == PASS).sum())
    system = PRESET_LABELS.get(preset, preset) if preset != OTHER_KEY else (system_label or PRESET_LABELS[OTHER_KEY])
    if system_label and preset != OTHER_KEY:
        system = f"{system} – {system_label}"
    about = pd.DataFrame({"item": ["Scenarios", "Passed", "Failed / not run", "Pass rate", "Rules snapshot",
                                   "Source system / field names", "Disclaimer"],
                          "value": [str(total), str(passed), str(total - passed),
                                    f"{(passed / total * 100 if total else 0):.1f}%",
                                    f"{snap['date']} – {snap['source']}", system, DISCLAIMER]})
    buffer = io.BytesIO()
    with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
        rows = {}
        for name, frame in (("Summary", summary), ("Results", results),
                            ("Failures", results[results["status"] != PASS]), ("Causes", cause_counts(results))):
            rows[name] = frame_to_sheet(writer, frame, name, preset, descriptions=with_desc, mapping=mapping, lang=lang)
        about.to_excel(writer, sheet_name="About", index=False)
        style_header(writer.book["About"], ["item", "value"], False)
        _autofit(writer.book["About"])
        for name in ("Results", "Failures"):
            ws = writer.book[name]
            header = rows[name]
            col = list(results.columns).index("status")
            for row in ws.iter_rows(min_row=header + 1):
                value = row[col].value
                row[col].fill = green if value == PASS else (amber if value == MISSING else red)
        ws = writer.book["Summary"]
        col = list(summary.columns).index("pass_rate")
        for row in ws.iter_rows(min_row=rows["Summary"] + 1):
            value = float(row[col].value or 0)
            row[col].fill = green if value >= 100 else (amber if value >= 90 else red)
    data = buffer.getvalue()
    if path:
        Path(path).write_bytes(data)
    return data
