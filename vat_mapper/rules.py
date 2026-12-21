"""Deterministic VAT treatment rules (the 'safe' layer) - the EU core.

Why this exists
---------------
An LLM is good at reading a free-text description and proposing a reduced
VAT rate. It is a poor source of truth for place-of-supply law. That is why
we first classify the *treatment* in plain Python (domestic, intra-EU supply,
export, B2B services to another EU country, intra-EU acquisition, import of
services, ...) and only then ask the model to pick a tax code, usually from a
short allowed list.

Core vs. country module
-----------------------
The place-of-supply logic below is the *common EU core*: it is based on the
EU VAT Directive, which all Member States implement. Everything that differs
per country (rates, tax codes, return boxes, exemptions wording, domestic
reverse charge such as construction) comes from a CountryConfig loaded from
countries/<CC>/. The reporting entity's country (``country.code``) plays the
role of "home": domestic = home country, intra-EU = another EU country.

Treatment keys (the shared vocabulary of the core)
  domestic, domestic_zero, wdt (intra-EU supply of goods), export,
  art_28b_sale (B2B services to another EU country - historical Polish name),
  oss, exempt, wnt (intra-EU acquisition), import_services_28b (services from
  an EU supplier), import_services_third (services from outside the EU),
  import_goods, domestic_reverse_charge, unclear.

These rules are intentionally simplified. They assume a single invoice line.
They do not cover triangulation, chain transactions, consignment stock, the
margin schemes, or a full OSS calculation. Ambiguous cases are flagged for a
human.
"""

from __future__ import annotations

import re
import unicodedata

from vat_mapper.catalog import codes_for
from vat_mapper.countries import CountryConfig, get_country
from vat_mapper.models import InvoiceLine, RuleResult, TaxCode

# EU-27 country codes (United Kingdom is not included - it is a third country).
EU_COUNTRIES = {
    "AT", "BE", "BG", "HR", "CY", "CZ", "DK", "EE", "FI", "FR",
    "DE", "GR", "HU", "IE", "IT", "LV", "LT", "LU", "MT", "NL",
    "PL", "PT", "RO", "SK", "SI", "ES", "SE",
}

# Common aliases that appear on invoices.
COUNTRY_ALIASES = {
    "UK": "GB",
    "EL": "GR",  # Greece is sometimes coded EL in VAT IDs
    "UKR": "UA",
}

# Exceptions to the general B2B place-of-supply rule (the place of supply may
# not follow the customer). If we see these, we do not auto-accept it.
# Patterns are accent-free and lower-case; they cover Polish, German, English.
PLACE_OF_SUPPLY_EXCEPTION_PATTERNS = [
    r"instalacj",
    r"montaz",
    r"nieruchom",
    r"budowl",
    r"hotel",
    r"nocleg",
    r"restaurac",
    r"catering(?!.*kraj)",  # catering abroad is an exception; domestic catering is just a reduced rate
    r"wst[eę]p na",
    r"transport osob",
    r"przewoz osob",
    # German / English additions for the DE and IE modules
    r"install",
    r"montage",
    r"immobilie",
    r"grundstuck",
    r"real estate",
    r"construction",
    r"bauleistung",
    r"bauarbeiten",
    r"beherbergung",
    r"unterkunft",
    r"accommodation",
]

# Domestic hospitality is a normal domestic supply, not a place-of-supply exception.
DOMESTIC_HOSPITALITY_PATTERNS = [
    r"gastronom", r"catering", r"restaurac", r"hotel", r"nocleg",
    r"restaurant", r"verpflegung", r"speisen", r"beherbergung", r"unterkunft", r"accommodation",
]

# Samples / gifts often have special VAT consequences.
SAMPLE_GIFT_PATTERNS = [
    r"probk",
    r"sample",
    r"prezent",
    r"bez wynagrodzen",
    r"wartosc symbolicz",
    r"warenmuster",
    r"gratisprobe",
    r"free of charge",
]

# Descriptions that are too vague to classify a domestic rate safely.
VAGUE_DESCRIPTION_PATTERNS = [
    r"opis niepeln",
    r"brak opisu",
    r"towary\s*$",
    r"uslugi\s*$",
    r"various goods",
    r"as per attachment",
    r"zgodnie z zalaczn",
    r"beschreibung unvollst",
    r"description incomplete",
    r"incomplete description",
]


