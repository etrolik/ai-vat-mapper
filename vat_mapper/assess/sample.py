"""Fictional SAP-like sample for the Intrastat assessment (v3.9.0).

Two company codes of one client, October-December 2026:

* NL01 - reference company code, Intrastat runs without findings.
* DE01 - the problematic German company code. Built-in issues (what the assessment should find):
  - billing type ZF2 and item category ZTAN never reach Intrastat (NL01 reports ZF2) -> customizing (inferred)
  - new plant DE20 never reaches Intrastat -> customizing (inferred)
  - returns to vendor (movement type 161) missing in Intrastat (NL01 reports them) -> customizing (inferred)
  - customer returns (RE / REN) reported with nature of transaction 11 instead of 21 -> customizing default (inferred)
  - material master at plant DE10: CN8 missing, net mass 0, supplementary unit missing, country of origin missing -> master data
  - two customers without VAT ID -> master data; VAT ID of customer C-AT01 not transferred to Intrastat -> relevant fields
  - region of origin / destination (Bundesland) empty on every DE01 Intrastat line -> relevant fields
  - Incoterms and mode of transport missing on some documents; cross-border sales with domestic tax code A0 -> transactional data

All numbers, names and VAT IDs are fictional.
"""

from __future__ import annotations

import random

import pandas as pd

REFERENCE, PROBLEM = "NL01", "DE01"
MONTHS = ["2026-10", "2026-11", "2026-12"]
HOME = {"NL01": "NL", "DE01": "DE"}
PLANTS = {"NL10": ("NL01", "NL1A", ""), "NL20": ("NL01", "NL2A", ""), "DE10": ("DE01", "DE1A", "02"), "DE20": ("DE01", "DE2A", "14")}

MATERIALS = [
    ("M-1001", "Hydraulic pump", "84136031", 12.5, "", "DE"),
    ("M-1002", "Control unit", "85371091", 1.2, "", "DE"),
    ("M-1003", "Laptop", "84713000", 2.1, "p/st", "CN"),
    ("M-1004", "Router", "85176200", 0.8, "p/st", "CN"),
    ("M-1005", "Steel tube", "73041910", 45.0, "", "DE"),
    ("M-1006", "Ball bearing", "84821010", 0.4, "", "SE"),
    ("M-1007", "Safety shoes", "64034000", 1.6, "pa", "PT"),
    ("M-1008", "Monitor", "85285210", 4.5, "p/st", "CN"),
    ("M-1009", "Power cable", "85444290", 3.0, "", "PL"),
    ("M-1010", "Hydraulic oil", "27101981", 18.0, "", "NL"),
    ("M-1011", "Valve", "84818081", 2.2, "", "IT"),
    ("M-1012", "Gearbox", "84834023", 35.0, "", "DE"),
]
SERVICE = ("S-9001", "Installation service")
GOODS = [m[0] for m in MATERIALS]
# material master gaps at plant DE10 (field -> materials)
DE10_GAPS = {"cn8": {"M-1009", "M-1012"}, "net_mass": {"M-1011"}, "supp_unit": {"M-1007"}, "origin": {"M-1003", "M-1008"}}

PARTNERS = [  # partner, role, country, VAT ID, name
    ("C-FR01", "customer", "FR", "FR11123456782", "Atelier Lumière SARL"), ("C-FR02", "customer", "FR", "", "Mécanique Durand"),
    ("C-IT01", "customer", "IT", "IT01234560157", "Officine Rossi Srl"), ("C-IT02", "customer", "IT", "", "Idraulica Bianchi"),
    ("C-PL01", "customer", "PL", "PL5250001233", "Hydro-Tech Sp. z o.o."), ("C-AT01", "customer", "AT", "ATU12345675", "Alpen Antriebe GmbH"),
    ("C-BE01", "customer", "BE", "BE0412345614", "Flandria Tools NV"), ("C-DE01", "customer", "DE", "DE123456788", "Nordmaschinen GmbH"),
    ("C-NL01", "customer", "NL", "NL001234560B01", "Polder Pompen BV"), ("C-DE09", "customer", "DE", "DE987654328", "Inland Handel GmbH"),
    ("C-NL09", "customer", "NL", "NL009876546B01", "Binnenland BV"), ("C-NL10", "customer", "NL", "NL001111115B01", "Demo Group NL01 (intercompany)"),
    ("C-DE10", "customer", "DE", "DE111111117", "Demo Group DE01 (intercompany)"),
    ("V-SE01", "vendor", "SE", "SE556012345601", "Nordic Bearings AB"), ("V-IT01", "vendor", "IT", "IT09876540155", "Valvole Milano SpA"),
    ("V-PL01", "vendor", "PL", "PL7770001200", "Kable Polska S.A."), ("V-CZ01", "vendor", "CZ", "CZ12345679", "Strojírny Brno s.r.o."),
    ("V-BE01", "vendor", "BE", "BE0498765486", "Antwerp Oils NV"), ("V-AT01", "vendor", "AT", "ATU87654324", "Steiermark Stahl AG"),
    ("V-DE09", "vendor", "DE", "DE222222220", "Lokal Lieferant GmbH"), ("V-NL09", "vendor", "NL", "NL002222292B01", "Lokale Leverancier BV"),
    ("V-NL10", "vendor", "NL", "NL001111115B01", "Demo Group NL01 (intercompany)"), ("V-DE10", "vendor", "DE", "DE111111117", "Demo Group DE01 (intercompany)"),
]
PARTNER = {p[0]: p for p in PARTNERS}
EU_CUSTOMERS = {"NL01": ["C-DE01", "C-FR01", "C-BE01", "C-PL01", "C-IT01", "C-AT01"],
                "DE01": ["C-NL01", "C-FR01", "C-FR02", "C-IT01", "C-IT02", "C-PL01", "C-AT01", "C-BE01"]}
