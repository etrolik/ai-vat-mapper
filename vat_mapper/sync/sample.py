"""SAP-like sample data for the VAT <-> Intrastat sync (v3.7.0) - deterministic, example data only.

Company PL01 (Poland) sells and buys goods in the EU; CZ01 is a small Czech entity below the arrivals threshold.
Analysis period October - December 2026, with a few documents in September 2026 and January 2027 so that
timing differences are visible. Every row carries a SCENARIO label (ignored by the engine) for the demo.
"""

from __future__ import annotations

import random
from pathlib import Path

import pandas as pd

DATA_DIR = Path(__file__).resolve().parent.parent.parent / "data" / "sync"
VAT_FILE = DATA_DIR / "sample_vat_register.csv"
INT_FILE = DATA_DIR / "sample_intrastat_report.csv"  # invoice-based (default); goods-movement files end in _goods
FLOW_FILE = DATA_DIR / "sample_doc_flow.csv"
PERIOD = ("2026-10", "2026-12")
SIM_MONTH = "2026-12"

MATERIALS = [  # MATNR, CN8, price EUR per unit, net kg per unit
    ("PMP-1001", "84137021", 1450.0, 38.5), ("VLV-2040", "84818085", 212.0, 4.2), ("MTR-3300", "85015220", 890.0, 21.0),
    ("CBL-0450", "85444995", 3.15, 0.21), ("BRG-7710", "84821010", 18.4, 0.65), ("PNL-5200", "85371098", 2340.0, 55.0),
    ("SNS-0090", "90262020", 145.0, 0.3), ("FLT-6600", "84212300", 36.0, 1.1), ("GBX-8100", "84834023", 1980.0, 64.0),
    ("SEA-0120", "40169300", 2.4, 0.05),
]
CUSTOMERS = {
    "DE": [("100201", "DE811234565"), ("100202", "DE297654327")], "FR": [("100301", "FR40303265045")],
    "CZ": [("100401", "CZ27082440")], "NL": [("100501", "NL853746333B01")], "IT": [("100601", "IT01234560108")],
    "SK": [("100701", "SK2020317068")], "AT": [("100801", "ATU13585627")],
}
VENDORS = {"DE": ("200201", "DE143593638"), "NL": ("200501", "NL004495445B01"), "IT": ("200601", "IT00743110157"),
           "SK": ("200701", "SK2020216748")}
VAT_COLS = ["BUKRS", "BELNR", "GJAHR", "BUZEI", "BLART", "BUDAT", "XBLNR", "VBELN", "EBELN", "FKART", "MWSKZ", "LAND1",
            "STCEG", "PARTNER", "HWBAS", "SCENARIO"]
INT_COLS = ["BUKRS", "VBELN_VL", "POSNR_VL", "MBLNR", "BWART", "WADAT_IST", "MATNR", "STAWN", "NTGEW", "STAT_VALUE", "FLOW",
            "LAND1", "EXART", "VBELN_VF", "EBELN", "XBLNR", "SCENARIO"]
FLOW_COLS = ["VBELV", "VBTYP_V", "VBELN", "VBTYP_N"]


