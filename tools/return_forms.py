"""Verified VAT-return box mappings for the generated EU country modules (v3.2).

Every entry below was read from the OFFICIAL periodic VAT return form or the
official filling guidance published by the national tax authority, checked on
2026-12-06 (sources in each entry; working copies of the documents were kept
outside the repo).  Nothing here is inferred from secondary sources: where a
box could not be confirmed on an official document, the country is NOT in this
file and its module stays "indicative" with a reason in UNVERIFIABLE.

Keys per country
  form, version, url, additional_sources, note   -> metadata shown in country.json
  S   {rate: text}      domestic supplies (base + output VAT)
  S0  text | None       domestic 0% supplies (None = no 0% line on the form -> code omitted)
  EXM, WDT, EXP, B2BEU, OSS, DRC-S                 sale side
  P   {rate: text} | text                           input VAT on domestic purchases
  ACQ {rate: text} | text                           intra-EU acquisitions of goods
  RCEU, RCNE, DRC-P, IMP                            purchase side
  HIST text with {r}    former rates (codes valid only before a rate change); HIST_P = purchase-side variant

Edit this file (not the generated CSV/JSON), then run tools/build_eu_modules.py.
"""

from __future__ import annotations

CHECKED_ON = "2026-12-06"

# Countries whose official form/guidance could NOT be verified from this machine.
UNVERIFIABLE = {
    "MT": "No current official box-by-box guidance from the Commissioner for Revenue was found; the only official "
          "text (S.L. 406.09 Value Added Tax (Forms) Regulations) carries the form layouts as images from 2010/2016. "
          "Secondary guides exist but were not used.",
}

_IN = "deductible as input VAT"

