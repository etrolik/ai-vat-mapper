# Changelog

## 3.14.1 – “Close” wording spelled out as “month-end close” (2026-12-30)

### Changed
- Where “close” meant the month-end close, the interface now says “month-end close”: the checklist title “How to finish the month-end close” (PL “Jak dokończyć zamknięcie miesiąca”), the sidebar entry “Month-End Close Assistant” (PL “Asystent zamknięcia miesiąca”), the page badge “MONTH-END CLOSE ASSISTANT”, “Reset month-end close”, “Month-end close status by company code”, “Blocks month-end close”, “Month-end close started”, “Month-end close check”, “Download month-end close pack with audit trail (Excel)”, the guide pointer and descriptions, and the SQL explanation “blocks the month-end close”. Verbs such as “Close 2026-11 for DE01” and “Close the period” are unchanged.
- README: “close assistant” and “Close checklist” now read “month-end close assistant” and “Month-end close checklist”.
- Version 3.14.1.

## 3.14.0 – Step-by-step close checklist (2026-12-30)

### Added
- Month-end close page: a “How to finish the close” checklist for every company that is not closed yet. In order: approve the pending proposals (remaining count), second approval above the four-eyes threshold with the other reviewer (remaining count), explain unsettled VAT GL items and save, close the period. Completed steps are marked, the next step is highlighted, and the list updates as the reviewer works. EN / PL, all ERP presets, sample and uploaded data.
- Rejected blocking proposals are counted in step 1 with a note to return them to the queue and approve them.
- Buttons on the next step open the Approval queue with the relevant proposal selected, open VAT GL reconciliation with the relevant item selected, switch the reviewer to the other person, or close the period once no blockers remain.
- Guide: the close result points to the checklist on the month-end close page.
- `tests/test_checklist_v3140.py`.

### Changed
- Guide results show readable source names (for example “Month-end close engine”) instead of internal module paths.
- Version 3.14.0.

## 3.13.1 – AI mode polish (2026-12-29)

### Changed
- Close assistant: with the server key the caption under the AI input shows only the privacy note (request text and table, column and company names go to OpenAI; report contents do not). The "kept only in this browser session" wording appears only for a key entered by the visitor. EN / PL.
- The mapper's OpenAI mode and *Ask AI for mapping suggestions* in the Streamlit app use only a key entered by the visitor in their own session. A server `OPENAI_API_KEY` (environment or Streamlit secrets) powers only the close assistant. `run.py` still uses `.env`.
- Mapper texts no longer mention a key from `.env`; they say the key stays in the browser session.
- AI chat area: the input and the Send button sit on one row, the visitor's request is shown as a discreet quote, and the tools used are listed with readable names instead of internal ids. An AI answer appears directly under the AI input. An empty request shows a hint, the spinner says what is happening, and a failed request keeps the question visible.

### Fixed
- If the visitor's key fails in the mapper's OpenAI mode, the run falls back to Mock mode with a clear message instead of an error.
- Version 3.13.1.

## 3.13.0 – Month-End Close Assistant, VAT GL reconciliation and SQL (2026-12-29)

### Added
- `vat_mapper/close/` and a new Streamlit page (dashboard → *Open the assistant*, EN / PL).
- Guided assistant with author introduction, module tour, clickable prompts, runs on sample data and suggested next steps. Works without an API key.
- Month-end close per company code reusing tax-code mapping, VAT ID, CN8, VAT ↔ Intrastat sync and ESL 3-way reconciliation, with ERP field names for all presets, universal import, uploads kept in session memory and skipped steps with reasons.
- Governance: per-step action allowlists, approval queue, configurable four-eyes threshold, audit trail, Excel export and per-line decision explanations.
- VAT GL reconciliation of VAT account postings to the VAT report, with unsettled non-invoice balance-sheet items (amount, age, owner, status, explanation). A missing explanation blocks the close.
- DuckDB SQL checks and an ad-hoc extraction builder: read-only, project tables only, 500-row limit, external access disabled. CSV, SQL and a local zip pack downloads.
- Optional AI routing to allowlisted tools (`ASSISTANT_MODEL`, `ASSISTANT_SESSION_LIMIT`, `ASSISTANT_GLOBAL_LIMIT`) with fallback to guided mode.
- `tests/test_close.py` (1102 tests in total) and screenshots in `examples/`.

