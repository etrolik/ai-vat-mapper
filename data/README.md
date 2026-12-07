# Sample data (example only)

All files in this folder are **fictional educational examples**. They are not real invoices and not tax advice.

- `sample_invoices.csv` — 21 lines of a made-up **Polish** company (reporting entity PL).
- `sample_invoices_de.csv` — 22 lines of a made-up **German** company (reporting entity DE).
- `sample_invoices_ie.csv` — 25 lines of a made-up **Irish** company (reporting entity IE).
- `sample_invoices_generic.csv` — 24 lines for **any of the 27 EU countries**. `HOME` is replaced by the selected country, `EU_OTHER` by another EU country (DE, or FR when the home country is DE), `HOME_CCY` by the country's currency. Two lines are dated 2025 to show date-dependent rates.

Every invoice row has `is_example_data=YES`. VAT IDs are made-up placeholders. The tax-code catalogs live in `../countries/<CC>/tax_codes.csv` and are indicative, ERP-style tables.