EU_VENDORS = ["V-SE01", "V-IT01", "V-PL01", "V-CZ01", "V-BE01", "V-AT01"]
INCOTERMS = ["FCA", "DAP", "EXW", "CPT", "DDP"]


def material_master() -> pd.DataFrame:
    rows = []
    for plant in PLANTS:
        for matnr, desc, cn8, mass, supp, origin in MATERIALS:
            r = dict(MATNR=matnr, WERKS=plant, STAWN=cn8, NTGEW=mass, BEMEH=supp, HERKL=origin, MAKTX=desc)
            if plant == "DE10":
                for f, col in (("cn8", "STAWN"), ("net_mass", "NTGEW"), ("supp_unit", "BEMEH"), ("origin", "HERKL")):
                    if matnr in DE10_GAPS[f]:
                        r[col] = 0.0 if f == "net_mass" else ""
            rows.append(r)
        rows.append(dict(MATNR=SERVICE[0], WERKS=plant, STAWN="", NTGEW=0.0, BEMEH="", HERKL="", MAKTX=SERVICE[1]))
    return pd.DataFrame(rows)


def partner_master() -> pd.DataFrame:
    return pd.DataFrame([dict(PARTNER=p, ROLE=r, LAND1=c, STCEG=v, NAME1=n) for p, r, c, v, n in PARTNERS])