### Changed
- Version 3.13.0, landing-page intro and `README.md`. New dependency `duckdb>=1.1`; `openai>=1.66`.
- `pipeline.map_lines` extracted so the close can reuse the mapping pipeline.
- An OpenAI key entered in the mapper now stays in the visitor's session instead of the shared process environment.

## 3.12.0 – EC Sales List (ESL / VAT-UE) & 3-Way Reconciliation (2026-12-22)

### Added
- `vat_mapper/esl/` (`rules.py`, `engine.py`, `sample.py`, `report.py`, `texts.py`): bilingual (EN / PL) EC Sales List (ESL / VAT-UE / Zusammenfassende Meldung) module covering all EU-27 Member States.
- Classifies EU B2B sales into Goods (`G`, Art. 138 ICS), Services (`S`, Art. 44/196 Reverse Charge), and Simplified Triangulation (`T`, Art. 141), excluding domestic sales, non-EU exports, and B2C with explicit reasons.
- Aggregates ready-to-file ESL rows by `(period, customer_vat_id, category)` with national form labels across EU-27 and runs offline format/check-digit VAT ID validation plus optional live EC VIES lookup with consultation numbers.
- 3-way reconciliation engine (**VAT Return ↔ EC Sales List ↔ Intrastat Dispatches**) diagnosing VAT ID filing blockers, services or triangulation leaked into Intrastat, missing goods in Intrastat, freight/timing variances, and VAT vs ESL mismatches.
- Streamlit page (dashboard → *Open EC Sales List*), demo ERP dataset (`DE01 · 2026-11`), CSV/Excel upload, formatted 5-sheet Excel export (EN / PL), and comprehensive test suite (`tests/test_esl.py`).

### Changed
- Version 3.12.0. Updated landing-page intro (EN / PL) and `README.md`.

## 3.11.0 – VAT ID check on the VAT report lines: mapper results and VAT register of the VAT–Intrastat sync (2026-12-21)

### Added
- vat_mapper/vatid/lines.py – VAT ID check per VAT report line. Relevance by treatment (mapper: WDT / triangulation = error; WNT, Art. 28b B2B services, imported services, domestic reverse charge = warning) or by kind (sync VAT register: goods / call-off supplies and triangulation = error; acquisitions and services = warning). Statuses: not relevant, non-EU partner, missing, format error, check-digit error, VIES invalid, VIES unavailable, valid offline, valid in VIES. Root cause and fix (SAP KNA1/LFA1-STCEG, Oracle tax registration), EN / PL.
- **Mapper**: expander *VAT ID check on the mapped lines* with an optional live VIES check (EC VIES REST, consultation number when the requester VAT ID is given); VAT ID columns appended to the Mapper Excel lines sheet.
- **VAT–Intrastat sync**: expander *VAT ID check on the VAT register (STCEG)* with optional live VIES check; VAT ID results in the sync Excel report.
- **Intrastat completeness**: reported Intrastat lines checked against the Combined Nomenclature of the reference year (REP_CN8_MISSING / FORMAT / NOT_IN_CN / EXPIRED / NOT_YET_VALID / SUPP_MISSING).
- Tests: tests/test_vatid_lines.py, tests/test_app_v311.py (VIES always mocked).

### Changed
- Version 3.11.0. Tests: 1016 passed + 1 optional live VIES test.

## 3.10.0 – VAT ID check (VIES) and CN8 check against the Combined Nomenclature 2026 (2026-12-16)

### Added
- **VAT ID check (VIES)** page (dashboard → *Open VAT ID check*, EN / PL) and package vat_mapper/vatid:
  - checksum.py – VIES format + national check-digit algorithms for AT BE BG CY CZ DE DK EE EL ES FI FR HR HU IE IT LT LU LV MT NL PL PT RO SE SI SK and XI (partial: CZ 9-digit pre-1954 birth numbers, LV personal codes = format only). Status FORMAT_ERROR / CHECKSUM_ERROR (likely typo) / VALID_FORMAT. Cross-checked against python-stdnum on 40 000 random numbers per country during development (not a dependency).
  - vies.py – client for the official EC VIES REST API (POST /check-vat-number, GET /check-status; verified live 2026-12-16): valid / invalid, name, address, request date, consultation number (with requester VAT ID); error states (MS_UNAVAILABLE, MS_MAX_CONCURRENT_REQ, GLOBAL_MAX_CONCURRENT_REQ, INVALID_INPUT, INVALID_REQUESTER_INFO, HTTP 429 / 5xx, timeouts, network); throttling, retry with exponential back-off, TTL cache of definitive answers, injectable transport, offline fallback; never raises.
  - Sources: paste, upload, Intrastat extract, VAT register of the sync sample; colour-coded results; Excel with Results / Evidence / About sheets.
