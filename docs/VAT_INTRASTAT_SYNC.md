# VAT register ↔ Intrastat sync (v3.7.0)

> Portfolio demo – not legal or tax advice. Example data only.

## Why this control

In practice Intrastat is **not** reported from invoices. It is built from separate reports on deliveries and goods
movements (SAP: LIKP / LIPS, MKPF / MSEG; Oracle: shipments / MTL transactions). The VAT return – intra-EU supplies
(WDT) and acquisitions (WNT) in the Polish JPK, or the equivalent boxes in other Member States – comes from the VAT
register (SAP BKPF / BSEG / BSET). The control that matters is therefore:

**VAT register (intra-EU goods) vs Intrastat declaration, by country × month × flow – with every difference explained.**

Two different sources mean two different dates: the **posting date** decides the VAT period, the **goods issue /
receipt date** decides the Intrastat month. Services, triangulation, credit memos, returns, call-off stock and
own-goods transfers make the two sides differ even when nothing is wrong. The page separates these explained causes
from the items that need a look and the real errors.

## Inputs

| File | SAP-like source | Key columns (sample) | Required |
|---|---|---|---|
| VAT register extract | BKPF / BSEG / BSET | BUKRS, BELNR, GJAHR, BUZEI, BLART, BUDAT, XBLNR, VBELN, EBELN, FKART, MWSKZ, LAND1, STCEG, HWBAS | yes |
| Intrastat report | LIKP / LIPS / MKPF / MSEG | BUKRS, VBELN_VL, POSNR_VL, MBLNR, BWART, WADAT_IST, MATNR, STAWN, NTGEW, STAT_VALUE, FLOW, LAND1, EXART, VBELN_VF, EBELN, XBLNR | yes |
| Document flow | VBFA (EKBE-like) | VBELV, VBTYP_V, VBELN, VBTYP_N | optional |

Other column names are recognised (SAP, Oracle, generic English and Polish) and every field can be mapped by hand in
the app. Templates (Excel, description row above the column names, EN / PL) are on the page. The **tax-code map**
says which codes are intra-EU goods (WDT / WNT), call-off stock, services, triangulation or out of scope; the sample
uses E1 (WDT), E2 (WDT from call-off stock), S1 (services supplied), T1 (triangulation, intermediary),
V1 (WNT) and V2 (services received). A `vat_kind` column, when present, overrides the map.

## How it works (`vat_mapper/sync/engine.py`)

1. **Link the documents – cascade of keys, most precise first.** Each intra-EU goods line of the VAT register keeps
   the first level that finds a link:
   1. billing document on the Intrastat line (`VBELN_VF` = VBRK-VBELN),
   2. document flow billing ↔ delivery (VBFA: `VBELN` billing ↔ `VBELV` delivery or return delivery),
   3. purchase order (`EBELN`, EKBE-like for goods receipts and vendor invoices),
   4. external reference (`XBLNR` / `XABLN`, or the delivery / material document number in XBLNR – e.g. an internal VAT
      document for an own-goods transfer).
2. **Match groups.** Linked documents form connected components, so one invoice with two deliveries (1:2) or one
   delivery billed in two invoices (2:1) is compared as a whole.
3. **Classify.** Linked groups: *Matched*, *Rounding* (inside the tolerance, default 5 EUR or 0.5 %), *Timing
   difference* (months differ), *Value difference*, *Country difference*, *Flow difference*, *Return*. Unlinked VAT
   lines: *Services*, *Triangulation*, *Price correction*, *Call-off stock*, *Below threshold* (company × flow marked as
   exempt), otherwise *Missing in Intrastat* (with the delivery from VBFA as a hint). Unlinked Intrastat lines:
   *Goods for repair* (customer-specific movement type, e.g. Y41), *Return*, *Own-goods transfer* (641 / 643),
   *Call-off stock* (631), *Not invoiced yet* (delivery without a billing document in VBFA, or goods moved in the last
   7 days of the period), otherwise *Missing in VAT* (with the referenced billing document as a hint).
   Unlinked pairs with the same country and flow, value within 1 % and dates within 10 days are shown as a
   **suggested match** – they stay unexplained until someone confirms them.
4. **Bridge.** Every in-period difference *Intrastat − VAT* is split into bridge rows by category. Each category is
   **explained**, **to check** or **unexplained**, and in every country × month × flow cell
   `explained + to check + unexplained = Intrastat − VAT` exactly (tested). For a linked group with a value difference,
   the value part goes to the month of the main invoice and the rest is timing.

## Sample data (`data/sync/`, `tools/build_sync_sample.py`)

Company **PL01** (Poland) and a small Czech entity **CZ01** (below the arrivals threshold), partner countries DE, FR,
CZ, NL, IT, SK, AT, analysis period **October – December 2026**, plus documents in September 2026 and January 2027.
70 VAT lines (68 documents), 110 Intrastat lines, 47 document-flow links, 31 scenarios, each row labelled in a
`SCENARIO` column (ignored by the engine):

