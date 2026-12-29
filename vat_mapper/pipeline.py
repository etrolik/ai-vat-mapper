"""Orchestrate the layers: country module -> rules -> LLM suggestion -> validation."""

from __future__ import annotations

from pathlib import Path

from vat_mapper.catalog import load_catalog
from vat_mapper.countries import CountryConfig, get_country
from vat_mapper.io_utils import load_invoices, resolve_placeholders
from vat_mapper.llm import LlmClient, build_llm_client
from vat_mapper.models import MappedLine
from vat_mapper.report import write_report
from vat_mapper.rules import apply_rules
from vat_mapper.validate import MIN_ACCEPT_CONFIDENCE, validate_suggestion

PROJECT_ROOT = Path(__file__).resolve().parent.parent
# Polish defaults - kept so that `python run.py` works exactly as in version 1.
DEFAULT_INVOICES = PROJECT_ROOT / "data" / "sample_invoices.csv"
DEFAULT_OUTPUT = PROJECT_ROOT / "output" / "vat_mapping_report.xlsx"


def map_invoices(
    invoices_path: str | Path | None = None,
    catalog_path: str | Path | None = None,
    output_path: str | Path | None = None,
    mode: str | None = "auto",
    min_confidence: float = MIN_ACCEPT_CONFIDENCE,
    llm_client: LlmClient | None = None,
    write: bool = True,
    country: str | CountryConfig | None = "PL",
    preset: str = "auto",
    mapping: dict[str, str] | None = None,
    descriptions: bool | None = None,
    system_label: str = "",
    sheet: str | int | None = None,
) -> tuple[list[MappedLine], Path | None, LlmClient]:
    """Run the full pipeline and optionally write the Excel report.

    ``country`` selects the country module (PL, DE, IE, ...): its tax-code
    catalog, rates, local rules and sample file. The reporting entity's
    country is *not* a column of the invoice file - it is a setting of the run.

    preset / mapping select the input field names (ERP preset, "other" = auto-mapping, or a
    confirmed column mapping); the Excel report is written in the same field names.

    Returns (results, report_path_or_None, llm_client).
    """

    cfg = country if isinstance(country, CountryConfig) else get_country(country)

    invoices = load_invoices(invoices_path or cfg.sample_invoices_path, preset=preset, mapping=mapping, sheet=sheet)
    # The generic EU sample uses HOME / EU_OTHER placeholders - fill them for this country.
    invoices = resolve_placeholders(invoices, cfg.code, cfg.currency)
    catalog = load_catalog(catalog_path or cfg.catalog_path)
    client = llm_client or build_llm_client(mode)

    results = map_lines(invoices, catalog, cfg, client, min_confidence)

    report_path: Path | None = None
    if write:
        if output_path:
            target = Path(output_path)
        elif cfg.code == "PL":
            target = DEFAULT_OUTPUT
        else:
            target = DEFAULT_OUTPUT.with_name(f"vat_mapping_report_{cfg.code.lower()}.xlsx")
        out_preset = "generic" if preset in ("auto", None) else preset
        from vat_mapper.vatid.lines import mapper_checks
        report_path = write_report(results, target, llm_mode=client.mode, country=cfg, preset=out_preset,
                                   mapping=mapping, descriptions=descriptions, system_label=system_label,
                                   vat_ids=mapper_checks(results, None, "en"))

    return results, report_path, client


def map_lines(invoices, catalog, cfg: CountryConfig, client: LlmClient,
              min_confidence: float = MIN_ACCEPT_CONFIDENCE) -> list[MappedLine]:
    """Rules -> suggestion -> validation for invoice lines already in memory."""
    results: list[MappedLine] = []
    for invoice in invoices:
        # 1) Deterministic rules first (EU core + this country's local rules).
        rule = apply_rules(invoice, catalog, cfg)
        # 2) LLM (or mock) proposes a tax code as structured JSON, with country context.
        suggestion = client.suggest(invoice, rule, catalog, cfg)
        # 3) Python checks the proposal against this country's catalog and the rules.
        mapped = validate_suggestion(
            invoice,
            rule,
            suggestion,
            catalog,
            min_confidence=min_confidence,
            country=cfg,
        )
        results.append(mapped)
    return results
