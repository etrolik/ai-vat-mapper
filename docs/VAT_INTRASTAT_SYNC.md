# VAT register ↔ Intrastat sync (v3.8.0)

> Portfolio demo – not legal or tax advice. Example data only.

## Why this control

In **SAP standard** the Intrastat report is built from **invoiced billing documents** (VBRK / VBRP; arrivals from
MIRO vendor invoices). Only documents that have been invoiced go into the report, which is exactly why a company can
reconcile Intrastat with VAT in a given month: the VAT return – intra-EU supplies (WDT) and acquisitions (WNT) in the
Polish JPK, or the equivalent boxes in other Member States – comes from the VAT register (BKPF / BSEG / BSET) of the
**same invoices in the same period**. The control is therefore:

**VAT register (intra-EU goods) vs Intrastat declaration on the same invoices, by country × month × flow – with every
difference explained.**

The two sides still differ when nothing is wrong: services and triangulation are only in VAT, value-only credit /
debit memos have no Intrastat line, a return is an arrival in Intrastat but a credit memo in VAT, pro-forma invoices
(goods for repair, transfer to call-off stock, own-goods transfer) create Intrastat lines without a sale, a small
entity can be below the threshold. The page separates these explained causes from the items that need a look and the
real errors (value and country differences, master data, missing lines).

### Intrastat source – two modes

| Setting | When | What changes |
|---|---|---|
| **Invoice-based (SAP standard – billing documents)** – default | Intrastat report from VBRK / VBRP (and MIRO for arrivals), billing document on every line | Same period as VAT; matching billing document ↔ VAT document (plus XBLNR, purchase order). A different month on the two sides is a **period difference** (same invoice, posting period ≠ billing date). No timing / not-invoiced categories. |
| **Goods-movement based** | Company reports from deliveries / goods movements (LIKP / LIPS, MKPF / MSEG) | Goods-issue date vs posting date: **timing differences**, **not invoiced yet**, **own-goods transfer without invoice** are expected (v3.7.0 behaviour). |

The setting is on the page next to the data source; in code: `reconcile(..., source="invoice" | "goods")`.

## Inputs

| File | SAP-like source | Key columns (sample) | Required |
|---|---|---|---|
| VAT register extract | BKPF / BSEG / BSET | BUKRS, BELNR, GJAHR, BUZEI, BLART, BUDAT, XBLNR, VBELN, EBELN, FKART, MWSKZ, LAND1, STCEG, HWBAS | yes |
| Intrastat report – invoice-based (default) | VBRK / VBRP (MIRO for arrivals) | BUKRS, VBELN_VF, POSNR_VF, FKART, FKDAT, VBELN_VL, BWART, MATNR, STAWN, NTGEW, STAT_VALUE, FLOW, LAND1, EXART, EBELN, XBLNR | yes |
| Intrastat report – goods-movement based | LIKP / LIPS / MKPF / MSEG | BUKRS, VBELN_VL, POSNR_VL, MBLNR, BWART, WADAT_IST, MATNR, STAWN, NTGEW, STAT_VALUE, FLOW, LAND1, EXART, VBELN_VF, EBELN, XBLNR | yes |
| Document flow | VBFA (EKBE-like) | VBELV, VBTYP_V, VBELN, VBTYP_N | optional |

Other column names are recognised (SAP, Oracle, generic English and Polish) and every field can be mapped by hand in
the app. Templates (Excel, description row above the column names, EN / PL) are on the page. The **tax-code map**
says which codes are intra-EU goods (WDT / WNT), call-off stock, services, triangulation or out of scope; the sample
uses E1 (WDT), E2 (WDT from call-off stock), S1 (services supplied), T1 (triangulation, intermediary),
V1 (WNT) and V2 (services received). A `vat_kind` column, when present, overrides the map.

## How it works (`vat_mapper/sync/engine.py`)