def normalize_country(code: str) -> str:
    """Normalise a country code (trim, upper case, apply aliases)."""

    value = (code or "").strip().upper()
    return COUNTRY_ALIASES.get(value, value)


def is_eu(code: str) -> bool:
    """True if the country is an EU-27 member state."""

    return normalize_country(code) in EU_COUNTRIES


def is_third_country(code: str) -> bool:
    """True if we have a country code that is not in the EU-27."""

    value = normalize_country(code)
    return bool(value) and value not in EU_COUNTRIES


# Letters that do not decompose under Unicode NFD, so we map them by hand.
_EXTRA_LETTER_MAP = str.maketrans({"ł": "l", "Ł": "L", "ß": "ss"})


def _strip_accents(text: str) -> str:
    """Remove diacritics so that 'próbek', 'probek', 'niepełny' and 'Getränke' all match."""

    decomposed = unicodedata.normalize("NFD", (text or "").translate(_EXTRA_LETTER_MAP))
    return "".join(ch for ch in decomposed if unicodedata.category(ch) != "Mn")


def normalize_text(text: str) -> str:
    """Lower-case, accent-free text used only for keyword matching."""

    return _strip_accents(text or "").lower()


def _matches_any(text: str, patterns: list[str]) -> bool:
    haystack = normalize_text(text)
    return any(re.search(pattern, haystack) for pattern in patterns)


def _has_vat_id(value: str) -> bool:
    """A very light check: the ID looks like it starts with a country code.

    This light check only decides the rule confidence. Since v3.11 the mapper results also run the
    VAT ID check (vat_mapper.vatid.lines): national check digits always, and an optional live VIES
    call with the consultation evidence, for the treatments where the counterparty VAT ID matters.
    """

    cleaned = re.sub(r"[\s\.-]", "", value or "").upper()
    return bool(re.match(r"^[A-Z]{2}[A-Z0-9]{4,}$", cleaned))


def _result(
    treatment: str,
    allowed_codes: list[str],
    notes: str,
    confidence: float,
    review_reasons: list[str] | None = None,
) -> RuleResult:
    reasons = review_reasons or []
    return RuleResult(
        treatment=treatment,
        allowed_codes=allowed_codes,
        notes=notes,
        confidence=max(0.0, min(1.0, confidence)),
        needs_manual_review=bool(reasons),
        review_reasons=reasons,
    )


def apply_rules(
    line: InvoiceLine,
    catalog: dict[str, TaxCode],
    country: CountryConfig | None = None,
) -> RuleResult:
    """Classify one invoice line into a VAT treatment and an allowed-code list.

    ``country`` is the reporting entity's country module (default: Poland).
    """

    country = country or get_country("PL")
    result = _classify(line, catalog, country)
    return _apply_local_review_rules(result, line, country)


def _classify(line: InvoiceLine, catalog: dict[str, TaxCode], country: CountryConfig) -> RuleResult:
    side = (line.transaction_type or "").strip().lower()
    kind = (line.goods_or_services or "").strip().lower()
    b2b = (line.b2b_b2c or "").strip().upper()

    review: list[str] = []

    if side not in {"sale", "purchase"}:
        return _result(
            "unclear",
            [],
            "transaction_type must be 'sale' or 'purchase'.",
            0.2,
            ["Niepoprawny typ transakcji (oczekiwano sale/purchase)."],
        )
    if kind not in {"goods", "services"}:
        return _result(
            "unclear",
            [],
            "goods_or_services must be 'goods' or 'services'.",
            0.2,
            ["Niepoprawny typ: oczekiwano goods lub services."],
        )
    if b2b not in {"B2B", "B2C"}:
        review.append("Brak oznaczenia B2B/B2C – przyjęto ostrożną klasyfikację.")

    if side == "sale":
        return _rules_sale(line, catalog, country, kind, b2b, review)
    return _rules_purchase(line, catalog, country, kind, b2b, review)


def _apply_local_review_rules(result: RuleResult, line: InvoiceLine, country: CountryConfig) -> RuleResult:
    """Country-specific 'always look at this' rules from country.json (e.g. DE drinks at 19%)."""

    for item in country.local_review_rules:
        if _matches_any(line.description, item.get("patterns", [])):
            message = item.get("message", "Reguła lokalna wymaga weryfikacji.")
            if message not in result.review_reasons:
                result.review_reasons.append(message)
            result.needs_manual_review = True
            result.confidence = min(result.confidence, 0.6)
    return result


