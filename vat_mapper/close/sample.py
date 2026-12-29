"""Fictional month-end sample (period 2026-11) for two company codes.

DE01 reuses the EC Sales List sample (vat_mapper.esl.sample) and adds purchases and VAT GL postings.
NL01 is a mostly clean second entity. All companies, documents and amounts are invented.
"""

from __future__ import annotations

import pandas as pd

from vat_mapper.close import fields as FL
from vat_mapper.esl import sample as esl_sample

PERIOD = "2026-11"

_DE_CODES = {"A0_ICS": "UAIGL", "AS_RC": "UA21", "AT_TRI": "UATRI", "A1_19": "UA19", "AE_EXP": "UAEXP", "OSS_FR": "UAOSS"}
_RATES = {"UA19": 0.19, "VS19": 0.19, "VSIGE19": 0.19, "NL-S21": 0.21, "NL-P21": 0.21}
_ACCOUNTS = {("DE01", "output"): "175000", ("DE01", "input"): "154000", ("NL01", "output"): "1510", ("NL01", "input"): "1520"}

# Sample free texts are kept in both languages so that the demo follows the selected language.
TEXTS = {
    "sensors": ("Industrial sensors for production lines", "Czujniki przemysłowe do linii produkcyjnych"),
    "valves": ("Control valves for process equipment", "Zawory regulacyjne do urządzeń procesowych"),
    "plc": ("PLC control cabinets", "Szafy sterownicze PLC"),
    "pumps": ("Hydraulic pumps for machinery", "Pompy hydrauliczne do maszyn"),
    "parts": ("Gearbox spare parts", "Części zamienne do przekładni"),
    "scada": ("Remote SCADA engineering services", "Zdalne usługi inżynieryjne SCADA"),
    "soft": ("Annual software maintenance", "Roczna opieka serwisowa oprogramowania"),
    "tri": ("Triangular supply of machine parts CZ to IT", "Dostawa trójstronna części maszyn CZ do IT"),
    "dom": ("Control cabinets for domestic customer", "Szafy sterownicze dla klienta krajowego"),
    "exp": ("Machine components exported to Switzerland", "Komponenty maszyn wyeksportowane do Szwajcarii"),
    "b2c": ("Sensor kit sold online to a consumer", "Zestaw czujników sprzedany online konsumentowi"),
    "steel": ("Steel housings for control cabinets", "Stalowe obudowy szaf sterowniczych"),
    "cable": ("Industrial cable assemblies", "Przemysłowe wiązki kablowe"),
    "motors": ("Electric motors for conveyor drives", "Silniki elektryczne do napędów przenośników"),
    "pay": ("Payment to the tax office", "Płatność do urzędu skarbowego"),
    "pay_x": ("Overpayment of the October VAT return; to be offset against the November liability.",
              "Nadpłata za październikową deklarację VAT; do zaliczenia na poczet zobowiązania za listopad."),
    "def": ("Input VAT deferred to December", "VAT naliczony odroczony na grudzień"),
    "def_x": ("Supplier invoice received after the cut-off; deduction claimed in the December return.",
              "Faktura dostawcy otrzymana po dacie granicznej; odliczenie w deklaracji za grudzień."),
    "man": ("Manual journal on the output VAT account", "Ręczne księgowanie na koncie VAT należnego"),
    "corr": ("Correction of the September return", "Korekta deklaracji za wrzesień"),
    "corr_x": ("Adjustment from the amended September return, cleared with the next assessment notice.",
               "Korekta wynikająca ze zmienionej deklaracji za wrzesień, rozliczana z kolejną decyzją."),
    "old": ("Settled payment for September", "Rozliczona płatność za wrzesień"),
}


def text(value, lang: str = "en"):
    """Resolve a sample text token '@key'; any other value is returned unchanged."""
    if isinstance(value, str) and value.startswith("@") and value[1:] in TEXTS:
        return TEXTS[value[1:]][1 if lang == "pl" else 0]
    return value


def localize(frame: pd.DataFrame, lang: str) -> pd.DataFrame:
    out = frame.copy()
    for c in ("description", "explanation"):
        if c in out:
            out[c] = out[c].map(lambda v: text(v, lang))
    return out


def _v(cc, doc, day, side, supply, code, partner, pc, vat, desc, net, kind="", cust="B2B"):
    return {"company_code": cc, "reporting_country": cc[:2], "document_no": doc, "line_no": "1", "posting_date": f"{PERIOD}-{day:02d}",
            "side": side, "supply_type": supply, "customer_type": cust, "tax_code": code, "vat_kind": kind, "partner": partner,
            "partner_country": pc, "vat_id": vat, "description": "@" + desc, "net_amount": float(net),
            "vat_amount": round(net * _RATES.get(code, 0.0), 2), "currency": "EUR"}