1. **Link the documents – cascade of keys, most precise first.** Each intra-EU goods line of the VAT register keeps
   the first level that finds a link:
   1. billing document on the Intrastat line (`VBELN_VF` = VBRK-VBELN) – in invoice-based mode this links almost
      every line,
   2. document flow billing ↔ delivery (VBFA: `VBELN` billing ↔ `VBELV` delivery or return delivery),
   3. purchase order (`EBELN`, for arrivals from MIRO / goods receipts),
   4. external reference (`XBLNR` against the Intrastat reference, billing document, delivery or material document –
      e.g. an internal VAT document that carries the pro-forma number of an own-goods transfer).
2. **Match groups.** Linked documents form connected components, so all lines of one invoice (or one invoice with two
   deliveries) are compared as a whole.
3. **Classify.** Linked groups: *Matched*, *Rounding* (inside the tolerance, default 5 EUR or 0.5 %), *Value
   difference* (e.g. statistical value incl. freight, or a missing line of the invoice), *Country difference*, *Flow
   difference*, *Return*, *Master data* (CN8 not 8 digits or net mass 0 on a line of an otherwise matching invoice –
   checked only when the file has CN8 / mass at all), and – when the months differ – *Period difference*
   (invoice mode) or *Timing difference* (goods mode). Unlinked VAT lines: *Services*, *Triangulation*, *Price
   correction* (value-only credit / debit memo), *Call-off stock*, *Below threshold* (company × flow marked as exempt),
   otherwise *Missing in Intrastat*. Unlinked Intrastat lines: *Goods for repair* (pro-forma, e.g. movement type Y41),
   *Return*, *Call-off stock* (pro-forma for 631), *Own-goods transfer* (641 / 643), *Not invoiced yet* (**goods mode
   only**), otherwise *Missing in VAT* (with the billing document as a hint). Unlinked pairs with the same country and
   flow, value within 1 % and dates within 10 days are shown as a **suggested match** – they stay unexplained until
   someone confirms them.
4. **Bridge.** Every in-period difference *Intrastat − VAT* is split into bridge rows by category. Each category is
   **explained**, **to check** or **unexplained**, and in every country × month × flow cell
   `explained + to check + unexplained = Intrastat − VAT` exactly (tested). For a linked group with a value difference,
   the value part goes to the month of the main invoice and the rest is the period / timing difference.

## Sample data (`data/sync/`, `tools/build_sync_sample.py`)

Company **PL01** (Poland) and a small Czech entity **CZ01** (below the arrivals threshold), partner countries DE, FR,
CZ, NL, IT, SK, AT, analysis period **October – December 2026**. Each row is labelled in a `SCENARIO` column (ignored
by the engine).

**Invoice-based (default)** – `sample_vat_register.csv`, `sample_intrastat_report.csv`, `sample_doc_flow.csv`:
72 VAT lines (71 documents), 105 Intrastat lines, 48 document-flow links. Every dispatch line carries its billing
document (VBELN_VF, POSNR_VF, FKART, FKDAT = billing date); arrivals carry the purchase order and / or XBLNR of the
MIRO invoice.

