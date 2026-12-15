"""Build the bundled ERP sample files in data/ from the generic samples (run: python tools/build_erp_samples.py).

Every file is fictional example data (is_example_data=YES). The invoice samples are the generic EU sample
(HOME / EU_OTHER placeholders, filled in for the selected country) written in each system's field names;
the engine-result samples are data/sample_tax_engine_results.csv (with its deliberate errors) likewise.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from vat_mapper.erp_presets import describe, to_external  # noqa: E402

DATA = ROOT / "data"


def sap_date(iso: pd.Series) -> pd.Series:  # 2026-11-02 -> 02.11.2026 (SAP list display, DE/PL user settings)
    return pd.to_datetime(iso).dt.strftime("%d.%m.%Y")


def oracle_date(iso: pd.Series) -> pd.Series:  # 2026-11-02 -> 02-NOV-2026 (Oracle default DD-MON-YYYY)
    return pd.to_datetime(iso).dt.strftime("%d-%b-%Y").str.upper()


def decimal_comma(values: pd.Series) -> pd.Series:
    return values.map(lambda v: f"{float(v):.2f}".replace(".", ","))


def write(frame: pd.DataFrame, name: str, *, sep: str = ",", descriptions: list[str] | None = None,
          encoding: str = "utf-8") -> None:
    path = DATA / name
    with open(path, "w", encoding=encoding, newline="") as handle:
        if descriptions:
            pd.DataFrame([descriptions]).to_csv(handle, index=False, header=False, sep=sep, lineterminator="\n")
        frame.to_csv(handle, index=False, sep=sep, lineterminator="\n")
    print(f"{name}: {len(frame)} rows")


def invoices() -> None:
    base = pd.read_csv(DATA / "sample_invoices_generic.csv", dtype=str).fillna("")
    sale = base["transaction_type"] == "sale"
    internal_cols = list(base.columns)

    # SAP ECC - semicolon CSV, decimal comma, dd.mm.yyyy (typical SE16N / ALV download)
    ecc = base.copy()
    ecc["document_date"] = sap_date(ecc["document_date"])
    ecc["net_amount"] = decimal_comma(ecc["net_amount"])
    ecc = to_external(ecc, "sap_ecc")
    ecc.insert(0, "BUKRS", "1000")
    ecc.insert(2, "GJAHR", "2026")
    ecc["KTOSL"] = sale.map({True: "MWS", False: "VST"})
    write(ecc, "sample_invoices_sap_ecc.csv", sep=";")

    # SAP S/4HANA - ACDOCA names, readable description row above the field names
    s4 = base.copy()
    s4["line_no"] = s4["line_no"].astype(int).map(lambda n: f"{n:06d}")
    s4 = to_external(s4, "sap_s4")
    s4.insert(0, "RBUKRS", "1010")
    s4.insert(2, "GJAHR", "2026")
    s4["RLDNR"] = "0L"
    desc = ["Company code", describe("invoice_id"), "Fiscal year"] + [describe(c) for c in internal_cols[1:]] + ["Ledger"]
    write(s4, "sample_invoices_sap_s4.csv", descriptions=desc)

    # Oracle EBS 11i - Receivables names, DD-MON-YYYY dates
    o11 = base.copy()
    o11["document_date"] = oracle_date(o11["document_date"])
    o11 = to_external(o11, "oracle_11i")
    o11.insert(0, "CUSTOMER_TRX_ID", [str(10450 + i) for i in range(len(o11))])
    o11["LINE_TYPE"] = "LINE"
    o11["ORG_ID"] = "204"
    write(o11, "sample_invoices_oracle_11i.csv")

    # Oracle R12 / Fusion - ZX_LINES / ZX_LINES_DET_FACTORS names, description row
    fus = base.copy()
    fus = to_external(fus, "oracle_r12")
    fus.insert(0, "ENTITY_CODE", sale.map({True: "TRANSACTIONS", False: "AP_INVOICES"}))
    fus.insert(1, "EVENT_CLASS_CODE", sale.map({True: "INVOICE", False: "STANDARD INVOICES"}))
    desc = ["Entity code", "Event class"] + [describe(c) for c in internal_cols]
    write(fus, "sample_invoices_oracle_fusion.csv", descriptions=desc)

    # "Other system": Dynamics-365-like headers, semicolon, decimal comma, dd.mm.yyyy, Windows-1250 encoding
    dyn = base.copy()
    dyn["document_date"] = sap_date(dyn["document_date"])
    dyn["net_amount"] = decimal_comma(dyn["net_amount"])
    dyn["transaction_type"] = dyn["transaction_type"].map({"sale": "Sales", "purchase": "Purchase"})
    dyn["goods_or_services"] = dyn["goods_or_services"].map({"goods": "Item", "services": "Service"})
    dyn = dyn.rename(columns={
        "invoice_id": "InvoiceId", "line_no": "LineNum", "transaction_type": "Direction", "document_date": "InvoiceDate",
        "supplier_country": "SellerCountryRegionId", "customer_country": "BuyerCountryRegionId",
        "ship_from_country": "ShipFromCountryRegionId", "ship_to_country": "DeliveryCountryRegionId",
        "b2b_b2c": "CustomerClassification", "goods_or_services": "ItemType", "description": "Name",
        "net_amount": "LineAmount", "currency": "CurrencyCode", "counterparty_vat_id": "VATNum",
    })
    dyn.insert(0, "DataAreaId", "demo")
    write(dyn, "sample_invoices_dynamics_like.csv", sep=";", encoding="cp1250")


def engine_results() -> None:
    base = pd.read_csv(DATA / "sample_tax_engine_results.csv", dtype=str).fillna("")
    base["is_example_data"] = "YES"
    cols = ["scenario_id", "actual_tax_code", "actual_rate", "actual_reverse_charge"]

    ecc = to_external(base[cols].assign(actual_rate=decimal_comma(base["actual_rate"])), "sap_ecc")
    ecc.insert(0, "BUKRS", "1000")
    ecc["engine"] = base["engine"]
    ecc["is_example_data"] = "YES"
    write(ecc, "sample_tax_engine_results_sap_ecc.csv", sep=";")

    s4 = to_external(base[cols], "sap_s4")
    s4.insert(0, "RBUKRS", "1010")
    s4["engine"] = base["engine"]
    s4["is_example_data"] = "YES"
    write(s4, "sample_tax_engine_results_sap_s4.csv",
          descriptions=["Company code"] + [describe(c) for c in cols] + [describe("engine"), describe("is_example_data")])

    o11 = to_external(base[cols], "oracle_11i")
    o11.insert(0, "CUSTOMER_TRX_ID", [str(20000 + i) for i in range(len(o11))])
    o11["engine"] = base["engine"]
    o11["is_example_data"] = "YES"
    write(o11, "sample_tax_engine_results_oracle_11i.csv")

    fus = to_external(base[cols], "oracle_r12")
    fus.insert(0, "ENTITY_CODE", "TRANSACTIONS")
    fus["engine"] = base["engine"]
    fus["is_example_data"] = "YES"
    write(fus, "sample_tax_engine_results_oracle_fusion.csv",
          descriptions=["Entity code"] + [describe(c) for c in cols] + [describe("engine"), describe("is_example_data")])

    dyn = base[cols].rename(columns={"scenario_id": "TestCaseId", "actual_tax_code": "TaxCode",
                                     "actual_rate": "TaxPercentage", "actual_reverse_charge": "ReverseCharge"})
    dyn["ReverseCharge"] = dyn["ReverseCharge"].map({"Y": "Yes", "N": "No"})
    dyn["TaxPercentage"] = decimal_comma(base["actual_rate"])
    dyn["is_example_data"] = "YES"
    write(dyn, "sample_tax_engine_results_dynamics_like.csv", sep=";")


if __name__ == "__main__":
    invoices()
    engine_results()