def _build():
    rng = random.Random(20261215)
    mm = material_master().set_index(["MATNR", "WERKS"])
    otc, stp, ist = [], [], []
    num = {"NL01": [90100000, 80100000, 50100000, 4500100000], "DE01": [90500000, 80500000, 50500000, 4500500000]}

    def nxt(cc, i):
        num[cc][i] += 1
        return str(num[cc][i])

    def day(m):
        return f"{m}-{rng.randint(1, 28):02d}"

    def int_line(cc, flow, period, refdoc, refitem, plant, mat, partner, value, qty, nature, mode, region, vat_override=None):
        m = mm.loc[(mat, plant)]
        vat = PARTNER[partner][3] if flow == "D" else ""
        if vat_override is not None:
            vat = vat_override
        ist.append(dict(BUKRS=cc, FLOW=flow, PERIOD=period, REFDOC=refdoc, REFITEM=refitem, STAWN=m["STAWN"], LAND1=PARTNER[partner][2],
                        STCEG=vat, HERKL=m["HERKL"], WERT=value, NTGEW=round(qty * float(m["NTGEW"]), 1),
                        MENGE_BES=qty if m["BEMEH"] else 0, EXART=nature, EXPVZ=mode, HERKR=region))

    def sale(cc, m, fkart, pstyv, plant, cust, mat=None, tax="A1", nature="11", reach=True, flow="D", inco=None, mode="3",
             int_nature=None, vat_override=None):
        mat = mat or rng.choice(GOODS)
        qty = rng.randint(2, 60)
        value = round(qty * rng.uniform(40, 900), 2)
        vb, dl = nxt(cc, 0), nxt(cc, 1)
        region = PLANTS[plant][2]
        inco = rng.choice(INCOTERMS) if inco is None else inco
        otc.append(dict(BUKRS=cc, VBELN_VF=vb, POSNR_VF="10", FKART=fkart, FKDAT=day(m), VBELN_VL=dl, PSTYV=pstyv, WERKS=plant,
                        VSTEL=PLANTS[plant][1], MATNR=mat, KUNWE=cust, LAND1=PARTNER[cust][2], MWSKZ=tax, NETWR=value, FKIMG=qty,
                        INCO1=inco, EXART=nature, EXPVZ=mode, HERKR=region))
        if reach:
            int_line(cc, flow, m, vb, "10", plant, mat, cust, value, qty, int_nature or nature, mode,
                     "" if cc == "DE01" else region, vat_override)

    def receipt(cc, m, bwart, pstyp, plant, vendor, mat=None, tax="V1", nature="11", reach=True, flow="A", mode="3"):
        mat = mat or rng.choice(GOODS)
        qty = rng.randint(5, 120)
        value = round(qty * rng.uniform(20, 600), 2)
        mb = nxt(cc, 2)
        region = PLANTS[plant][2]
        stp.append(dict(BUKRS=cc, EBELN=nxt(cc, 3), EBELP="10", PSTYP=pstyp, BWART=bwart, MBLNR=mb, ZEILE="1", BUDAT=day(m),
                        BELNR=str(5100000000 + rng.randint(1, 99999)), WERKS=plant, MATNR=mat, LIFNR=vendor, LAND1=PARTNER[vendor][2],
                        MWSKZ=tax, DMBTR=value, MENGE=qty, INCO1=rng.choice(INCOTERMS), EXART=nature, EXPVZ=mode, HERKR=region))
        if reach:
            int_line(cc, flow, m, mb, "1", plant, mat, vendor, value, qty, nature, mode, "" if cc == "DE01" else region)

    for m in MONTHS:
        # ---------------- NL01: reference company code (works)
        cc = "NL01"
        for _ in range(8):
            sale(cc, m, "F2", "TAN", rng.choice(["NL10", "NL20"]), rng.choice(EU_CUSTOMERS[cc]))
        for _ in range(3):
            sale(cc, m, "ZF2", "TAN", "NL10", rng.choice(EU_CUSTOMERS[cc]))
        for _ in range(2):
            sale(cc, m, "F8", "NLN", "NL10", "C-DE10", tax="", nature="31")
        sale(cc, m, "RE", "REN", "NL20", "C-FR01", nature="21", flow="A")
        sale(cc, m, "G2", "G2N", "NL10", "C-BE01", reach=False)
        for _ in range(2):
            sale(cc, m, "F2", "TAD", "NL10", "C-DE01", mat=SERVICE[0], tax="S1", reach=False)
        for _ in range(3):
            sale(cc, m, "F2", "TAN", "NL10", "C-NL09", tax="A0", reach=False)
        for _ in range(5):
            receipt(cc, m, "101", "0", rng.choice(["NL10", "NL20"]), rng.choice(EU_VENDORS))
        receipt(cc, m, "161", "0", "NL10", rng.choice(EU_VENDORS), nature="21", flow="D")
        receipt(cc, m, "101", "7", "NL10", "V-DE10", nature="31", tax="")
        for _ in range(2):
            receipt(cc, m, "101", "0", "NL20", "V-NL09", tax="V0", reach=False)
        # ---------------- DE01: problematic German company code
        cc = "DE01"
        for i in range(9):
            cust = EU_CUSTOMERS[cc][i % len(EU_CUSTOMERS[cc])]
            sale(cc, m, "F2", "TAN", "DE10", cust, inco="" if i % 5 == 0 else None, mode="" if i % 6 == 3 else "3",
                 vat_override="" if cust == "C-AT01" else None)
        sale(cc, m, "F2", "TAN", "DE10", "C-FR01", tax="A0")  # cross-border sale with a domestic tax code
        for _ in range(3):
            sale(cc, m, "ZF2", "TAN", "DE10", rng.choice(EU_CUSTOMERS[cc]), reach=False)
        for _ in range(2):
            sale(cc, m, "F2", "ZTAN", "DE10", rng.choice(EU_CUSTOMERS[cc]), reach=False)
        for _ in range(3):
            sale(cc, m, "F2", "TAN", "DE20", rng.choice(EU_CUSTOMERS[cc]), reach=False)
        for _ in range(2):
            sale(cc, m, "F8", "NLN", "DE10", "C-NL10", tax="", nature="31")
        sale(cc, m, "RE", "REN", "DE10", "C-FR01", nature="21", flow="A", int_nature="11")
        sale(cc, m, "G2", "G2N", "DE10", "C-AT01", reach=False)
        for _ in range(2):
            sale(cc, m, "F2", "TAD", "DE10", "C-NL01", mat=SERVICE[0], tax="S1", reach=False)
        for _ in range(3):
            sale(cc, m, "F2", "TAN", "DE10", "C-DE09", tax="A0", reach=False)
        for _ in range(5):
            receipt(cc, m, "101", "0", "DE10", rng.choice(EU_VENDORS))
        receipt(cc, m, "161", "0", "DE10", rng.choice(EU_VENDORS), nature="21", flow="D", reach=False)
        receipt(cc, m, "101", "7", "DE10", "V-NL10", nature="31", tax="")
        for _ in range(2):
            receipt(cc, m, "101", "0", "DE10", "V-DE09", tax="V0", reach=False)
    return pd.DataFrame(otc), pd.DataFrame(stp), pd.DataFrame(ist)


def load() -> dict[str, pd.DataFrame]:
    """The five extracts with SAP-like column names."""
    otc, stp, ist = _build()
    return {"otc": otc, "stp": stp, "intrastat": ist, "materials": material_master(), "partners": partner_master()}