class _Book:
    def __init__(self, seed: int = 7):
        self.rng = random.Random(seed)
        self.vat: list[dict] = []
        self.int: list[dict] = []
        self.flow: list[dict] = []
        self.n = {"rv": 90000100, "vf": 90010100, "vl": 80010100, "rt": 84000100, "gi": 4900010100, "gr": 5000010100,
                  "re": 5100000100, "po": 4500010100, "sa": 100000100, "inv": 100}

    def nxt(self, k: str) -> str:
        self.n[k] += 1
        return str(self.n[k])

    def items(self, k: int, target: float | None = None) -> list[tuple[str, str, float, float]]:
        """k random items -> (matnr, cn8, value, kg)."""
        out = []
        for m in self.rng.sample(MATERIALS, k):
            qty = self.rng.choice([2, 4, 5, 8, 10, 12, 20, 40, 100, 250]) if m[2] > 100 else self.rng.choice([200, 500, 1000, 2400])
            out.append((m[0], m[1], round(qty * m[2], 2), round(qty * m[3], 1)))
        if target:
            tot = sum(v for _m, _c, v, _k in out)
            out = [(m, c, round(v * target / tot, 2), kg) for m, c, v, kg in out]
            diff = round(target - sum(v for _m, _c, v, _k in out), 2)
            m, c, v, kg = out[-1]
            out[-1] = (m, c, round(v + diff, 2), kg)
        return out

    def vat_line(self, bukrs, belnr, date, xblnr, vbeln, ebeln, fkart, blart, tax, country, partner, vatid, value, scen, buzei=1, **extra):
        self.vat.append(dict(BUKRS=bukrs, BELNR=belnr.zfill(10), GJAHR=date[:4], BUZEI=str(buzei).zfill(3), BLART=blart, BUDAT=date,
                             XBLNR=xblnr, VBELN=vbeln, EBELN=ebeln, FKART=fkart, MWSKZ=tax, LAND1=country, STCEG=vatid,
                             PARTNER=partner, HWBAS=round(value, 2), SCENARIO=scen, **extra))

    def int_lines(self, bukrs, delivery, mblnr, bwart, date, items, flow, country, scen, exart="11", billing_ref="", ebeln="", xblnr=""):
        for i, (mat, cn8, value, kg) in enumerate(items, start=1):
            self.int.append(dict(BUKRS=bukrs, VBELN_VL=delivery, POSNR_VL=str(i * 10).zfill(6), MBLNR=mblnr, BWART=bwart, WADAT_IST=date,
                                 MATNR=mat, STAWN=cn8, NTGEW=kg, STAT_VALUE=round(value, 2), FLOW=flow, LAND1=country, EXART=exart,
                                 VBELN_VF=billing_ref, EBELN=ebeln, XBLNR=xblnr, SCENARIO=scen))

    def link(self, prev, ptype, nxt, ntype):
        self.flow.append(dict(VBELV=prev, VBTYP_V=ptype, VBELN=nxt, VBTYP_N=ntype))

    # -- building blocks -------------------------------------------------------------------------------------
    def sale(self, country, bill_date, deliveries, scen, tax="E1", fkart="F2", ref_on_int=False, vbfa=True, bukrs="PL01",
             int_country=None, int_value_factor=1.0, cust=0, int_offset=0.0, in_report=True):
        """deliveries: list of (goods-issue date, items). One invoice over all deliveries."""
        partner, vatid = CUSTOMERS[country][cust]
        vbeln, belnr = self.nxt("vf"), self.nxt("rv")
        xblnr = f"FV/{bill_date[:4]}/{bill_date[5:7]}/{self.nxt('inv')[-4:]}"
        total = sum(v for _d, its in deliveries for _m, _c, v, _k in its)
        self.vat_line(bukrs, belnr, bill_date, xblnr, vbeln, "", fkart, "RV", tax, country, partner, vatid, total, scen)
        dels = []
        for gi, its in deliveries:
            vl = self.nxt("vl")
            dels.append(vl)
            if vbfa:
                self.link(vl, "J", vbeln, "M")
            if in_report:
                its2 = [(m, c, round(v * int_value_factor, 2), k) for m, c, v, k in its]
                if int_offset:
                    m, c, v, k = its2[-1]
                    its2[-1] = (m, c, round(v + int_offset, 2), k)
                self.int_lines(bukrs, vl, self.nxt("gi"), "601", gi, its2, "D", int_country or country, scen,
                               billing_ref=vbeln if ref_on_int else "")
        return vbeln, belnr, dels

    def purchase(self, country, inv_date, gr_date, items, scen, po_on_int=True, xblnr_on_int=False, in_report=True, bukrs="PL01"):
        partner, vatid = VENDORS[country]
        po, belnr = self.nxt("po"), self.nxt("re")
        xblnr = f"{country}-INV-{self.nxt('inv')}"
        total = sum(v for _m, _c, v, _k in items)
        self.vat_line(bukrs, belnr, inv_date, xblnr, "", po, "", "RE", "V1", country, partner, vatid, total, scen)
        if in_report:
            self.int_lines(bukrs, "", self.nxt("gr"), "101", gr_date, items, "A", country, scen,
                           ebeln=po if po_on_int else "", xblnr=xblnr if xblnr_on_int else "")
        return po, belnr


