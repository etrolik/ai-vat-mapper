#!/usr/bin/env python3
"""Command-line entry point for the VAT mapping assistant.

Examples
--------
    python run.py
    python run.py --mode mock
    python run.py --country DE --mode mock
    python run.py --country IE --mode mock
    python run.py --input data/sample_invoices.csv --output output/report.xlsx
    python run.py --mode openai
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

# Make the project importable when you run: python run.py
PROJECT_ROOT = Path(__file__).resolve().parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from dotenv import load_dotenv

load_dotenv(PROJECT_ROOT / ".env")

from vat_mapper.countries import get_country, list_countries
from vat_mapper.pipeline import DEFAULT_OUTPUT, map_invoices
from vat_mapper.validate import MIN_ACCEPT_CONFIDENCE


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="AI-assisted VAT tax-code mapping (educational project)."
    )
    parser.add_argument(
        "--country",
        default="PL",
        type=str.upper,
        choices=list_countries(),
        help="Country module of the reporting entity (default: PL). Folders in countries/.",
    )
    parser.add_argument(
        "--input",
        default=None,
        help="Path to an invoice CSV or Excel file (default: the country's sample file).",
    )
    parser.add_argument(
        "--catalog",
        default=None,
        help="Path to a tax-code catalog CSV (default: countries/<CC>/tax_codes.csv).",
    )
    parser.add_argument(
        "--output",
        default=None,
        help="Path of the Excel report to write (default: output/vat_mapping_report[_<cc>].xlsx).",
    )
    parser.add_argument(
        "--mode",
        choices=["auto", "mock", "openai"],
        default="auto",
        help="auto = OpenAI if OPENAI_API_KEY is set, otherwise mock.",
    )
    parser.add_argument(
        "--min-confidence",
        type=float,
        default=MIN_ACCEPT_CONFIDENCE,
        help=f"Suggestions below this confidence are flagged (default {MIN_ACCEPT_CONFIDENCE}).",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    country = get_country(args.country)
    input_path = args.input or str(country.sample_invoices_path)
    output_path = args.output
    if output_path is None:
        default_out = Path(DEFAULT_OUTPUT)
        output_path = str(default_out if country.code == "PL" else default_out.with_name(f"vat_mapping_report_{country.code.lower()}.xlsx"))
    results, report_path, client = map_invoices(
        invoices_path=input_path,
        country=country,
        catalog_path=args.catalog,
        output_path=output_path,
        mode=args.mode,
        min_confidence=args.min_confidence,
    )

    ok = sum(1 for item in results if item.status == "OK")
    review = len(results) - ok

    print()
    print("AI-assisted VAT tax-code mapper")
    print("================================")
    print(f"LLM mode:     {client.mode}" + ("  (offline mock – no API call)" if client.mode == "MOCK" else ""))
    print(f"Country:      {country.name_en} ({country.code}) – return: {country.return_name}")
    print(f"Input file:   {input_path}")
    print(f"Lines:        {len(results)}")
    print(f"Accepted:     {ok}")
    print(f"For review:   {review}  (do weryfikacji ręcznej)")
    if report_path:
        print(f"Report:       {report_path}")
    print()
    print(f"{'Invoice':<12} {'Code':<8} {'Rate':<6} {'Conf':<6} {'Status':<24} Description")
    print("-" * 100)
    for item in results:
        desc = item.invoice.description
        if len(desc) > 42:
            desc = desc[:39] + "..."
        rate = "" if item.final_rate is None else f"{item.final_rate:g}%"
        print(
            f"{item.invoice.invoice_id:<12} {item.final_code:<8} {rate:<6} "
            f"{item.suggestion.confidence:<6.2f} {item.status:<24} {desc}"
        )
    print()
    if client.mode == "MOCK":
        print(
            "Note: this run used MOCK mode. Suggestions are not from a live AI model. "
            "To try OpenAI, set OPENAI_API_KEY in a local .env file and rerun with --mode openai."
        )
    print(f"Rates source: {country.rates_source.get('url', 'n/a')} (checked {country.rates_source.get('checked_on', 'n/a')})")
    print(f"Check before use: {country.check_before_use}")
    print(f"Return boxes: {country.return_boxes_label} – {country.return_boxes_note}")
    print("Educational example data only – not tax advice.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