def vat_report() -> pd.DataFrame:
    descs = ["sensors", "valves", "plc", "pumps", "parts", "scada", "soft", "tri", "dom", "exp", "b2c"]
    rows = []
    for r, d in zip(esl_sample.sample_sales_lines().to_dict("records"), descs):
        tri = r["transaction_type"] == "triangulation"
        rows.append(_v("DE01", r["document_number"], int(r["posting_date"][-2:]), "sale", "goods" if tri else r["transaction_type"],
                       _DE_CODES[r["vat_code"]], r["customer_name"], r["customer_country"], r["customer_vat_id"], d, r["net_amount"],
                       "triangulation" if tri else "", r["customer_type"]))
    rows += [
        _v("DE01", "INV-2026-1112", 28, "sale", "goods", "UA19", "Hamburg Antriebe GmbH", "DE", "DE987654328", "motors", 120000),
        # deliberate defect: domestic code on a B2B dispatch to Austria
        _v("DE01", "INV-2026-1113", 29, "sale", "goods", "UA19", "Wien Technik GmbH", "AT", "ATU12345675", "valves", 8000),
        _v("DE01", "AP-2026-2201", 6, "purchase", "goods", "VS19", "Ruhr Stahl GmbH", "DE", "DE987654328", "steel", 60000),
        _v("DE01", "AP-2026-2202", 13, "purchase", "goods", "VS19", "Kabelwerk Nord GmbH", "DE", "DE987654328", "cable", 25000),
        _v("DE01", "AP-2026-2203", 20, "purchase", "goods", "VSIGE19", "Milano Componenti S.r.l.", "IT", "IT01234560157", "motors", 20000),
        _v("NL01", "NL-INV-501", 5, "sale", "goods", "NL-WDT", "Antwerp Logistics NV", "BE", "BE0123456749", "pumps", 54000),
        _v("NL01", "NL-INV-502", 12, "sale", "goods", "NL-S21", "Utrecht Industrie BV", "NL", "NL123456782B01", "dom", 90000),
        _v("NL01", "NL-INV-503", 18, "sale", "services", "NL-B2BEU", "Atelier Lyon SAS", "FR", "FR11123456782", "soft", 12000),
        _v("NL01", "NL-AP-701", 9, "purchase", "goods", "NL-P21", "Eindhoven Parts BV", "NL", "NL123456782B01", "cable", 40000),
    ]
    return FL.normalize(pd.DataFrame(rows), "vat", FL.identity("vat"))


def _i(cc, doc, day, flow, pc, vat, cn8, mat, kg, value):
    return {"company_code": cc, "document_no": doc, "movement_date": f"{PERIOD}-{day:02d}", "flow": flow, "partner_country": pc,
            "vat_id": vat, "cn8": cn8, "material": mat, "net_kg": float(kg), "value": float(value), "nature": "11"}


def intrastat_report() -> pd.DataFrame:
    vat = vat_report().set_index("document_no")
    rows = []
    for n, r in enumerate(esl_sample.sample_intrastat_dispatches().to_dict("records"), start=1):
        day = vat.loc[r["document_number"], "posting_date"].day
        cn8 = "84109000" if r["document_number"] == "INV-2026-1104" else r["cn8"]  # deliberate defect: expired CN code
        rows.append(_i("DE01", r["document_number"], day, "D", r["destination_country"], r["partner_vat_id"], cn8, f"MAT-{100 + n}",
                       0 if not cn8 else 150 * n, r["invoice_value"]))
    rows += [
        _i("DE01", "AP-2026-2203", 20, "A", "IT", "IT01234560157", "85015220", "MAT-201", 640, 20000),
        _i("NL01", "NL-INV-501", 5, "D", "BE", "BE0123456749", "84135069", "MAT-301", 900, 54000),
    ]
    return FL.normalize(pd.DataFrame(rows), "intrastat", FL.identity("intrastat"))


def _g(cc, side, doc, date, ptype, amount, desc, code="", owner="", status="", expl="", clearing=""):
    return {"company_code": cc, "gl_account": _ACCOUNTS[(cc, side)], "document_no": doc, "posting_date": date, "vat_side": side,
            "tax_code": code, "posting_type": ptype, "amount": float(amount), "currency": "EUR", "description": desc,
            "clearing_doc": clearing, "owner": owner, "status": status, "explanation": "@" + expl if expl else ""}


def gl_postings() -> pd.DataFrame:
    rows = []
    for r in vat_report().to_dict("records"):
        if not r["vat_amount"]:
            continue
        sides = ["input", "output"] if r["tax_code"] == "VSIGE19" else ["output" if r["side"] == "sale" else "input"]
        for s in sides:
            amt = r["vat_amount"] - (950.0 if r["document_no"] == "AP-2026-2202" else 0.0)  # deliberate defect
            rows.append(_g(r["company_code"], s, r["document_no"], r["posting_date"].strftime("%Y-%m-%d"), "invoice", amt, r["description"], r["tax_code"]))
    rows += [
        _g("DE01", "output", "GL-100231", "2026-11-10", "payment", -1850, "@pay", owner="Treasury", status="explained", expl="pay_x"),
        _g("DE01", "input", "GL-100245", "2026-11-30", "deferred", 3420, "@def", owner="Accounts Payable", status="in_progress", expl="def_x"),
        _g("DE01", "output", "GL-100198", "2026-08-14", "manual", 760, "@man", owner="General Ledger", status="open"),
        _g("DE01", "output", "GL-100150", "2026-10-09", "payment", -21000, "@old", owner="Treasury", clearing="CLR-7781"),
        _g("NL01", "output", "GL-200077", "2026-10-21", "correction", 640, "@corr", owner="Tax Team", status="explained", expl="corr_x"),
    ]
    return FL.normalize(pd.DataFrame(rows), "gl", FL.identity("gl"))


def load() -> dict[str, pd.DataFrame]:
    return {"vat": vat_report(), "intrastat": intrastat_report(), "gl": gl_postings()}
