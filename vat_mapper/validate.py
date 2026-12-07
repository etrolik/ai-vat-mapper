"""Validate the LLM suggestion against the catalog and the rule engine.

This is the third layer of the hybrid design:

  1. Python rules decide the VAT *treatment* and an allowed-code list.
  2. The LLM (or mock) proposes a tax code, a rate and a short justification.
  3. This module checks that the proposal is consistent. If it is not,
     the line is flagged 'do weryfikacji ręcznej'.

Never post an LLM output to a ledger just because it looks confident.
Models can hallucinate tax codes, rates and legal articles that do not exist.
"""

from __future__ import annotations

from vat_mapper.countries import CountryConfig
from vat_mapper.models import LlmSuggestion, MappedLine, InvoiceLine, RuleResult, TaxCode

# Suggestions below this confidence are always sent to a human.
# Changing this value is one of the practice exercises in PRZEWODNIK.md.
MIN_ACCEPT_CONFIDENCE = 0.75

STATUS_OK = "OK"
STATUS_REVIEW = "do weryfikacji ręcznej"


def validate_suggestion(
    invoice: InvoiceLine,
    rule: RuleResult,
    suggestion: LlmSuggestion,
    catalog: dict[str, TaxCode],
    min_confidence: float = MIN_ACCEPT_CONFIDENCE,
    country: CountryConfig | None = None,
) -> MappedLine:
    """Return the final mapped line, with a status and a list of flags.

    ``catalog`` is the tax-code table of the reporting entity's country, so a
    code that exists only in another country's table is treated as unknown.
    ``country`` (optional) lets us also check the rate against the country's
    declared list of valid rates.
    """

    flags: list[str] = []
    code = (suggestion.tax_code or "").strip().upper()
    item = catalog.get(code)

    if not code:
        flags.append("LLM nie zwrócił kodu podatkowego.")
    elif item is None:
        flags.append(f"Kod '{code}' nie istnieje w katalogu (możliwa halucynacja modelu).")
    else:
        if abs(item.rate - float(suggestion.rate)) > 0.01:
            flags.append(
                f"Stawka z modelu ({suggestion.rate}) nie zgadza się z katalogiem "
                f"dla kodu {item.code} ({item.rate}%)."
            )
        if country is not None and item.rate not in country.valid_rates:
            flags.append(
                f"Stawka katalogowa {item.rate:g}% nie jest na liście stawek modułu {country.code} "
                f"({', '.join(f'{r:g}' for r in country.valid_rates)}) – sprawdź konfigurację kraju."
            )
        if item.side != invoice.transaction_type:
            flags.append(
                f"Kod {item.code} jest kodem strony '{item.side}', a linia to '{invoice.transaction_type}'."
            )
        if not _code_valid_on(item, invoice.document_date):
            flags.append(
                f"Kod {item.code} obowiązuje w okresie {item.valid_from or '…'} – {item.valid_to or '…'}, "
                f"a data dokumentu to {invoice.document_date} (zmiana stawki)."
            )
        if rule.allowed_codes and code not in [c.upper() for c in rule.allowed_codes]:
            flags.append(
                f"Konflikt z regułami: model zaproponował {code}, "
                f"a warstwa reguł dopuszcza tylko {', '.join(rule.allowed_codes)} "
                f"(traktowanie: {rule.treatment})."
            )

    if suggestion.confidence < min_confidence:
        flags.append(
            f"Niska pewność modelu ({suggestion.confidence:.2f} < {min_confidence:.2f})."
        )

    if not (suggestion.justification or "").strip():
        flags.append("Brak uzasadnienia od modelu.")

    if rule.needs_manual_review:
        flags.extend(rule.review_reasons or ["Warstwa reguł wymaga weryfikacji ręcznej."])

    if rule.treatment == "unclear":
        flags.append("Warstwa reguł nie ustaliła jednoznacznego traktowania VAT.")

    # A line can be auto-accepted only when every check above passed.
    status = STATUS_REVIEW if flags else STATUS_OK

    catalog_description = ""
    boxes = ""
    final_rate: float | None = suggestion.rate
    if item is not None:
        catalog_description = item.description_pl or item.description_en
        boxes = item.return_boxes
        final_rate = item.rate

    return MappedLine(
        invoice=invoice,
        rule=rule,
        suggestion=suggestion,
        status=status,
        flags=flags,
        catalog_description=catalog_description,
        return_boxes=boxes,
        final_code=code,
        final_rate=final_rate,
    )


def _code_valid_on(item: TaxCode, document_date: str) -> bool:
    """A catalog code can be limited in time (e.g. a rate that changed in 2025/2026)."""
    from datetime import date

    if not item.valid_from and not item.valid_to:
        return True
    try:
        parsed = date.fromisoformat((document_date or "").strip()[:10])
    except ValueError:
        return True  # unknown date: other checks will catch real problems
    if item.valid_from and parsed < date.fromisoformat(item.valid_from):
        return False
    if item.valid_to and parsed > date.fromisoformat(item.valid_to):
        return False
    return True