| Scenario | Result |
|---|---|
| 30 routine sales and 9 purchases, linked by billing document, VBFA, purchase order or XBLNR | Matched |
| Rounding 0.40 EUR | Rounding (explained) |
| Invoice 30 Dec, goods issue 4 Jan; goods issue 29 Sep, invoice 1 Oct; goods issue 29 Dec, invoice 5 Jan; goods issue 28 Nov, invoice 2 Dec; goods receipt Nov, purchase invoice Dec | Timing difference |
| Invoice with two deliveries (Nov + Dec); one delivery billed in two invoices (Oct + Nov) | Timing difference, groups 1:2 and 2:1 |
| Services (S1, V2), a service line on a mixed goods + service invoice, a repair service invoice | Services |
| Triangulation, PL01 as intermediary (T1) | Triangulation |
| Credit memo G2 and debit memo L2 without goods movement | Price correction |
| Returns credit memo (RE) + return delivery reported as arrival, nature 21 | Return |
| Goods sent for repair (movement type Y41) | Goods for repair (to check) |
| Transfer to call-off stock (631) and the later partial call-off invoice (E2) | Call-off stock |
| Own-goods transfer to DE (641) without VAT document | Own-goods transfer (to check) |
| Own-goods transfer to SK with an internal VAT document (BLART SA, XBLNR = delivery) | Matched |
| Goods issued 30 Dec, not invoiced | Not invoiced yet |
| CZ01 acquisitions (V1) | Below threshold |
| Statistical value 44,250 vs invoice 41,000 | Value difference (unexplained) |
| Customer VAT ID DE, goods shipped to AT | Country difference (to check) |
| WDT invoice whose delivery is missing from the Intrastat report | Missing in Intrastat (unexplained, hint: delivery) |
| Intrastat line referring to a billing document posted with a domestic tax code | Missing in VAT (unexplained, hint) |
| Purchase invoice and goods receipt with no common reference | Missing in both, suggested match |

## Worked example – December 2026, sample data

KPIs: 25 VAT documents (26 lines), 34 Intrastat lines, 86.4 % of the intra-EU goods lines linked (99.0 % of the value).

| Step | EUR | Class |
|---|---:|---|
| **VAT register (intra-EU, December)** | **1,455,177** | |
| Services – not in Intrastat (3 lines) | −10,850 | explained |
| Triangulation – PL01 intermediary | −9,650 | explained |
| Price correction – credit memo without goods | +2,400 | explained |
| Goods for repair – Intrastat only | +6,800 | to check |
| Below threshold – CZ01 acquisition | −3,150 | explained |
| Call-off invoice – goods were reported in November | −9,000 | explained |
| Goods issued 30 Dec, not invoiced yet | +30,960 | explained |
| Timing differences (5 groups, net) | −124,468 | explained |
| Missing in VAT – billing document posted with a domestic tax code | +9,900 | unexplained |
| **Intrastat (December)** | **1,348,119** | |

The −107,058 EUR gap looks alarming, but 123,758 EUR (net) is explained; what is left is 6,800 EUR to check (repair)
and 9,900 EUR unexplained (one Intrastat line without an intra-EU invoice). The timing line contains, for example:
invoice FV/2026/12/141 (88,800 EUR, posted 30 Dec, goods issue 4 Jan → −88,800 in December, reverses in January),
FV/2027/01/144 (goods issue 29 Dec, invoiced 5 Jan → +17,620) and invoice FV/2026/12/165 with two deliveries
(goods issue 25 Nov and 3 Dec: 18,000 EUR moves between November and December, 0 over the quarter).

Drill-down for the value difference (October): *Invoice FV/2026/10/163 (BELNR 0090000148, VBELN 90010148, 41,000 EUR)
→ VBFA → delivery 80010143 (BWART 601, goods issue 22 Oct) → two Intrastat lines, 44,250 EUR* – 3,250 EUR unexplained,
action: compare price, quantity and delivery terms (statistical value incl. freight?).

## Dashboard and simulation

* **Dashboard**: filters (months, flow, company code); KPIs (documents and lines analysed, matched %, VAT and
  Intrastat value, difference to check, unexplained difference); bar charts VAT vs Intrastat by country and by month;
  waterfall (bridge) from the VAT value to the Intrastat value through the causes; differences by cause (coloured by
  class); heatmap country × month (all or only unexplained); tables *Country × month × flow*, *Only in VAT*, *Only in
  Intrastat*, *Timing differences*, *Match groups*; **document drill-down** with the document flow drawn as a graph
  (invoice → delivery / goods movement → Intrastat lines, edges labelled with the key that linked them).
* **Simulation (step by step)** for one month: 1. SAP extracts (raw columns), 2. document matching (Sankey VAT lines
  → key → result, cascade counts, example document flow), 3. differences by country, 4. explanation (waterfall and
  causes with the reason), 5. result (what is left for the tax team, with the next action).
* **Excel export**: About, KPIs, Country_month_flow, Causes, Bridge_VAT_to_Intrastat, Only_in_VAT, Only_in_Intrastat,
  Timing_differences, Match_groups, VAT_register, Intrastat_report, Bridge_rows, Tax_code_map – each with a description
  row above the column names, in the selected language.

## Limits and notes

* One reporting currency (EUR in the sample); no FX conversion in this module.
* Value rules (statistical value, invoice value, value corrections) and the treatment of repair and returns differ by
  Member State; the categories say *explained* / *to check*, not *correct*.
* Movement-type conventions (641 / 643 own transfer, 631 call-off stock, 651 return, Y41 repair) are configurable
  constants in `engine.py` – adapt them to your customising.
* Performance (local): 52,500 VAT lines + 82,500 Intrastat lines reconcile in about 4–5 s; above 20,000 lines the Excel
  export is built on request.
