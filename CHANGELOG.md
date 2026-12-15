# Changelog

## 3.6.0 – Intrastat data quality, root causes and declaration (2026-12-15)
- **New page: Intrastat** (dashboard card → *Open Intrastat*, EN/PL). Upload an Intrastat line extract (CSV/Excel, read with `read_any`: delimiter/encoding detection, description row skipped) or use the bundled example (fictional DE01 / PL01 extract, 47 lines with deliberate errors). Input errors are shown before the analysis.
- **ERP presets for Intrastat** (`vat_mapper/intrastat/erp_fields.py`): Generic, SAP ECC, SAP S/4HANA (VBRK/VBRP, EIKP/EIPO, MARC, T001: VBELN, POSNR, FKDAT, LAND1, STCEG, STAWN, NTGEW, FKIMG, NETWR, STAWE, EXART, INCO1, EXPVZ, HERKL, HERKR …), Oracle EBS 11i and Oracle R12 / Fusion (MTL_MOVEMENT_STATISTICS: DOCUMENT_REFERENCE, MOVEMENT_TYPE, COMMODITY_CODE, TRANSACTION_NATURE, TOTAL_WEIGHT, ALTERNATE_QUANTITY …) and **Other system** with Intrastat-specific auto-mapping (header synonyms + data profiling). Field check with status per field and a switch when the headers look like another system; analysis only when the required fields are present. Input template per system with the **description row above the technical field names**.
- **Analysis**: 42 checks in 6 root causes (material master, business partner master, transactional document, customizing / mapping, OTC vs STP process, threshold & obligation) shown as cards; filterable findings (severity, root cause, reporting country); thresholds per country and flow (optional prior-year values); reconciliation with the **EC Sales List** and the **VAT return** (optional uploads or the example files); declaration preview with an *exclude lines with ERROR findings* switch; country-rules table with verified / to-verify status.
- **Downloads**: Excel report and declaration CSV (built on request above 5,000 lines), input template. Limits: 50 MB, 50,000 lines per run (50k lines: about 4 s analysis + 30 s formatted Excel locally). Session-only data note and disclaimer; works without an AI key.
- **Fix:** the dashboard showed "Proposed column mapping…" above the EU map because a later translation update reused the `map_title` key. The column-mapping text now has its own key `colmap_title`.
- **Country data re-check (2026-12-15)**: portal names verified on official pages for PL (PUESC – *Złóż zgłoszenie INTRASTAT*), DE (Destatis IDEV / .CORE) and GR (ELSTAT eurostat.statistics.gr). BG portal still *to verify* (nra.bg captcha). MT and SI thresholds still *to verify – secondary sources only* (MT official pages did not load; SI: FURS confirms the rule but not the number).
- `read_any` recognises SAP/Oracle field codes as headers. **Tests 504 → 616.** Screenshots: `examples/app_intrastat_screenshot.png`, `examples/app_intrastat_input_screenshot.png`; dashboard screenshot refreshed.