- **CN8 check** page (dashboard → *Open CN8 check*, EN / PL) and package vat_mapper/cn: lookup by code or words, bulk check (paste, upload with code / quantity / date columns, Intrastat extract), Excel export. Statuses VALID / EXPIRED (with successors) / NOT_YET_VALID (with predecessors) / NOT_IN_CN (with same-HS6 codes) / FORMAT / YEAR_NOT_BUNDLED, supplementary-unit check, deletion in next year's CN.
- **data/cn**: full CN 2026 (9 791 codes, EN + PL official texts, supplementary units – Eurostat SKOS), CN 2027 (9 809 codes – Finnish Customs), correlation tables 2025→2026 and 2026→2027, supplementary-unit legend; tools/build_cn_data.py and data/cn/SOURCES.md (URLs, download date 2026-12-16).
- **Intrastat checks**: VAT_ID_CHECKSUM, VAT_ID_VIES_INVALID, VAT_ID_VIES_UNAVAILABLE (optional live VIES check on the Intrastat page, run_intrastat(..., vies=...)), CN8_NOT_IN_CN, CN8_EXPIRED, CN8_NOT_YET_VALID, CN8_CHANGES_NEXT_YEAR, with Polish titles and fixes. The supplementary-unit checks (also SUPP_UNIT_WRONG_UOM) use the CN unit of the code.
- Tests: tests/test_vatid.py, tests/test_cn.py, tests/test_app_v310.py (VIES network always mocked), tests/test_vies_live.py (optional live smoke test, VIES_LIVE=1).

### Changed
- CN8_NOT_IN_SAMPLE is now emitted only when the reference year's CN is not bundled (title adjusted); the 22-code sample is no longer used by the checks.
- Example data (Intrastat lines, ESL, sync VAT register, assessment sample) use fictitious VAT IDs with correct check digits (last digit changed); tests updated accordingly.
- Version 3.10.0. Tests 853 → 999 (998 run by default + 1 optional live VIES test).

## 3.9.0 – Intrastat assessment: company-code comparison, gap list, effort estimate and remediation plan (2026-12-15)

### Added
- **Assessment page** (dashboard → *Open assessment*, EN / PL) and package vat_mapper/assess (schema, sample, engine, texts, report).
- **Sample data**: one client, reference company code NL01 (Intrastat works) and problematic German company code DE01, Oct–Dec 2026 – OTC billing / delivery items (billing types F2, ZF2, F8, RE, G2; item categories TAN, ZTAN, NLN, REN, TAD), STP goods movements (101, 161; PO item categories standard / stock transport), Intrastat lines, material master per plant (CN8, net mass, supplementary unit, country of origin), partners with country and VAT ID, Incoterms, nature of transaction, mode of transport, region. Upload of the same five extracts with column mapping.
- **Comparison**: KPIs per company code (relevant lines and value, value coverage, OTC / STP coverage, complete Intrastat lines), coverage by plant / billing or movement type / item category / tax code / shipping point / partner country with findings, nature-of-transaction defaults, completeness of master data, document fields and Intrastat lines.
- **Gap list** with exactly one category per gap (Master data / Transactional data / Relevant fields / Customizing / Authorization): customizing gaps inferred from data (plant, billing / movement type, item category never reaching Intrastat, nature-of-transaction default), master data (CN8, net mass, supplementary unit, country of origin, partner VAT ID), transactional data (domestic tax code on cross-border goods, mode of transport, Incoterms, documents not selected), relevant fields (region, partner VAT ID, nature of transaction, mode of transport not transferred), authorization (whole-flow hypothesis and a generic checklist to verify). Evidence, documents, value, root cause, recommendation, side, priority, owner role.
- **Effort estimate**: base effort per gap type × volume factor, rounded up to 0.5 day, editable; effort by category and phase; **remediation plan** Assessment → Fixes (parallel streams) → SIT → UAT → first legally compliant Intrastat declaration, timeline chart, editable assumptions.
- **Exports**: *Assessment report* Excel (11 sheets incl. authorization checklist and assumptions & disclaimer), one-page summary as HTML and Markdown.
- **Link to the VAT ↔ Intrastat sync**: the diagnosis of a company code (data loaded on the sync page or its sample) can be added to the gap list.
- Sample result DE01: value coverage 65.1 % (NL01 100 %), 16 gaps (customizing 5, master data 5, transactional data 3, relevant fields 2, authorization 1), 32 person-days, about 6 weeks with default assumptions.
- tests/test_assess.py (20 tests): schema, comparison, gap categorisation, sample gaps, unexplained lines and whole-flow hypothesis, sync link, effort rule, plan order, Excel / HTML / Markdown exports, EN / PL texts, rendered page with language switch.

