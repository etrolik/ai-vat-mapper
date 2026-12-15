# Intrastat module (phase 1 – engine, data, tests)

Part of **AI VAT Tax-Code Mapper**. Portfolio demo – not legal or tax advice. Example data only.

The module checks Intrastat data extracted from an ERP (SAP S/4HANA / ECC, Oracle, Dynamics or any CSV/Excel),
finds the **root cause** of each problem, checks the **threshold obligation**, **reconciles** Intrastat with the
EC Sales List and the VAT return, and builds the **aggregated declaration** for all EU-27 Member States.
Phase 1 has no UI; the Streamlit page comes in phase 2.

## Run it

```bash
python tools/build_intrastat_sample.py          # rebuilds the example CSVs in data/intrastat/
python tools/intrastat_demo.py /workspace/intrastat-work   # writes intrastat_sample_report.xlsx + declaration CSV
python -m pytest tests/test_intrastat.py -q
```

```python
from vat_mapper.intrastat import run_intrastat, write_intrastat_report
from vat_mapper.intrastat.schema import read_any
result = run_intrastat(read_any("my_extract.xlsx"), esl=esl_df, vat_return=vat_df,
                       prior_year={("PL", "arrival"): 7_500_000})
if not result.ok: print(result.input_errors)       # missing columns etc. – never an exception
write_intrastat_report(result, "report.xlsx")
```

## Files

| Path | What |
| --- | --- |
| `vat_mapper/intrastat/schema.py` | internal line schema (31 fields + descriptions), column aliases (SAP/Oracle/PL/DE names), robust parsing (`1.234,56`, `100-`, cp1250, `;`, description row above header, lost leading zero in CN8) |
| `vat_mapper/intrastat/reference.py` | loaders for country rules, codes, CN8 sample; VAT ID format regexes (VIES formats, incl. EL and XI) |
| `vat_mapper/intrastat/checks.py` | 42 line / dataset checks with severity, root-cause category and "where to fix" |
| `vat_mapper/intrastat/thresholds.py` | cumulative value per country and flow vs threshold → obligation status and trigger month |
| `vat_mapper/intrastat/reconcile.py` | Intrastat vs EC Sales List (per partner VAT ID and period) and vs VAT return boxes, with likely reasons |
| `vat_mapper/intrastat/declaration.py` | aggregation by the standard key + generic CSV |
| `vat_mapper/intrastat/report.py` | Excel report: row 1 readable description, row 2 field name, data from row 3 |
| `vat_mapper/intrastat/pipeline.py` | `run_intrastat`, `run_sample`, `IntrastatResult` |
| `data/intrastat/country_rules.json` | EU-27 thresholds 2026, source URL + verification status per country, portals, delivery terms / transport collection, simplified tiers |
| `data/intrastat/reference.json` | EU-27 codes, XI/EL/GB treatment, nature-of-transaction codes (Reg. 2020/1197), mode of transport, Incoterms 2020 |
| `data/intrastat/cn8_sample.csv` | 22 real CN 2026 codes with supplementary unit (sample only) |
| `data/intrastat/sample_*.csv` | example lines (DE01, PL01), ESL and VAT return |
| `tools/build_intrastat_sample.py`, `tools/intrastat_demo.py` | sample builder and demo run |
| `tests/test_intrastat.py` | 86 tests |

## Web page (v3.6)

`streamlit run app.py` → dashboard → **Open Intrastat**. Steps: (1) source system (Generic, SAP ECC, SAP S/4HANA, Oracle EBS 11i,
Oracle R12 / Fusion, Other system with auto-mapping), (2) upload lines or use the example, field check, (3) optional
EC Sales List, VAT return and prior-year values, (4) results: root-cause cards, filterable findings, thresholds,
reconciliations, declaration preview (exclude-errors switch), country rules, Excel / CSV downloads.
Limits: 50 MB per file, 50,000 lines per run; above 5,000 lines the Excel report is built on request.
The ERP field names live in `vat_mapper/intrastat/erp_fields.py`.

## Per-line decision, completeness and net mass (v3.6.1)

**Decision per line** (`decision.py`). Order of the tests: flow known? → flow consistent with the document type? →
service → repair → partner country present → domestic → partner outside the EU / XI → no physical movement to or from the
reporting country → triangulation without ship countries → no CN8 and no mass → arrivals collected? → threshold result for
the country and flow (*Obligated from YYYY-MM*: earlier months are *Below threshold*). Result codes: ARRIVAL_REQUIRED,
DISPATCH_REQUIRED, BELOW_THRESHOLD, NOT_APPLICABLE, CHECK_MANUALLY with a reason code; texts in EN and PL.

