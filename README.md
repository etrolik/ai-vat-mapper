# AI-assisted VAT tax-code mapper (EU-27: 27 country modules)

An educational Python project that maps invoice lines to VAT tax codes the way an indirect-tax technology specialist would design it: **deterministic rules first, a language model second, and Python validation last**. Ambiguous or low-confidence results are flagged for a human (`do weryfikacji ręcznej`).

The project has **one common EU core** and **27 country modules defined as config files**, plus a small **Streamlit web demo**. Version 3 extends the original Poland / Germany / Ireland modules to **all 27 EU Member States**. The rates come from the European Commission's official **TEDB** database. Return-box mapping is **detailed and verified against the official national return form for 26 countries** (v3.2) and **indicative (generic)** for Malta, where no current official box-level guidance could be retrieved.

This is a **portfolio / training** project. It is **not tax advice**, it does not file a return, and the bundled invoices and tax-code catalogs are **fictional / indicative example data**.

Beyond VAT tax-code and return-box mapping, the demo now covers **tax engine regression testing**, **Intrastat** (line validation, VAT–Intrastat reconciliation and a company-code assessment), an **EC Sales List (ESL / VAT-UE)** module with **3-way reconciliation (VAT Return ↔ EC Sales List ↔ Intrastat Dispatches)**, a **VAT ID check** (national check digits plus a live batch check in the official EC **VIES** service) and a **CN8 check** against the official **Combined Nomenclature** 2026 and 2027. Since v3.13 a **month-end close assistant** ties these modules together with a **VAT GL reconciliation**, human approvals, an audit trail and **SQL (DuckDB)** checks.

Built as a hands-on exercise for a Senior Indirect Tax Technology Specialist who already knows VAT engines (ONESOURCE, Vertex, SAP tax codes, JPK, KSeF) and wants a concrete, honest way to talk about *AI-assisted tax automation*.

![Streamlit dashboard](examples/app_screenshot.png)

![Country view](examples/app_country_screenshot.png)

## New in v3.13: Month-End Close Assistant, VAT GL reconciliation and SQL

A new page (`vat_mapper/close/`, dashboard → **Open the assistant**, EN / PL) turns the separate modules into one controlled month-end process.

![Month-end close assistant](examples/app_assistant_screenshot.png)

- **Guided assistant:** introduces the author and the project, explains every module, runs it on sample data and suggests the next step. Everything works **without an API key** through clickable prompts, and this mode is labelled as guided, not as an AI conversation.
- **Month-end close:** one status panel per company code for VAT, EC Sales List, Intrastat and the VAT GL account, with the list of blocking issues. Six steps reuse the existing engines: tax-code mapping, VAT ID check (offline), CN8 check, VAT ↔ Intrastat sync, ESL 3-way reconciliation and VAT GL reconciliation. Input and output use the field names of the chosen ERP system (Generic, SAP ECC, SAP S/4HANA, Oracle EBS 11i, Oracle EBS R12 / Fusion Cloud, or the universal import). Own reports stay in session memory; a step without the needed data is skipped with a reason.
- **Month-end close checklist (v3.14):** the month-end close page shows, for each company that is not closed yet, the remaining steps in order: approve pending proposals (rejected ones must be returned to the queue), the second approval above the four-eyes threshold by the other reviewer, explanations for unsettled VAT GL items, and closing the period. Completed steps are marked and the next one is highlighted, with a button to the right place. Nothing is approved or closed automatically.
- **Governance:** each step has an allowlist of actions and can only propose a fix with evidence and the ERP field. A reviewer approves or rejects it. Above a configurable threshold a second reviewer is required (four-eyes principle). The audit trail and the whole month-end close export to Excel. Reviewer identities are simulated for the demo.
- **Decision explanations:** for each line, the rule that fired, the ERP fields used and the legal reference where the existing rules provide one.
- **VAT GL reconciliation:** compares the VAT account postings with the VAT report per company, VAT side and document. Unsettled non-invoice items are listed as balance-sheet items with amount, age, owner, status and explanation. An item without an explanation blocks the month-end close.
- **SQL (DuckDB):** seven readable checks built with `SELECT`, `WHERE`, `JOIN`, `GROUP BY`, `SUM`, `CASE WHEN` and `WITH`, shown next to their results, plus an ad-hoc builder for tables, columns and filters. Results, SQL and a zip pack for local use can be downloaded. Queries are read-only, limited to project tables and 500 rows, and DuckDB's external file and network access is disabled.
- **Optional AI routing:** with `OPENAI_API_KEY` (environment, Streamlit secrets or entered by the visitor for their own session), a model maps a free-text request to at most three allowlisted tools. It receives the request, the tool list, table and column names, company codes and the period, but no report lines. Calculations stay in the rules, and the model cannot approve or change anything. Settings: `ASSISTANT_MODEL` (default `gpt-6-luna`), `ASSISTANT_SESSION_LIMIT` (default 10) and `ASSISTANT_GLOBAL_LIMIT` (default 300 per day and server process). When a limit is reached or the API fails, the page falls back to guided mode. The global counter resets when the app restarts, so also set a spending limit with the API provider. A key configured on the server (environment or Streamlit secrets) powers only the month-end close assistant; the mapper's OpenAI mode and *Ask AI for mapping suggestions* use only a key the visitor enters in their own session. The command line (`run.py`) still reads `OPENAI_API_KEY` from `.env`.

![Month-end close](examples/app_close_screenshot.png)

Sample data: fictional companies DE01 and NL01 for 2026-11. For the ESL step the VAT return side is derived from the same VAT register.

## New in v3.12: EC Sales List (ESL / VAT-UE) & 3-Way Reconciliation

A dedicated **EC Sales List (ESL / VAT-UE / Zusammenfassende Meldung)** module (`vat_mapper/esl/`, dashboard → **Open EC Sales List**, EN / PL) closes the classic EU month-end compliance triangle: **VAT Return ↔ EC Sales List ↔ Intrastat Dispatches**.

- **EU-27 classification & aggregation:** classifies cross-border B2B sales into **Goods (`G`, Art. 138 ICS)**, **Services (`S`, Art. 44/196 Reverse Charge)** and **Simplified Triangulation (`T`, Art. 141)**, excludes domestic sales, non-EU exports and B2C with explicit reasons, and aggregates by `(customer_vat_id, category)` with national form labels across all 27 Member States (`VAT-UE`, `ZM`, `ICP`, `VIES Statement`, `Modelo 349`, etc.).
- **Counterparty VAT ID check:** runs offline EU-27 + XI format and national check-digit validation on every ESL line (flagging missing, domestic, malformed, bad-checksum or VIES-invalid IDs as filing blockers), with optional one-click **live EC VIES** verification and consultation numbers.
- **3-way reconciliation:** checks that **Goods (`G`)** tie across VAT Return, ESL and Intrastat Dispatches within configurable tolerance, while **Services (`S`)** and **Triangulation (`T`)** tie between VAT Return and ESL and stay strictly at `0` in Intrastat Dispatches — diagnosing leaked services/triangulation, missing goods, freight/timing variances and VAT ID blockers, with a 5-sheet formatted Excel report (EN / PL).

## New in v3.11: VAT ID check on the VAT report lines

The VAT ID check now runs where the VAT ID actually matters: on the **Mapper results** (WDT / triangulation = error; WNT, Art. 28b B2B services, imported services, domestic reverse charge = warning) and on the **VAT register of the VAT–Intrastat sync** (STCEG). National check digits always run offline; an optional **live EC VIES check** adds valid / not valid and the consultation number. Each flagged line names the root cause (SAP KNA1/LFA1-STCEG, Oracle tax registration) and the fix; the results go into the Excel reports (EN / PL). Reported Intrastat lines are also checked against the Combined Nomenclature of the reference year.

## New in v3.10: VAT ID check (VIES) and CN8 check against the Combined Nomenclature 2026

Two checks that every Intrastat / VAT team runs and that usually break a declaration: **is the customer's VAT ID real and active**, and **does the commodity code exist in this year's CN**. Dashboard → **Open VAT ID check** / **Open CN8 check**.