def _ref(country: CountryConfig, treatment: str, default: str) -> str:
    """Legal reference text for a treatment, taken from the country module."""
    return country.legal_refs.get(treatment, default)


def _is_domestic_reverse_charge(line: InvoiceLine, country: CountryConfig, b2b: str) -> bool:
    """Country-specific domestic reverse charge (e.g. construction services)."""

    settings = country.domestic_reverse_charge
    if not country.reverse_charge_enabled or b2b != "B2B":
        return False
    return _matches_any(line.description, settings.get("patterns", []))


def _rules_sale(
    line: InvoiceLine,
    catalog: dict[str, TaxCode],
    country: CountryConfig,
    kind: str,
    b2b: str,
    review: list[str],
) -> RuleResult:
    home = country.code
    supplier = normalize_country(line.supplier_country) or home
    customer = normalize_country(line.customer_country)
    ship_from = normalize_country(line.ship_from_country) or supplier
    ship_to = normalize_country(line.ship_to_country) or customer

    if supplier and supplier != home:
        review.append(
            f"Sprzedaż: dostawca nie jest z {home}. To narzędzie zakłada podatnika z kraju modułu ({country.name_pl})."
        )

    # Exempt supplies (e.g. financial services) can override the standard place-of-supply path.
    if _matches_any(line.description, country.exempt_patterns):
        codes = codes_for(catalog, side="sale", treatment="exempt")
        review.append(country.exempt_message)
        return _result(
            "exempt",
            codes,
            "Description looks like an exempt financial service (simplified keyword rule).",
            0.7,
            review,
        )

    if kind == "goods":
        return _rules_sale_goods(line, catalog, country, b2b, ship_from, ship_to, customer, review)
    return _rules_sale_services(line, catalog, country, b2b, customer, review)


def _rules_sale_goods(
    line: InvoiceLine,
    catalog: dict[str, TaxCode],
    country: CountryConfig,
    b2b: str,
    ship_from: str,
    ship_to: str,
    customer: str,
    review: list[str],
) -> RuleResult:
    home = country.code

    if _matches_any(line.description, SAMPLE_GIFT_PATTERNS):
        review.append(
            "Próbki / prezenty / wartość symboliczna – sprawdź zasady opodatkowania nieodpłatnych wydań."
        )

    if not ship_to:
        return _result(
            "unclear",
            codes_for(catalog, side="sale", treatment="domestic"),
            "Missing ship-to / customer country.",
            0.3,
            review + ["Brak kraju dostawy / nabywcy."],
        )

    # Domestic supply: goods stay in the home country.
    if ship_from == home and ship_to == home:
        codes = codes_for(catalog, side="sale", treatment="domestic")
        rates = "%/".join(f"{r:g}" for r in sorted(country.rates_on(line.document_date)) if r > 0)
        if len((line.description or "").strip()) < 12 or _matches_any(line.description, VAGUE_DESCRIPTION_PATTERNS):
            review.append(f"Zbyt krótki lub niejasny opis towaru – stawka {rates}% wymaga weryfikacji.")
            confidence = 0.45
        else:
            # Treatment is clear; the reduced vs standard *rate* still needs classification.
            confidence = 0.8
        return _result(
            "domestic",
            codes,
            f"Domestic supply of goods in {country.name_en}. Rate ({rates.replace('%', '')}) depends on the product.",
            confidence,
            review,
        )

    # Intra-EU B2B dispatch of goods (WDT).
    if ship_from == home and is_eu(ship_to) and ship_to != home and b2b == "B2B":
        codes = codes_for(catalog, side="sale", treatment="wdt")
        if not _has_vat_id(line.counterparty_vat_id):
            review.append(
                "WDT wymaga zwykle ważnego numeru VAT UE nabywcy (wynik kontroli numeru VAT – patrz kolumny kontroli VAT ID)."
            )
            return _result(
                "wdt",
                codes,
                "Looks like an intra-EU supply of goods (WDT), but the customer VAT ID is missing or incomplete.",
                0.55,
                review,
            )
        confidence = 0.7 if review else 0.92
        return _result(
            "wdt",
            codes,
            f"Intra-EU supply of goods (WDT): B2B goods dispatched from {home} to another EU country.",
            confidence,
            review,
        )

    # Intra-EU B2C distance sales - OSS may apply. We do not auto-decide the rate.
    if ship_from == home and is_eu(ship_to) and ship_to != home and b2b == "B2C":
        codes = codes_for(catalog, side="sale", treatment="oss")
        review.append(
            "Sprzedaż wysyłkowa B2C do innego kraju UE – sprawdź procedurę OSS / próg i stawkę kraju przeznaczenia."
        )
        return _result(
            "oss",
            codes,
            "Possible EU B2C distance sale (OSS). This educational tool does not calculate the destination rate.",
            0.4,
            review,
        )

    # Export of goods outside the EU.
    if ship_from == home and is_third_country(ship_to):
        codes = codes_for(catalog, side="sale", treatment="export")
        return _result(
            "export",
            codes,
            "Export of goods to a third country (outside the EU), e.g. the United Kingdom after Brexit. "
            "In real life, evidence that the goods left the EU is required.",
            0.85 if not review else 0.7,
            review,
        )

    review.append("Nie udało się jednoznacznie ustalić miejsca opodatkowania dostawy towarów.")
    return _result(
        "unclear",
        [],
        "Could not determine a single goods-supply treatment from the countries provided.",
        0.3,
        review,
    )