**Flow derivation.** Document type first (SAP billing type / movement type, Oracle source / movement type, EN/PL/DE words),
then the process (OTC → dispatch, STP → arrival), then ship-from / ship-to versus the reporting country. A blank flow is
filled; an unrecognised value stays and is reported (FLOW_INVALID); a valid flow that contradicts the derived one gives
FLOW_DOC_TYPE_MISMATCH.

**Document keys and matching** (`completeness.py`). In SAP the billing document (VBRK-VBELN) is not the printed invoice
number (XBLNR / legal number). The reported Intrastat lines are matched in a cascade: billing document + item →
accounting document (+ company code, fiscal year) + CN8 → invoice number + CN8 → delivery + item → delivery + CN8 →
material document + CN8 → document + CN8. The key that matched is shown per line; all numbers are shown side by side per invoice.

**Net mass** (`mass.py`). expected kg = quantity → base unit (UMREZ / UMREN) × net weight per base unit → kg (weight unit).
Cause tests in this order: missing conversion, missing net weight, within tolerance, rounding (< 1 kg), gross weight,
weight unit (× 1000, ÷ 1000, lb ↔ kg), quantity reported as kg or a box counted as one unit, other.

### Worked example: invoice net-kg reconciliation

Sample invoice **9000140** (printed number DE-2026-004712, delivery 80000140, delivery net weight 190 kg) has five CN8 codes:

| Line | CN8 | Invoice data | Expected kg | Reported kg | Cause |
|---|---|---|---|---|---|
| 10 | 84713000 | 5 BOX × 4 PC × 2.2 KG | 44.0 | 5 | box counted as 1 kg (missing UoM conversion) |
| 20 | 85171300 | 100 PC × 180 G | 18.0 | 18 000 | grams reported as kg |
| 30 | 85076000 | 20 PC × 1.5 KG (gross 1.9) | 30.0 | 38 | gross weight instead of net |
| 40 | 40111000 | 8 PC × 8.5 KG | 68.0 | 0 | line missing in the Intrastat report |
| 50 | 84714100 | 3 CAR × 10 PC × 2.2 LB | 29.9 | 66 | pounds reported as kg |
| **Total** | | | **189.9** (delivery 190) | **18 109** | **Difference** |

The invoice total is compared first (tolerance 1 kg or 2 %); because it differs, the CN8 and line levels show where the
difference comes from. Invoice **9000150** (DE-2026-004711, two CN8 codes, 22 + 9 = 31 kg, delivery 31 kg) is reported
via invoice number + CN8 and matches.

## Root-cause categories

Material master · Business partner master · Transactional document · Customizing / mapping · Process (OTC vs STP) · Threshold & obligation.
The `CHECKS` table in `checks.py` lists every check with its category and the typical ERP place to fix it
(e.g. SAP material master commodity code / net weight / country of origin, customer VAT number, business transaction type determination, shipping type → mode of transport).

## Country data

`country_rules.json` holds a snapshot (2026-12-15) for reference year 2026. `threshold_status`:

* `verified_official` – number read on the national authority's page or official act (25 countries incl. FR/NL notification),
* `to_verify_secondary_only` – only professional sources found (Malta, Slovenia; re-checked 2026-12-15: MT official pages did not load, SI FURS page confirms the rule but not the number),
* delivery-terms / mode-of-transport collection comes from the Deloitte Intrastat Guide 2026 (secondary); `null` = to verify.

Rules applied EU-wide since 2022 (Reg. (EU) 2019/2152, Impl. Reg. (EU) 2020/1197): partner VAT ID and country of
origin are mandatory on dispatches; the nature-of-transaction code has 2 digits; goods for/after repair are excluded.

Special handling: EE and FI no longer collect arrivals; FR (EMEBI) and NL select reporters by notification; IT arrivals
use a quarterly EUR 2m test and dispatches have no exemption; SE uses a rolling 12-month value; LT uses the previous year;
MT applies one EUR 700 threshold; DE obligation also covers the following year. Croatia's 2027 thresholds are included.

Portal names (re-checked 2026-12-15, `portal_check_date`): PL PUESC (*Złóż zgłoszenie INTRASTAT*), DE Destatis IDEV / .CORE
and GR ELSTAT are verified on official pages; BG (nra.bg, captcha) is still to verify.

## Limits

* National portal file formats (IDEP/INSTAT XML, PUESC XML, national CSV layouts) differ and are **out of scope**; the CSV is a generic layout.
* CN8: format check + a small sample of real codes. The Combined Nomenclature changes every year; the full list is not bundled.
* VAT IDs: format check only, no VIES call.
* Statistical value, region and national extra fields are carried through but not validated per country.
* The threshold check only sees the uploaded period; pass `prior_year` values for a real assessment.