### Changed
- Version 3.9.0 (footer, sync Excel *About* sheet now uses the package version). Tests 833 → 853.

### Limitations
- Works on extracted data only; customizing and authorization findings are hypotheses to verify in the system. National Intrastat specifics are simplified (demo lists of CN8 codes needing a supplementary unit and of countries asking for a region).

## 3.8.1 – i18n audit: no Polish under English (2026-12-15)

Owner report: with English selected, explanations and descriptions sometimes appeared in Polish.

### Fixed – places that leaked the wrong language (and why)
- Tax-code mapper MOCK justifications (e.g. "[MOCK] Sprzedaż/zakup krajowy: … Proponuję kod AT-S20."): hard-coded Polish f-strings in llm.py plus Polish catalog descriptions / rate reasons. Now bilingual.
- Real LLM (OpenAI) prompt always asked for an explanation "in Polish"; it now uses the UI language. A justification generated in the other language is flagged with a caption (re-run to regenerate).
- Mapper review flags and statuses (rules.py, validate.py, "do weryfikacji ręcznej", PL exempt message) were Polish-only; now translated at render time.
- Mapper Excel report: catalog description taken from description_pl, Polish status in Summary/Disclaimer, untranslated flags/justification, and the workbook was built once in the run language. Now built per language on download (Lines, Summary, Disclaimer).
- Rule notes, sync evidence, engine hints, auto-mapping reasons and field-check statuses were English-only in Polish mode; now localized.
- Hard-coded English in Polish mode: Lines metric, inspect labels, rates source, catalog columns, field-note captions, regression inspect labels, error message, ERP mapping table descriptions.
- Resolution log: the deadline was stored as text in the build language (CSV imported from the other language kept it) and did not follow a changed decision; switching language rebuilt the log and lost edits. Deadline is now derived from codes, the log is localized at render/export time (CSV, Excel) and edits survive a language switch.
- Language switch: the language radio label lagged one run; preset/scope selectboxes matched the translated label and could reset. Fixed (on_change, language-captured labels, sticky selection).

### Added
- vat_mapper/i18n.py – bilingual template catalog (tr, tr_reasons, tr_list) used at render time; Polish source strings kept for data compatibility.
- tests/test_i18n.py (15 tests): scan of all English outputs for Polish characters/words (diagnosis for every rule, dictionaries, mapper for all 27 countries, Excel sheets, resolution log CSV, AppTest pages), Polish-mode checks, and switching language after computing.

### Known limitations
- Country-module texts (check-before-use notes, local review rules), regression scenario titles, Intrastat findings and ERP field technical notes remain English in Polish mode (established terminology).
- Tests: 818 → 833.