def build(seed: int = 7) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    b = _Book(seed)
    rng = b.rng
    # 1) routine matched sales and purchases (fill the charts)
    plan = {"2026-10": ["DE", "DE", "FR", "CZ", "NL", "IT", "SK", "AT", "DE", "FR"],
            "2026-11": ["DE", "DE", "FR", "CZ", "NL", "IT", "SK", "DE", "CZ", "AT"],
            "2026-12": ["DE", "DE", "FR", "CZ", "NL", "IT", "SK", "AT", "DE", "NL"]}
    for month, countries in plan.items():
        for i, cc in enumerate(countries):
            day = 3 + 2 * i
            d = f"{month}-{day:02d}"
            b.sale(cc, d, [(d, b.items(rng.choice([1, 2, 3])))], "Matched", ref_on_int=(i % 3 == 0), cust=i % len(CUSTOMERS[cc]))
        for cc, day in (("DE", 6), ("NL", 14), ("IT", 21)):
            gr = f"{month}-{day:02d}"
            inv = f"{month}-{day + 2:02d}"
            b.purchase(cc, inv, gr, b.items(rng.choice([1, 2])), "Matched", po_on_int=(cc != "NL"), xblnr_on_int=(cc == "NL"))
    # rounding difference inside tolerance
    b.sale("DE", "2026-11-24", [("2026-11-24", b.items(2))], "Matched - rounding 0.40 EUR", int_offset=0.40)

    # 2) timing differences
    b.sale("DE", "2026-12-30", [("2027-01-04", b.items(2))], "Timing - invoice Dec, goods issue Jan", ref_on_int=True)
    b.sale("FR", "2026-12-02", [("2026-11-28", b.items(2))], "Timing - goods issue Nov, invoice Dec")
    b.sale("CZ", "2026-10-01", [("2026-09-29", b.items(1))], "Timing - goods issue Sep, invoice Oct")
    b.sale("IT", "2027-01-05", [("2026-12-29", b.items(2))], "Timing - goods issue Dec, invoice Jan")
    b.purchase("DE", "2026-12-03", "2026-11-27", b.items(1), "Timing - goods received Nov, purchase invoice Dec")

    # 3) only in VAT - services, triangulation, price correction
    for cc, d, v in (("FR", "2026-10-15", 12000.0), ("DE", "2026-11-12", 4850.0), ("NL", "2026-12-10", 7300.0)):
        p, vid = CUSTOMERS[cc][0]
        b.vat_line("PL01", b.nxt("rv"), d, f"FV/{d[:4]}/{d[5:7]}/{b.nxt('inv')[-4:]}", b.nxt("vf"), "", "F2", "RV", "S1", cc, p, vid, v,
                   "Only in VAT - services (engineering / commissioning)")
    vbeln, belnr, _ = b.sale("DE", "2026-12-08", [("2026-12-08", b.items(2))], "Matched - goods line of a mixed goods + service invoice")
    p, vid = CUSTOMERS["DE"][0]
    b.vat_line("PL01", belnr, "2026-12-08", b.vat[-1]["XBLNR"], vbeln, "", "F2", "RV", "S1", "DE", p, vid, 2600.0,
               "Only in VAT - service line on a mixed invoice (installation)", buzei=2)
    p, vid = VENDORS["DE"]
    b.vat_line("PL01", b.nxt("re"), "2026-11-20", f"DE-INV-{b.nxt('inv')}", "", b.nxt("po"), "", "RE", "V2", "DE", p, vid, 3900.0,
               "Only in VAT - services received (software support)")
    for cc, d, v in (("IT", "2026-11-18", 18500.0), ("SK", "2026-12-15", 9650.0)):
        p, vid = CUSTOMERS[cc][0]
        b.vat_line("PL01", b.nxt("rv"), d, f"FV/{d[:4]}/{d[5:7]}/{b.nxt('inv')[-4:]}", b.nxt("vf"), "", "F2", "RV", "T1", cc, p, vid, v,
                   "Only in VAT - triangulation (PL01 intermediary, goods go directly from DE)")
    # price correction: credit memo G2 referring to an invoice, no goods movement
    orig, _, _ = b.sale("DE", "2026-10-09", [("2026-10-09", b.items(2))], "Matched")
    p, vid = CUSTOMERS["DE"][0]
    cm = b.nxt("vf")
    b.vat_line("PL01", b.nxt("rv"), "2026-12-11", f"FK/2026/12/{b.nxt('inv')[-4:]}", cm, "", "G2", "RV", "E1", "DE", p, vid, -2400.0,
               "Only in VAT - price correction (credit memo, no goods movement)")
    b.link(orig, "M", cm, "O")
    p, vid = CUSTOMERS["FR"][0]
    dm = b.nxt("vf")
    b.vat_line("PL01", b.nxt("rv"), "2026-11-26", f"FD/2026/11/{b.nxt('inv')[-4:]}", dm, "", "L2", "RV", "E1", "FR", p, vid, 860.0,
               "Only in VAT - price correction (debit memo, no goods movement)")

    # 4) return (credit memo + return delivery reported as arrival) and repair
    p, vid = CUSTOMERS["CZ"][0]
    rcm, rt = b.nxt("vf"), b.nxt("rt")
    its = b.items(1, target=3150.0)
    b.vat_line("PL01", b.nxt("rv"), "2026-11-16", f"FK/2026/11/{b.nxt('inv')[-4:]}", rcm, "", "RE", "RV", "E1", "CZ", p, vid, -3150.0,
               "Return - credit memo for returned goods")
    b.link(rt, "T", rcm, "O")
    b.int_lines("PL01", rt, b.nxt("gr"), "651", "2026-11-13", its, "A", "CZ", "Return - returned goods reported as arrival (nature 21)", exart="21")
    b.int_lines("PL01", b.nxt("vl"), b.nxt("gi"), "Y41", "2026-12-04", b.items(1, target=6800.0), "D", "AT",
                "Only in Intrastat - goods sent for repair (no sale invoice)", exart="")
    p, vid = CUSTOMERS["AT"][0]
    b.vat_line("PL01", b.nxt("rv"), "2026-12-21", f"FV/2026/12/{b.nxt('inv')[-4:]}", b.nxt("vf"), "", "F2", "RV", "S1", "AT", p, vid, 950.0,
               "Only in VAT - repair service invoice")

    # 5) only in Intrastat - call-off stock, own-goods transfer, not yet invoiced
    b.int_lines("PL01", b.nxt("vl"), b.nxt("gi"), "631", "2026-11-09", b.items(2, target=22000.0), "D", "NL",
                "Only in Intrastat - transfer to call-off stock (VAT at call-off)")
    p, vid = CUSTOMERS["NL"][0]
    b.vat_line("PL01", b.nxt("rv"), "2026-12-17", f"FV/2026/12/{b.nxt('inv')[-4:]}", b.nxt("vf"), "", "F2", "RV", "E2", "NL", p, vid, 9000.0,
               "Only in VAT - call-off from call-off stock (goods reported in Intrastat earlier)")
    b.int_lines("PL01", b.nxt("vl"), b.nxt("gi"), "641", "2026-10-20", b.items(2, target=15400.0), "D", "DE",
                "Only in Intrastat - own-goods transfer to own warehouse in DE (deemed supply not in VAT register)")
    vl = b.nxt("vl")
    b.int_lines("PL01", vl, b.nxt("gi"), "641", "2026-12-14", b.items(1, target=8200.0), "D", "SK", "Matched - own-goods transfer with internal VAT document")
    b.vat_line("PL01", b.nxt("sa"), "2026-12-14", vl, "", "", "", "SA", "E1", "SK", "PL01-SK", "SK4120098763", 8200.0,
               "Matched - own-goods transfer with internal VAT document")
    so, vl = "10" + b.nxt("inv").zfill(6), b.nxt("vl")
    b.link(so, "C", vl, "J")
    b.int_lines("PL01", vl, b.nxt("gi"), "601", "2026-12-30", b.items(2), "D", "FR", "Only in Intrastat - goods issued 30 Dec, not invoiced yet")

    # 6) below threshold: CZ01 arrivals (not obliged)
    for cc, d in (("DE", "2026-10-12"), ("SK", "2026-11-05"), ("DE", "2026-12-09")):
        b.purchase(cc, d, d, b.items(1), "Below threshold - CZ01 arrivals not obliged", in_report=False, bukrs="CZ01")

    # 7) differences to investigate
    b.sale("SK", "2026-10-22", [("2026-10-22", b.items(2, target=41000.0))], "Value mismatch - statistical value incl. freight / wrong price",
           int_value_factor=44250.0 / 41000.0)
    b.sale("DE", "2026-11-10", [("2026-11-10", b.items(2))], "Country difference - customer VAT ID DE, goods shipped to AT", int_country="AT", cust=1)
    b.sale("FR", "2026-12-07", [("2026-11-25", b.items(2, target=18000.0)), ("2026-12-03", b.items(1, target=12000.0))],
           "Several deliveries to one invoice (goods issue Nov + Dec)", ref_on_int=True)
    # one delivery billed in two invoices (Oct + Nov)
    p, vid = CUSTOMERS["IT"][0]
    vl, its = b.nxt("vl"), b.items(2, target=25000.0)
    b.int_lines("PL01", vl, b.nxt("gi"), "601", "2026-10-26", its, "D", "IT", "One delivery billed in two invoices (Oct + Nov)")
    for d, v in (("2026-10-28", 15000.0), ("2026-11-04", 10000.0)):
        vb = b.nxt("vf")
        b.vat_line("PL01", b.nxt("rv"), d, f"FV/{d[:4]}/{d[5:7]}/{b.nxt('inv')[-4:]}", vb, "", "F2", "RV", "E1", "IT", p, vid, v,
                   "One delivery billed in two invoices (Oct + Nov)")
        b.link(vl, "J", vb, "M")
    b.sale("NL", "2026-11-19", [("2026-11-19", b.items(2, target=7700.0))], "Missing in Intrastat - delivery not picked up by the Intrastat report",
           in_report=False)
    # Intrastat line refers to a billing document that is not in the intra-EU VAT extract (posted with a domestic code)
    b.int_lines("PL01", b.nxt("vl"), b.nxt("gi"), "601", "2026-12-16", b.items(1, target=9900.0), "D", "DE",
                "Missing in VAT - billing document posted with a domestic tax code", billing_ref=b.nxt("vf"))
    # arrival without references in the report + purchase invoice whose PO is not in the report -> suggested match
    its = b.items(1, target=12340.0)
    b.purchase("NL", "2026-10-29", "2026-10-27", its, "No document link - suggested match on country, value and date", in_report=False)
    b.int_lines("PL01", "", b.nxt("gr"), "101", "2026-10-27", its, "A", "NL", "No document link - suggested match on country, value and date")

    vat = pd.DataFrame(b.vat, columns=VAT_COLS)
    intr = pd.DataFrame(b.int, columns=INT_COLS)
    flow = pd.DataFrame(b.flow, columns=FLOW_COLS)
    return vat, intr, flow