## 3.5.0 – ERP field-mapping presets and universal import (2026-12-15)
- **Source / target system selector** on the Mapper and the regression page (EN/PL): Generic (current), SAP ECC, SAP S/4HANA, Oracle EBS 11i, Oracle EBS R12 / Oracle Fusion Cloud (E-Business Tax), and **Other system / any file**. Optional free-text *System and version*, written into the report header.
- **Two-way field mapping** in one data structure (`vat_mapper/erp_presets.py`): BKPF/BSEG/BSET (BELNR, BUZEI, BLDAT, KOART, EGLLD/EGBLD, SGTXT, WRBTR, WAERS, STCEG, MWSKZ, KBETR, XBLNR), ACDOCA (BELNR, DOCLN, WSL, RWCUR …), RA_CUSTOMER_TRX(_LINES)_ALL / AR_VAT_TAX_ALL (TRX_NUMBER, LINE_NUMBER, EXTENDED_AMOUNT, INVOICE_CURRENCY_CODE, TAX_CODE, TAX_RATE, CT_REFERENCE) and ZX_LINES / ZX_LINES_DET_FACTORS (TRX_NUMBER, TRX_LINE_NUMBER, APPLICATION_ID, PRODUCT_TYPE, LINE_AMT, TAX_RATE_CODE, TAX_RATE, SELF_ASSESSED_FLAG, TAX_REGISTRATION_NUMBER). Value maps (KOART D/K, APPLICATION_ID 222/200, PRODUCT_TYPE GOODS/SERVICES). Concepts without a standard field keep the generic name, with the reason documented.
- **Readable description row above the field names** in all Excel exports for the presets (scenario pack, actual-results template, Mapper report, regression report, input templates). Imports detect and skip it (Excel and CSV), with or without it.
- **Field check before analysis**: description, field code, status (found / alias / mapped / missing-required / missing-optional), file column, note and why a missing field is needed; extra and context columns; detected system with a switch button; downloadable as Excel. The analysis button is enabled only when required fields are present.
- **Universal import** (`vat_mapper/automap.py`): header synonyms (EN/PL/DE, SAP/Oracle/Dynamics/NetSuite/JDE-style) + data profiling of the first 2,000 rows (country codes, EU VAT number patterns, dates, amounts, rates, tax-code strings, flags, B2B/B2C, sale/purchase, goods/services), confidence and reason per field, editable mapping table, reusable mapping files (JSON / Excel), input template in the user's own column names. Optional LLM hint only with an API key (8 s timeout, silent fallback); everything else works without a key.
- **Robust reading** (`vat_mapper/tabular.py`): delimiter and encoding detection (UTF-8, BOM, Windows-1250, Latin-1), Excel sheet picker, title/description rows, empty rows/columns, decimal comma, thousands separators, trailing minus, many date formats; limits 50 MB / 200,000 rows (20,000 lines per Mapper run, 300 in OpenAI mode); friendly error messages; cached parsing. Privacy note in the UI: uploads are processed only in session memory.
- **Bundled samples** per system (`data/sample_invoices_<system>.csv`, `data/sample_tax_engine_results_<system>.csv`, incl. a Dynamics-like file with unusual headers), built by `tools/build_erp_samples.py`; loaded automatically when a system is selected and nothing is uploaded.
- Generic behaviour unchanged by default. **Tests 440 → 504.** Screenshots: `examples/app_erp_presets_screenshot.png`, `examples/app_automap_screenshot.png`; `app_country_screenshot.png` and `app_regression_screenshot.png` refreshed.

## 3.4.0 – Tax Engine Regression Testing (2026-12-15)
- **New page: Tax Engine Regression Testing** (button on the dashboard, Back to dashboard returns). It addresses the gap between ERP and tax engines (Vertex, ONESOURCE, Avalara): checking that VAT determination is still correct after configuration changes, rate updates or S/4HANA migrations.
- **Scenario generator** (`vat_mapper/regression.py`) for one country or all EU-27 (541 scenarios): domestic standard / reduced / zero rate, exempt, domestic purchase, intra-EU supply (with and without a valid VAT ID), intra-EU acquisition, B2B services (general rule, reverse charge; EU and non-EU supplier), B2C services, OSS distance sales (destination rate from the partner module), export, import, domestic reverse charge where the module supports it, triangulation (rate + RC flag only - no catalog code) and call-off stock. Expected tax code, rate, return boxes come from the country modules; invoice wording cites the VAT Directive articles. The rules snapshot date (2026-12-06) is shown in the UI and in the files.
- **Compare**: upload a CSV/XLSX engine export (column aliases accepted) or use the bundled sample with deliberate errors (`data/sample_tax_engine_results.csv`). PASS / FAIL / NOT RUN per scenario, pass-rate map and tiles per country, a likely-cause chart, a filterable colour-coded table, a scenario inspector and an Excel test report (Summary, Results, Failures, Causes, About).
- **Exports**: scenario pack as Excel (with an empty Actual_results template) or CSV.
- Existing mapper behaviour unchanged. No new dependencies; works offline without an API key. `__version__` is now 3.4.0 (shown in the footer).
- Screenshots: `examples/app_regression_screenshot.png`, `examples/app_regression_scenarios_screenshot.png`. **Tests 304 → 440.**

## 3.3.0 – Streamlit dashboard and 3-step country flow (2026-12-06)
- The web demo now opens on an **EU-27 dashboard**: clickable Plotly map of Europe (colour by standard VAT rate or return-box status), KPI tiles (27 countries, 26 verified return forms, 2025–2026 rate-change dates), a recent-changes list, and a flag card grid. A select box remains as a fallback.
- **Country view** is a guided 3-step flow: (1) use sample data or upload a file, (2) **Map tax codes**, (3) KPI tiles (OK / for review / total net), a status chart, a filterable colour-coded table and an Excel download. The header shows the flag, current rates, the official return form, a verified/indicative badge and a source link. A **Back to dashboard** button returns to the overview.
- Mock mode stays the default; OpenAI and the confidence slider live in an **Advanced** expander. UI labels can be switched between English (default) and Polish.
- Clean theme in `.streamlit/config.toml` (wide layout). `plotly` added to `requirements.txt` (no system dependencies; fine on Streamlit Community Cloud).
- Screenshots: `examples/app_screenshot.png` (dashboard) and `examples/app_country_screenshot.png` (country view). Tests 301 → 304. Poland still identical to version 1 (0 differences).