* **VAT ID check (VIES)** – offline first: the VIES format of each country **plus the national check-digit algorithm** for all 27 Member States and XI (CZ: 9-digit pre-1954 birth numbers and LV personal codes have no check digit and are format-checked only). The result separates a **format error**, a **check-digit error (almost always a typo in the master data)** and a **valid format**. Then a **live batch check in the official EC VIES REST API** (`POST https://ec.europa.eu/taxation_customs/vies/rest-api/check-vat-number`, endpoint and response verified 2026-12-16): valid / not valid, name, address, request date and – when your own VAT ID is given as requester – the **consultation number** (request identifier) as evidence for intra-EU supplies. Numbers that fail the offline check are not sent. Throttling, retry with exponential back-off for `MS_UNAVAILABLE` / `MS_MAX_CONCURRENT_REQ` / HTTP 429 / 5xx / timeouts, a cache of definitive answers and an offline fallback – the page never crashes when VIES is down. Sources: paste, upload (column auto-detected), the partner VAT IDs of the Intrastat extract or of the VAT register (sync sample). Colour-coded results and an **Excel export with an Evidence sheet**.
* **Intrastat hook**: new checks `VAT_ID_CHECKSUM` (error on dispatches) and – when *Check partner VAT IDs in VIES* is ticked on the Intrastat page – `VAT_ID_VIES_INVALID` (error on dispatches, warning on arrivals) and `VAT_ID_VIES_UNAVAILABLE`, with root cause *Business partner master* and the fix (SAP KNA1-STCEG / LFA1-STCEG or ship-to, Oracle party tax profile).
* **CN8 check** against the **full official CN 2026** (9 791 subheadings, official English and Polish texts and supplementary units from Eurostat) and **CN 2027** (9 809 subheadings), with the CN 2025 → 2026 and 2026 → 2027 **correlation tables** (sources and dates: [data/cn/SOURCES.md](data/cn/SOURCES.md)). Per code: exists in the CN of the reference period's year; **supplementary unit required → is the quantity present** (and reported although not required); **expired at the annual CN change → successor code(s)**; code of next year's CN used too early; valid now but **deleted next year → successors to maintain before January**; codes with the same HS6 for typos; official description in the UI language. Lookup by code or words, bulk check (paste, upload with code / quantity / date columns, or the Intrastat extract) and Excel export.
* **Intrastat hook**: the CN8 checks now use the full CN instead of the 22-code sample – `CN8_NOT_IN_CN`, `CN8_EXPIRED`, `CN8_NOT_YET_VALID`, `CN8_CHANGES_NEXT_YEAR` – and the supplementary-unit checks use the real CN unit – root cause *Material master* (SAP MARC-STAWN, Oracle commodity code).
* The example extracts now use fictitious VAT IDs **with correct check digits** (only the last digit changed), so the existing scenarios are unchanged.

## New in v3.9: Intrastat assessment – company-code comparison, gap list, effort and remediation plan

Built for the typical *urgent Intrastat issue in one company code* engagement: **short assessment of the existing solution → gaps / root causes → concrete recommendation with an implementation and remediation effort estimate**. Dashboard → **Open assessment**.

* **Company-code comparison** on extracted data: a working **reference** company code (sample: NL01) vs the **problematic** one (sample: German company code DE01), both OTC (billing / delivery) and STP (PO / goods receipt / MIRO), Intrastat lines, material master per plant (CN8, net mass, supplementary unit, country of origin) and partners (country, VAT ID). Upload your own five extracts with column mapping (SAP technical names or aliases).
* **What reaches Intrastat, side by side**: coverage by plant, billing type / movement type, item category, tax code, shipping point and partner country; nature-of-transaction defaults; completeness of master data, document fields (Incoterms, mode of transport, region) and Intrastat lines.
* **Gap list** – every gap in exactly one category of the scope: *Master data / Transactional data / Relevant fields / Customizing / Authorization*, with evidence, affected documents and value, root cause, recommendation, OTC / STP side, priority, owner role and effort in person-days. **Customizing findings are inferred from data** (e.g. *billing type ZF2 never reaches Intrastat in DE01 although it does in NL01 → likely not flagged Intrastat-relevant; verify in SPRO*) – the demo never reads SAP configuration. **Authorizations cannot be detected from data**: a generic checklist (selection / declaration apps, organizational levels, job user, file download, change rights, SoD) is included as *to verify*.
* **Effort and plan**: transparent rule-based estimate (base effort per gap type × volume factor, rounded up to half a day – all editable), effort by category and phase, and a timeline: Assessment → Fixes (customizing & authorizations / master data / transactional data & fields, in parallel) → SIT → UAT → first legally compliant Intrastat declaration (with corrections of earlier months per the national rules).
* **Exports**: *Assessment report* Excel (summary, comparison, coverage, field completeness, nature of transaction, gap list, effort, plan, authorization checklist, affected documents, assumptions & disclaimer) and a **one-page summary** (HTML / Markdown) to adapt for a client e-mail. Optional: add the diagnosis of the VAT ↔ Intrastat sync for a company code to the gap list.
* Sample result for DE01: 65 % of the Intrastat-relevant value reaches Intrastat (NL01: 100 %), 16 gaps (customizing 5, master data 5, transactional data 3, relevant fields 2, authorization 1), estimate 32 person-days in about 6 weeks with the default assumptions.

Honest scope: a demo on extracted data. Customizing and authorization conclusions are hypotheses to verify in the system; the effort estimate is a starting point for an offer, not a quote.

![Assessment – gap list](examples/app_assessment_gaps_screenshot.png)

![Assessment – effort and plan](examples/app_assessment_plan_screenshot.png)

## New in v3.8: automatic diagnosis of every VAT ↔ Intrastat difference

No difference ends as a bare "unexplained": every item to check or unexplained gets a **data-driven diagnosis** with a decision and what to do.

* **Root cause from the data**: the Intrastat line of a missing invoice is looked up in the full VAT register – *invoice FV/2026/12/165 posted with tax code A1 (domestic) – should be the intra-EU supply code E1 → VAT correction, JPK_V7 correction for 2026-12*. Missing in Intrastat: plant or billing type never in the report, company without report, delivery not reported. Value differences split into freight / insurance in the statistical value (Incoterms), FX rate, quantity × price and missing billing items. Flow, country, period, repair, master-data and own-transfer items get their own rules.
* **Decision, steps, owner, deadline hint, confidence** for every item: *Correct – no correction needed*, *VAT correction*, *Intrastat correction*, *Master-data fix*, or *Needs manual investigation* with a checklist when nothing fits. Deadline hints are general and say to check the national rules.
* **Resolution log**: proposals prefilled, accept / change, comment, status *Open / Resolved / Carried forward*; CSV download / upload so unresolved items come back next month. Goal metric: **Unexplained without action: 0 EUR**.
* Simulation step 5 ends with every December item having a decision; Excel sheets *Diagnosis & actions* and *Resolution log*.

![Diagnosis & actions](examples/app_sync_diagnosis_screenshot.png)

![Simulation step 5 – result with diagnosis](examples/app_sync_result_screenshot.png)

## New in v3.7: VAT register ↔ Intrastat sync – dashboard and simulation

In SAP standard the Intrastat report is extracted from **invoiced billing documents** (VBRK / VBRP; MIRO for arrivals), so in a given month VAT and Intrastat cover the same invoices and can be reconciled. The page (dashboard → **Open VAT ↔ Intrastat**) does exactly that:

* **Intrastat source** setting (v3.7.1): **Invoice-based (SAP standard – billing documents)** by default, or **Goods-movement based** for companies that report from deliveries / goods movements (then timing and not-invoiced differences are expected).
* **SAP-like example data** for both modes – VAT register (BKPF / BSEG / BSET), Intrastat report from billing documents (VBRK / VBRP) or from deliveries / goods movements (LIKP / LIPS / MKPF / MSEG), document flow (VBFA), Oct–Dec 2026 – or your own files with column mapping and templates.
* **Document linking** billing document ↔ VAT document, then XBLNR, purchase order and VBFA document flow; all lines of one invoice compared together.
* **Every difference explained** by country × month × flow: services, triangulation, value-only credit / debit memos, returns, pro-forma repair and call-off stock, own-goods transfers, below threshold, period differences – separated from what needs a look and the real errors (value and country differences, master data, missing lines).
* **Dashboard** (KPIs, bars, waterfall, heatmap, drill-down with the document flow graph) and a **step-by-step simulation** of one month. Excel export. Details and a worked example: [docs/VAT_INTRASTAT_SYNC.md](docs/VAT_INTRASTAT_SYNC.md).