FORMS: dict[str, dict] = {
    # ------------------------------------------------------------------ Austria
    "AT": {
        "form": "U 30 – Umsatzsteuervoranmeldung (UVA) 2026",
        "version": "U 30, Version vom 13.03.2026; Ausfüllhilfe U 30a 2026",
        "url": "https://formulare.bmf.gv.at/service/formulare/inter-Steuern/pdfs/2026/U30.pdf",
        "additional_sources": ["https://formulare.bmf.gv.at/service/formulare/inter-Steuern/pdfd/2026/U30a.pdf"],
        "note": "Kennzahlen (KZ) of the BMF form U 30 (2026). KZ 124/125 (4.9%) apply to periods from 07/2026.",
        "S": {20: "KZ 000 + KZ 022 (20%)", 13: "KZ 000 + KZ 006 (13%)", 10: "KZ 000 + KZ 029 (10%)",
              4.9: "KZ 000 + KZ 124 (4.9%, periods from 07/2026)"},
        "S0": None,
        "EXM": "KZ 000 + KZ 020 (tax-exempt supplies without input-VAT deduction)",
        "WDT": "KZ 000 + KZ 017 (intra-Community supplies) + EC Sales List (ZM)",
        "EXP": "KZ 000 + KZ 011 (export supplies)",
        "B2BEU": "No U 30 box (place of supply abroad) – EC Sales List (ZM) only",
        "OSS": "OSS return (separate; not in U 30)",
        "DRC-S": "KZ 000 + KZ 021 (supplies where the customer owes the VAT, § 19 (1a)/(1d) UStG)",
        "P": "KZ 060 (input VAT)",
        "ACQ": {20: "KZ 070 + KZ 072 (20%); input KZ 065", 13: "KZ 070 + KZ 008 (13%); input KZ 065",
                10: "KZ 070 + KZ 073 (10%); input KZ 065", 4.9: "KZ 070 + KZ 125 (4.9%, from 07/2026); input KZ 065"},
        "RCEU": "KZ 057 (VAT owed under § 19 (1) UStG); input KZ 066",
        "RCNE": "KZ 057 (VAT owed under § 19 (1) UStG); input KZ 066",
        "DRC-P": "Construction: KZ 048 + input KZ 082; scrap: KZ 032 + input KZ 089",
        "IMP": "Input KZ 061 (import VAT paid) or KZ 083 (import VAT booked on the tax account)",
    },
    # ------------------------------------------------------------------ Belgium
    "BE": {
        "form": "Déclaration périodique à la TVA (Intervat)",
        "version": "Intervat help – grilles of cadres II–V (SPF Finances); page not dated",
        "url": "https://eservices.minfin.fgov.be/intervat/static/help/FR/cadre_ii_operations_a_la_sortie.htm",
        "additional_sources": [
            "https://eservices.minfin.fgov.be/intervat/static/help/FR/cadre_iii_operations_a_l_entree.htm",
            "https://eservices.minfin.fgov.be/intervat/static/help/FR/cadre_iv_taxes_dues.htm",
            "https://eservices.minfin.fgov.be/intervat/static/help/FR/cadre_v_taxes_deductibles.htm",
        ],
        "note": "Grilles from the official Intervat help of SPF Finances. Purchases are also reported in grilles 81/82/83 by type.",
        "S": {21: "Grille 03 + 54 (21%)", 12: "Grille 02 + 54 (12%)", 6: "Grille 01 + 54 (6%)"},
        "S0": None,
        "EXM": "Grille 00 (art. 44 exempt supplies of a mixed/partial taxpayer)",
        "WDT": "Grille 46 (exempt intra-Community supplies) + listing",
        "EXP": "Grille 47 (other exempt operations incl. exports)",
        "B2BEU": "Grille 44 (services taxed at the customer in another Member State) + listing",
        "OSS": "OSS return (separate)",
        "DRC-S": "Grille 45 (operations where the customer owes the VAT)",
        "P": "Grille 81/82/83 (base by type) + 59 (deductible VAT)",
        "ACQ": "Grille 86 + 55; deductible in 59 (base also in 81/82/83)",
        "RCEU": "Grille 88 + 55; deductible in 59",
        "RCNE": "Grille 87 + 56; deductible in 59",
        "DRC-P": "Grille 87 + 56; deductible in 59",
        "IMP": "Deductible VAT in 59 (VAT paid at customs) or grille 87 + 57 + 59 (import with deferred payment)",
    },
    # ------------------------------------------------------------------ Bulgaria
    "BG": {
        "form": "Справка-декларация за данък върху добавената стойност (Приложение № 13 към чл. 116, ал. 1 от ППЗДДС)",
        "version": "Appendix 13 to the PPZDDS, Word file dated 24.11.2020 (the form still published by NRA on 2026-12-06)",
        "url": "https://nra.bg/wps/portal/nra/documents/taxes/zdds/35c5ece4-a1d9-4c15-92a8-04db8c158a0e",
        "additional_sources": [],
        "note": "Cells (кл.) of Appendix 13. The official file is dated 24.11.2020 and the footer still says amounts are in leva; "
                "box numbers and the 20%/9% lines match the 2026 rates. Euro adoption (1.1.2026) does not change the cells. "
                "There is no separate supplier cell for domestic reverse charge (the customer reports the base and VAT in 12 and 22).",
        "S": {20: "Кл. 11 + 21 (20%)", 9: "Кл. 13 + 24 (9%)"},
        "S0": "Кл. 14 (0% supplies under Chapter III of the ZDDS, other than intra-Community supplies of goods)",
        "EXM": "Кл. 19 (exempt supplies and exempt intra-Community acquisitions)",
        "WDT": "Кл. 15 (intra-Community supplies of goods) + VIES declaration",
        "EXP": "Кл. 14 (0% supplies under Chapter III of the ZDDS, including exports, art. 28)",
        "B2BEU": "Кл. 17 (services under art. 21(2) ZDDS with place of supply in another Member State) + VIES declaration",
        "OSS": "Кл. 18 (supplies under art. 69(2) ZDDS, incl. distance sales with place of supply in another Member State) + OSS return",
        "DRC-S": "No separate cell for the supplier on this form (the customer reports the base and VAT in кл. 12 and 22, art. 82(2)–(5) ZDDS)",
        "P": "Кл. 31 + 41 (full right of deduction; 32 + 42 if only partial)",
        "ACQ": "Кл. 12 + 22 (intra-Community acquisitions); deductible 31 + 41 (or 32 + 42 if partial)",
        "RCEU": "Кл. 12 + 22 (received supplies under art. 82(2)–(5) ZDDS); deductible 31 + 41",
        "RCNE": "Кл. 12 + 22 (received supplies under art. 82(2)–(5) ZDDS); deductible 31 + 41",
        "DRC-P": "Кл. 12 + 22 (received supplies under art. 82(2)–(5) ZDDS); deductible 31 + 41",
        "IMP": "Кл. 31 + 41 (import VAT with right of deduction; 30 if no right of deduction)",
    },
    # ------------------------------------------------------------------ Cyprus
    "CY": {
        "form": "VAT 4 – Φορολογική Δήλωση ΦΠΑ (Tax For All)",
        "version": "Οδηγός Συμπλήρωσης Φορολογικής Δήλωσης ΦΠΑ (Tax Department; text dated 31/08/2020, republished on gov.cy 01/2026)",
        "url": "https://www.gov.cy/media/sites/167/2026/01/%CE%9F%CE%B4%CE%B7%CE%B3%CF%8C%CF%82-%CE%B3%CE%B9%CE%B1-%CE%A3%CF%85%CE%BC%CF%80%CE%BB%CE%AE%CF%81%CF%89%CF%83%CE%B7-%CE%94%CE%AE%CE%BB%CF%89%CF%83%CE%B7%CF%82-%CE%A6%CE%A0%CE%91-06082024.pdf",
        "additional_sources": [],
        "note": "The VAT 4 return has no split by rate: output VAT goes to box 1, values to boxes 6–11B. "
                "The guide predates OSS (it mentions MOSS sales in box 10).",
        "S": {19: "Box 1 (output VAT) + box 6 (value)", 9: "Box 1 + box 6", 5: "Box 1 + box 6", 3: "Box 1 + box 6"},
        "S0": "Box 9 + box 6 (0%-rated supplies)",
        "EXM": "Box 6 only (exempt supplies are part of total outputs)",
        "WDT": "Box 8A + box 6 + VIES recapitulative statement",
        "EXP": "Box 9 + box 6 (0% incl. exports)",
        "B2BEU": "Box 8B + box 6 + VIES recapitulative statement",
        "OSS": "OSS return (separate); the 2020 guide put MOSS sales in box 10 + 6",
        "DRC-S": "Box 6 (value of sales under articles 11A–11Δ, no output VAT)",
        "P": "Box 4 (input VAT) + box 7 (value)",
        "ACQ": "Box 2 (VAT on acquisitions) + box 11A + box 7; input in box 4",
        "RCEU": "Box 1 (output VAT) + box 11B + boxes 6 and 7; input in box 4",
        "RCNE": "Box 1 (output VAT, services from abroad) + box 7; input in box 4",
        "DRC-P": "Box 1 (output VAT, articles 11A–11Δ) + box 7; input in box 4",
        "IMP": "Box 4 (import VAT paid) + box 7 (customs-cleared goods)",
    },
    # ------------------------------------------------------------------ Czechia
    "CZ": {
        "form": "Přiznání k dani z přidané hodnoty (25 5401)",
        "version": "Tiskopis 25 5401 vzor č. 26; Pokyny 25 5412 vzor č. 22",
        "url": "https://adisspr.mfcr.cz/dpr/adis/idpr_pub/dph/dp3/pokyny/pokyny_dphdp3.pdf",
        "additional_sources": [],
        "note": "Řádky (ř.) of the official VAT return; 'základní' = 21%, 'snížená' = 12%. Control statement (kontrolní hlášení) not modelled.",
        "S": {21: "ř. 1 (basic rate)", 12: "ř. 2 (reduced rate)"},
        "S0": None,
        "EXM": "ř. 50 (exempt supplies without right to deduct)",
        "WDT": "ř. 20 (supply of goods to another Member State) + EC Sales List",
        "EXP": "ř. 22 (export of goods)",
        "B2BEU": "ř. 21 (services with place of supply in another Member State) + EC Sales List",
        "OSS": "OSS return (separate)",
        "DRC-S": "ř. 25 (reverse charge § 92a – supplier)",
        "P": {21: "ř. 40 (input VAT from payers, basic rate)", 12: "ř. 41 (input VAT from payers, reduced rate)"},
        "ACQ": {21: "ř. 3 + input ř. 43", 12: "ř. 4 + input ř. 44"},
        "RCEU": "ř. 5 (21%) / ř. 6 (12%) + input ř. 43/44",
        "RCNE": "ř. 12 (21%) / ř. 13 (12%) – other supplies from non-established persons + input ř. 43/44",
        "DRC-P": "ř. 10 (21%) / ř. 11 (12%) – reverse charge § 92a customer + input ř. 43/44",
        "IMP": "ř. 42 (import VAT administered by customs) or ř. 7/8 + input ř. 43/44 (self-assessed, § 23)",
    },
    # ------------------------------------------------------------------ Denmark
    "DK": {
        "form": "Momsangivelse (TastSelv Erhverv)",
        "version": "Den juridiske vejledning 2026-2, A.B.3.3.3.2.1 'Særlige konti'; skat.dk field help",
        "url": "https://info.skat.dk/data.aspx?oid=2068799",
        "additional_sources": [
            "https://skat.dk/erhverv/moms/moms-ved-handel-med-udlandet/indberet-din-handel-med-udlandet",
            "https://info.skat.dk/data.aspx?oid=1878548",
        ],
        "note": "The Danish return has named fields (salgsmoms, købsmoms, rubrik A/B/C), not numbered boxes.",
        "S": {25: "Salgsmoms (output VAT)"},
        "S0": None,
        "EXM": "Not reported (rubrik C covers only zero-rated / reverse-charge supplies listed in JV A.B.3.3.3.2.1)",
        "WDT": "Rubrik B – varer (med EU-salgsangivelse) + EU-salg uden moms",
        "EXP": "Rubrik C (exports etc.)",
        "B2BEU": "Rubrik B – ydelser + EU-salg uden moms",
        "OSS": "OSS return (separate)",
        "DRC-S": "Rubrik C (supplies where the buyer is liable, ML § 46 (1) nr. 4 and 6–11)",
        "P": "Købsmoms (input VAT)",
        "ACQ": "Moms af varekøb i udlandet + Rubrik A – varer; input in Købsmoms",
        "RCEU": "Moms af ydelseskøb i udlandet + Rubrik A – ydelser; input in Købsmoms",
        "RCNE": "Moms af ydelseskøb i udlandet; input in Købsmoms",
        "DRC-P": "Salgsmoms (buyer-liable domestic purchases); input in Købsmoms",
        "IMP": "Moms af varekøb i udlandet (import VAT); input in Købsmoms",
    },
    # ------------------------------------------------------------------ Estonia
    "EE": {
        "form": "Käibedeklaratsioon (vorm KMD)",
        "version": "Vorm KMD 2025-07 with filling instructions on the reverse (in force in 2026)",
        "url": "https://www.emta.ee/sites/default/files/documents/2025-07/vorm_kmd_2025_07.pdf",
        "additional_sources": [],
        "note": "Lahtrid of form KMD. Superscript box numbers: 1¹ (20%), 1² (22%), 2¹ (5%), 2² (13%), 4¹ (import VAT). "
                "Lines 6, 7, 9 are informative.",
        "S": {24: "Lahter 1 (24%) → VAT in 4", 13: "Lahter 2² (13%) → VAT in 4", 9: "Lahter 2 (9%) → VAT in 4"},
        "S0": "Lahter 3 (0%-rated turnover)",
        "EXM": "Lahter 8 (exempt turnover)",
        "WDT": "Lahter 3 + 3.1 + 3.1.1 (intra-Community supply of goods) + VD",
        "EXP": "Lahter 3 + 3.2 (export of goods)",
        "B2BEU": "Lahter 3 + 3.1 (services to a taxable person of another Member State) + VD",
        "OSS": "OSS return (separate)",
        "DRC-S": "Lahter 9 (supplies under the special arrangement of KMS § 41¹)",
        "P": "Lahter 5 (deductible input VAT; fixed assets also in 5.2)",
        "ACQ": "Rate line (1 / 2 / 2²) + informative 6 and 6.1; input in 5",
        "RCEU": "Rate line (1 / 2 / 2²) + informative 6; input in 5",
        "RCNE": "Rate line (1 / 2 / 2²) + informative 7; input in 5",
        "DRC-P": "Rate line 1 + informative 7 and 7.1 (KMS § 41¹ purchases); input in 5",
        "IMP": "Input in 5 and 5.1 (import VAT paid) or 4¹ + 5 + 5.1 (import VAT declared in the KMD)",
        "HIST": "[historical rate {r}%] on the current KMD only credit-note corrections of {r}% transactions are reported "
                "(22% → lahter 1², 5% → lahter 2¹); original periods were filed on the KMD version then in force",
        "HIST_P": "[historical rate {r}%] input VAT is deductible in lahter 5 regardless of rate",
    },
    # ------------------------------------------------------------------ Spain
    "ES": {
        "form": "Modelo 303 – IVA autoliquidación",
        "version": "Instrucciones Modelo 303 (2026) and form image of the AEAT 2026 VAT manual",
        "url": "https://sede.agenciatributaria.gob.es/Sede/todas-gestiones/impuestos-tasas/iva/modelo-303-iva-autoliquidacion_/instrucciones-2026/instrucciones-02-12-2t-4t-2026.html",
        "additional_sources": ["https://sede.agenciatributaria.gob.es/static_files/Sede/Biblioteca/Manual/Practicos/IVA/IVA_2026/Imagenes/Cap7_303_1T.pdf"],
        "note": "Casillas of Modelo 303 (régimen general). Exempt supplies without deduction have no periodic casilla "
                "(annual summary Modelo 390).",
        "S": {21: "Casillas 07/08/09 (21%)", 10: "Casillas 04/05/06 (10%)", 4: "Casillas 01/02/03 (4%)"},
        "S0": "Casillas 150/151/152 (0%)",
        "EXM": "No casilla in Modelo 303 (exempt supplies appear only in the annual Modelo 390)",
        "WDT": "Casilla 59 (intra-Community supplies of goods and services) + Modelo 349",
        "EXP": "Casilla 60 (exports and assimilated operations)",
        "B2BEU": "Casilla 59 (intra-Community supplies of goods and services) + Modelo 349",
        "OSS": "Casilla 123 (non-subject operations under the OSS/IOSS schemes) + OSS return",
        "DRC-S": "Casilla 122 (subject operations with reverse charge – supplier)",
        "P": "Casillas 28/29 (current domestic purchases; 30/31 for capital goods)",
        "ACQ": "Casillas 10/11 + deductible 36/37 (current; 38/39 capital goods)",
        "RCEU": "Casillas 10/11 (intra-EU acquisitions of goods and services) + deductible 36/37",
        "RCNE": "Casillas 12/13 (other reverse-charge operations) + deductible 28/29",
        "DRC-P": "Casillas 12/13 (other reverse-charge operations) + deductible 28/29",
        "IMP": "Deductible 32/33 (imports, current goods; 34/35 capital goods); deferred import VAT: casilla 77",
    },
    # ------------------------------------------------------------------ Finland
    "FI": {
        "form": "Arvonlisäveroilmoitus (OmaVero – oma-aloitteisten verojen ilmoitus)",
        "version": "Vero.fi 'Näin ilmoitat arvonlisäveron' – ilmoituksen täyttöohje (2026 rates 25.5/13.5/10)",
        "url": "https://www.vero.fi/yritykset-ja-yhteisot/verot-ja-maksut/arvonlisaverotus/ilmoitus-ja-maksuohjeet/",
        "additional_sources": [],
        "note": "Field names (kohdat) of the Finnish VAT return as published by Verohallinto; the return has named fields.",
        "S": {25.5: "Vero kotimaan myynnistä verokannoittain – 25,5 %", 13.5: "Vero kotimaan myynnistä verokannoittain – 13,5 %",
              10: "Vero kotimaan myynnistä verokannoittain – 10 %"},
        "S0": "0-verokannan alainen liikevaihto (zero-rated turnover)",
        "EXM": "Not reported (exempt sales without deduction are excluded from the return)",
        "WDT": "Tavaroiden myynnit muihin EU-maihin + yhteenvetoilmoitus",
        "EXP": "0-verokannan alainen liikevaihto",
        "B2BEU": "Palvelujen myynnit muihin EU-maihin + yhteenvetoilmoitus",
        "OSS": "0-verokannan alainen liikevaihto + OSS return (erityisjärjestelmä)",
        "DRC-S": "Rakentamispalvelun ja metalliromun myynnit",
        "P": "Verokauden vähennettävä vero",
        "ACQ": "Vero tavaraostoista muista EU-maista + Tavaraostot muista EU-maista; vähennettävä vero",
        "RCEU": "Vero palveluostoista muista EU-maista + Palveluostot muista EU-maista; vähennettävä vero",
        "RCNE": "Vero kotimaan myynnistä verokannoittain (non-EU services); vähennettävä vero",
        "DRC-P": "Vero rakentamispalvelun ja metalliromun ostoista + Rakentamispalvelun ja metalliromun ostot; vähennettävä vero",
        "IMP": "Vero tavaroiden maahantuonneista EU:n ulkopuolelta + Tavaroiden maahantuonnit EU:n ulkopuolelta; vähennettävä vero",
        "HIST": "[historical rate {r}%] the 2026 return lists only 25.5/13.5/10 %; use the rate-change guidance of Vero.fi for older supplies",
        "HIST_P": "[historical rate {r}%] Verokauden vähennettävä vero (deductible VAT is not split by rate)",
    },
    # ------------------------------------------------------------------ France
    "FR": {
        "form": "Déclaration de TVA CA3 (3310-CA3-SD)",
        "version": "Formulaire 3310-CA3-SD 2026 (n° 5377) and notice 3310-NOT-CA3-SD 2026 (n° 5426)",
        "url": "https://www.impots.gouv.fr/sites/default/files/formulaires/3310-ca3-sd/2026/3310-ca3-sd_5377.pdf",
        "additional_sources": ["https://www.impots.gouv.fr/sites/default/files/formulaires/3310-ca3-sd/2026/3310-ca3-sd_5426.pdf"],
        "note": "Lines and codes of the CA3 2026. Input VAT on fixed assets: line 19 (0703).",
        "S": {20: "A1 (0979) + line 08 (0207)", 10: "A1 (0979) + line 9B (0151)", 5.5: "A1 (0979) + line 09 (0105)",
              2.1: "A1 (0979) + line T6 (1010)"},
        "S0": None,
        "EXM": "E2 (0033) – other non-taxable operations",
        "WDT": "F2 (0034) – intra-Community supplies + DEB/EC Sales List",
        "EXP": "E1 (0032) – exports outside the EU",
        "B2BEU": "E2 (0033) – services to a customer established abroad + EC Sales List",
        "OSS": "E3 (0047) + OSS return",
        "DRC-S": "E2 (0033) – supplies under art. 283-2 nonies (construction subcontracting)",
        "P": "Line 20 (0702) – other goods and services (fixed assets: line 19, 0703)",
        "ACQ": "B2 (0031) + rate line + line 17 (0035); deductible line 20",
        "RCEU": "A3 (0044) + rate line; deductible line 20",
        "RCNE": "A3 (0044) + rate line; deductible line 20",
        "DRC-P": "A2 (0981) + rate line; deductible line 20",
        "IMP": "A4 (0056) + I1 (0210) / I2 (0211) / I4 (0213) / I5 (0214) by rate; deductible line 24 (0710)",
    },
    # ------------------------------------------------------------------ Greece
    "GR": {
        "form": "Δήλωση Φ.Π.Α. (έντυπο 050 – Φ.Π.Α.)",
        "version": "Έκδοση 2026 (AADE form F2 / 050-Φ.Π.Α., 1 page)",
        "url": "https://www.aade.gr/sites/default/files/2026-11/f2_050_fpa_2026.pdf",
        "additional_sources": [],
        "note": "Κωδικοί (codes) of table B of the 2026 Φ2 form. Codes used here are the mainland lines "
                "(I. εκροές σε λοιπή Ελλάδα εκτός από τα νησιά Αιγαίου). Aegean island rates "
                "(17%/9%/4%/3% in codes 306/304/305/309) are not modelled. Intra-Community acquisitions and "
                "recipient operations are reported together with outputs in 301–308/331–338, by rate, and again as inputs.",
        "S": {24: "Κωδ. 303 + 333 (24%, mainland)", 13: "Κωδ. 301 + 331 (13%, mainland)",
              6: "Κωδ. 302 + 332 (6%, mainland)", 4: "Κωδ. 308 + 338 (4%, mainland)"},
        "S0": None,
        "EXM": "Κωδ. 310 (exempt and excluded outputs without right of deduction)",
        "WDT": "Κωδ. 342 (intra-Community supplies of goods) + recapitulative statement",
        "EXP": "Κωδ. 348 (exports and exemptions for ships and aircraft)",
        "B2BEU": "Κωδ. 345 (intra-Community supplies of services, art. 18.2.a as labelled on the form)",
        "OSS": "OSS return (separate; no dedicated OSS code on form 050)",
        "P": "Κωδ. 361 + 381 (domestic purchases and expenses; capital goods 362 + 382)",
        "ACQ": {24: "Κωδ. 303 + 333 + 364 + 384 (24%)", 13: "Κωδ. 301 + 331 + 364 + 384 (13%)",
                6: "Κωδ. 302 + 332 + 364 + 384 (6%)", 4: "Κωδ. 308 + 338 + 364 + 384 (4%)"},
        "RCEU": "Rate line (301–308 / 331–338) + κωδ. 365 + 385 (intra-Community receipt of services)",
        "RCNE": "Rate line (301–308 / 331–338) + κωδ. 366 + 386 (other recipient operations)",
        "IMP": "Κωδ. 363 + 383 (imports other than capital goods; capital goods 362 + 382)",
    },
    # ------------------------------------------------------------------ Croatia
    "HR": {
        "form": "Obrazac PDV – prijava poreza na dodanu vrijednost",
        "version": "Obrazac PDV published by Porezna uprava (PDF dated 11.12.2025, valid from 2026, incl. section VII food donations)",
        "url": "https://porezna-uprava.gov.hr/UserDocsImages/Propisi/PDV/Obrazac%20PDV.pdf",
        "additional_sources": [],
        "note": "Rows (I.–III.) of the official Obrazac PDV; mapping follows the printed row labels.",
        "S": {25: "II.3 (25%)", 13: "II.2 (13%)", 5: "II.1 (5%)"},
        "S0": "I.11 (supplies at 0%)",
        "EXM": "I.8 (domestic exempt supplies)",
        "WDT": "I.3 (supplies of goods within the EU) + EC Sales List (ZP)",
        "EXP": "I.9 (export supplies)",
        "B2BEU": "I.4 (services within the EU) + EC Sales List (ZP)",
        "OSS": "OSS return (separate)",
        "DRC-S": "I.1 (domestic reverse charge – supplies)",
        "P": {25: "III.3 (25%)", 13: "III.2 (13%)", 5: "III.1 (5%)"},
        "ACQ": {25: "II.7 + III.7 (25%)", 13: "II.6 + III.6 (13%)", 5: "II.5 + III.5 (5%)"},
        "RCEU": "II.10 / II.9 / II.8 (25/13/5%) + III.10 / III.9 / III.8",
        "RCNE": "II.13 + III.13 (supplies from suppliers not established in Croatia)",
        "DRC-P": "II.4 + III.4 (domestic reverse charge – purchases)",
        "IMP": "III.14 (input VAT on import); II.15 where import VAT is accounted for in the return",
    },
    # ------------------------------------------------------------------ Hungary
    "HU": {
        "form": "2665 Áfabevallás (2665A-01 lapok)",
        "version": "2665 kitöltési útmutató and 2665A nyomtatványkép (NAV, 2026 return)",
        "url": "https://nav.gov.hu/pfile/file?path=%2Fnyomtatvanyok%2Fletoltesek%2Fnyomtatvanykitolto_programok%2Fnyomtatvanykitolto_programok_nav%2F2665%2F2665-kitoltesi-utmutato",
        "additional_sources": ["https://nav.gov.hu/pfile/file?path=%2Fnyomtatvanyok%2Fletoltesek%2Fnyomtatvanykitolto_programok%2Fnyomtatvanykitolto_programok_nav%2F2665%2F2665A_nyomtatvanykep.pdf1"],
        "note": "Sorok (rows) of the 2665A-01 sheets.",
        "S": {27: "Sor 07 (27%)", 18: "Sor 06 (18%)", 5: "Sor 05 (5%)"},
        "S0": "Sor 110 (0% sales)",
        "EXM": "Sor 08 (exempt supplies without right to deduct)",
        "WDT": "Sor 02 (exempt intra-Community supply of goods) + A60 recapitulative statement",
        "EXP": "Sor 01 (exempt export)",
        "B2BEU": "Sor 91 + 92 (services to taxable persons in other Member States) + A60",
        "OSS": "OSS return (separate)",
        "DRC-S": "Sor 04 (supplies to another taxable person under domestic reverse charge, Áfa tv. 142. §)",
        "P": {27: "Sor 66 (27%)", 18: "Sor 65 (18%)", 5: "Sor 64 (5%)"},
        "ACQ": {27: "Sor 14 + deductible sor 69", 18: "Sor 13 + deductible sor 69", 5: "Sor 12 + deductible sor 69"},
        "RCEU": "Sor 18 (services from a Community taxable person) + deductible sor 67",
        "RCNE": "Sor 27 (services from a third-country taxable person) + deductible sor 67",
        "DRC-P": "Sor 29 (VAT owed under domestic reverse charge) + deductible sor 64–66 by rate",
        "IMP": "Sor 70 (import VAT assessed by NAV/customs) or sor 24–26 + sor 71 (self-assessed import with licence)",
    },
    # ------------------------------------------------------------------ Italy
    "IT": {
        "form": "Dichiarazione IVA annuale – Modello IVA/2026 (quadri VE, VF, VJ)",
        "version": "Modello IVA/2026 and Istruzioni IVA/2026 (tax year 2025; latest published annual model)",
        "url": "https://www.agenziaentrate.gov.it/portale/documents/20143/9602686/IVA_ANNUALE_2026_istr.pdf/2a42fb92-1b76-229a-d0f5-06069d79b514",
        "additional_sources": ["https://www.agenziaentrate.gov.it/portale/documents/20143/9602686/IVA_ANNUALE_2026_mod.pdf/016d3be2-98cb-2ed8-2d66-32408b08b749"],
        "note": "Italy's periodic communication (LIPE) only carries totals; transaction-level lines are in the annual return "
                "(righi VE/VF/VJ). IVA/2026 is the model for tax year 2025, the latest published on 2026-12-06.",
        "S": {22: "Rigo VE23 (22%)", 10: "Rigo VE22 (10%)", 5: "Rigo VE21 (5%)", 4: "Rigo VE20 (4%)"},
        "S0": None,
        "EXM": "Rigo VE33 (exempt operations, art. 10)",
        "WDT": "Rigo VE30 campo 1 + campo 3 (intra-Community supplies of goods) + INTRASTAT",
        "EXP": "Rigo VE30 campo 1 + campo 2 (exports)",
        "B2BEU": "Rigo VE34 (non-taxable operations for lack of territoriality, artt. 7–7-septies)",
        "OSS": "OSS return (separate)",
        "DRC-S": "Rigo VE35 (reverse-charge supplies; e.g. campo 4 construction subcontracting)",
        "P": {22: "Rigo VF13 (22%)", 10: "Rigo VF11 (10%)", 5: "Rigo VF3 (5%)", 4: "Rigo VF2 (4%)"},
        "ACQ": "Rigo VJ9 (intra-Community acquisitions) + VF rate line for deduction",
        "RCEU": "Rigo VJ3 (purchases from non-residents, art. 17 c.2) + VF rate line",
        "RCNE": "Rigo VJ3 (purchases from non-residents, art. 17 c.2) + VF rate line",
        "DRC-P": "Rigo VJ12 (construction subcontracting) or VJ6 (scrap) + VF rate line",
        "IMP": "VF rate line (imports are included in VF1–VF13 'acquisti e importazioni imponibili')",
    },
    # ------------------------------------------------------------------ Lithuania
    "LT": {
        "form": "Mokestinio laikotarpio PVM deklaracija (forma FR0600)",
        "version": "FR0600 versija 03, in force from 2026-01-01 (VA-29 as amended by VA-129 of 22.12.2025); "
                   "field meanings also from VMI memo KM1739 (the memo itself warns that part of its text is outdated after 2026-01-01)",
        "url": "https://www.vmi.lt/evmi/pridetines-vertes-mokesciu-pakeitimai-nuo-2026-m.",
        "additional_sources": [
            "https://www.vmi.lt/evmi/mokesciu-naujienos/-/asset_publisher/Ayr4qj31Q5pu/content/form-c5-b3-fr0608-ir-fr0600-naujos-versijos-nuo-2026-m.-sausio-1-d.",
            "https://e-tar.lt/rs/actualedition/TAR.121CF573EC0E/PYymbuxCmB/",
            "https://www.vmi.lt/evmi/documents/20142/391077/KM1739+%E2%80%9EMokestinio+laikotarpio+PVM+deklaracijos+FR0600+formos+u%C5%BEpildymas%E2%80%9C.pdf/d4535d6f-0bc3-0a86-c4fb-05bda59fdc96?t=1768286711391",
        ],
        "note": "Laukelis (fields) of FR0600 v03. From 2026-01-01 a new field 29A holds 12% sales VAT (VA-129 / VMI notice); "
                "field 30 remains labelled '9 proc. pardavimo PVM' for residual or pre-change 9% amounts. "
                "The KM1739 filling memo still describes field 30 as the reduced-rate line (examples: books, accommodation) "
                "and does not mention 29A – those passages are outdated; field numbers 11–28 and 29, 31–36 are unchanged.",
        "S": {21: "Laukelis 11 + 29 (standard-rate sales VAT)",
              12: "Laukelis 11 + 29A (12% sales VAT, FR0600 v03 from 2026-01-01)",
              5: "Laukelis 11 + 31 (5% sales VAT)"},
        "S0": "Laukelis 19 (other VAT-taxable transactions at 0%)",
        "EXM": "Laukelis 13 (VAT-exempt transactions)",
        "WDT": "Laukelis 18 (goods supplied to EU VAT payers, 0%) + EC Sales List FR0564",
        "EXP": "Laukelis 17 (export of goods, 0%)",
        "B2BEU": "Laukelis 20 (transactions that took place outside Lithuania) + EC Sales List FR0564",
        "OSS": "Laukelis 20 (includes the special intra-EU distance-sales scheme) + OSS return",
        "DRC-S": "Laukelis 12 (taxable transactions where the customer accounts for the VAT, art. 96)",
        "P": "Laukelis 25 (purchase VAT); deductible in 35",
        "ACQ": "Laukelis 21 + 34 (output VAT on intra-EU acquisitions of goods); also 25, deductible in 35",
        "RCEU": "Laukelis 23 + 24 (of which from EU VAT payers) + 32 (output VAT, art. 95); also 25, deductible in 35",
        "RCNE": "Laukelis 23 + 32 (output VAT, art. 95); also 25, deductible in 35",
        "DRC-P": "Laukelis 33 (output VAT, art. 96); also 25, deductible in 35",
        "IMP": "Laukelis 26 (import VAT paid) or 27 (import VAT whose credit is controlled by VMI); deductible in 35",
        "HIST": "[historical rate {r}%] Laukelis 11 + 30 (9% sales VAT). Field 30 remains on FR0600 v03 for residual 9%; "
                "from 2026-01-01 the reduced rate for accommodation, regular passenger transport and similar services is 12% (field 29A), "
                "and books moved to 5% (field 31)",
        "HIST_P": "[historical rate {r}%] input VAT is reported in laukelis 25 and deductible in 35 regardless of rate",
    },
    # ------------------------------------------------------------------ Luxembourg
    "LU": {
        "form": "Déclaration TVA mensuelle/trimestrielle (eCDF TVA_DECM / TVA_DECT)",
        "version": "eCDF form TVA_DECM 2026M1V001 (déclaration de janvier 2026)",
        "url": "https://ecdf.b2g.etat.lu/ecdf/formdocs/2026/TVA_DECM/2026M1V001/TVA_DECM_FORMSTATIC_FR_2026M01_2026M1V001.pdf",
        "additional_sources": [],
        "note": "Box numbers (cases) of the official eCDF form; turnover also in total 012.",
        "S": {17: "012 + 701/702 (17%)", 14: "012 + 703/704 (14%)", 8: "012 + 705/706 (8%)", 3: "012 + 031/040 (3%)"},
        "S0": None,
        "EXM": "012 + 016 (other exemptions, art. 44 and 56quater)",
        "WDT": "012 + 457 (intra-Community supplies) + état récapitulatif",
        "EXP": "012 + 014 (exports)",
        "B2BEU": "012 + 423 (services to VAT-identified customers in another Member State) + état récapitulatif",
        "OSS": "012 + 226 (OSS/IOSS operations) + OSS return",
        "P": "458 (input VAT on domestic purchases)",
        "ACQ": {17: "711/712 + input 459", 14: "713/714 + input 459", 8: "715/716 + input 459", 3: "049/054 + input 459"},
        "RCEU": "741/742 (17%; 743/744 14%, 745/746 8%, 431/432 3%) + input 461",
        "RCNE": "751/752 (17%; 753/754 14%, 755/756 8%, 441/442 3%) + input 461",
        "IMP": "721/722 (17%; 723/724 14%, 725/726 8%, 059/068 3%) + input 460",
    },
    # ------------------------------------------------------------------ Latvia
    "LV": {
        "form": "PVN deklarācija (taksācijas perioda deklarācija)",
        "version": "VID metodiskais materiāls 'Par PVN deklarācijas un tās pielikumu aizpildīšanu' (updated 29.05.2026)",
        "url": "https://www.vid.gov.lv/lv/media/2299/download?attachment",
        "additional_sources": [],
        "note": "Rindas (rows) of the Latvian VAT return.",
        "S": {21: "Rinda 41 + 52 (21%)", 12: "Rinda 42 + 53 (12%)", 5: "Rinda 42.1 + 53.1 (5%)"},
        "S0": "Rinda 43 (0%-rated transactions)",
        "EXM": "Rinda 49 (exempt transactions, art. 52)",
        "WDT": "Rinda 43 + 45 (intra-EU supplies of goods) + PVN 2",
        "EXP": "Rinda 43 + 48.1 (exported goods)",
        "B2BEU": "Rinda 48.2 (transactions with place of supply outside Latvia) + PVN 2",
        "OSS": "OSS return (separate)",
        "DRC-S": "Rinda 41.1 (domestic supplies where the customer accounts for the VAT)",
        "P": "Rinda 62 (input VAT on domestic purchases)",
        "ACQ": {21: "Rinda 50 + 55; input 64", 12: "Rinda 51 + 56; input 64", 5: "Rinda 51.1 + 56.1; input 64"},
        "RCEU": "Rinda 50 + 55 (services from a registered EU taxable person); input 64",
        "RCNE": "Rinda 54 (VAT on services from third-country taxable persons); input 63",
        "DRC-P": "Rinda 52 / 53 / 53.1 (VAT calculated as recipient under domestic reverse charge); input 62",
        "IMP": "Rinda 61 (VAT on imported goods)",
    },
    # ------------------------------------------------------------------ Netherlands
    "NL": {
        "form": "Btw-aangifte (omzetbelasting)",
        "version": "Toelichting bij de btw-aangifte 2026 (Belastingdienst, oktober 2026)",
        "url": "https://download.belastingdienst.nl/belastingdienst/docs/toelichting_bij_btw_aangifte_ob0731t63fd.pdf",
        "additional_sources": [],
        "note": "Rubrieken of the Dutch VAT return.",
        "S": {21: "Rubriek 1a (high rate)", 9: "Rubriek 1b (low rate)"},
        "S0": "Rubriek 1e (0% or not taxed at you)",
        "EXM": "Not reported (exempt supplies are not declared, per the Toelichting)",
        "WDT": "Rubriek 3b (supplies to/services in EU countries) + opgaaf ICP",
        "EXP": "Rubriek 3a (export outside the EU)",
        "B2BEU": "Rubriek 3b + opgaaf ICP",
        "OSS": "OSS return (separate; rubriek 3c only when OSS is not used)",
        "DRC-S": "Rubriek 1e (supplies with VAT reverse-charged to the customer)",
        "P": "Rubriek 5b (input VAT)",
        "ACQ": "Rubriek 4b + input 5b",
        "RCEU": "Rubriek 4b + input 5b",
        "RCNE": "Rubriek 4a + input 5b",
        "DRC-P": "Rubriek 2a + input 5b",
        "IMP": "Rubriek 4a + 5b (art. 23 licence) or input 5b (VAT paid at customs)",
    },
    # ------------------------------------------------------------------ Portugal
    "PT": {
        "form": "Declaração periódica do IVA (quadro 06 / 06-A)",
        "version": "Instruções da declaração periódica (model in force; the new model of Portaria 298/2026/1 applies only to periods from 07/2027 – Ofício-Circulado 25119/2026)",
        "url": "https://info.portaldasfinancas.gov.pt/pt/apoio_contribuinte/modelos_formularios/iva/Documents/declaracao_periodica_IVA.pdf",
        "additional_sources": [
            "https://info.portaldasfinancas.gov.pt/pt/informacao_fiscal/legislacao/instrucoes_administrativas/Documents/Oficio-Circulado-25119-2026.pdf",
        ],
        "note": "Campos of quadro 06/06-A, mainland rates. Deductible VAT campos 20–24 split by asset type "
                "(20 non-current assets, 21–23 inventories by rate, 24 other goods and services).",
        "S": {23: "Campos 3/4 (normal rate)", 13: "Campos 5/6 (intermediate rate)", 6: "Campos 1/2 (reduced rate)"},
        "S0": None,
        "EXM": "Campo 9 (exempt operations without right to deduct)",
        "WDT": "Campo 7 (intra-Community supplies, in the recapitulative statement)",
        "EXP": "Campo 8 (exempt with right to deduct, incl. exports)",
        "B2BEU": "Campo 7 (services located in the customer's Member State, in the recapitulative statement)",
        "OSS": "OSS return (separate)",
        "DRC-S": "Campo 8 (operations under reverse charge – supplier)",
        "P": "Campos 20–24 (deductible VAT by asset type / rate)",
        "ACQ": "Campos 12/13 (intra-Community acquisitions); deductible 20–24",
        "RCEU": "Campos 16/17 (services from other Member States); deductible 20–24",
        "RCNE": "Campos 1/5/3 + tax + campo 98 (quadro 06-A, third-country suppliers); deductible 20–24",
        "DRC-P": "Campos 1/5/3 + tax + campo 102 (construction) or 101 (scrap) in quadro 06-A; deductible 20–24",
        "IMP": "Deductible 20–24 (VAT paid at customs) or campos 18/19 (option of art. 27 (8) CIVA)",
    },
    # ------------------------------------------------------------------ Romania
    "RO": {
        "form": "Decont de taxă pe valoarea adăugată (formular 300)",
        "version": "Formular 300 and instrucțiuni, OPANAF nr. 174/2026",
        "url": "https://static.anaf.ro/static/10/Anaf/formulare/D300_OPANAF_174_2026.pdf",
        "additional_sources": [],
        "note": "Rânduri (rows) of D300 (2026). Row 11 is the transitional 9% for housing (art. III Law 141/2025).",
        "S": {21: "Rd. 9 (21%)", 11: "Rd. 10 (11%)"},
        "S0": None,
        "EXM": "Rd. 15 (exempt supplies without right to deduct)",
        "WDT": "Rd. 1 (exempt intra-Community supplies) + D390",
        "EXP": "Rd. 14 (exempt with right to deduct, incl. exports)",
        "B2BEU": "Rd. 3 + 3.1 (services not taxable in Romania, art. 278 (2)) + D390",
        "OSS": "OSS return (separate)",
        "DRC-S": "Rd. 13 (supplies under domestic reverse charge / simplification measures)",
        "P": {21: "Rd. 24 (21%)", 11: "Rd. 25 (11%)"},
        "ACQ": "Rd. 5 (collected) + rd. 20 (deductible)",
        "RCEU": "Rd. 7 + 7.1 (collected) + rd. 22 + 22.1 (deductible)",
        "RCNE": "Rd. 7 (collected) + rd. 22 (deductible)",
        "DRC-P": "Rd. 12 / 12.1 / 12.2 (collected) + rd. 26 / 26.1 / 26.2 (deductible)",
        "IMP": "Rd. 24/25 (import VAT paid at customs) or rd. 7 + rd. 22 (deferred import VAT, art. 326 (4)–(5))",
        "HIST": "[historical rate {r}%] not on the 2026 D300 (rd. 11 covers only the transitional 9% for housing); "
                "use the D300 version valid for the period of supply",
    },
    # ------------------------------------------------------------------ Sweden
    "SE": {
        "form": "Momsdeklaration",
        "version": "Skatteverket 'Fylla i momsdeklarationen' (field guidance, fält 05–62)",
        "url": "https://www.skatteverket.se/foretag/moms/deklareramoms/fyllaimomsdeklarationen.4.3a2a542410ab40a421c80004214.html",
        "additional_sources": [],
        "note": "Fält (fields) of the Swedish VAT return.",
        "S": {25: "Fält 05 + 10 (25%)", 12: "Fält 05 + 11 (12%)", 6: "Fält 05 + 12 (6%)"},
        "S0": None,
        "EXM": "Fält 42 (other sales, exempt from VAT)",
        "WDT": "Fält 35 (sales of goods to another EU country) + periodisk sammanställning",
        "EXP": "Fält 36 (sales of goods outside the EU)",
        "B2BEU": "Fält 39 (services to a taxable person in another EU country, main rule) + periodisk sammanställning",
        "OSS": "OSS return (separate)",
        "DRC-S": "Fält 41 (sales where the buyer is liable for VAT in Sweden)",
        "P": "Fält 48 (deductible input VAT)",
        "ACQ": {25: "Fält 20 + 30; input 48", 12: "Fält 20 + 31; input 48", 6: "Fält 20 + 32; input 48"},
        "RCEU": "Fält 21 + 30/31/32; input 48",
        "RCNE": "Fält 22 + 30/31/32; input 48",
        "DRC-P": "Fält 24 (construction services) or 23 (goods) + 30/31/32; input 48",
        "IMP": "Fält 50 + 60/61/62; input 48",
    },
    # ------------------------------------------------------------------ Slovenia
    "SI": {
        "form": "Obračun DDV (obrazec DDV-O, eDavki)",
        "version": "DDV-O form (EN version, Aug 2025) and Instructions for completing VAT returns (FURS, Nov 2025)",
        "url": "https://edavki.durs.si/OpenPortal/Dokumenti/ddv_o.n.en.pdf",
        "additional_sources": ["https://edavki.durs.si/OpenPortal/Dokumenti/ddv_o.i.en.pdf"],
        "note": "Polja (fields) of DDV-O.",
        "S": {22: "Polje 11 + 21 (22%)", 9.5: "Polje 11 + 22 (9.5%)", 5: "Polje 11 + 22a (5%)"},
        "S0": None,
        "EXM": "Polje 15 (exempt supplies without right to deduct)",
        "WDT": "Polje 12 (supplies to other EU Member States) + recapitulative statement",
        "EXP": "Polje 11 (supplies in Slovenia incl. exempt with right to deduct, e.g. exports)",
        "B2BEU": "Polje 12 (supplies of services to other EU Member States) + recapitulative statement",
        "OSS": "OSS return (separate; not in polje 13 when OSS is used)",
        "DRC-S": "Polje 11a (supplies on which the recipient charges VAT)",
        "P": {22: "Polje 31 + 41 (22%)", 9.5: "Polje 31 + 42 (9.5%)", 5: "Polje 31 + 42a (5%)"},
        "ACQ": {22: "Polje 32 + 23; input 41", 9.5: "Polje 32 + 24; input 42", 5: "Polje 32 + 24b; input 42a"},
        "RCEU": "Polje 32a + 23a / 24a / 24c; input 41 / 42 / 42a",
        "RCNE": "Polje 31 + 25 / 25a / 25b (self-assessment as recipient); input 41 / 42 / 42a",
        "DRC-P": "Polje 31a + 25 / 25a / 25b; input 41 / 42 / 42a",
        "IMP": "Polje 31 + input 41 / 42 / 42a (VAT paid at customs) or polje 26 (self-assessed import)",
    },
    # ------------------------------------------------------------------ Slovakia
    "SK": {
        "form": "Daňové priznanie k DPH (vzor MF/007833/2025-731)",
        "version": "Poučenie na vyplnenie DP k DPH za obdobia od 1. júla 2025 (in force in 2026); § 27 Act 222/2004 as of 1.1.2026",
        "url": "https://pfseform.financnasprava.sk/Formulare/Poucenia/DPHv25-poucenie.pdf",
        "additional_sources": [
        ],
        "note": "Riadky of the Slovak VAT return: § 27(2) = 19%, § 27(3) = 5%, basic = 23%. Control statement not modelled.",
        "S": {23: "Riadok 03 + 04 (23%)", 19: "Riadok 01 + 02 (19%)", 5: "Riadok 01a + 02a (5%)"},
        "S0": None,
        "EXM": "Riadok 13 (exempt supplies)",
        "WDT": "Riadok 13 + 14 (exempt intra-EU supply of goods) + súhrnný výkaz",
        "EXP": "Riadok 13 + 15 (exempt export)",
        "B2BEU": "No row in the VAT return per the poučenie (rows 13–15 cover exempt supplies only) – súhrnný výkaz",
        "OSS": "OSS return (separate)",
        "DRC-S": "No row for the supplier in the VAT return per the poučenie – kontrolný výkaz",
        "P": {23: "Riadok 19 (23%; from domestic suppliers also 21)", 19: "Riadok 18 (19%; also 20)", 5: "Riadok 18a (5%; also 20a)"},
        "ACQ": {23: "Riadok 07 + 08; input 19", 19: "Riadok 05 + 06; input 18", 5: "Riadok 05a + 06a; input 18a"},
        "RCEU": "Riadok 09b + 10b (23%; 09/10 19%, 09a/10a 5%); input 19 / 18 / 18a",
        "RCNE": "Riadok 09b + 10b (23%; 09/10 19%, 09a/10a 5%); input 19 / 18 / 18a",
        "DRC-P": "Riadok 09b + 10b (§ 69 (12), 23%); input 19",
        "IMP": "Riadok 22 / 22a / 23 (import VAT paid to customs) or 11c–11e + 12c–12e and input 23a–23c (§ 84a (3))",
        "HIST": "[historical rate {r}%] periods before 07/2025 used the previous DP DPH form; not mapped",
    },
}