## 3.2.0 – Verified return boxes for BG, GR and LT (2026-12-06)
- Official forms for Bulgaria, Greece and Lithuania were read from copies obtained via a browser (the tax-authority sites had blocked automated downloads). Malta stays indicative: no current official box-level guidance.
- **BG** – Справка-декларация, Appendix 13 to the PPZDDS (official Word file dated 24.11.2020, still the form published by NRA). Cells 11/21 (20 %), 13/24 (9 %), 14 (Chapter III 0 %, including exports), 15 (intra-EU supplies of goods), 17 (B2B services to another Member State), 18 (art. 69(2) / distance sales), 19 (exempt), 12/22 (art. 82(2)–(5) acquisitions and received supplies) and 31/41 (input VAT). Caveats: the file date is 2020; the footer still says amounts are in leva (euro adopted 1.1.2026); no separate supplier cell for domestic reverse charge.
- **GR** – Δήλωση Φ.Π.Α. 050, Έκδοση 2026 (AADE). Mainland codes: 303/333 (24 %), 301/331 (13 %), 302/332 (6 %), 308/338 (4 %), 342 (intra-EU supplies of goods), 345 (intra-EU services), 348 (exports), 310 (exempt), 361/381 (domestic input), 364/384 (acquisitions), 365/385 and 366/386 (recipient operations), 363/383 (imports). Aegean island rates (17/9/4/3 %) are not modelled. No domestic 0 % line (S0 omitted).
- **LT** – FR0600 version 03 from 2026-01-01 (VA-29 as amended by VA-129 of 22.12.2025) plus the VMI filling memo KM1739. Fields 11+29 (21 %), 11+29A (12 %, new field), 11+31 (5 %), 13 (exempt), 17 (export), 18 (intra-EU supplies of goods), 19 (other 0 %), 20 (supplies outside Lithuania / OSS), 12 / 33 (art. 96 reverse charge), 21+34 (acquisitions), 23+32 (imported services, art. 95), 25/35 (input VAT), 26 or 27 (import VAT). Caveat: KM1739 itself warns that part of its text is outdated after 2026-01-01 – it still describes field 30 as the reduced-rate line (books, accommodation) and does not mention 29A; field 30 remains on v03 for residual 9 %.
- Official forms are linked, not copied into the repo.
- Tests: 292 → 301. Docs (README table and sources, PRZEWODNIK, CV bullets) updated: **26 of 27 detailed**.

## 3.1.0 – Verified return boxes for 20 more countries (2026-12-06)
- **Return boxes verified against the official national form or guidance** for AT, BE, CY, CZ, DK, EE, ES, FI, FR, HR, HU, IT, LU, LV, NL, PT, RO, SE, SI, SK (checked 2026-12-06). Together with PL, DE and IE: **23 of 27 detailed**.
- New `tools/return_forms.py`: one entry per country with form name, version, source URL, check date and the box(es) for every treatment and rate. `tools/build_eu_modules.py` uses it; nothing is edited in the generated CSV/JSON.
- Generated `country.json` now has `return_boxes_source` (form, version, URL, `checked_on`), `coverage: "detailed"`, a form-specific `return_boxes_note` and `check_before_use`. `CountryConfig.return_boxes_source` loads it (a plain URL string still works for PL/DE/IE).
- Historical-rate codes (EE, FI, RO, SK) are marked `[historical rate …]` with how the current form treats them. The domestic 0 % code is generated only where the form has a 0 % line (CY, EE, ES, FI, HR, HU, LV, NL).
- Italy: the periodic LIPE has totals only, so the codes point to lines of the annual return (Modello IVA/2026, quadri VE/VF/VJ).
- **Still indicative (generic boxes, reason in `country.json`):** BG (NRA site behind a captcha), GR (AADE PDFs blocked, HTTP 403), LT (VMI / e-tar behind Cloudflare), MT (no current official box-level guidance).
- **Tests: 226 → 292.** Every verified generated country: official source recorded; every catalog code carries the box text from the official-form table; per-rate tables list exactly the current rates; no `[generic]` text. Poland still identical to version 1 (0 differences).
- Docs: README (table, return-box sources, maintenance), PRZEWODNIK (section 3D, exercise 9), CV bullets (23/27 verified).