![VAT ↔ Intrastat sync dashboard](examples/app_sync_dashboard_screenshot.png)

![Simulation – document matching](examples/app_sync_simulation_screenshot.png)

## New in v3.6.1: per-line Intrastat decision, completeness and net-mass reconciliation

* **Must this line go to Intrastat?** Every line gets *Intrastat required – Arrival / Dispatch*, *Below threshold*, *Not applicable* or *Check manually* with a short reason (EN / PL). The flow is derived from the document type, process or ship-from / ship-to when the file has none.
* **SAP document number ≠ invoice number**: billing document, accounting document, external invoice number, delivery and material document are kept side by side and matched in a cascade.
* **Completeness**: were all lines that require Intrastat actually reported? Status per invoice and coverage % per country and flow; missing lines, extra lines, CN8 changes and wrong aggregation are findings.
* **Net mass**: expected kg from quantity, unit-of-measure conversion and net weight per unit, with causes (gross instead of net, g / lb as kg, box counted as 1 kg …) and an invoice → CN8 → line kg drill-down.

![Intrastat decision per line](examples/app_intrastat_decision_screenshot.png)

![Invoice kg reconciliation](examples/app_intrastat_kg_screenshot.png)

## New in v3.6: Intrastat – data quality, root causes and declaration (EU-27)

A new page (dashboard → **Open Intrastat**) checks an Intrastat line extract from SAP ECC, SAP S/4HANA, Oracle EBS 11i, Oracle R12 / Fusion or any other system:

* **Field mapping**: the same system selector as v3.5 with Intrastat field names (SAP VBRK/VBRP, EIKP/EIPO, MARC; Oracle MTL_MOVEMENT_STATISTICS), auto-mapping for other systems, a field check before the analysis and input templates with a readable description row above the field names.
* **42 checks in 6 root causes** – material master (CN8, supplementary unit, origin), business partner master (VAT ID, country), transactional document, customizing / mapping (nature of transaction, mode of transport, Incoterms, XI/EL/GB), process (OTC vs STP, stock transfers) and threshold & obligation – with the place where to fix each problem.
* **Thresholds** per country and flow (2026 snapshot, optional prior-year values), **reconciliation with the EC Sales List and the VAT return**, and an **aggregated declaration preview** (optionally without lines that have errors).
* Excel report, declaration CSV and templates to download. Data stays in the session; works without an AI key. Details: [docs/INTRASTAT.md](docs/INTRASTAT.md).

![Intrastat page](examples/app_intrastat_screenshot.png)

## New in v3.5: ERP field-mapping presets and universal import

Recruiters and tax-technology teams think in SAP and Oracle field names, so both the Mapper and the regression page now speak them – in both directions.

* **Source / target system selector** (Mapper and regression page, EN/PL): **Generic (current)** · **SAP ECC** · **SAP S/4HANA** · **Oracle EBS 11i** · **Oracle EBS R12 / Oracle Fusion Cloud (E-Business Tax)** · **Other system / any file (smart auto-mapping)**, plus an optional free-text *System and version* (e.g. "Microsoft Dynamics 365 F&O") that is written into the report header.
* **Import**: a file in the system's standard field names (BELNR, BUZEI, MWSKZ, KBETR … / TRX_NUMBER, TAX_RATE_CODE, SELF_ASSESSED_FLAG …) is mapped to the internal model. System values are translated (SAP `KOART` D/K → sale/purchase, Oracle `APPLICATION_ID` 222/200, `PRODUCT_TYPE` GOODS/SERVICES). The system is auto-detected from the headers; if it differs from the selected one the app offers to switch.
* **Field check before the analysis**: for every expected field – readable description, system field code, status (found / found via alias / mapped / missing-required / missing-optional), file column and a note; extra columns and known context fields (BUKRS, GJAHR, ORG_ID …) are listed. The analysis button is enabled only when all required fields are present; otherwise the app says which fields are missing and *why they are needed*. Downloadable as Excel.
* **Export**: scenario pack (Excel/CSV), actual-results template, Mapper Excel report and regression test report can be written in the selected system's field names.
* **Readable descriptions above the columns**: in Excel exports a light-blue row of plain-English descriptions ("Tax code", "Document number") sits above the dark-blue technical field-name row (MWSKZ, BELNR), for every preset (a checkbox in the UI; the generic layout stays unchanged by default in the Python API). Imports detect and skip that description row in Excel and CSV – files with or without it both work. CSV exports carry the technical header only by default (what test harnesses expect). In the app tables the field code is shown with the description as label/tooltip.
* **Templates and samples**: an empty input template per system (Template + Field guide sheets). If nothing is uploaded, the page loads that system's bundled sample automatically (clearly labelled as example data).
* **Universal import – any system, any report** ("Other system / any file"): columns are matched by **header synonyms** (EN / PL / DE plus SAP, Oracle, Dynamics, NetSuite and JDE-style names; camelCase and TABLE-FIELD split into words) and by **data profiling** of the first 2,000 rows (ISO country codes, EU VAT number patterns per country, dates, amounts, VAT-rate percentages, short tax-code strings, Y/N flags, B2B/B2C, sale/purchase, goods/services, free text, IDs). Each proposal has a confidence score and a reason; the user confirms or changes it in an editable table (drop-downs), then the field check runs. The confirmed mapping can be **downloaded as JSON or Excel and uploaded next time**, and an **input template in the user's own column names** (with descriptions above) can be downloaded.
* **Robust and non-hanging**: CSV delimiter auto-detect (, ; tab |), encodings UTF-8 / UTF-8-BOM / Windows-1250 / Latin-1, Excel files with several sheets (sheet picker), title rows and description rows above the header, empty rows/columns, decimal comma and thousands separators, SAP trailing minus, numbers stored as text, dates such as 02.11.2026, 20261102, 02-NOV-2026 or Excel serials. Vectorised pandas, cached parsing and mapping, upload limit 50 MB / 200,000 rows, 20,000 lines per Mapper run (300 in OpenAI mode); every failure is shown as a friendly message. 50,000 rows are read, auto-mapped and checked in about a second.
* **Privacy**: uploaded files are processed only in the session's memory and are not stored by the app.
* **Works fully without an API key** (as on the free Streamlit demo): presets, auto-detection, auto-mapping (rules + profiling), field check, templates, mapping files and all exports. Only if the visitor enters their own OpenAI key in *Advanced* does an *Ask AI for mapping suggestions* button appear (8-second timeout, silent fallback to the rules); a key configured on the server is not used here. If the visitor's key fails, the mapper run falls back to Mock mode with a clear message.

All mappings live in one readable data structure: [`vat_mapper/erp_presets.py`](vat_mapper/erp_presets.py) (`PRESETS`: field code, source table, accepted aliases, value map and a note). The smart auto-mapping is in [`vat_mapper/automap.py`](vat_mapper/automap.py), robust file reading in [`vat_mapper/tabular.py`](vat_mapper/tabular.py).

### Field mappings of the presets

