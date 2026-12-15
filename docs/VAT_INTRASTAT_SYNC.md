# VAT register ↔ Intrastat sync (v3.7.1)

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
66 VAT lines (64 documents), 100 Intrastat lines, 42 document-flow links. Every dispatch line carries its billing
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
| Statistical value incl. freight 44,250 vs invoice 41,000 | Value difference (unexplained) |
| Customer VAT ID DE, goods shipped to AT | Country difference (to check) |
| One of three invoice items left out of the report (material without CN8) | Value difference (unexplained) |
| CN8 empty and net mass 0 on a line of a matching invoice | Master data (to check) |
| Billing type not Intrastat-relevant in customizing | Missing in Intrastat (unexplained) |
| Billing document posted with a domestic tax code | Missing in VAT (unexplained, hint) |
| Billing date 31 Dec, posted to accounting 4 Jan | Period difference (to check) |
| Manual Intrastat line without document reference | Missing on both sides, suggested match |

**Goods-movement based** – the same files with the suffix `_goods`: 70 VAT lines (68 documents), 110 Intrastat lines
(LIKP / LIPS / MKPF / MSEG), 47 document-flow links, 31 scenarios incl. timing both ways (September / January
documents), goods issued but not invoiced yet, own-goods transfer without VAT document and 1:2 / 2:1 delivery ↔
invoice relations.

## Worked example – December 2026, invoice-based sample (default)

KPIs (December): 23 VAT documents (24 lines), 34 Intrastat lines, 85.0 % of the intra-EU goods lines linked (98.9 % of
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

Whole quarter (Oct–Dec): 64 documents, 65 VAT lines, 100 Intrastat lines, 86.0 % linked (99.2 % of the value);
explained −54,315 EUR net, to check 73,520 EUR absolute (country difference: 30,960 EUR reported for AT instead of DE, i.e. 61,920 EUR
absolute; repair; period difference), unexplained 58,193 EUR absolute (value differences 15,913, missing in Intrastat 20,040, missing in
VAT 22,240); 1 invoice with a master-data issue.

Drill-down for the value difference (October): *Invoice FV/2026/10/158 (BELNR 0090000145, VBELN 90010148, 41,000 EUR)
→ billing document on the Intrastat lines → two lines, statistical value 44,250 EUR* – 3,250 EUR unexplained, action:
compare price, quantity and delivery terms (statistical value incl. freight?).

**Goods-movement mode, same month** (sample `_goods`): VAT 1,455,177 → Intrastat 1,348,119 EUR; 123,758 EUR (net)
explained, mostly timing (−124,468 EUR net, e.g. invoice posted 30 Dec with goods issue 4 Jan) and goods issued but
not invoiced yet (+30,960); 6,800 to check, 9,900 unexplained.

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
  causes with the reason), 5. result (what is left for the tax team, with the next action).
* **Excel export**: About, KPIs, Country_month_flow, Causes, Bridge_VAT_to_Intrastat, Only_in_VAT, Only_in_Intrastat,
  Timing_differences, Match_groups, VAT_register, Intrastat_report, Bridge_rows, Tax_code_map – each with a description
  row above the column names, in the selected language.

## Limits and notes

* One reporting currency (EUR in the sample); no FX conversion in this module.
* Value rules (statistical value, invoice value, value corrections) and the treatment of repair and returns differ by
  Member State; the categories say *explained* / *to check*, not *correct*.
* Billing-type and movement-type conventions (F8 pro-forma, G2 / L2 value-only memos, RE returns; 641 / 643 own
  transfer, 631 call-off stock, 651 return, Y41 repair) are configurable
  constants in `engine.py` – adapt them to your customising.
* Performance (local): 52,500 VAT lines + 82,500 Intrastat lines reconcile in about 4–5 s; above 20,000 lines the Excel
  export is built on request.