## 3.8.0 – VAT ↔ Intrastat sync: automatic diagnosis of every difference and a resolution log (2026-12-15)
- **Automatic root-cause diagnosis** (vat_mapper/sync/diagnose.py): every item left *to check* or *unexplained* gets a diagnosis built from the data – diagnosis code, plain-language reason (EN / PL), evidence (document numbers and the compared fields), proposed decision (*Correct – no correction needed*, *VAT correction*, *Intrastat correction*, *Master-data fix*, *Needs manual investigation*), numbered action steps, responsible role (tax / logistics / master data / AP-AR), a deadline **hint** (general, "check the national rules") and a confidence level (high / medium / low). *Needs manual investigation* only when no rule fits – then with a checklist.
- **Rules**: *Missing in VAT* – the billing document / reference / PO is looked up in the **full VAT register** (all tax codes, all periods, all company codes): domestic / out-of-scope code (e.g. A1 → should be E1, JPK_V7 correction of that month), service code, unmapped code, other company code; not found → billing document not released to accounting (VBFA evidence) or vendor invoice not posted. *Missing in Intrastat* – plant never in the Intrastat report (plant not Intrastat-relevant), billing type never in the report (customizing), no report for the company × flow (threshold?), delivery in VBFA but not reported. *Value difference* – decomposed into statistical-value adjustment (freight / insurance, Incoterms; reclassified as correct when it explains the whole difference), FX rate (VAT vs Intrastat rate), quantity × price and missing billing items (gap in POSNR); otherwise the components with the largest driver. *Flow difference* – tax code against the document type (sales invoice with an acquisition code), return not flagged, wrong flow on the Intrastat line. Plus country difference (VAT ID country vs ship-to), period difference (billing vs posting date), repair (nature of transaction), master data (CN8 / net mass), own-goods transfer, unmapped tax code, and suggested pairs (same transaction without a document key, or in another month).
- **Resolution log** (vat_mapper/sync/resolution.py, new dashboard tab): all open items with the diagnosis prefilled; accept or change the decision, add a comment, set the status *Open / Resolved / Carried forward*; download / upload as CSV so it persists between months – unresolved items of the previous log come back as carried forward, decisions and comments are kept for the same items (stable item keys). KPIs: unexplained *diagnosed with action* vs *no diagnosis*, resolved vs open amount, carried forward and the goal metric **"Unexplained without action: 0 EUR"**.
- **Dashboard**: new KPI row (diagnosed with action, no diagnosis, diagnosed as correct, unexplained without action) and the tabs *Diagnosis & actions* (table with the decision colour, details per item) and *Resolution log*; the document drill-down shows the diagnosis. **Simulation step 5** shows the diagnosis: bridge VAT → Intrastat with the diagnosed reasons, amount by decision, the action table and "every item has a decision".
- **Excel**: new sheets *Diagnosis & actions* and *Resolution log* (open / carried / resolved items, decision, owner, deadline hint, comment) with the colour coding (class, decision, status); KPIs sheet with the diagnosis and log figures.
- **Schema / sample**: optional fields plant (WERKS), currency, exchange rate (KURSF / KURRF), quantity (MENGE / FKIMG), invoice value (NETWR) and Incoterms (INCO1); tax code **A1** (domestic, excluded) in the default map. Invoice-based sample: 72 VAT lines (71 documents), 105 Intrastat lines, 48 links – the December "missing in VAT" invoice is now in the register with the domestic code A1, the dropped invoice item leaves a gap in the item numbering, the "billing type not relevant" invoice is ZF2, and new October / November scenarios: quantity, price, FX and flow differences, plant PL30 not Intrastat-relevant, billing document not released to accounting. **December numbers unchanged** (VAT 1,186,622 → Intrastat 1,179,447 EUR, 11,600 to check, 9,900 unexplained) – now **100 % diagnosed**: 9,900 VAT correction (domestic code A1 instead of E1), 4,800 VAT correction (period), 6,800 Intrastat correction (repair without nature of transaction), master-data fix for the CN8 line. Quarter: 73,654 EUR unexplained and 73,520 to check, all diagnosed (89,850 EUR diagnosed as correct). Goods-movement sample unchanged.
- **Tests 770 → 818.**

## 3.7.1 – VAT ↔ Intrastat sync: invoice-based Intrastat source as SAP standard (2026-12-15)
- **New setting "Intrastat source"** (EN / PL) next to the data source: **Invoice-based (SAP standard – billing documents)** – default – or **Goods-movement based** (the 3.7.0 behaviour). In code: `reconcile(..., source="invoice" | "goods")`, invalid values raise `ValueError`.
- **Invoice-based sample** (default files in `data/sync/`; goods-movement files kept with the suffix `_goods`): Intrastat lines derived from billing documents VBRK / VBRP (VBELN_VF, POSNR_VF, FKART, FKDAT on every dispatch line, MIRO EBELN / XBLNR for arrivals), same period as VAT. 66 VAT lines (64 documents), 100 Intrastat lines, 42 links. Scenarios: services, triangulation, value-only credit / debit memos (G2 / L2), returns credit memo RE with arrival, pro-forma F8 for repair, call-off stock and own-goods transfer (with internal VAT document), below threshold, value difference (statistical value incl. freight), country difference, missing invoice line, master-data error, missing in Intrastat / in VAT, period difference (billing 31 Dec, posted 4 Jan), manual line with suggested match.
- **Engine**: billing document ↔ VAT document is the main link (XBLNR also checked against the billing document); new categories **Period difference** (invoice mode, to check) and **Master data** (CN8 / net mass on a matching invoice, to check; only when the file has CN8 / mass); *Timing* and *Not invoiced yet* only in goods mode; new KPI `master_data`; suggested matches name the Intrastat line when it has no document number.
- **Dashboard / simulation / Excel**: texts follow the mode (step 1 says the Intrastat report is extracted from invoiced billing documents), master-data note under the KPIs, About sheet states the source. Schema: new Intrastat fields `billing_type` (FKART) and `billing_item` (POSNR_VF); FKDAT recognised as the Intrastat date.
- Default numbers (Oct–Dec): 86.0 % of intra-EU goods lines linked (99.2 % of value), December: VAT 1,186,622 → Intrastat 1,179,447 EUR, 9,900 EUR unexplained. Docs updated ([docs/VAT_INTRASTAT_SYNC.md](docs/VAT_INTRASTAT_SYNC.md)). **Tests 752 → 770** (both modes).