## 3.0.0 – EU-27 coverage (2026-12-06)
- **All 27 EU Member States.** 24 new country modules (AT, BE, BG, CY, CZ, DK, EE, ES, FI, FR, GR, HR, HU, IT, LT, LU, LV, MT, NL, PT, RO, SE, SI, SK). PL, DE and IE are unchanged and remain the hand-built "detailed" modules.
- **Official rates from EU TEDB.**
  - `tools/tedb_fetch.py` is a client for the European Commission's TEDB SOAP web service.
  - The snapshot for 2026-12-06 is committed in `countries/_sources/`.
  - The 2025–2026 changes with effective dates were found by day-before / day-of queries: SK 1.1.2025; EE 1.1.2025 and 1.7.2025; RO 1.8.2025; FI and LT 1.1.2026; BE 1.3.2026; SE 1.4.2026 (temporary until 31.12.2027); AT 1.7.2026.
  - The major changes were cross-checked on national tax-authority sites.
- `tools/build_eu_modules.py` generates the 24 modules:
  - rates without regional rates
  - date-dependent rate rules and historical codes (`valid_from` / `valid_to` in `tax_codes.csv`)
  - keyword hints derived from TEDB categories
  - review rules where a category is split across several rates or no longer listed
  - indicative domestic reverse-charge hints, generic exemptions
- **`return_boxes_verified` flag.**
  - `true` for PL (JPK_V7, MF brochure 2026), DE (Vordruckmuster USt 1 A 2026) and IE (Revenue VAT3 guidance).
  - `false` (generic boxes) for the other 24.
  - Shown in the Excel report (new column `return_boxes_status`, Summary row "Return boxes", Disclaimer with the `unverified` list), in the CLI output and in Streamlit (dropdown "detailed / indicative", badge, metric, column).
- **Core (small, generic changes):**
  - `CountryConfig.standard_rate_on(date)` (e.g. EE 22 % until 30.6.2025) and `rates_on(date)`
  - validation flags a catalog code used outside its validity period
  - the LLM prompt carries code validity
- **Generic sample** `data/sample_invoices_generic.csv` (24 fictional lines with `HOME` / `EU_OTHER` / `HOME_CCY` placeholders) runs with every module. It is the default for countries without a bespoke sample and an option in the app.
- **Tests: 46 → 226.**
  - New `tests/test_eu27.py`, parametrized over 27 countries: schema, catalog consistency, rates = TEDB, generic end-to-end run, date-dependent rates.
  - App tests for the generic sample and the badge.
  - **Poland is still identical to version 1** (0 differences).
- Docs: README (EU-27 table, sources, what is not verified, maintenance), PRZEWODNIK.md section 3D + exercise 9, CV bullets updated; new example `examples/sample_report_mock_se_generic.xlsx`.

## 2.0.0 – multi-country architecture + web demo
- **EU core + country modules.** Rates, tax-code catalogs, return-box mapping, exemptions, domestic reverse charge and rate keywords moved out of the code into `countries/<CC>/country.json` and `countries/<CC>/tax_codes.csv`. New modules: **DE** (UStVA Kennzahlen, indicative) and **IE** (VAT3 T1/T2/E1/E2/ES1/ES2/PA1, indicative). **PL** keeps the JPK_V7 mapping.
- Country is a run setting (`--country`, dropdown in the demo). The LLM prompt carries the country context; validation checks the suggestion against that country's catalog and declared rates.
- New treatment `domestic_reverse_charge` (DE § 13b Abs. 2 Nr. 4 construction, IE RCT construction); date-dependent rate rules (IE catering 13.5 % → 9 % on 1 July 2026; DE restaurant food 7 % from 1 Jan 2026); local review rules (DE drinks at 19 %).
- Rates and sources verified 2026-12-06 and recorded in each `country.json` (`rates_source`, `checked_on`, `check_before_use`).
- `jpk_v7_boxes` column renamed `return_boxes` (the loader still accepts the old name).
- **Poland unchanged:** all 21 sample lines give identical codes, rates, confidence, statuses, flags and justifications to version 1 (regression test added).
- New: `app.py` Streamlit demo, `data/sample_invoices_de.csv` (22 lines), `data/sample_invoices_ie.csv` (25 lines), `tests/test_countries.py`, `tests/test_app.py`, `examples/app_screenshot.png`, reports in `examples/`.
- Docs: README (EN) and PRZEWODNIK.md (PL) updated – core + modules concept, adding a country, running the demo on a Mac, exercises 7–8, new CV bullets.

## 1.0.0
- First version: Polish VAT mapping with rules → LLM (OpenAI/mock) → validation, Excel report, tests, README, PRZEWODNIK.