# ---------------------------------------------------------------------------------------------------------------
# Invoice-based Intrastat (SAP standard, v3.7.1): the Intrastat report is built from invoiced billing documents
# (VBRK / VBRP; arrivals from MIRO vendor invoices), so every line carries its billing document and the period is the
# billing / posting period - the same invoices as in the VAT register.
# ---------------------------------------------------------------------------------------------------------------
INV_INT_COLS = ["BUKRS", "VBELN_VF", "POSNR_VF", "FKART", "FKDAT", "VBELN_VL", "BWART", "MATNR", "STAWN", "NTGEW", "STAT_VALUE",
                "FLOW", "LAND1", "EXART", "EBELN", "XBLNR", "WERKS", "NETWR", "INCO1", "FKIMG", "WAERK", "KURRF", "SCENARIO"]
# v3.8.0: the invoice-based VAT extract also carries plant, currency, exchange rate and (when the report joins VBRP) quantity
INV_VAT_COLS = VAT_COLS[:-1] + ["WERKS", "WAERS", "KURSF", "MENGE", "SCENARIO"]
_MAT = {m[0]: m for m in MATERIALS}


def _qty(mat: str, value: float, kg: float) -> float:
    m = _MAT.get(mat)
    if not m:
        return 0.0
    return float(max(1, round(kg / m[3]))) if kg > 0 else float(max(1, round(value / m[2])))


