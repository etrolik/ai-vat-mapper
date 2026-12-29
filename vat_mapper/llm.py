"""Pluggable LLM layer: OpenAI when a key is present, otherwise a mock.

The rest of the pipeline never talks to OpenAI directly. It only calls
LlmClient.suggest(...). That makes it easy to swap providers later, and
it lets us demonstrate the full flow without spending any API credit.
"""

from __future__ import annotations

import json
import os
import re
from abc import ABC, abstractmethod

from vat_mapper.countries import CountryConfig, get_country
from vat_mapper.i18n import norm_lang, tr
from vat_mapper.models import InvoiceLine, LlmSuggestion, RuleResult, TaxCode
from vat_mapper.rules import normalize_text

# NOTE: the keyword lists the mock uses to guess a reduced rate used to live
# here as RATE_5_KEYWORDS / RATE_8_KEYWORDS. They now live in each country's
# country.json ("rate_rules"), because rates and products differ per country.


class LlmClient(ABC):
    """Interface that both the mock and the OpenAI client implement."""

    mode: str
    # Language of the justification (v3.8.1): the UI passes the selected language. The mock keeps its
    # Polish source texts by default; any text is shown in the UI language through vat_mapper.i18n.tr.
    language: str = "pl"

    @abstractmethod
    def suggest(
        self,
        invoice: InvoiceLine,
        rule: RuleResult,
        catalog: dict[str, TaxCode],
        country: CountryConfig | None = None,
    ) -> LlmSuggestion:
        """Return a structured tax-code suggestion for one invoice line.

        ``country`` is the reporting entity's country module (default: Poland).
        """


def build_llm_client(mode: str | None = None, language: str | None = None, api_key: str | None = None,
                     allow_env_key: bool = True) -> LlmClient:
    """allow_env_key=False (the Streamlit app) uses only the given session key and never OPENAI_API_KEY
    from the environment or Streamlit secrets; without a session key the offline mock is used."""
    if api_key and (mode or "").strip().lower() == "openai":
        client = OpenAiLlmClient(api_key=api_key)  # session-only key, never written to os.environ
    elif not allow_env_key:
        client = MockLlmClient()
    else:
        client = _build_llm_client(mode)
    if language:
        client.language = norm_lang(language)
    return client


def _build_llm_client(mode: str | None = None) -> LlmClient:
    """Create a client.

    mode:
      - "mock"    – always use the offline mock
      - "openai"  – use the OpenAI API (requires OPENAI_API_KEY)
      - "auto" or None – OpenAI if the key is set, otherwise mock
    """

    requested = (mode or os.getenv("VAT_MAPPER_MODE") or "auto").strip().lower()
    has_key = bool(os.getenv("OPENAI_API_KEY", "").strip())

    if requested == "mock":
        return MockLlmClient()
    if requested == "openai":
        if not has_key:
            raise RuntimeError(
                "Mode is 'openai' but the environment variable OPENAI_API_KEY is empty. "
                "Copy .env.example to .env and add your key, or run with --mode mock."
            )
        return OpenAiLlmClient()
    if requested in {"auto", ""}:
        return OpenAiLlmClient() if has_key else MockLlmClient()
    raise ValueError(f"Unknown LLM mode: {mode}. Use auto, mock or openai.")


class FallbackLlmClient(LlmClient):
    """Wraps an OpenAI client: if a call fails (bad key, missing permission, network, timeout), that line and
    every later line use the offline mock instead, so the run finishes with a labelled MOCK result."""

    mode = "OPENAI"

    def __init__(self, client: LlmClient) -> None:
        self.client = client
        self.mock = MockLlmClient()
        self.failed = False
        self.error = ""

    @property
    def language(self) -> str:  # type: ignore[override]
        return self.client.language

    @language.setter
    def language(self, value: str) -> None:
        self.client.language = value
        self.mock.language = value

    def suggest(self, invoice, rule, catalog, country=None) -> LlmSuggestion:
        if not self.failed:
            try:
                return self.client.suggest(invoice, rule, catalog, country)
            except Exception as exc:  # noqa: BLE001 - fall back instead of failing the run
                self.failed = True
                self.error = type(exc).__name__
                self.mode = "MOCK"
        return self.mock.suggest(invoice, rule, catalog, country)


# ---------------------------------------------------------------------------
# Mock client – no network, clearly labelled
# ---------------------------------------------------------------------------

class MockLlmClient(LlmClient):
    """A stand-in that returns the same JSON shape as a real model would.

    It is *not* an AI model. It uses the rule-engine result plus a few
    product keywords. The report always marks these rows as mode = MOCK.
    """

    mode = "MOCK"

    def suggest(
        self,
        invoice: InvoiceLine,
        rule: RuleResult,
        catalog: dict[str, TaxCode],
        country: CountryConfig | None = None,
    ) -> LlmSuggestion:
        country = country or get_country("PL")
        code, rate, confidence, justification = _mock_decide(invoice, rule, catalog, country)
        if self.language != "pl":
            justification = tr(justification, self.language)
        payload = {
            "tax_code": code,
            "rate": rate,
            "confidence": confidence,
            "justification": justification,
        }
        return LlmSuggestion(
            tax_code=code,
            rate=rate,
            confidence=confidence,
            justification=justification,
            mode=self.mode,
            raw_response=json.dumps(payload, ensure_ascii=False),
        )