| Description | Generic | SAP ECC | SAP S/4HANA | Oracle EBS 11i | Oracle EBS R12 / Oracle Fusion Cloud (E-Business Tax) |
|---|---|---|---|---|---|
| Document number | `invoice_id` | `BELNR` | `BELNR` | `TRX_NUMBER` | `TRX_NUMBER` |
| Line item | `line_no` | `BUZEI` | `DOCLN` | `LINE_NUMBER` | `TRX_LINE_NUMBER` |
| Sale or purchase | `transaction_type` | `KOART` | `KOART` | – | `APPLICATION_ID` |
| Document date | `document_date` | `BLDAT` | `BLDAT` | `TRX_DATE` | `TRX_DATE` |
| Supplier country | `supplier_country` | `LFA1-LAND1` | `LFA1-LAND1` | – | – |
| Customer country | `customer_country` | `KNA1-LAND1` | `KNA1-LAND1` | – | – |
| Customer type (B2B / B2C) | `b2b_b2c` | – | – | – | – |
| Goods or services | `goods_or_services` | – | – | – | `PRODUCT_TYPE` |
| Line description | `description` | `SGTXT` | `SGTXT` | `DESCRIPTION` | `TRX_LINE_DESCRIPTION` |
| Net amount | `net_amount` | `WRBTR` | `WSL` | `EXTENDED_AMOUNT` | `LINE_AMT` |
| Ship-from country | `ship_from_country` | `EGLLD` | `EGLLD` | – | – |
| Ship-to country | `ship_to_country` | `EGBLD` | `EGBLD` | – | – |
| Currency | `currency` | `WAERS` | `RWCUR` | `INVOICE_CURRENCY_CODE` | `TRX_CURRENCY_CODE` |
| Counterparty VAT number | `counterparty_vat_id` | `STCEG` | `STCEG` | `TAX_REFERENCE` | `TAX_REGISTRATION_NUMBER` |
| Scenario ID (test reference) | `scenario_id` | `XBLNR` | `XBLNR` | `CT_REFERENCE` | `TRX_NUMBER` |
| Tax code returned | `actual_tax_code` | `MWSKZ` | `MWSKZ` | `TAX_CODE` | `TAX_RATE_CODE` |
| Tax rate returned % | `actual_rate` | `KBETR` | `KBETR` | `TAX_RATE` | `TAX_RATE` |
| Reverse charge returned (Y/N) | `actual_reverse_charge` | – | – | – | `SELF_ASSESSED_FLAG` |
| Tax code | `suggested_tax_code` | `MWSKZ` | `MWSKZ` | `TAX_CODE` | `TAX_RATE_CODE` |
| Tax rate % | `suggested_rate` | `KBETR` | `KBETR` | `TAX_RATE` | `TAX_RATE` |