## 3.7.0 – VAT register ↔ Intrastat sync: dashboard and step-by-step simulation (2026-12-15)
- **New page: VAT ↔ Intrastat sync** (dashboard card and a button on the Intrastat page, EN primary / full PL). Intrastat is built from deliveries and goods movements, the VAT return from invoices – the page reconciles the **VAT register (WDT / WNT)** with the **Intrastat report** by country × month × flow and explains every difference.
- **SAP-like sample data** (`vat_mapper/sync/sample.py`, `data/sync/`, `tools/build_sync_sample.py`): VAT register extract (BKPF / BSEG / BSET: BUKRS, BELNR, GJAHR, XBLNR, VBELN, EBELN, FKART, MWSKZ, LAND1, STCEG, HWBAS), Intrastat report from deliveries / goods movements (LIKP / LIPS / MKPF / MSEG: VBELN_VL, POSNR_VL, MBLNR, BWART, WADAT_IST, STAWN, NTGEW, STAT_VALUE, FLOW, EXART, VBELN_VF) and document flow (VBFA). PL01 + CZ01, 7 countries, Oct–Dec 2026 plus Sep / Jan documents; 70 VAT lines, 110 Intrastat lines, 31 scenarios (timing both ways, services, triangulation, credit / debit memos, return, repair, call-off stock, own-goods transfer with and without VAT document, not invoiced yet, below threshold, value and country differences, 1:2 and 2:1 document relations, missing on either side, suggested match).
- **Reconciliation engine** (`vat_mapper/sync/engine.py`): cascade billing document on the Intrastat line → VBFA document flow → purchase order → XBLNR, match groups (connected components), 17 categories in three classes (*explained*, *to check*, *unexplained*), bridge rows that explain every country × month × flow cell exactly, hints (delivery from VBFA, referenced billing document) and suggested matches (same country / flow, value within 1 %, dates within 10 days). Configurable period, tolerance, exempt company × flow and tax-code map; works without the document-flow file. 52,500 + 82,500 lines in about 5 s locally.
- **Dashboard**: KPIs (documents and lines analysed, matched %, VAT vs Intrastat value, difference to check, unexplained difference), bar charts by country and month, waterfall VAT → Intrastat through the causes, causes chart, country × month heatmap, tables only-in-VAT / only-in-Intrastat / timing / match groups and a **document drill-down** with the document flow as a graph (invoice → delivery → Intrastat line).
- **Simulation mode**: one month step by step – SAP extracts → document matching (Sankey + cascade + example flow) → differences → explanation (waterfall) → result.
- **Uploads** of own VAT register, Intrastat report and document flow (CSV / Excel) with column mapping (SAP, Oracle, English and Polish names recognised) and Excel templates (description row, EN / PL). **Excel export** with 13 sheets (description row above the column names, selected language).
- Docs: [docs/VAT_INTRASTAT_SYNC.md](docs/VAT_INTRASTAT_SYNC.md) with a worked example. New translation keys `sy_*` (EN = PL key sets, tested). **Tests 694 → 752.**