def _pick_rate(invoice: InvoiceLine, text: str, country: CountryConfig) -> tuple[float, str]:
    """Choose a rate from the country's rate_rules (first matching, date-valid rule wins).

    Rate rules live in countries/<CC>/country.json, so Poland, Germany and
    Ireland can each have their own keywords, rates and validity dates.
    """

    standard = country.standard_rate_on(invoice.document_date)
    for rule in country.rate_rules:
        if rule.applies_on(invoice.document_date) and any(word in text for word in rule.keywords):
            reason = getattr(rule, "reason", None) or (
                f"opis wskazuje na towar lub usługę objętą stawką {rule.rate:g}%"
            )
            return rule.rate, reason
    return standard, f"brak słów kluczowych dla stawki obniżonej, przyjmuję stawkę podstawową {standard:g}%"


def _mock_decide(
    invoice: InvoiceLine,
    rule: RuleResult,
    catalog: dict[str, TaxCode],
    country: CountryConfig,
) -> tuple[str, float, float, str]:
    """Very small keyword helper used only when no API key is available."""

    text = normalize_text(invoice.description)
    allowed = [code.upper() for code in rule.allowed_codes]
    standard = country.standard_rate_on(invoice.document_date)

    # If the rules already narrowed the choice to a single tax code, use it.
    if len(allowed) == 1:
        item = catalog[allowed[0]]
        confidence = min(rule.confidence, 0.9)
        if rule.needs_manual_review:
            confidence = min(confidence, 0.55)
        justification = (
            f"[MOCK] Reguły wskazały jedno traktowanie ({rule.treatment}). "
            f"Proponuję kod {item.code} ({item.description_pl}). {rule.notes}"
        ).rstrip()
        return item.code, item.rate, confidence, justification

    # Several allowed codes (one per rate): pick the rate from the description.
    if len(allowed) > 1 and rule.treatment != "unclear":
        chosen_rate, reason = _pick_rate(invoice, text, country)

        side = invoice.transaction_type
        match = next(
            (
                catalog[code]
                for code in allowed
                if code in catalog
                and catalog[code].rate == chosen_rate
                and catalog[code].side == side
            ),
            None,
        )
        if match is None:
            # Fall back to the standard rate if present, otherwise the first allowed code.
            match = next(
                (catalog[code] for code in allowed if code in catalog and catalog[code].rate == standard),
                catalog[allowed[0]] if allowed and allowed[0] in catalog else None,
            )
        if match is None:
            return "", 0.0, 0.2, "[MOCK] Nie udało się dobrać kodu z katalogu."

        known_standard_item = any(word in text for word in country.standard_rate_keywords)
        confidence = 0.82 if chosen_rate != standard or known_standard_item else 0.7
        if len(invoice.description.strip()) < 12 or rule.needs_manual_review:
            confidence = min(confidence, 0.45)
            reason += " Opis jest niejasny albo reguły wymagają weryfikacji, pewność jest niska."
        label = "Sprzedaż/zakup krajowy" if rule.treatment == "domestic" else f"Traktowanie {rule.treatment}"
        justification = f"[MOCK] {label}: {reason}. Proponuję kod {match.code}."
        return match.code, match.rate, confidence, justification

    if allowed and allowed[0] in catalog:
        item = catalog[allowed[0]]
        return (
            item.code,
            item.rate,
            min(rule.confidence, 0.55),
            f"[MOCK] Wiele możliwych kodów – biorę pierwszy z listy reguł ({item.code}). Wymagana weryfikacja.",
        )

    return "", 0.0, 0.2, "[MOCK] Brak dozwolonego kodu z warstwy reguł."


# ---------------------------------------------------------------------------
# OpenAI client
# ---------------------------------------------------------------------------

SYSTEM_PROMPT_TEMPLATE = """
You are an assistant helping an indirect-tax specialist map invoice lines to
VAT tax codes for a reporting entity in {country} ({country_code}). You do not
replace the specialist.

Rules you must follow:
- Use ONLY tax codes from the catalog provided in the user message. The catalog
  is the tax-code table of {country}; other countries' codes are not allowed.
- Use only the VAT rates listed under country_context.valid_rates.
- Prefer the allowed codes suggested by the deterministic rule engine.
- Respect country_context.local_rules (e.g. domestic reverse charge, exemptions).
- If you are not sure, lower the confidence (0.0-1.0) instead of guessing boldly.
- Do not invent legal provisions or reporting boxes that are not in the catalog.
- Return ONLY a single JSON object with this exact shape:
  {{
    "tax_code": "{example_code}",
    "rate": {example_rate},
    "confidence": 0.86,
    "justification": "short explanation in {language}, 1-3 sentences"
  }}
- justification must be short and factual and written in {language}. If the case is unusual, say so.
""".strip()


LANGUAGE_NAMES = {"en": "English", "pl": "Polish"}


