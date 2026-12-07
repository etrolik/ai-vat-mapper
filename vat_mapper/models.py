"""Simple data structures used across the project.

We use dataclasses instead of a database or a heavy framework so that
the flow stays easy to follow: one invoice line in, one mapped result out.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class InvoiceLine:
    """One line from the input Excel/CSV file."""

    invoice_id: str
    line_no: int
    transaction_type: str  # "sale" or "purchase"
    document_date: str
    supplier_country: str
    customer_country: str
    ship_from_country: str
    ship_to_country: str
    b2b_b2c: str  # "B2B" or "B2C"
    goods_or_services: str  # "goods" or "services"
    description: str
    net_amount: float
    currency: str
    counterparty_vat_id: str
    is_example_data: str = "YES"


@dataclass
class TaxCode:
    """One row from the ERP-style tax-code catalog."""

    code: str
    rate: float
    side: str  # "sale" or "purchase"
    treatment: str
    description_en: str
    description_pl: str
    return_boxes: str  # reporting boxes of the country return, e.g. JPK_V7 K_19, UStVA Kz 81, VAT3 T1
    notes: str
    valid_from: str = ""  # optional ISO date: code usable from this date (rate changes)
    valid_to: str = ""  # optional ISO date: code usable until this date (inclusive)


@dataclass
class RuleResult:
    """What the deterministic Python rules decided *before* the LLM runs."""

    treatment: str
    allowed_codes: list[str]
    notes: str
    confidence: float
    needs_manual_review: bool
    review_reasons: list[str] = field(default_factory=list)


@dataclass
class LlmSuggestion:
    """Structured suggestion returned by the LLM layer (real or mock)."""

    tax_code: str
    rate: float
    confidence: float
    justification: str
    mode: str  # "MOCK" or "OPENAI"
    raw_response: str = ""


@dataclass
class MappedLine:
    """Final, validated result for one invoice line – written to the Excel report."""

    invoice: InvoiceLine
    rule: RuleResult
    suggestion: LlmSuggestion
    status: str  # "OK" or "do weryfikacji ręcznej"
    flags: list[str]
    catalog_description: str
    return_boxes: str
    final_code: str
    final_rate: float | None