| Scenario | Result |
|---|---|
| Routine sales (F2) and purchases (MIRO: EBELN + XBLNR, NL by XBLNR only) | Matched |
| Rounding 0.40 EUR; one invoice covering two deliveries; goods line of a mixed goods + service invoice | Rounding / Matched |
| Services supplied (S1, three invoices), service line on a mixed invoice, services received (V2), repair service invoice | Services |
| Triangulation, PL01 as intermediary (T1) | Triangulation |
| Credit memo G2 and debit memo L2 – value only, not in the Intrastat report | Price correction |
| Returns credit memo RE with Intrastat arrival (nature 21, BWART 651) | Return |
| Pro-forma F8 – goods sent for repair (Y41) | Goods for repair (to check) |
| Pro-forma F8 – transfer to call-off stock (631) and the later call-off invoice (E2) | Call-off stock |
| Pro-forma F8 – own-goods transfer to SK + internal VAT document (BLART SA, XBLNR = pro-forma) | Matched |
| CZ01 acquisitions (V1) | Below threshold |
| Statistical value incl. freight 44,250 vs invoice 41,000 (NETWR 41,000, Incoterms EXW) | Value difference → diagnosed *statistical value*, correct |
| Customer VAT ID DE, goods shipped to AT | Country difference (to check) |
| Item 000020 of three left out of the report (material without CN8) | Value difference → *billing item missing*, master-data fix |
| CN8 empty and net mass 0 on a line of a matching invoice | Master data (to check) |
| Billing type ZF2 not Intrastat-relevant in customizing | Missing in Intrastat → *billing type*, Intrastat correction |
| Billing document posted with the domestic tax code A1 (the VAT line is in the register, excluded) | Missing in VAT → *domestic code*, VAT correction |
| Quantity: 10 billed, Intrastat line edited to 8 (Oct) | Value difference → *quantity*, Intrastat correction |
| Price: 4 % discount condition not in the Intrastat value (Nov) | Value difference → *price*, Intrastat correction |
| USD invoice, VAT rate 0.9210 vs Intrastat rate 0.9265 (Nov) | Value difference → *FX rate*, Intrastat correction |
| Sales invoice F2 posted with the acquisition code V1 (Oct) | Flow difference → *tax code*, VAT correction |
| Plant PL30 (new warehouse) not Intrastat-relevant (Nov) | Missing in Intrastat → *plant*, master-data fix |
| Billing document in the report, never released to accounting (Nov) | Missing in VAT → *not posted*, VAT correction |
| Billing date 31 Dec, posted to accounting 4 Jan | Period difference (to check) |
| Manual Intrastat line without document reference | Missing on both sides, suggested match |

**Goods-movement based** – the same files with the suffix `_goods`: 70 VAT lines (68 documents), 110 Intrastat lines
(LIKP / LIPS / MKPF / MSEG), 47 document-flow links, 31 scenarios incl. timing both ways (September / January
documents), goods issued but not invoiced yet, own-goods transfer without VAT document and 1:2 / 2:1 delivery ↔
invoice relations.

## Worked example – December 2026, invoice-based sample (default)

KPIs (December): 24 VAT documents (25 lines, incl. the domestic A1 line), 34 Intrastat lines, 85.0 % of the intra-EU goods lines linked (98.9 % of
the value), 94.1 % of the Intrastat lines linked to VAT.

| Step | EUR | Class |
|---|---:|---|
| **VAT register (intra-EU, December)** | **1,186,622** | |
| Services – not in Intrastat (3 lines) | −10,850 | explained |
| Triangulation – PL01 intermediary | −9,650 | explained |
| Price correction – credit memo G2, value only | +2,400 | explained |
| Goods for repair – pro-forma F8, Intrastat only | +6,800 | to check |
| Below threshold – CZ01 acquisition | −1,575 | explained |
| Call-off invoice – goods were reported at the transfer (pro-forma, November) | −9,000 | explained |
| Period difference – billing date 31 Dec, posted 4 Jan (FV/2026/12/163) | +4,800 | to check |
| Missing in VAT – billing document 90010153 posted with a domestic tax code | +9,900 | unexplained |
| **Intrastat (December)** | **1,179,447** | |

Of the −7,175 EUR gap, 28,675 EUR (net) is explained; 11,600 EUR is to check (repair, period difference) and
**9,900 EUR is unexplained** (one Intrastat line without an intra-EU invoice). There are no timing differences: both
sides come from the same invoices.

**Diagnosis of December (v3.8.0)** – every item has a decision, unexplained without action: 0 EUR:

| Item | EUR | Diagnosis | Decision | Owner | Confidence |
|---|---:|---|---|---|---|
| Intrastat line of billing document 90010153 | 9,900 | invoice FV/2026/12/165 is in the VAT register with tax code A1 (domestic) – should be E1 | VAT correction (tax code, JPK_V7 of 2026-12, EC Sales List) | Tax | high |
| Pro-forma F8 90010143, movement type Y41 | 6,800 | repair without nature-of-transaction code; repair service invoiced separately (950 EUR) | Intrastat correction (check the national repair rule) | Logistics | medium |
| FV/2026/12/163 | 4,800 | billed 31 Dec, posted 4 Jan – VAT probably belongs to December | VAT correction (hint: check the tax point) | Tax | medium |
| FV/2026/12/161 – one Intrastat line with CN8 / net mass empty | 0 | material FLT-6600 without CN8 / net mass | Master-data fix | Master data | high |

So 9,900 of 9,900 EUR unexplained and 11,600 of 11,600 EUR to check are diagnosed: 14,700 EUR VAT correction,
6,800 EUR Intrastat correction, one master-data fix.

Whole quarter (Oct–Dec): 70 documents, 71 VAT lines, 105 Intrastat lines, 85.5 % linked (99.1 % of the value);
explained −54,315 EUR net, to check 73,520 EUR absolute (country difference 61,920 absolute – diagnosed as correct,
VAT ID DE / ship-to AT; repair; period difference), unexplained 73,654 EUR absolute (value differences 9,064, flow
difference 11,600, missing in Intrastat 26,400, missing in VAT 26,590) – **all 16 items diagnosed**: 89,850 EUR correct
(statistical value, pair without key, ship-to country), 30,650 VAT correction, 17,078 Intrastat correction, 9,596
master-data fix.

Drill-down for the value difference (October): *Invoice FV/2026/10/158 (41,000 EUR) → billing document on the
Intrastat lines → two lines, statistical value 44,250 EUR, invoice value (NETWR) 41,000, Incoterms EXW* – diagnosis:
3,250 EUR freight / insurance up to the border, *Correct – no correction needed* (high), counted as explained after the
diagnosis.

**Goods-movement mode, same month** (sample `_goods`): VAT 1,455,177 → Intrastat 1,348,119 EUR; 123,758 EUR (net)
explained, mostly timing (−124,468 EUR net, e.g. invoice posted 30 Dec with goods issue 4 Jan) and goods issued but
not invoiced yet (+30,960); 6,800 to check, 9,900 unexplained.

## Automatic diagnosis and resolution log (v3.8.0)

vat_mapper/sync/diagnose.py runs after the reconciliation. One item = one bridge source (match group, unlinked VAT
line or unlinked Intrastat line) that is *to check* or *unexplained*; master-data groups with zero difference are
included. Each item gets diagnosis, reason (EN / PL), evidence, decision, steps, owner, deadline hint and confidence.
The engine categories are not changed (the bridge stays exact); *Correct* items count as explained in the diagnosed
view (final_class) and in the diagnosed bridge.

| Category | Rule (data used) | Decision |
|---|---|---|
| Missing in VAT | billing document / XBLNR / delivery / PO looked up in the full VAT register: domestic or excluded code (MV_DOMESTIC_CODE), service code, unmapped code, other company code | VAT correction / master-data fix (tax-code map) |
| | not in the register, billing document in VBFA → not released to accounting (MV_NOT_POSTED); arrival with PO → vendor invoice not posted | VAT correction (AP / AR) |
| | suggested pair (same country, flow, value ±1 %) – same month: key missing; other month: period mismatch | Correct / VAT or Intrastat correction |
| Missing in Intrastat | plant never in the report (WERKS); billing type never in the report (FKART); company × flow without report; delivery in VBFA not reported; suggested pair | Master-data fix / Intrastat correction |
| Value difference | statistical value − invoice value (NETWR, INCO1) explains all → *Correct*; FX (KURSF vs KURRF); quantity × price (MENGE vs FKIMG); gap in POSNR / Intrastat lines cover less than the invoice; otherwise components + largest driver | Correct / Intrastat correction / master-data fix |
| Flow difference | tax code vs document type (RV / FKART F2 with an acquisition code, RE with a supply code); credit / return; Intrastat flow vs document type | VAT correction / Intrastat correction |
| Country difference | VAT ID country = VAT country, Intrastat = ship-to | Correct (verify CMR) / master-data fix |
| Period difference | billing date vs posting date | VAT correction (hint: tax point) |
| Repair | nature of transaction empty; related service invoice as evidence | Intrastat correction / Correct |
| Master data | CN8 / net mass missing | Master-data fix |
| Own transfer / unmapped code | no internal VAT document / code not in the map | VAT correction / master-data fix |
| anything else | – | Needs manual investigation + checklist |