def build_system_prompt(country: CountryConfig, catalog: dict[str, TaxCode], language: str = "pl") -> str:
    """The system prompt carries the country context (name, rules of the game)."""

    example = next(iter(catalog.values()))
    return SYSTEM_PROMPT_TEMPLATE.format(
        country=country.name_en,
        country_code=country.code,
        example_code=example.code,
        example_rate=f"{example.rate:g}",
        language=LANGUAGE_NAMES[norm_lang(language)],
    )


class OpenAiLlmClient(LlmClient):
    """Calls the OpenAI Chat Completions API and asks for a JSON object."""

    mode = "OPENAI"

    def __init__(self, model: str | None = None, api_key: str | None = None) -> None:
        self.model = model or os.getenv("OPENAI_MODEL", "gpt-4o-mini")
        self._api_key = api_key or None

    def suggest(
        self,
        invoice: InvoiceLine,
        rule: RuleResult,
        catalog: dict[str, TaxCode],
        country: CountryConfig | None = None,
    ) -> LlmSuggestion:
        country = country or get_country("PL")
        try:
            from openai import OpenAI
        except ImportError as exc:
            raise RuntimeError(
                "The 'openai' package is not installed. Run: pip install -r requirements.txt"
            ) from exc

        client = OpenAI(api_key=self._api_key) if self._api_key else OpenAI()
        user_prompt = _build_user_prompt(invoice, rule, catalog, country)

        response = client.chat.completions.create(
            model=self.model,
            response_format={"type": "json_object"},
            temperature=0,
            messages=[
                {"role": "system", "content": build_system_prompt(country, catalog, self.language)},
                {"role": "user", "content": user_prompt},
            ],
        )
        raw = response.choices[0].message.content or "{}"
        return _parse_suggestion(raw, mode=self.mode)


def _build_user_prompt(
    invoice: InvoiceLine,
    rule: RuleResult,
    catalog: dict[str, TaxCode],
    country: CountryConfig | None = None,
) -> str:
    country = country or get_country("PL")
    catalog_rows = []
    for item in catalog.values():
        catalog_rows.append(
            {
                "code": item.code,
                "rate": item.rate,
                "side": item.side,
                "treatment": item.treatment,
                "description_en": item.description_en,
                "return_boxes": item.return_boxes,
            }
        )
        if item.valid_from or item.valid_to:
            catalog_rows[-1]["valid"] = f"{item.valid_from or '...'} to {item.valid_to or '...'}"
    payload = {
        "country_context": country.prompt_context(),
        "invoice_line": {
            "invoice_id": invoice.invoice_id,
            "line_no": invoice.line_no,
            "transaction_type": invoice.transaction_type,
            "document_date": invoice.document_date,
            "supplier_country": invoice.supplier_country,
            "customer_country": invoice.customer_country,
            "ship_from_country": invoice.ship_from_country,
            "ship_to_country": invoice.ship_to_country,
            "b2b_b2c": invoice.b2b_b2c,
            "goods_or_services": invoice.goods_or_services,
            "description": invoice.description,
            "net_amount": invoice.net_amount,
            "currency": invoice.currency,
            "counterparty_vat_id": invoice.counterparty_vat_id,
        },
        "rule_engine": {
            "treatment": rule.treatment,
            "allowed_codes": rule.allowed_codes,
            "notes": rule.notes,
            "needs_manual_review": rule.needs_manual_review,
            "review_reasons": rule.review_reasons,
        },
        "tax_code_catalog": catalog_rows,
    }
    return (
        f"Map the following invoice line of a {country.name_en} reporting entity to a VAT tax code. "
        "Remember: this is educational example data unless stated otherwise.\n\n"
        + json.dumps(payload, ensure_ascii=False, indent=2)
    )


def _parse_suggestion(raw: str, mode: str) -> LlmSuggestion:
    """Parse the model's JSON, with a little tolerance for extra text."""

    text = raw.strip()
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", text, flags=re.DOTALL)
        if not match:
            return LlmSuggestion(
                tax_code="",
                rate=0.0,
                confidence=0.0,
                justification="Model did not return valid JSON.",
                mode=mode,
                raw_response=raw,
            )
        try:
            data = json.loads(match.group(0))
        except json.JSONDecodeError:
            return LlmSuggestion(
                tax_code="",
                rate=0.0,
                confidence=0.0,
                justification="Model did not return valid JSON.",
                mode=mode,
                raw_response=raw,
            )

    if not isinstance(data, dict):
        return LlmSuggestion(
            tax_code="",
            rate=0.0,
            confidence=0.0,
            justification="Model returned JSON that is not an object.",
            mode=mode,
            raw_response=raw,
        )

    try:
        rate = float(data.get("rate", 0) or 0)
    except (TypeError, ValueError):
        rate = 0.0
    try:
        confidence = float(data.get("confidence", 0) or 0)
    except (TypeError, ValueError):
        confidence = 0.0

    return LlmSuggestion(
        tax_code=str(data.get("tax_code", "")).strip().upper(),
        rate=rate,
        confidence=max(0.0, min(1.0, confidence)),
        justification=str(data.get("justification", "")).strip(),
        mode=mode,
        raw_response=raw,
    )