def _inv_lines(b, bukrs, vbeln, fkart, date, items, flow, country, scen, exart="11", deliveries=(), bwart="", ebeln="", xblnr="",
               invoice_values=None, qtys=None, inco=None, cur="EUR", rate=1.0, plant="PL10", posnr=None):
    """Invoice-based Intrastat lines. NETWR = invoice value of the item in EUR (stat. value unless freight / insurance is added)."""
    dels = list(deliveries) or [""]
    for n, (mat, cn8, value, kg) in enumerate(items, start=1):
        inv = round(value if invoice_values is None else invoice_values[n - 1], 2)
        b.int.append(dict(BUKRS=bukrs, VBELN_VF=vbeln, POSNR_VF=str((posnr[n - 1] if posnr else n) * 10).zfill(6), FKART=fkart, FKDAT=date,
                          VBELN_VL=dels[(n - 1) % len(dels)], BWART=bwart, MATNR=mat, STAWN=cn8, NTGEW=kg, STAT_VALUE=round(value, 2), FLOW=flow,
                          LAND1=country, EXART=exart, EBELN=ebeln, XBLNR=xblnr, WERKS=plant, NETWR=inv,
                          INCO1=inco or ("FCA" if flow == "D" else "DAP"), FKIMG=qtys[n - 1] if qtys else _qty(mat, value, kg), WAERK=cur,
                          KURRF=f"{rate:.5f}", SCENARIO=scen))