– = no standard field in that system: the generic column name is kept and the reason is documented in the preset (e.g. B2B/B2C is derived from the partner's VAT registration; in SAP reverse charge is a property of the tax code, not a flag; Oracle keeps countries on the site address, HZ_LOCATIONS.COUNTRY). Tables used: SAP ECC – BKPF, BSEG, BSET, KNA1/LFA1; SAP S/4HANA – ACDOCA, BKPF, BSEG/BSET, PRCD_ELEMENTS, Business Partner; Oracle EBS 11i – RA_CUSTOMER_TRX_ALL, RA_CUSTOMER_TRX_LINES_ALL, AR_VAT_TAX_ALL, HZ_CUST_SITE_USES_ALL; Oracle R12 / Fusion – ZX_LINES, ZX_LINES_DET_FACTORS. Notes: SAP partner countries come from KNA1-LAND1 / LFA1-LAND1 (for your own side use the company-code country T001-LAND1); `KBETR` is exported as a percentage as shown in FTXP (SAP stores percentage conditions internally in per mille); in the regression results the scenario ID travels in the reference field (`XBLNR` / `CT_REFERENCE` / `TRX_NUMBER`). This is a documented subset for a portfolio demo, not a complete data dictionary.

Bundled samples (all fictional, `is_example_data=YES`): `data/sample_invoices_sap_ecc.csv` (semicolon, decimal comma, dd.mm.yyyy), `_sap_s4.csv` (with a description row), `_oracle_11i.csv` (DD-MON-YYYY), `_oracle_fusion.csv` (with a description row), `_dynamics_like.csv` (Dynamics-365-style headers, Windows-1250, for the auto-mapping demo) and the matching `data/sample_tax_engine_results_<system>.csv` files. They are rebuilt with `python tools/build_erp_samples.py`.

![SAP S/4HANA preset: field check](examples/app_erp_presets_screenshot.png)

![Other system: smart auto-mapping of a Dynamics-like file](examples/app_automap_screenshot.png)

## New in v3.4: Tax Engine Regression Testing (EU-27)

Connecting SAP or Oracle to a tax engine (Vertex, ONESOURCE, Avalara) is a solved problem - standard connectors exist. What is usually still done by hand in Excel is **proving that the engine returns the right VAT after a configuration change, a rate update or an S/4HANA migration**. The new **Tax Engine Regression Testing** page (button on the dashboard) closes that gap for all 27 EU Member States:

1. **Scenario generator** - for one country or all EU-27 it builds a pack of key VAT determination cases (541 scenarios for EU-27): domestic supplies at the standard, every reduced and (where the law has one) zero rate, exempt supplies, domestic purchases, intra-EU supply of goods (with and without a valid VAT ID), intra-EU acquisition, B2B services under the general rule (out and in, EU and non-EU supplier, reverse charge), B2C services, OSS distance sales, exports, imports, domestic reverse charge where the country module has it, triangulation and call-off stock. Each scenario has the inputs (supplier / customer / ship-from / ship-to country, B2B/B2C, VAT ID status, goods or services, product category) and the **expected outcome**: tax code from the country's catalog, rate, reverse-charge flag, return boxes and invoice wording. Nothing is invented: rates, codes and boxes come from the existing country modules (EU TEDB snapshot **2026-12-06**, shown on the page).
2. **Run / compare** - upload the engine's or ERP's export (CSV/XLSX: `scenario_id`, `actual_tax_code`, `actual_rate`, `actual_reverse_charge`; common column names such as `tax_code`, `rate`, `rc_flag` are accepted) or use the bundled sample with deliberate errors. Each scenario gets PASS / FAIL / NOT RUN, a colour-coded **pass rate per country** (map and tiles) and a **likely cause** for every failure: outdated rate (taken from the modules' dated rate history, e.g. EE 22% → 24%), missing reverse charge, wrong place of supply (domestic VAT on an intra-EU supply, home rate on an OSS sale), product category not mapped to the reduced rate, wrong tax-code mapping, unknown code, scenario not run.
3. **Exports** - the scenario pack as Excel (Scenarios + empty Actual_results template + About) or CSV for a tax-engine test harness, and the **test report** as Excel (Summary, colour-coded Results, Failures, Causes, About).

The module (`vat_mapper/regression.py`) is pure Python/pandas and works offline - no API key, no LLM. Tests also check that every expected treatment agrees with the app's own place-of-supply rule engine.

![Tax Engine Regression Testing](examples/app_regression_screenshot.png)

## Architecture: EU core + country modules

```
                       ┌───────────────────────────── EU core (code, same for all) ───────────────────────────┐
invoice CSV/Excel ───► │ rules.py (place of supply) ─► llm.py (JSON suggestion) ─► validate.py ─► report.py   │ ─► Excel
                       └───────────▲──────────────────────────▲──────────────────────────▲───────────────────┘
                                   │ local rules              │ country context          │ country's catalog
                       ┌───────────┴──────────────────────────┴──────────────────────────┴───────────────────┐
                       │ countries/<CC>/country.json + tax_codes.csv  (27 modules: PL, DE, IE hand-built;    │
                       │ 24 generated from official TEDB data by tools/build_eu_modules.py)                   │
                       └───────────────────────────────────────────────────────────────────────────────────────┘
```

* **Core**: the place-of-supply logic follows the EU VAT Directive, which every Member State implements. It covers:
  * domestic supplies
  * intra-EU supplies of goods (WDT / IGL / E1)
  * exports
  * B2B services taxed at the customer's place (Art. 44/196)
  * intra-EU acquisitions
  * reverse-charge imports of services
  * OSS and exemptions (both flagged for review)
  
  The LLM layer and the validation layer come next. The core hard-codes no rate, tax code or return box.
* **Country module**: a folder with two files:
  * `country.json`: rates and their source, date-dependent rate rules, local rules, keyword hints, legal references and the `return_boxes_verified` flag
  * `tax_codes.csv`: an ERP-style tax-code table mapped to return boxes, with optional `valid_from` / `valid_to` columns for codes that apply only before or after a rate change
* This mirrors how tax-content products (ONESOURCE, Vertex) separate a calculation engine from per-jurisdiction content. **Adding a country means adding a folder, not changing the engine.** Scaling from 3 to 27 countries needed no change to the place-of-supply rules.

## EU-27 coverage

**Detailed** means the return boxes were checked against the official, public return form or guidance. **Indicative** means the boxes are a generic mapping by VAT treatment, used only where the official form could not be read (`[generic] Output VAT – domestic supplies at 21 %` …), with `return_boxes_verified = false`. That status shows as a column in the Excel report, on its Summary and Disclaimer sheets, and as a badge and metric in the Streamlit app.

| | Country | Standard / reduced rates (situation on 2026-12-06) | Date-dependent changes modelled (2025–2026) | Domestic reverse charge hint | Return boxes |
|---|---|---|---|---|---|
| **AT** | Austria | **20** / 13 / 10 / 4.9 | new 4.9 % for selected staple foods from 1.7.2026 (food lines flagged: split by product) | yes | ✅ **verified**: U 30 2026 |
| **BE** | Belgium | **21** / 12 / 6 | hotel/camping accommodation 6 → 12 % from 1.3.2026 | yes | ✅ **verified**: Intervat grilles |
| **BG** | Bulgaria | **20** / 9 | – | yes | ✅ **verified**: справка-декларация (Прил. 13, 2020 form) |
| **CY** | Cyprus | **19** / 9 / 5 / 3 | – | yes | ✅ **verified**: VAT 4 |
| **CZ** | Czechia | **21** / 12 | – | yes | ✅ **verified**: DPH 25 5401 vzor 26 |
| **DE** | Germany | **19** / 7 | restaurant food 7 % from 1.1.2026 | yes | ✅ **verified**: UStVA 2026 |
| **DK** | Denmark | **25** | – | yes | ✅ **verified**: Momsangivelse (JV 2026-2) |
| **EE** | Estonia | **24** / 13 / 9 | standard 22 → 24 % from 1.7.2025; accommodation 9 → 13 % and press 5 → 9 % from 1.1.2025 | yes | ✅ **verified**: KMD 2025-07 |
| **ES** | Spain | **21** / 10 / 4 | – | yes | ✅ **verified**: Modelo 303 2026 |
| **FI** | Finland | **25.5** / 13.5 / 10 | reduced 14 → 13.5 % from 1.1.2026 (food, restaurants, accommodation, transport, books …) | yes | ✅ **verified**: OmaVero ALV return |
| **FR** | France | **20** / 10 / 5.5 / 2.1 | electricity / gas no longer listed at 5.5 % in TEDB from 1.3.2026 (flagged, *unverified*) | yes | ✅ **verified**: CA3 3310 2026 |
| **GR** | Greece (EL) | **24** / 13 / 6 / 4 | – | not modelled | ✅ **verified**: Δήλωση Φ.Π.Α. 050 (2026) |
| **HR** | Croatia | **25** / 13 / 5 | – | yes | ✅ **verified**: Obrazac PDV 2026 |
| **HU** | Hungary | **27** / 18 / 5 | – | yes | ✅ **verified**: 2665 (2026) |
| **IE** | Ireland | **23** / 13.5 / 9 / 4.8 | catering, hot takeaway, hairdressing 13.5 → 9 % from 1.7.2026 | yes (RCT) | ✅ **verified**: VAT3 |
| **IT** | Italy | **22** / 10 / 5 / 4 | – | yes | ✅ **verified**: IVA/2026 quadri VE/VF/VJ |
| **LT** | Lithuania | **21** / 12 / 5 | accommodation & passenger transport 9 → 12 %, books 9 → 5 % from 1.1.2026; heating/water no longer at 9 % (flagged, *unverified*) | yes | ✅ **verified**: FR0600 v03 (29A for 12 %) |
| **LU** | Luxembourg | **17** / 14 / 8 / 3 | – | not modelled | ✅ **verified**: eCDF TVA_DECM 2026 |
| **LV** | Latvia | **21** / 12 / 5 | – | yes | ✅ **verified**: PVN deklarācija (VID 05/2026) |
| **MT** | Malta | **18** / 12 / 7 / 5 | – | not modelled | ⚠️ indicative (no official current box guidance) |
| **NL** | Netherlands | **21** / 9 | – | yes | ✅ **verified**: btw-aangifte (Toelichting 2026) |
| **PL** | Poland | **23** / 8 / 5 | – | – (abolished 2019) | ✅ **verified**: JPK_V7 |
| **PT** | Portugal (mainland) | **23** / 13 / 6 | – | yes | ✅ **verified**: DP IVA (model in force) |
| **RO** | Romania | **21** / 11 | standard 19 → 21 %, reduced 9 % / 5 % → single 11 % from 1.8.2025 | yes | ✅ **verified**: D300 (OPANAF 174/2026) |
| **SE** | Sweden | **25** / 12 / 6 | food 12 → 6 % from 1.4.2026, temporary until 31.12.2027 | yes | ✅ **verified**: Momsdeklaration |
| **SI** | Slovenia | **22** / 9.5 / 5 | – | yes | ✅ **verified**: DDV-O |
| **SK** | Slovakia | **23** / 19 / 5 | standard 20 → 23 %, reduced 10 → 19 / 5 % from 1.1.2025 | yes | ✅ **verified**: DP DPH (from 07/2025) |

Every country also has 0 % codes for exports, intra-EU supplies and reverse-charge lines.

### Where the rates come from (checked 2026-12-06: *check before use*)

* **All 27 countries: EU TEDB** (Taxes in Europe Database, European Commission – DG TAXUD), queried through its official public web service.
  * `tools/tedb_fetch.py` asks for the situation on 2026-12-06. A compact copy is committed as `countries/_sources/tedb_2026-12-06.json`.
  * The 2025–2026 changes were found by querying TEDB on the day before and the day of each change. They are in `countries/_sources/tedb_changes_2025_2026.json`.
  * A test checks that the standard rate of **every** module, PL/DE/IE included, equals TEDB, and that the reduced rates of the 24 generated modules match it.
* **National tax-authority cross-checks** of the big changes:
  * EE: EMTA (24 % from 1.7.2025)
  * RO: ANAF (Law 141/2025, 21 % / 11 % from 1.8.2025)
  * FI: vero.fi (13.5 % from 1.1.2026)
  * LT: VMI (12 % from 1.1.2026)
  * BE: Belgian Official Gazette (accommodation 12 % from 1.3.2026)
  * AT: BMF / USP (4.9 % from 1.7.2026)
  * SE: Skatteverket and Riksdagen (food 6 % from 1.4.2026 to 31.12.2027)
  * DE, IE and PL: as in version 2 (gesetze-im-internet / BMF; Revenue.ie; podatki.gov.pl)
* **Return boxes (detailed modules only)**:
  * PL: Ministry of Finance brochure *JPK_VAT z deklaracją od 1 lutego 2026*
  * DE: BMF *Vordruckmuster USt 1 A 2026*
  * IE: Revenue *Completing a VAT3 return*


### Where the return boxes come from (checked 2026-12-06: *check before use*)

Generated in `tools/build_eu_modules.py` from the box tables in `tools/return_forms.py`. Each `country.json` carries `return_boxes_source` (form, version, URL, check date). Where a form has no separate domestic 0 % line, the module has no `S0` code.

| | Official form / guidance | Version | Source |
|---|---|---|---|
| AT | U 30 – Umsatzsteuervoranmeldung (UVA) 2026 | U 30, Version vom 13.03.2026; Ausfüllhilfe U 30a 2026 | [link](https://formulare.bmf.gv.at/service/formulare/inter-Steuern/pdfs/2026/U30.pdf) |
| BE | Déclaration périodique à la TVA (Intervat) | Intervat help – grilles of cadres II–V (SPF Finances); page not dated | [link](https://eservices.minfin.fgov.be/intervat/static/help/FR/cadre_ii_operations_a_la_sortie.htm) |
| BG | Справка-декларация за данък върху добавената стойност (Приложение № 13 към чл. 116, ал. 1 от ППЗДДС) | Appendix 13 to the PPZDDS, Word file dated 24.11.2020 (the form still published by NRA on 2026-12-06) | [link](https://nra.bg/wps/portal/nra/documents/taxes/zdds/35c5ece4-a1d9-4c15-92a8-04db8c158a0e) |
| CY | VAT 4 – Φορολογική Δήλωση ΦΠΑ (Tax For All) | Οδηγός Συμπλήρωσης Φορολογικής Δήλωσης ΦΠΑ (Tax Department; text dated 31/08/2020, republished on gov.cy 01/2026) | [link](https://www.gov.cy/media/sites/167/2026/01/%CE%9F%CE%B4%CE%B7%CE%B3%CF%8C%CF%82-%CE%B3%CE%B9%CE%B1-%CE%A3%CF%85%CE%BC%CF%80%CE%BB%CE%AE%CF%81%CF%89%CF%83%CE%B7-%CE%94%CE%AE%CE%BB%CF%89%CF%83%CE%B7%CF%82-%CE%A6%CE%A0%CE%91-06082024.pdf) |
| CZ | Přiznání k dani z přidané hodnoty (25 5401) | Tiskopis 25 5401 vzor č. 26; Pokyny 25 5412 vzor č. 22 | [link](https://adisspr.mfcr.cz/dpr/adis/idpr_pub/dph/dp3/pokyny/pokyny_dphdp3.pdf) |
| DK | Momsangivelse (TastSelv Erhverv) | Den juridiske vejledning 2026-2, A.B.3.3.3.2.1 'Særlige konti'; skat.dk field help | [link](https://info.skat.dk/data.aspx?oid=2068799) |
| EE | Käibedeklaratsioon (vorm KMD) | Vorm KMD 2025-07 with filling instructions on the reverse (in force in 2026) | [link](https://www.emta.ee/sites/default/files/documents/2025-07/vorm_kmd_2025_07.pdf) |
| ES | Modelo 303 – IVA autoliquidación | Instrucciones Modelo 303 (2026) and form image of the AEAT 2026 VAT manual | [link](https://sede.agenciatributaria.gob.es/Sede/todas-gestiones/impuestos-tasas/iva/modelo-303-iva-autoliquidacion_/instrucciones-2026/instrucciones-02-12-2t-4t-2026.html) |
| FI | Arvonlisäveroilmoitus (OmaVero – oma-aloitteisten verojen ilmoitus) | Vero.fi 'Näin ilmoitat arvonlisäveron' – ilmoituksen täyttöohje (2026 rates 25.5/13.5/10) | [link](https://www.vero.fi/yritykset-ja-yhteisot/verot-ja-maksut/arvonlisaverotus/ilmoitus-ja-maksuohjeet/) |
| FR | Déclaration de TVA CA3 (3310-CA3-SD) | Formulaire 3310-CA3-SD 2026 (n° 5377) and notice 3310-NOT-CA3-SD 2026 (n° 5426) | [link](https://www.impots.gouv.fr/sites/default/files/formulaires/3310-ca3-sd/2026/3310-ca3-sd_5377.pdf) |
| GR | Δήλωση Φ.Π.Α. (έντυπο 050 – Φ.Π.Α.) | Έκδοση 2026 (AADE form F2 / 050-Φ.Π.Α., 1 page) | [link](https://www.aade.gr/sites/default/files/2026-11/f2_050_fpa_2026.pdf) |
| HR | Obrazac PDV – prijava poreza na dodanu vrijednost | Obrazac PDV published by Porezna uprava (PDF dated 11.12.2025, valid from 2026, incl. section VII food donations) | [link](https://porezna-uprava.gov.hr/UserDocsImages/Propisi/PDV/Obrazac%20PDV.pdf) |
| HU | 2665 Áfabevallás (2665A-01 lapok) | 2665 kitöltési útmutató and 2665A nyomtatványkép (NAV, 2026 return) | [link](https://nav.gov.hu/pfile/file?path=%2Fnyomtatvanyok%2Fletoltesek%2Fnyomtatvanykitolto_programok%2Fnyomtatvanykitolto_programok_nav%2F2665%2F2665-kitoltesi-utmutato) |
| IT | Dichiarazione IVA annuale – Modello IVA/2026 (quadri VE, VF, VJ) | Modello IVA/2026 and Istruzioni IVA/2026 (tax year 2025; latest published annual model) | [link](https://www.agenziaentrate.gov.it/portale/documents/20143/9602686/IVA_ANNUALE_2026_istr.pdf/2a42fb92-1b76-229a-d0f5-06069d79b514) |
| LT | Mokestinio laikotarpio PVM deklaracija (forma FR0600) | FR0600 versija 03, in force from 2026-01-01 (VA-29 as amended by VA-129 of 22.12.2025); field meanings also from VMI memo KM1739 (the memo itself warns that part of its text is outdated after 2026-01-01) | [link](https://www.vmi.lt/evmi/pridetines-vertes-mokesciu-pakeitimai-nuo-2026-m.) |
| LU | Déclaration TVA mensuelle/trimestrielle (eCDF TVA_DECM / TVA_DECT) | eCDF form TVA_DECM 2026M1V001 (déclaration de janvier 2026) | [link](https://ecdf.b2g.etat.lu/ecdf/formdocs/2026/TVA_DECM/2026M1V001/TVA_DECM_FORMSTATIC_FR_2026M01_2026M1V001.pdf) |
| LV | PVN deklarācija (taksācijas perioda deklarācija) | VID metodiskais materiāls 'Par PVN deklarācijas un tās pielikumu aizpildīšanu' (updated 29.05.2026) | [link](https://www.vid.gov.lv/lv/media/2299/download?attachment) |
| NL | Btw-aangifte (omzetbelasting) | Toelichting bij de btw-aangifte 2026 (Belastingdienst, oktober 2026) | [link](https://download.belastingdienst.nl/belastingdienst/docs/toelichting_bij_btw_aangifte_ob0731t63fd.pdf) |
| PT | Declaração periódica do IVA (quadro 06 / 06-A) | Instruções da declaração periódica (model in force; the new model of Portaria 298/2026/1 applies only to periods from 07/2027 – Ofício-Circulado 25119/2026) | [link](https://info.portaldasfinancas.gov.pt/pt/apoio_contribuinte/modelos_formularios/iva/Documents/declaracao_periodica_IVA.pdf) |
| RO | Decont de taxă pe valoarea adăugată (formular 300) | Formular 300 and instrucțiuni, OPANAF nr. 174/2026 | [link](https://static.anaf.ro/static/10/Anaf/formulare/D300_OPANAF_174_2026.pdf) |
| SE | Momsdeklaration | Skatteverket 'Fylla i momsdeklarationen' (field guidance, fält 05–62) | [link](https://www.skatteverket.se/foretag/moms/deklareramoms/fyllaimomsdeklarationen.4.3a2a542410ab40a421c80004214.html) |
| SI | Obračun DDV (obrazec DDV-O, eDavki) | DDV-O form (EN version, Aug 2025) and Instructions for completing VAT returns (FURS, Nov 2025) | [link](https://edavki.durs.si/OpenPortal/Dokumenti/ddv_o.n.en.pdf) |
| SK | Daňové priznanie k DPH (vzor MF/007833/2025-731) | Poučenie na vyplnenie DP k DPH za obdobia od 1. júla 2025 (in force in 2026); § 27 Act 222/2004 as of 1.1.2026 | [link](https://pfseform.financnasprava.sk/Formulare/Poucenia/DPHv25-poucenie.pdf) |

Not verified (generic boxes, reason recorded in `country.json`):

* **MT**: No current official box-by-box guidance from the Commissioner for Revenue was found; the only official text (S.L. 406.09 Value Added Tax (Forms) Regulations) carries the form layouts as images from 2010/2016. Secondary guides exist but were not used.

### What is not verified (and is labelled as such)

* **Return boxes for Malta.** They are generic: no current official box-by-box guidance from the Commissioner for Revenue was found. Each `country.json` lists such items under `unverified`, and the report's Disclaimer sheet and the app repeat them.
* **Domestic zero rates.** TEDB reports them together with exemptions. Generated modules have a "domestic 0 %" code only where the return form has a 0 % line (or, for Malta, as a placeholder).
* **Special cases in verified countries.** Partial exemption, corrections, margin schemes and regional rates are not mapped. Italy's periodic LIPE carries totals only, so its codes point to the lines of the annual return (IVA/2026).
* **LT (FR0600).** From 2026-01-01 field **29A** holds 12 % sales VAT (order VA-129 / VMI notice). The published filling memo KM1739 still labels field 30 as "9 proc." and does not mention 29A; those passages are outdated. Field 30 remains on version 03 for residual 9 %.
* **BG (Appendix 13).** The official form file is dated 24.11.2020 (still the one published by NRA); the footer still says amounts are in leva, though Bulgaria adopted the euro on 1.1.2026. The 20 % / 9 % cells are unchanged. There is no separate supplier cell for domestic reverse charge.
* **GR (form 050, 2026).** Codes are the mainland lines; Aegean island rates (17 / 9 / 4 / 3 %) are not modelled.
* **Regional rates are not modelled.** These include Madeira and Azores, Corsica and the French overseas departments, the Greek islands, and Jungholz/Mittelberg. The Canary Islands, Ceuta and Melilla are outside EU VAT.
* **Rates TEDB stops listing.** If TEDB no longer lists a category at a reduced rate (FR energy, LT heating/water, RO sporting events), the tool does **not** assume the standard rate. It sends those lines to manual review.
* **Products split across several rates.** Where TEDB lists one category at several rates (e.g. AT food 4.9 / 10 / 13 %, IT food 4 / 5 / 10 %), the tool does not guess and flags the line ("depends on the CN code").
* **Domestic reverse-charge categories are indicative keyword hints** (construction, scrap, mobile phones …). The national conditions are not modelled, and these lines always go to review.
* **The IE 4.8 % livestock rate is not in the TEDB response.** The IE module keeps it from Revenue.ie.

## What it does

1. Reads an Excel or CSV file of invoice lines (country, B2B/B2C, goods/services, description, amount, …).
2. Loads the **country module** of the reporting entity: tax-code catalog, rates, local rules.
3. **Python rules** decide the VAT *treatment* (EU core + the country's local rules).
4. An **LLM** (OpenAI, or an offline mock) suggests a tax code, a rate and a short justification as **structured JSON**. The prompt carries the country context (valid rates, legal references, local rules).
5. **Validation** checks the suggestion against *that country's* catalog and the rule engine. Unknown codes, rate mismatches, conflicts and low confidence go to manual review.
6. An **Excel report** is written with a line-by-line sheet, a summary sheet (incl. country module) and a disclaimer.

## Quick start

```bash
cd ai-vat-mapper
python3 -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt

# Offline demo – no API key required
python run.py --mode mock                  # Poland (default, as in version 1)
python run.py --country DE --mode mock     # Germany – 22 sample lines
python run.py --country IE --mode mock     # Ireland – 25 sample lines
python run.py --country SE --mode mock     # any of the 27 – uses the generic EU sample (24 lines)
python run.py --country FR --input data/sample_invoices_generic.csv --mode mock
```

Reports are written to `output/vat_mapping_report.xlsx` (PL) and `output/vat_mapping_report_<cc>.xlsx` for the other countries. Pre-generated mock reports are in `examples/` (PL, DE, IE and SE with the generic sample).

**Generic sample** (`data/sample_invoices_generic.csv`): 24 fictional lines that use the placeholders `HOME` (the selected country), `EU_OTHER` (another EU country) and `HOME_CCY` (the country's currency). The same file therefore runs with every module. It covers the following, plus two invoices dated 2025 that show the date-dependent rates:
* domestic standard and reduced-rate lines (books, hotel, food, transport, medicines, cinema)
* WDT, export, B2B services to the EU, OSS
* exempt insurance, domestic reverse charge for construction
* WNT, reverse-charge services, import of goods
* one vague line

### Web demo (Streamlit)

```bash
streamlit run app.py        # opens http://localhost:8501
```

The app opens on an **EU-27 dashboard**: a clickable map of standard VAT rates, KPI tiles (27 countries, 26 verified return forms, 2025–2026 rate-change dates), a list of recent rate changes, and a country card grid with flags. Click a country (map, card or the jump list) to open a short **3-step flow**: (1) use sample data or upload a CSV/XLSX, (2) **Map tax codes**, (3) review KPI tiles, a status chart, a filterable colour-coded table and download the Excel report. The country header shows the flag, current rates, the official return form and a verified/indicative badge with a source link. Mock mode is the default; OpenAI is under **Advanced**. A language toggle switches the UI between English (default) and Polish. The page carries a *demo – not tax advice* disclaimer. In OpenAI mode, invoice descriptions are sent to the OpenAI API – use example data only.

### Optional: use a real OpenAI key

```bash
cp .env.example .env
# edit .env and set OPENAI_API_KEY=sk-...
python run.py --country DE --mode openai
```

Without a key, `python run.py` falls back to mock mode automatically. Mock results are clearly labelled `MOCK`. Do **not** commit `.env` or upload real invoices to a public API.

## Project layout

```
ai-vat-mapper/
├── run.py                     # command line:  python run.py --country DE --mode mock
├── app.py                     # Streamlit web demo
├── vat_mapper/                # the EU core
│   ├── countries.py           # loads a country module (country.json + catalog), date-dependent rates
│   ├── models.py              # InvoiceLine, TaxCode, results
│   ├── catalog.py             # load a tax-code table
│   ├── io_utils.py            # read CSV / Excel invoices
│   ├── rules.py               # place-of-supply rules (+ local rules from the module)
│   ├── llm.py                 # OpenAI client + offline mock (pluggable), country-aware prompt
│   ├── validate.py            # catalog + rule checks, human-in-the-loop flags
│   ├── report.py              # Excel workbook (+ DataFrame helper for the web demo)
│   ├── regression.py          # v3.4: tax-engine regression scenarios, expected-vs-actual comparison, reports
│   ├── erp_presets.py         # v3.5: SAP ECC / S/4HANA / Oracle 11i / R12-Fusion field mappings, description rows, field check
│   ├── automap.py             # v3.5: smart auto-mapping for any system (header synonyms + data profiling), mapping files
│   ├── tabular.py             # v3.5: robust CSV / Excel reading (encodings, delimiters, header rows, numbers, dates)
│   ├── vatid/                 # v3.10: VAT ID check digits (checksum.py), VIES REST client (vies.py), texts, Excel
│   ├── cn/                    # v3.10: CN 2026 / 2027 lookup and checks (nomenclature.py), texts, Excel
│   ├── close/                 # v3.13: month-end close assistant, governance, VAT GL reconciliation, DuckDB SQL, optional AI routing
│   └── pipeline.py            # wires the layers together
├── countries/                 # one folder per country = the "tax content"
│   ├── PL/ DE/ IE/            # hand-built, detailed (verified return boxes)
│   ├── AT/ BE/ … SK/          # 24 generated modules (TEDB rates; 23 with verified return boxes)
│   └── _sources/              # TEDB snapshot 2026-12-06 + 2025-2026 changes (evidence)
├── tools/
│   ├── tedb_fetch.py          # downloads rates from the official TEDB web service
│   ├── build_eu_modules.py    # generates the 24 modules from the TEDB data
│   └── build_cn_data.py       # v3.10: builds data/cn from the official Eurostat / Finnish Customs CN files
├── data/
│   ├── sample_invoices.csv        # PL – 21 fictional lines (unchanged from v1)
│   ├── sample_invoices_de.csv     # DE entity – 22 fictional lines
│   ├── sample_invoices_ie.csv     # IE entity – 25 fictional lines
│   ├── sample_invoices_generic.csv # 24 fictional lines for ANY country (HOME / EU_OTHER placeholders)
│   ├── sample_tax_engine_results.csv # v3.4: simulated tax-engine export for the EU-27 scenario pack (with deliberate errors)
│   ├── sample_*_{sap_ecc,sap_s4,oracle_11i,oracle_fusion,dynamics_like}.csv # v3.5: the same samples in ERP / unusual field names
│   └── cn/                        # v3.10: CN 2026 / 2027, correlation tables, supplementary units (SOURCES.md)
├── examples/                  # pre-generated reports (mock mode) + screenshots of the dashboard and country view
├── tests/                     # pytest: core, country modules, EU-27 consistency, Streamlit smoke test
├── PRZEWODNIK.md              # step-by-step learning guide (Polish)
└── README.md                  # this file (English, for GitHub)
```

## Adding or maintaining a country

* **Generated countries (24):**
  1. Refresh the official data with `python tools/tedb_fetch.py <date>`.
  2. Record any new rate change in `countries/_sources/tedb_changes_2025_2026.json`.
  3. Run `python tools/build_eu_modules.py`.
  4. Run `pytest -q`. The tests compare every module with the TEDB snapshot.
  
  Edit the generator (its `META`, keyword groups and notes), not the generated JSON.
* **Return boxes of generated countries:** edit `tools/return_forms.py` (one entry per country: form, version, URL, boxes per treatment and rate), then re-run the generator. A country listed there gets `return_boxes_verified = true`; tests check that every catalog code carries the box text recorded from the official form. Countries in `UNVERIFIABLE` stay indicative with the reason shown.
* **Hand-built countries (PL, DE, IE)**: edit `country.json` / `tax_codes.csv` directly.

No change to the core is needed (a test copies a country folder and runs the whole pipeline to prove it).

## Sample scenarios

| Entity | What the sample lines cover |
|---|---|
| **PL** | domestic 23/8/5 %, WDT, export to the UK, art. 28b services, exempt financial services, B2C OSS case, WNT, import of services, three deliberately ambiguous lines |
| **DE** | 19 % / 7 % (books, food, catering food from 2026), ig. Lieferung (Kz 41), Swiss export (Kz 43), B2B service to NL (Kz 21), § 13b purchases (Kz 46/47, 84/85), construction reverse charge, buffet *with drinks* (split needed), exempt credit brokerage, OSS, import |
| **IE** | 23 / 13.5 / 9 / 4.8 / 0 %, restaurant meals before and after 1 July 2026, E1 / ES1 / ES2 reporting, RCT construction reverse charge on both sides, livestock, exempt loan arrangement, OSS, import |
| **Any of the 27** | the generic EU sample: 24 lines, see above |

Mock-mode results (all fictional data):
* **PL** 21 lines → 16 OK / 5 manual review
* **DE** 22 lines → 15 OK / 7 manual review
* **IE** 25 lines → 18 OK / 7 manual review
* **Generic sample** (24 lines): 13–19 OK per generated country, e.g. SE 17 OK / 7 review.

The bespoke PL/DE/IE samples are in the national language. PL/DE keywords therefore do not match the English generic file, and more lines are flagged there.

## Tests

```bash
pytest -q
```

1102 tests (one optional live VIES smoke test is skipped unless `VIES_LIVE=1`). They cover the main VAT treatments, the validation guardrails (unknown code, rate mismatch, rule conflict, low confidence, a code from another country's catalog), data integrity of every country module (catalog rates ⊆ declared rates, documented source), date-dependent rates, local reverse-charge rules, a regression test that Poland's results are unchanged from version 1, and a smoke test of the Streamlit app. For each of the 27 countries, parametrized tests also check:
* the config schema and the return-box flag
* for the 20 generated countries with verified boxes: an official source (form, version, URL, check date) and every catalog code mapped to the recorded box
* catalog codes, rates and the required treatments
* that rates match the TEDB snapshot
* an end-to-end mock run of the generic sample
* the 2025–2026 date-dependent rates (EE, RO, FI, SE, LT, BE, AT)
* ERP presets and universal import (v3.5): round trip export → import per preset (Excel and CSV, with and without the description row), value maps, auto-detection of the system, the field check (missing required / optional fields, aliases, extra and context columns), smart auto-mapping (renamed and shuffled headers in EN/PL/DE, data profiling without header hints, confidence), mapping files, messy files (semicolon + decimal comma + Windows-1250, title rows, empty columns, several Excel sheets) and a 50,000-row performance test
* the month-end close assistant (v3.13, `tests/test_close.py`): operation without an API key, read-only SQL, blocking of unexplained GL items, four-eyes approval, ERP field names, AI routing limits with a mocked model, and complete EN / PL texts
* the regression-testing scenario pack (v3.4): core scenarios present, expected codes / rates / boxes taken from the catalog, rates valid on the snapshot date, reverse-charge flags, and agreement with the place-of-supply rule engine

`tests/test_regression.py` also checks the comparison logic (each likely cause, NOT RUN rows, column aliases, CSV/Excel input, Excel exports) and that the bundled sample engine export is in sync with the generator.

## Honest CV bullets

These describe the project accurately. Do not claim a production VAT engine, country-specific legal expertise in 27 countries, or a trained private model.

- Built a VAT tax-code mapping tool in Python covering all 27 EU Member States. It has a common EU place-of-supply rule core and per-country configuration modules: rates, date-dependent rate changes and ERP-style tax-code catalogs.
- Sourced the VAT rates for all 27 countries from the European Commission's TEDB web service (a SOAP client written in Python). I captured the 2025–2026 rate changes with effective dates (e.g. EE, RO, FI, LT, BE, SE, AT) and cross-checked the major ones on national tax-authority sites. Automated tests keep every module consistent with the official snapshot.
- Mapped every tax code to periodic VAT-return boxes for 26 of the 27 EU countries, verified against the official national forms or guidance current in 2026 (e.g. JPK_V7, UStVA, VAT3, CA3, Modelo 303, U 30, Φ2 050, FR0600, справка-декларация). Each mapping records the form version and source. Malta is labelled as indicative, with the reason, because no current official box-level guidance could be retrieved.
- Added an LLM suggestion layer (OpenAI, country context in the prompt) with structured JSON output and validation against the country's catalog, including code validity dates. A human-in-the-loop workflow flags low-confidence results, unknown codes, rule conflicts and products split across several rates. Offline mock mode; 504 automated pytest tests.
- Delivered a Streamlit web demo: an EU-27 dashboard (clickable map, country cards, rate-change list) and a 3-step country flow (sample or upload, map, review and download), with English/Polish UI labels, as a proof of concept on fictional example data.
- Added a tax-engine regression testing module for all 27 EU countries: it generates 541 VAT determination test scenarios (domestic, intra-EU, B2B/B2C services, OSS, export/import, domestic reverse charge, triangulation, call-off stock) with expected tax codes, rates, reverse-charge flags and return boxes, compares them with a tax-engine or ERP export and reports pass rates per country with a likely cause for each failure (outdated rate, missing reverse charge, wrong place of supply, wrong code mapping).

## Important limits

- Rules are simplified and assume one invoice line and a reporting entity in the selected country.
- The tax-code mapper itself does not call VIES (use the *VAT ID check (VIES)* page, v3.10); there is no triangulation / chain-transaction logic in the mapper, no full OSS calculation, and no customs import declaration flow.
- The CN8 check covers CN 2026 and CN 2027 only; a code that exists in the CN can still be the wrong classification (binding classification: BTI).
- Rates, return boxes and keyword rules in the country modules are **example data for a portfolio project**, were checked on 2026-12-06 and **must be checked before any real use**. The DE Kennzahlen change with each year's form. Return boxes are verified for 26 countries and generic for Malta.
- Keyword hints for the 24 generated modules are English (derived from TEDB category names). Product-level (CN code) rate splits are flagged, not decided.
- Messages and justifications are written in Polish (the project's learner); making them multilingual is a good exercise.
- A language model can be wrong. The validation layer exists for that reason.

If you are learning the code, start with **[PRZEWODNIK.md](PRZEWODNIK.md)** (Polish).