## 3.6.1 – Intrastat: per-line decision, document keys, completeness and net-mass reconciliation (2026-12-15)
- **Per-line Intrastat decision** (`vat_mapper/intrastat/decision.py`): *Intrastat required – Arrival (purchase / stock transfer / return …)*, *Intrastat required – Dispatch (sale / stock transfer / return …)*, *Below threshold – no declaration required (still check national rules)*, *Not applicable* or *Check manually*, each with a reason: services / no goods, domestic movement, partner outside the EU (customs instead), no physical movement (triangulation middle party), goods for / after repair, arrivals not collected (EE, FI), threshold not reached or reached only in a later month, selection by notification, flow conflict. Combined with the threshold result per country and flow (thresholds now count only intra-EU goods lines).
- **Flow derivation**: `flow` is optional when it can be derived from the document / transaction type (SAP FKART / BWART: F2, RE, 101, 641/643, 122 …; Oracle DOCUMENT_SOURCE_TYPE / MOVEMENT_TYPE A, D, AA, DA; EN/PL/DE text), the process or ship-from / ship-to. New finding **FLOW_DOC_TYPE_MISMATCH** when the file's flow contradicts the document type; **SERVICE_LINE** for service items.
- **Multiple document keys kept side by side** (SAP: billing document VBRK/VBRP-VBELN + POSNR, accounting document BKPF-BELNR + BUKRS + GJAHR, external / legal invoice number XBLNR / ODN, delivery LIKP/LIPS-VBELN + POSNR, material document MKPF-MBLNR, MIRO RBKP-BELNR; Oracle CUSTOMER_TRX_ID / TRX_NUMBER, INVOICE_ID / INVOICE_NUM, GL/XLA voucher, shipment and movement references). Findings **DOCKEY_LINK_MISSING** and **DOCKEY_AMBIGUOUS**.
- **Invoice completeness** (`vat_mapper/intrastat/completeness.py`): optional upload of the reported Intrastat lines (template with description row), cascade matching billing document + item → accounting document + CN8 → invoice number + CN8 → delivery + item / CN8 → material document + CN8 → document + CN8, matched key shown per line. Findings **CMP_NOT_REPORTED**, **CMP_NO_SOURCE**, **CMP_NOT_REQUIRED_REPORTED**, **CMP_CN8_DIFF**, **CMP_WRONG_CN8_AGGREGATION**, **CMP_VALUE_DIFF / CMP_MASS_DIFF / CMP_SUPP_DIFF** (invoice × CN8). Status per invoice (Complete / Partially reported / Not reported / Over-reported / no source) and coverage % of required value by country and flow.
- **Net mass and units of measure** (`vat_mapper/intrastat/mass.py`): expected net kg = quantity → base unit (MARM UMREZ/UMREN, MTL_UOM_CONVERSIONS) × net weight per unit (MARA-NTGEW, UNIT_WEIGHT) → kg (GEWEI / WEIGHT_UOM_CODE: G, KG, LB, TO …), configurable tolerance. Findings **MASS_GROSS_USED**, **MASS_WEIGHT_UNIT**, **MASS_UOM_CONVERSION**, **MASS_QTY_AS_KG**, **MASS_NET_WEIGHT_MISSING**, **MASS_ROUNDING**, **MASS_DIFF**, **MASS_KG_PER_UNIT_OUTLIER**, **SUPP_UNIT_WRONG_UOM**; over / under-reported kg per country and flow.
- **Invoice net-kg reconciliation**: per invoice, kg on the invoice lines (and delivery net weight LIKP-NTGEW / shipment net weight) vs kg reported, drill-down invoice → CN8 → line with the attributed cause (missing line, gross vs net, wrong weight unit, missing UoM conversion, rounding), tolerance in kg and %, status Match / Difference.
- **UI** (EN primary, full PL): new tabs *Decision per line* (with summary per country / flow / decision), *Net mass (kg)*, *Completeness*, *Invoice kg reconciliation*; decision column in the findings table; tolerances; new KPIs. **Excel**: sheets Line_decisions, Decision_summary, Net_mass, Net_mass_summary, Completeness_invoices, Completeness_lines, Coverage, Invoice_kg_recon (description row above the technical names), in the selected language. Input template with all new fields.
- **Sample data**: 58 lines incl. a matching two-CN8 invoice (9000150, invoice no. DE-2026-004711 ≠ document no.) and a five-CN8 invoice (9000140) with BOX, gram, pound, gross-weight and missing-line cases; `sample_reported_lines.csv` with deliberate gaps.
- All new texts in EN and PL under unique translation keys (`isd_*`, module texts under `isx_ / ism_ / isc_ / isk_`); a test guards against duplicate keys. **Tests 616 → 694.** 50,000 lines: about 10 s (30 s with a 35,000-line reported file) locally.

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