**Resolution log** (vat_mapper/sync/resolution.py): build(diag, previous) prefills the proposals; to_csv /
from_csv (comma or semicolon) keep the log between months; items of the previous log that are not *Resolved* and not
in the new data reappear as *Carried forward*, items still in the data keep their decision and comment. kpis() gives
resolved / open / carried amounts and **unexplained without action** (no diagnosis and no decision taken) – the goal is
0 EUR. Deadline hints are general (e.g. "correct the VAT return / JPK_V7 of the period the transaction belongs to",
"submit a correcting Intrastat declaration for the reference month") and always say to check the national rules.

## Dashboard and simulation

* **Dashboard**: filters (months, flow, company code); KPIs (documents and lines analysed, matched %, VAT and
  Intrastat value, difference to check, unexplained difference); bar charts VAT vs Intrastat by country and by month;
  waterfall (bridge) from the VAT value to the Intrastat value through the causes; differences by cause (coloured by
  class); heatmap country × month (all or only unexplained); tables *Country × month × flow*, *Only in VAT*, *Only in
  Intrastat*, *Timing differences*, *Match groups*; **document drill-down** with the document flow drawn as a graph
  (invoice → delivery / goods movement → Intrastat lines, edges labelled with the key that linked them).
* **Intrastat source** switch (invoice-based default / goods-movement based) next to the data source; texts, sample
  data and categories follow the mode.
* **Simulation (step by step)** for one month: 1. SAP extracts (raw columns; in invoice mode the Intrastat report is
  extracted from invoiced billing documents), 2. document matching (Sankey VAT lines
  → key → result, cascade counts, example document flow), 3. differences by country, 4. explanation (waterfall and
  causes with the reason), 5. result with the diagnosis (bridge with the diagnosed reasons, amount by decision,
  action table, details per item; "every item has a decision").
* **Diagnosis & actions** and **Resolution log** tabs (first two tabs of the dashboard) and a KPI row: unexplained
  diagnosed with action / no diagnosis, diagnosed as correct, unexplained without action.
* **Excel export**: About, KPIs, Country_month_flow, Causes, Diagnosis & actions, Resolution log, Bridge_VAT_to_Intrastat, Only_in_VAT, Only_in_Intrastat,
  Timing_differences, Match_groups, VAT_register, Intrastat_report, Bridge_rows, Tax_code_map – each with a description
  row above the column names, in the selected language.

## Limits and notes

* One reporting currency (EUR in the sample); no FX conversion in this module – the FX diagnosis only compares the
  optional exchange-rate fields (KURSF / KURRF) and says which rate to check.
* The diagnosis states causes and proposes decisions from the data; legal treatment (tax point, statistical value,
  repair, correction deadlines) must be checked against the national rules – the deadline column is a hint only.
* Value rules (statistical value, invoice value, value corrections) and the treatment of repair and returns differ by
  Member State; the categories say *explained* / *to check*, not *correct*.
* Billing-type and movement-type conventions (F8 pro-forma, G2 / L2 value-only memos, RE returns; 641 / 643 own
  transfer, 631 call-off stock, 651 return, Y41 repair) are configurable
  constants in `engine.py` – adapt them to your customising.
* Performance (local): 52,500 VAT lines + 82,500 Intrastat lines reconcile in about 4–5 s; above 20,000 lines the Excel
  export is built on request.