def build_invoice(seed: int = 7) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    b = _Book(seed)
    rng = b.rng

    def sale(cc, d, items, scen, tax="E1", fkart="F2", cust=0, int_country=None, factor=1.0, offset=0.0, drop=0, in_report=True,
             bukrs="PL01", post_date=None, deliveries=1, blank_cn8=False, drop_item=0, invoice_values=None, inco=None):
        partner, vatid = CUSTOMERS[cc][cust]
        vbeln, belnr = b.nxt("vf"), b.nxt("rv")
        xblnr = f"FV/{d[:4]}/{d[5:7]}/{b.nxt('inv')[-4:]}"
        b.vat_line(bukrs, belnr, post_date or d, xblnr, vbeln, "", fkart, "RV", tax, cc, partner, vatid, sum(v for _m, _c, v, _k in items), scen)
        dels = [b.nxt("vl") for _ in range(deliveries)]
        for vl in dels:
            b.link(vl, "J", vbeln, "M")
        if in_report:
            its = [(m, c, round(v * factor, 2), k) for m, c, v, k in items]
            if offset:
                m, c, v, k = its[-1]
                its[-1] = (m, c, round(v + offset, 2), k)
            if drop:
                its = its[:-drop]
            pos = None
            if drop_item:  # billing item left out of the report: item numbering keeps the gap (e.g. 10, 30)
                pos = [n for n in range(1, len(its) + 1) if n != drop_item]
                its = [x for n, x in enumerate(its, start=1) if n != drop_item]
            if blank_cn8:
                m, c, v, k = its[0]
                its[0] = (m, "", v, 0.0)
            _inv_lines(b, bukrs, vbeln, fkart, d, its, "D", int_country or cc, scen, deliveries=dels, posnr=pos,
                       invoice_values=invoice_values, inco=inco)
        return vbeln, belnr

    def purchase(cc, d, items, scen, in_report=True, bukrs="PL01", po_on_int=True):
        partner, vatid = VENDORS[cc]
        po, belnr = b.nxt("po"), b.nxt("re")
        xblnr = f"{cc}-INV-{b.nxt('inv')}"
        b.vat_line(bukrs, belnr, d, xblnr, "", po, "", "RE", "V1", cc, partner, vatid, sum(v for _m, _c, v, _k in items), scen)
        if in_report:  # arrival from the MIRO vendor invoice: purchase order + supplier invoice number
            _inv_lines(b, bukrs, "", "", d, items, "A", cc, scen, ebeln=po if po_on_int else "", xblnr=xblnr)
        return po

    def doc(cc, d, tax, value, scen, fkart="F2", blart="RV", prefix="FV", ref=None):
        p, vid = CUSTOMERS[cc][0]
        vb = b.nxt("vf")
        b.vat_line("PL01", b.nxt("rv"), d, ref or f"{prefix}/{d[:4]}/{d[5:7]}/{b.nxt('inv')[-4:]}", vb, "", fkart, blart, tax, cc, p, vid, value, scen)
        return vb

    plan = {"2026-10": ["DE", "DE", "FR", "CZ", "NL", "IT", "SK", "AT", "DE", "FR"],
            "2026-11": ["DE", "DE", "FR", "CZ", "NL", "IT", "SK", "DE", "CZ", "AT"],
            "2026-12": ["DE", "DE", "FR", "CZ", "NL", "IT", "SK", "AT", "DE", "NL"]}
    for month, countries in plan.items():
        for k, cc in enumerate(countries):
            d = f"{month}-{3 + 2 * k:02d}"
            sale(cc, d, b.items(rng.choice([1, 2, 3])), "Matched", cust=k % len(CUSTOMERS[cc]))
        for cc, day in (("DE", 8), ("NL", 16), ("IT", 23)):
            purchase(cc, f"{month}-{day:02d}", b.items(rng.choice([1, 2])), "Matched", po_on_int=(cc != "NL"))
    sale("DE", "2026-11-24", b.items(2), "Matched - rounding 0.40 EUR", offset=0.40)
    sale("FR", "2026-12-07", b.items(2, target=30000.0), "Matched - one invoice covering two deliveries", deliveries=2)

    # only in VAT - services, triangulation, value-only corrections
    for cc, d, v in (("FR", "2026-10-15", 12000.0), ("DE", "2026-11-12", 4850.0), ("NL", "2026-12-10", 7300.0)):
        doc(cc, d, "S1", v, "Only in VAT - services (engineering / commissioning)")
    vbeln, belnr = sale("DE", "2026-12-08", b.items(2), "Matched - goods line of a mixed goods + service invoice")
    p, vid = CUSTOMERS["DE"][0]
    b.vat_line("PL01", belnr, "2026-12-08", b.vat[-1]["XBLNR"], vbeln, "", "F2", "RV", "S1", "DE", p, vid, 2600.0,
               "Only in VAT - service line on a mixed invoice (installation)", buzei=2)
    pv, vv = VENDORS["DE"]
    b.vat_line("PL01", b.nxt("re"), "2026-11-20", f"DE-INV-{b.nxt('inv')}", "", b.nxt("po"), "", "RE", "V2", "DE", pv, vv, 3900.0,
               "Only in VAT - services received (software support)")
    for cc, d, v in (("IT", "2026-11-18", 18500.0), ("SK", "2026-12-15", 9650.0)):
        doc(cc, d, "T1", v, "Only in VAT - triangulation (PL01 intermediary, goods go directly from DE)")
    orig, _ = sale("DE", "2026-10-09", b.items(2), "Matched")
    cm = doc("DE", "2026-12-11", "E1", -2400.0, "Only in VAT - price correction (credit memo G2, value only, not Intrastat-relevant)", fkart="G2", prefix="FK")
    b.link(orig, "M", cm, "O")
    doc("FR", "2026-11-26", "E1", 860.0, "Only in VAT - price correction (debit memo L2, value only)", fkart="L2", prefix="FD")

    # return: returns credit memo RE -> Intrastat arrival from the same billing document (nature 21)
    rcm = doc("CZ", "2026-11-16", "E1", -3150.0, "Return - returns credit memo RE with Intrastat arrival (nature 21)", fkart="RE", prefix="FK")
    _inv_lines(b, "PL01", rcm, "RE", "2026-11-16", b.items(1, target=3150.0), "A", "CZ",
               "Return - returns credit memo RE with Intrastat arrival (nature 21)", exart="21", bwart="651")
    # repair: goods sent for repair on a pro-forma invoice (F8), repair service invoiced later
    _inv_lines(b, "PL01", b.nxt("vf"), "F8", "2026-12-04", b.items(1, target=6800.0), "D", "AT",
               "Pro-forma F8 - goods sent for repair (no sale)", exart="", bwart="Y41", deliveries=[b.nxt("vl")])
    doc("AT", "2026-12-21", "S1", 950.0, "Only in VAT - repair service invoice")
    # call-off stock: transfer on a pro-forma (F8), VAT supply at call-off
    _inv_lines(b, "PL01", b.nxt("vf"), "F8", "2026-11-09", b.items(2, target=22000.0), "D", "NL",
               "Pro-forma F8 - transfer to call-off stock (VAT at call-off)", bwart="631", deliveries=[b.nxt("vl")])
    doc("NL", "2026-12-17", "E2", 9000.0, "Only in VAT - call-off from call-off stock (goods reported at transfer)")
    # own-goods transfer: pro-forma F8 in Intrastat + internal VAT document (deemed intra-EU supply) referring to it
    pf = b.nxt("vf")
    _inv_lines(b, "PL01", pf, "F8", "2026-12-14", b.items(1, target=8200.0), "D", "SK",
               "Matched - own-goods transfer: pro-forma F8 + internal VAT document", bwart="641", deliveries=[b.nxt("vl")])
    b.vat_line("PL01", b.nxt("sa"), "2026-12-14", pf, "", "", "", "SA", "E1", "SK", "PL01-SK", "SK4120098763", 8200.0,
               "Matched - own-goods transfer: pro-forma F8 + internal VAT document")
    # below threshold
    for cc, d in (("DE", "2026-10-12"), ("SK", "2026-11-05"), ("DE", "2026-12-09")):
        purchase(cc, d, b.items(1), "Below threshold - CZ01 arrivals not obliged", in_report=False, bukrs="CZ01")
    # differences to investigate
    its = b.items(2, target=41000.0)
    sale("SK", "2026-10-22", its, "Value mismatch - statistical value incl. freight vs invoice value", factor=44250.0 / 41000.0,
         invoice_values=[v for _m, _c, v, _k in its], inco="EXW")
    sale("DE", "2026-11-10", b.items(2), "Country difference - customer VAT ID DE, goods shipped to AT (ship-to master data)", int_country="AT", cust=1)
    sale("IT", "2026-11-17", b.items(3, target=21000.0), "Missing line - material without commodity code (MARC-STAWN) left out of the report", drop_item=2)
    sale("FR", "2026-12-02", b.items(2), "Master data - CN8 and net mass empty on the Intrastat line", blank_cn8=True)
    sale("NL", "2026-11-19", b.items(2, target=7700.0), "Missing in Intrastat - billing type not Intrastat-relevant in customizing", in_report=False, fkart="ZF2")
    vb_dom = b.nxt("vf")
    _inv_lines(b, "PL01", vb_dom, "F2", "2026-12-16", b.items(1, target=9900.0), "D", "DE",
               "Missing in VAT - billing document posted with a domestic tax code", deliveries=[b.nxt("vl")])
    sale("IT", "2026-12-31", b.items(1, target=4800.0), "Period difference - billing date 31 Dec, posted to accounting 4 Jan", post_date="2027-01-04")
    its = b.items(1, target=12340.0)
    purchase("NL", "2026-10-29", its, "No document link - manual Intrastat line, suggested match", in_report=False)
    _inv_lines(b, "PL01", "", "", "2026-10-29", its, "A", "NL", "No document link - manual Intrastat line, suggested match")

    # ---- v3.8.0: scenarios for the automatic diagnosis (appended so the random items above stay unchanged) ----
    # the 'Missing in VAT' billing document of December is in the full VAT register with the domestic tax code A1
    p, vid = CUSTOMERS["DE"][0]
    b.vat_line("PL01", b.nxt("rv"), "2026-12-16", f"FV/2026/12/{b.nxt('inv')[-4:]}", vb_dom, "", "F2", "RV", "A1", "DE", p, vid, 9900.0,
               "Domestic tax code A1 on an intra-EU invoice (VAT side of the Missing in VAT line)")
    pmp, mtr, pnl, gbx, vlv = (_MAT[k] for k in ("PMP-1001", "MTR-3300", "PNL-5200", "GBX-8100", "VLV-2040"))
    # quantity: 10 motors billed, the Intrastat line was edited to 8
    vb, _ = sale("DE", "2026-10-20", [(mtr[0], mtr[1], 8900.0, 210.0)], "Value difference - quantity: Intrastat line edited to 8 of 10 billed units",
                 in_report=False)
    b.vat[-1]["MENGE"] = 10.0
    _inv_lines(b, "PL01", vb, "F2", "2026-10-20", [(mtr[0], mtr[1], 7120.0, 168.0)], "D", "DE",
               "Value difference - quantity: Intrastat line edited to 8 of 10 billed units", qtys=[8.0], deliveries=[b.flow[-1]["VBELV"]])
    # price: 4 % discount condition on the invoice, Intrastat took the gross price
    vb, _ = sale("FR", "2026-11-13", [(pnl[0], pnl[1], 11232.0, 275.0)], "Value difference - price: discount condition not in the Intrastat value",
                 in_report=False)
    b.vat[-1]["MENGE"] = 5.0
    _inv_lines(b, "PL01", vb, "F2", "2026-11-13", [(pnl[0], pnl[1], 11700.0, 275.0)], "D", "FR",
               "Value difference - price: discount condition not in the Intrastat value", qtys=[5.0], deliveries=[b.flow[-1]["VBELV"]])
    # FX: USD invoice, VAT converted at the posting-date rate, Intrastat at the billing-document rate
    vb, _ = sale("SK", "2026-11-25", [(gbx[0], gbx[1], 55260.0, 1792.0)], "Value difference - FX rate: USD invoice, different rates in VAT and Intrastat",
                 in_report=False)
    b.vat[-1].update(WAERS="USD", KURSF="0.92100")
    _inv_lines(b, "PL01", vb, "F2", "2026-11-25", [(gbx[0], gbx[1], 55590.0, 1792.0)], "D", "SK",
               "Value difference - FX rate: USD invoice, different rates in VAT and Intrastat", cur="USD", rate=0.9265, deliveries=[b.flow[-1]["VBELV"]])
    # flow: sales invoice posted with the acquisition tax code V1
    sale("CZ", "2026-10-27", [(pmp[0], pmp[1], 5800.0, 154.0)], "Flow difference - sales invoice F2 posted with the acquisition tax code V1", tax="V1")
    # plant not Intrastat-relevant: new warehouse PL30
    sale("DE", "2026-11-26", [(vlv[0], vlv[1], 6360.0, 126.0)], "Missing in Intrastat - plant PL30 (new warehouse) not flagged Intrastat-relevant",
         in_report=False, cust=1)
    b.vat[-1]["WERKS"] = "PL30"
    # billing document never released to accounting: in the Intrastat report, no accounting document
    vb, dl = b.nxt("vf"), b.nxt("vl")
    b.link(dl, "J", vb, "M")
    _inv_lines(b, "PL01", vb, "F2", "2026-11-27", [(pmp[0], pmp[1], 4350.0, 115.5)], "D", "AT",
               "Missing in VAT - billing document not released to accounting (posting block)", deliveries=[dl])

    vat = pd.DataFrame(b.vat, columns=INV_VAT_COLS)
    sales = vat["BLART"] == "RV"
    vat["WERKS"] = vat["WERKS"].fillna(sales.map({True: "PL10", False: ""}))
    vat["WAERS"] = vat["WAERS"].fillna("EUR")
    vat["KURSF"] = vat["KURSF"].fillna("1.00000")
    vat["MENGE"] = vat["MENGE"].astype(object).where(vat["MENGE"].notna(), "")
    intr = pd.DataFrame(b.int, columns=INV_INT_COLS)
    flow = pd.DataFrame(b.flow, columns=FLOW_COLS)
    return vat, intr, flow


MODES = ("invoice", "goods")


def _files(mode: str, directory: Path = DATA_DIR) -> tuple[Path, Path, Path]:
    sfx = "" if mode == "invoice" else "_goods"
    return (directory / f"sample_vat_register{sfx}.csv", directory / f"sample_intrastat_report{sfx}.csv", directory / f"sample_doc_flow{sfx}.csv")


def build_mode(mode: str = "invoice", seed: int = 7):
    return build_invoice(seed) if mode == "invoice" else build(seed)


def write(directory: Path = DATA_DIR) -> dict:
    directory.mkdir(parents=True, exist_ok=True)
    out = {}
    for mode in MODES:
        frames = build_mode(mode)
        for frame, path in zip(frames, _files(mode, directory)):
            frame.to_csv(path, index=False)
        out[mode] = tuple(len(f) for f in frames)
    return out


def load(mode: str = "invoice") -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    paths = _files(mode)
    if not all(p.exists() for p in paths):
        return build_mode(mode)
    kw = dict(dtype=str, keep_default_na=False)
    return tuple(pd.read_csv(p, **kw) for p in paths)