def _rules_sale_services(
    line: InvoiceLine,
    catalog: dict[str, TaxCode],
    country: CountryConfig,
    b2b: str,
    customer: str,
    review: list[str],
) -> RuleResult:
    home = country.code

    # Services tied to immovable property, installation, hospitality, etc.
    # are exceptions to the general B2B place-of-supply rule.
    exception_hit = _matches_any(line.description, PLACE_OF_SUPPLY_EXCEPTION_PATTERNS)
    # Domestic catering / restaurant / hotel is a normal domestic supply
    # at a reduced or standard rate - not an 'exception' we need to escalate,
    # unless the customer is abroad.
    domestic_hospitality = customer in {"", home} and _matches_any(
        line.description, DOMESTIC_HOSPITALITY_PATTERNS
    )

    if b2b == "B2B" and customer and customer != home:
        if exception_hit:
            review.append(
                f"Opis sugeruje wyjątek od ogólnej zasady {country.b2b_services_rule_label} "
                "(np. instalacja, nieruchomość, hotel). Miejsce świadczenia wymaga ręcznej oceny."
            )
            return _result(
                "unclear",
                codes_for(catalog, side="sale", treatment="art_28b_sale")
                + codes_for(catalog, side="sale", treatment="domestic"),
                f"Possible {_ref(country, 'art_28b_sale', 'B2B')} service, but the description looks like a place-of-supply exception.",
                0.35,
                review,
            )
        codes = codes_for(catalog, side="sale", treatment="art_28b_sale")
        return _result(
            "art_28b_sale",
            codes,
            f"B2B services, customer established outside {country.name_en} – general rule of "
            f"{_ref(country, 'art_28b_sale', 'the general B2B rule')} (place of supply at the customer).",
            0.88,
            review,
        )

    # Domestic reverse charge (country module), e.g. construction services.
    if customer in {"", home} and _is_domestic_reverse_charge(line, country, b2b):
        review.append(country.domestic_reverse_charge.get("message", "Możliwe krajowe odwrotne obciążenie."))
        return _result(
            "domestic_reverse_charge",
            codes_for(catalog, side="sale", treatment="domestic_reverse_charge"),
            f"Possible domestic reverse charge in {country.name_en} (supplier side): no VAT on the invoice, "
            "the customer accounts for it. Conditions must be confirmed.",
            0.7,
            review,
        )

    # B2C services: general rule is the supplier's country, with exceptions.
    if b2b == "B2C" and customer and customer != home:
        review.append(
            "Usługa B2C dla klienta spoza kraju modułu – sprawdź wyjątki od zasady ogólnej (np. nieruchomości, wstęp na imprezy)."
        )

    if exception_hit and not domestic_hospitality:
        review.append("Opis usługi może wskazywać na szczególne miejsce świadczenia.")

    codes = codes_for(catalog, side="sale", treatment="domestic")
    if len((line.description or "").strip()) < 12:
        review.append("Zbyt krótki opis usługi – stawka wymaga weryfikacji.")
        confidence = 0.45
    else:
        confidence = 0.8
    return _result(
        "domestic",
        codes,
        f"Domestic (or treated-as-domestic) supply of services in {country.name_en}. Rate depends on the service.",
        confidence,
        review,
    )