KEY_BY_TREATMENT = {
    ("sale", "domestic"): "S", ("sale", "domestic_zero"): "S0", ("sale", "exempt"): "EXM",
    ("sale", "wdt"): "WDT", ("sale", "export"): "EXP", ("sale", "art_28b_sale"): "B2BEU",
    ("sale", "oss"): "OSS", ("sale", "domestic_reverse_charge"): "DRC-S",
    ("purchase", "domestic"): "P", ("purchase", "wnt"): "ACQ",
    ("purchase", "import_services_28b"): "RCEU", ("purchase", "import_services_third"): "RCNE",
    ("purchase", "domestic_reverse_charge"): "DRC-P", ("purchase", "import_goods"): "IMP",
}


def verified_box(cc: str, side: str, treatment: str, rate: float, historical: bool = False) -> str:
    """Return the verified box text, or raise KeyError if not mapped (so gaps fail loudly)."""
    form = FORMS[cc]
    if historical:
        if side == "purchase" and "HIST_P" in form:
            return form["HIST_P"].format(r=f"{rate:g}")
        if "HIST" not in form:
            raise KeyError(f"{cc}: no HIST text for historical {side} {rate}")
        return form["HIST"].format(r=f"{rate:g}")
    value = form[KEY_BY_TREATMENT[(side, treatment)]]
    if isinstance(value, dict):
        for key, text in value.items():
            if abs(float(key) - rate) < 1e-9:
                return text
        raise KeyError(f"{cc}: no box for {side}/{treatment} at {rate}%")
    if value is None:
        raise KeyError(f"{cc}: {side}/{treatment} has no box on the form")
    return value
