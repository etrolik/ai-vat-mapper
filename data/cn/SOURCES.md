# Combined Nomenclature data (v3.10.0)

Bundled, compact copies of official CN data used by `vat_mapper/cn/nomenclature.py`. Rebuild with
`python tools/build_cn_data.py --src <folder with the downloaded files>` (the script asserts that the Eurostat and
Finnish Customs CN 2026 code lists and supplementary units are identical).

| File | Content | Source (downloaded 2026-12-16) |
|---|---|---|
| `cn2026.csv.gz` | all 9 791 CN 2026 subheadings: code, supplementary unit, official EN and PL text (heading › … › subheading) | Eurostat / EU Publications Office, *Combined Nomenclature, 2026 (CN 2026)*, SKOS_CORE distribution `ESTAT-CN2026.rdf`: https://data.europa.eu/data/datasets/combined-nomenclature-2026 |
| (cross-check) | CN 2026 code list and supplementary units | Finnish Customs (Tulli), *CN 2026 official texts.xlsx*: https://tilastot.tulli.fi/en/nomenclatures-and-classifications/combined-nomenclature-cn |
| `cn2027.csv.gz` | all 9 809 CN 2027 subheadings: code, supplementary unit, official EN text; PL text copied from CN 2026 for unchanged codes, heading text for the new codes (`pl_source`) | Finnish Customs, *CN 2027 official texts.xlsx* (CN 2027 published in OJ L 2026/2163, 30.10.2026), same page |
| `correlation_2025_2026.csv` | CN 2025 code → CN 2026 code(s); `partial` = "ex" (content partly moved) | Finnish Customs, *Correlation table between the CN versions of 2025 and 2026.xlsx*, same page |
| `correlation_2026_2027.csv` | CN 2026 code → CN 2027 code(s) | Finnish Customs, *Correlation table between the CN versions of 2026 and 2027.xlsx*, same page |
| `supplementary_units.csv` | unit abbreviation used in the CN, Polish abbreviation, EN / PL label, UN/ECE Rec. 20 code (indicative) | maintained by hand from the CN supplementary-unit list (Eurostat codes `statUnitMeasure` in the SKOS file) |

Notes
- The CN of the **reference period's year** applies (January 2027 declarations use CN 2027).
- The correlation tables are indicative and have no legal value (as stated by the publisher).
- Long official texts are shortened to 160 characters per hierarchy level ("…").
- Only CN 2026 and CN 2027 are bundled; other years are format-checked only (`CN8_NOT_IN_SAMPLE` / status `YEAR_NOT_BUNDLED`).
- `data/intrastat/cn8_sample.csv` (22 codes, v3.6) is kept for backward compatibility; all its codes and units match CN 2026.