def _rules_purchase(
    line: InvoiceLine,
    catalog: dict[str, TaxCode],
    country: CountryConfig,
    kind: str,
    b2b: str,
    review: list[str],
) -> RuleResult:
    home = country.code
    supplier = normalize_country(line.supplier_country)
    customer = normalize_country(line.customer_country) or home
    ship_from = normalize_country(line.ship_from_country) or supplier

    if customer and customer != home:
        review.append(
            f"Zakup: nabywca nie jest z {home}. To narzędzie zakłada podatnika z kraju modułu ({country.name_pl})."
        )

    adjective = country.adjective_en  # e.g. "Polish" - used in the English rule notes below

    if kind == "goods":
        if supplier == home:
            codes = codes_for(catalog, side="purchase", treatment="domestic")
            if len((line.description or "").strip()) < 12:
                review.append("Zbyt krótki opis zakupu – stawka wymaga weryfikacji.")
                confidence = 0.45
            else:
                confidence = 0.8
            return _result(
                "domestic",
                codes,
                f"Domestic purchase from a {adjective} supplier. Rate depends on the product or service.",
                confidence,
                review,
            )
        if is_eu(supplier) and supplier != home:
            codes = codes_for(catalog, side="purchase", treatment="wnt")
            if b2b != "B2B":
                review.append("WNT dotyczy zwykle transakcji B2B.")
            notes = (
                "Intra-EU acquisition of goods (WNT): goods acquired from another EU Member State."
            )
            if len(codes) <= 1:
                # Only one acquisition code in the catalog -> it carries the standard rate.
                notes += (
                    f" The catalog default rate is {country.standard_rate:g}%; "
                    "reduced-rate goods would need a different code."
                )
                if codes and _matches_any(line.description, country.reduced_rate_hint_patterns):
                    rate = catalog[codes[0]].rate if codes[0] in catalog else country.standard_rate
                    review.append(
                        f"WNT: opis sugeruje towar z możliwą stawką obniżoną, a katalogowy kod {codes[0]} ma {rate:g}%."
                    )
            else:
                notes += " The catalog has several acquisition codes (one per rate); the rate follows the goods."
            return _result(
                "wnt",
                codes,
                notes,
                0.8 if not review else 0.6,
                review,
            )
        if is_third_country(supplier) or is_third_country(ship_from):
            codes = codes_for(catalog, side="purchase", treatment="import_goods")
            review.append(
                "Import towarów spoza UE – rozliczenie zależy od odprawy celnej. Wymagana weryfikacja ręczna."
            )
            return _result(
                "import_goods",
                codes,
                "Import of goods from a third country. Customs and import-VAT handling are out of scope here.",
                0.4,
                review,
            )

    if kind == "services":
        if supplier == home:
            if _is_domestic_reverse_charge(line, country, b2b):
                review.append(country.domestic_reverse_charge.get("message", "Możliwe krajowe odwrotne obciążenie."))
                return _result(
                    "domestic_reverse_charge",
                    codes_for(catalog, side="purchase", treatment="domestic_reverse_charge"),
                    f"Possible domestic reverse charge in {country.name_en} (customer side): the customer "
                    "accounts for the VAT. Conditions must be confirmed.",
                    0.7,
                    review,
                )
            codes = codes_for(catalog, side="purchase", treatment="domestic")
            confidence = 0.45 if len((line.description or "").strip()) < 12 else 0.8
            if confidence < 0.5:
                review.append("Zbyt krótki opis zakupu – stawka wymaga weryfikacji.")
            return _result(
                "domestic",
                codes,
                f"Domestic purchase of services from a {adjective} supplier. Rate depends on the service.",
                confidence,
                review,
            )
        if is_eu(supplier) and supplier != home:
            codes = codes_for(catalog, side="purchase", treatment="import_services_28b")
            return _result(
                "import_services_28b",
                codes,
                "Import of services from another EU country – reverse charge under "
                f"{_ref(country, 'import_services_28b', 'the general B2B rule')}.",
                0.88,
                review,
            )
        if is_third_country(supplier):
            codes = codes_for(catalog, side="purchase", treatment="import_services_third")
            return _result(
                "import_services_third",
                codes,
                f"Import of services from outside the EU – reverse charge ({adjective} customer accounts for VAT).",
                0.85,
                review,
            )

    review.append("Nie udało się jednoznacznie ustalić traktowania zakupu.")
    return _result(
        "unclear",
        [],
        "Could not determine a single purchase treatment from the countries provided.",
        0.3,
        review,
    )
