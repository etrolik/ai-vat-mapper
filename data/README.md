# Sample data (example only)

All files in this folder are **fictional educational examples**. They are not real invoices and not tax advice.

- `sample_invoices.csv` — 21 lines of a made-up **Polish** company (reporting entity PL).
- `sample_invoices_de.csv` — 22 lines of a made-up **German** company (reporting entity DE).
- `sample_invoices_ie.csv` — 25 lines of a made-up **Irish** company (reporting entity IE).
- `sample_invoices_generic.csv` — 24 lines for **any of the 27 EU countries**. `HOME` is replaced by the selected country, `EU_OTHER` by another EU country (DE, or FR when the home country is DE), `HOME_CCY` by the country's currency. Two lines are dated 2025 to show date-dependent rates.

- ERP / other-system versions of the generic sample (v3.5, built by `tools/build_erp_samples.py`): `sample_invoices_sap_ecc.csv` (BKPF/BSEG names, semicolon, decimal comma, dd.mm.yyyy), `sample_invoices_sap_s4.csv` (ACDOCA names, description row above the header), `sample_invoices_oracle_11i.csv` (Receivables names, DD-MON-YYYY), `sample_invoices_oracle_fusion.csv` (ZX_LINES names, description row) and `sample_invoices_dynamics_like.csv` (Dynamics-365-style headers such as InvoiceId / LineAmount, Windows-1250 – an illustrative layout, not an official export – used to demo the smart auto-mapping).
- `sample_tax_engine_results_<system>.csv` – the simulated engine export (with its deliberate errors) in the same field names (XBLNR + MWSKZ + KBETR, CT_REFERENCE + TAX_CODE + TAX_RATE, TRX_NUMBER + TAX_RATE_CODE + TAX_RATE + SELF_ASSESSED_FLAG, TestCaseId + TaxCode …).

Every invoice row has `is_example_data=YES`. VAT IDs are made-up placeholders. The tax-code catalogs live in `../countries/<CC>/tax_codes.csv` and are indicative, ERP-style tables.
