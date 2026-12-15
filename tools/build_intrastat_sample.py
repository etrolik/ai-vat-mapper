"""Build the Intrastat example dataset (fictional DE01 and PL01 company codes with deliberate errors).

python tools/build_intrastat_sample.py  -> data/intrastat/sample_intrastat_lines.csv, sample_esl.csv, sample_vat_return.csv
All VAT IDs are fictional placeholders in a valid format. EXAMPLE DATA ONLY.
"""

from __future__ import annotations

import csv
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

OUT = Path(__file__).resolve().parents[1] / "data" / "intrastat"
COLS = ["company_code", "document_id", "line_no", "flow", "document_date", "reporting_country", "partner_country",
        "partner_vat_id", "cn8", "description", "net_mass_kg", "supplementary_qty", "invoice_value", "currency", "fx_rate",
        "nature_of_transaction", "delivery_terms", "mode_of_transport", "country_of_origin", "region", "material_id",
        "partner_id", "process", "same_legal_entity", "ship_from_country", "ship_to_country", "vat_tax_code", "esl_flag",
        "triangulation", "scenario", "is_example_data"]
# v3.6.1: document keys, document type and unit-of-measure / weight data (filled automatically when not given)
EXTRA = ["document_type", "invoice_number", "fi_document", "fiscal_year", "delivery_id", "delivery_item", "material_document",
         "quantity", "quantity_uom", "base_uom", "uom_numerator", "uom_denominator", "net_weight_per_unit",
         "gross_weight_per_unit", "weight_unit", "delivery_net_weight"]
DOC_TYPE = {("OTC", "dispatch"): "Billing (F2)", ("STP", "arrival"): "Goods receipt (101)",
            ("STO", "dispatch"): "Stock transfer out (641)", ("STO", "arrival"): "Stock transfer in (101)",
            ("RET", "arrival"): "Customer return (651)", ("RET", "dispatch"): "Return to vendor (122)",
            ("REP", "dispatch"): "Repair order", ("REP", "arrival"): "Repair order"}

FR, IT, AT, NL, CZ, ES, LT, PLV, DEV = ("FR40123456789", "IT01234567890", "ATU12345678", "NL123456789B01", "CZ12345678",
                                       "ESB12345674", "LT123456789", "PL5260001234", "DE123456789")


def line(cc, doc, ln, flow, date, rc, pc, vat, cn8, desc, kg, su, value, cur, nat="11", inco="DAP", mot="3", origin="DE",
         mat="", partner="", process="OTC", same="", sf="", st="", taxcode="", esl="", tri="", scenario="clean", fx="", region="",
         **extra):
    if not taxcode:
        taxcode = {"dispatch": "A1", "arrival": "E1"}.get(flow, "")
    if esl == "" and flow == "dispatch" and process in ("OTC", "STO"):
        esl = "Y"
    row = dict(zip(COLS, [cc, doc, ln, flow, date, rc, pc, vat, cn8, desc, kg, su, value, cur, fx, nat, inco, mot, origin,
                          region, mat, partner, process, same, sf, st, taxcode, esl, tri, scenario, "YES"]))
    defaults = {"document_type": DOC_TYPE.get((process, flow), ""), "invoice_number": f"{rc}-2026-{doc[-4:]}",
                "fi_document": f"14000{doc[-5:]}", "fiscal_year": "2026", "delivery_id": f"8{doc[-7:]}", "delivery_item": ln,
                "material_document": f"49{doc[-8:]}"}
    for k in EXTRA:
        row[k] = extra.get(k, defaults.get(k, ""))
    return row


def build_lines() -> list[dict]:
    L = []
    d, p = "DE01", "PL01"
    # ---- DE01: clean OTC dispatches (laptops, phones, tyres) ----
    L += [
        line(d, "9000101", "10", "dispatch", "2026-10-06", "DE", "FR", FR, "84713000", "Laptop 14in", 220, 100, 98000, "EUR", mat="M-100", partner="C-FR01", region="09"),
        line(d, "9000102", "10", "dispatch", "2026-10-13", "DE", "IT", IT, "84713000", "Laptop 14in", 330, 150, 147000, "EUR", mat="M-100", partner="C-IT01", region="09"),
        line(d, "9000103", "10", "dispatch", "2026-10-20", "DE", "AT", AT, "84713000", "Laptop 14in", 110, 50, 49000, "EUR", mat="M-100", partner="C-AT01", region="09"),
        line(d, "9000104", "10", "dispatch", "2026-11-03", "DE", "NL", NL, "84713000", "Laptop 14in", 2200, 10, 9800, "EUR", mat="M-100", partner="C-NL01", region="09", scenario="NET_MASS_OUTLIER: weight maintained in g instead of kg"),
        line(d, "9000105", "10", "dispatch", "2026-11-04", "DE", "FR", FR, "85171300", "Smartphone 128GB", 45, 250, 112500, "EUR", origin="CN", mat="M-110", partner="C-FR01"),
        line(d, "9000106", "10", "dispatch", "2026-11-05", "DE", "IT", IT, "85171300", "Smartphone 128GB", 36, "", 90000, "EUR", origin="CN", mat="M-110", partner="C-IT01", scenario="SUPP_UNIT_MISSING: no alternative unit p/st in material master"),
        line(d, "9000107", "10", "dispatch", "2026-11-10", "DE", "CZ", CZ, "40111000", "Car tyre 205/55 R16", 4250, 500, 310000, "EUR", mat="M-120", partner="C-CZ01"),
        line(d, "9000108", "10", "dispatch", "2026-11-12", "DE", "ES", ES, "40111000", "Car tyre 205/55 R16", 0, 300, 186000, "EUR", mat="M-121", partner="C-ES01", scenario="OTC: sales order dispatch, material master has no net weight"),
        line(d, "9000109", "10", "dispatch", "2026-11-14", "DE", "PL", "", "40111000", "Car tyre 205/55 R16", 1700, 200, 124000, "EUR", mat="M-120", partner="C-PL09", scenario="VAT_ID_MISSING: customer master without VAT registration number"),
        line(d, "9000110", "10", "dispatch", "2026-11-16", "DE", "FR", "FR123", "61091000", "T-shirt cotton", 120, 600, 7200, "EUR", origin="BD", mat="M-130", partner="C-FR02", scenario="VAT_ID_FORMAT"),
        line(d, "9000111", "10", "dispatch", "2026-11-17", "DE", "AT", AT, "61091000", "T-shirt cotton", 80, 400, 4800, "EUR", origin="", mat="M-130", partner="C-AT01", scenario="ORIGIN_MISSING_DISPATCH: material master without country of origin"),
        line(d, "9000112", "10", "dispatch", "2026-11-18", "DE", "NL", NL, "", "Spare parts kit", 15, "", 2300, "EUR", mat="M-140", partner="C-NL01", scenario="CN8_MISSING: material without commodity code"),
        line(d, "9000113", "10", "dispatch", "2026-11-19", "DE", "IT", IT, "847130", "Laptop 14in (old plant)", 22, 10, 9800, "EUR", mat="M-101", partner="C-IT01", scenario="CN8_FORMAT: only HS6 maintained in material master"),
        line(d, "9000127", "10", "dispatch", "2026-11-19", "DE", "AT", "DE987654321", "84181020", "Fridge-freezer 360 l", 1450, 20, 13900, "EUR", origin="TR", mat="M-190", partner="C-AT02", scenario="VAT_ID_COUNTRY: sold-to German VAT ID, goods delivered to AT"),
        line(d, "9000128", "10", "dispatch", "2026-11-19", "DE", "BE", "BE0123456789", "84181020", "Fridge-freezer 360 l", 725, 10, 6950, "EUR", mot="", origin="TR", mat="M-190", partner="C-BE01", scenario="TRANSPORT_MISSING: shipping type not mapped to mode of transport"),
        line(d, "9000114", "10", "dispatch", "2026-11-20", "DE", "DE", DEV, "84713000", "Laptop 14in", 22, 10, 9800, "EUR", mat="M-100", partner="C-DE05", scenario="PARTNER_SAME_AS_REPORTING: domestic delivery in extract"),
        line(d, "9000115", "10", "dispatch", "2026-11-20", "DE", "GB", "GB123456789", "84713000", "Laptop 14in", 22, 10, 9800, "EUR", mat="M-100", partner="C-GB01", scenario="PARTNER_NOT_EU: GB is extra-EU (customs)"),
        line(d, "9000116", "10", "dispatch", "2026-11-21", "DE", "EL", "EL123456789", "22030001", "Beer 0.5l bottles", 9000, 12000, 15600, "EUR", mat="M-150", partner="C-GR01", scenario="PARTNER_CODE_EL: VAT prefix used as country code"),
        line(d, "9000117", "10", "dispatch", "2026-11-23", "DE", "FR", FR, "84713000", "Laptop 14in", 44, 20, 19600, "EUR", nat="1", mat="M-100", partner="C-FR01", scenario="NOT_INVALID: legacy 1-digit nature of transaction"),
        line(d, "9000118", "10", "dispatch", "2026-11-24", "DE", "IT", IT, "84713000", "Laptop 14in", 22, 10, 9800, "EUR", nat="21", mat="M-100", partner="C-IT01", scenario="NOT_FLOW_MISMATCH: sales order item category mapped to 21"),
        line(d, "9000119", "10", "dispatch", "2026-11-24", "DE", "CZ", CZ, "40111000", "Car tyre 205/55 R16", 850, 100, 62000, "EUR", mot="6", mat="M-120", partner="C-CZ01", scenario="TRANSPORT_INVALID: code 6 not used"),
        line(d, "9000120", "10", "dispatch", "2026-11-25", "DE", "AT", AT, "61091000", "T-shirt cotton (free samples)", 4, 20, 0, "EUR", origin="BD", mat="M-130", partner="C-AT01", scenario="VALUE_ZERO: free-of-charge item without value (should be NoT 34 with value)"),
        line(d, "9000121", "10", "dispatch", "2026-11-25", "DE", "NL", NL, "84714100", "Desktop PC", 400, 50, 21000, "USD", mat="M-160", partner="C-NL02", scenario="FX_MISSING: USD invoice without exchange rate"),
        line(d, "9000107", "10", "dispatch", "2026-11-10", "DE", "CZ", CZ, "40111000", "Car tyre 205/55 R16", 4250, 500, 310000, "EUR", mat="M-120", partner="C-CZ01", scenario="DUPLICATE_LINE: billing joined twice with delivery"),
        line(d, "9100001", "10", "dispatch", "2026-11-26", "DE", "FR", FR, "84713000", "Laptop 14in - credit note", 0, 0, -4900, "EUR", mat="M-100", partner="C-FR01", scenario="VALUE_NEGATIVE: price credit note in Intrastat extract"),
        line(d, "9000122", "10", "dispatch", "2026-11-27", "DE", "IT", IT, "84713000", "Laptop 14in (chain FR->IT)", 22, 10, 9800, "EUR", origin="CN", mat="M-100", partner="C-IT01", sf="FR", st="IT", tri="Y", taxcode="A3", esl="Y", scenario="NO_PHYSICAL_MOVEMENT: DE01 is the middle party in a triangular deal"),
        line(d, "9000123", "10", "dispatch", "2026-11-27", "DE", "FR", FR, "84713000", "Laptop returned after repair", 2, 1, 350, "EUR", process="REP", mat="M-100", partner="C-FR01", esl="N", scenario="REPAIR_EXCLUDED: repair order in Intrastat extract"),
        line(d, "9000124", "10", "dispatch", "2026-11-30", "DE", "AT", AT, "40111000", "Car tyre 205/55 R16", 425, 50, 31000, "EUR", mat="M-120", partner="C-AT01", taxcode="A0", esl="N", scenario="ESL_FLAG_MISMATCH: domestic tax code on intra-EU sale"),
        line(d, "9000125", "10", "dispatch", "2026-11-30", "DE", "FR", FR, "64041100", "Running shoes", 60, 100, 5500, "EUR", nat="12", origin="VN", mat="M-170", partner="C-FR03", scenario="NOT_PRIVATE_WITH_VAT: B2B customer classified as consumer"),
        line(d, "9000126", "10", "dispatch", "2026-11-30", "DE", "NL", NL, "85171300", "Smartphone 128GB", 18, 100, 45000, "EUR", origin="CN", mat="M-100", partner="C-NL01", scenario="CN8_INCONSISTENT: material M-100 carries two commodity codes"),
        # stock transfers
        line(d, "4500900", "10", "dispatch", "2026-11-09", "DE", "PL", PLV, "40111000", "Car tyre - STO to PL01", 2125, 250, 0, "EUR", mat="M-120", partner="PL01", process="STO", same="N", scenario="STO between company codes DE01->PL01 without transfer price (STO_ZERO_VALUE)"),
        line(d, "4500901", "10", "dispatch", "2026-11-11", "DE", "AT", "ATU99999999", "84713000", "Laptop - transfer to own AT warehouse", 66, 30, 29400, "EUR", mat="M-100", partner="WH-AT", process="STO", same="Y", scenario="STO_INTRA_ENTITY_11: own-goods transfer coded 11"),
        line(d, "4500902", "10", "dispatch", "2026-11-12", "DE", "CZ", CZ, "40111000", "Car tyre - STO to CZ toll manufacturer", 850, 100, 56000, "EUR", nat="", mat="M-120", partner="V-CZ77", process="STO", same="Y", scenario="STO_NOT: nature of transaction not determined"),
        line(d, "4500903", "10", "dispatch", "2026-10-15", "DE", "CZ", CZ, "72083900", "Steel coil sent for processing", 18000, "", 14400, "EUR", nat="41", mat="M-180", partner="V-CZ77", process="STO", same="Y", esl="N", scenario="Processing (subcontracting) - in Intrastat, not in ESL"),
        # DE arrivals (STP)
        line(d, "5000201", "10", "arrival", "2026-10-07", "DE", "PL", "", "94036010", "Dining table oak", 3200, "", 41000, "EUR", origin="PL", mat="M-300", partner="V-PL01", process="STP"),
        line(d, "5000202", "10", "arrival", "2026-11-09", "DE", "IT", "", "04069099", "Cheese", 1500, "", 18000, "EUR", origin="", mat="M-310", partner="V-IT01", process="STP", scenario="STP: purchase order receipt without country of origin"),
        line(d, "5000203", "10", "arrival", "2026-11-18", "DE", "FR", "", "84713000", "Customer return laptop", 22, 10, 9800, "EUR", nat="11", origin="CN", mat="M-100", partner="C-FR01", process="RET", scenario="RETURN_PROCESS_NOT: customer return coded 11 instead of 21"),
    ]
    # ---- PL01 (PLN): arrivals (STP) and dispatches ----
    L += [
        line(p, "PL-GR-1001", "1", "arrival", "2026-10-02", "PL", "DE", "", "40111000", "Opona 205/55 R16", 4250, 500, 1302000, "PLN", inco="FCA", origin="DE", mat="M-120", partner="V-DE01", process="STP", region="30"),
        line(p, "PL-GR-1002", "1", "arrival", "2026-10-21", "PL", "CZ", "", "48191000", "Kartony", 5200, "", 61000, "PLN", inco="EXW", origin="CZ", mat="M-400", partner="V-CZ02", process="STP", region="30"),
        line(p, "PL-GR-1003", "1", "arrival", "2026-11-05", "PL", "IT", "", "15179099", "Mieszanka tłuszczów", 20000, "", 236000, "EUR", inco="", origin="IT", fx="4.25", mat="M-410", partner="V-IT02", process="STP", scenario="DELIVERY_TERMS_MISSING: PL collects delivery terms; vendor master has no Incoterms"),
        line(p, "PL-GR-1004", "1", "arrival", "2026-11-06", "PL", "DE", "", "90183110", "Strzykawki", 800, "", 412000, "PLN", inco="DDU", origin="", mat="M-420", partner="V-DE02", process="STP", scenario="STP: purchase order receipt without country of origin + legacy Incoterm DDU"),
        line(p, "PL-GR-1005", "1", "arrival", "2026-11-10", "PL", "DE", "", "40111000", "Opona - STO z DE01", 2125, 250, 651000, "PLN", inco="FCA", origin="DE", mat="M-120", partner="DE01", process="STO", same="N", scenario="Arrival side of STO DE01->PL01 (value from PL01 invoice receipt)"),
        line(p, "PL-GR-1006", "1", "arrival", "2026-11-19", "PL", "SK", "", "17019910", "Cukier biały", 24000, "", 98000, "PLN", inco="DAP", nat="21", origin="SK", mat="M-430", partner="V-SK01", process="STP", scenario="NOT_FLOW_MISMATCH: purchase receipt coded as return 21"),
        line(p, "PL-FV-2001", "1", "dispatch", "2026-10-12", "PL", "DE", DEV, "94036010", "Stół dębowy", 3200, "", 174000, "PLN", inco="FCA", origin="PL", mat="M-300", partner="C-DE01", region="30"),
        line(p, "PL-FV-2002", "1", "dispatch", "2026-11-13", "PL", "LT", LT, "94036010", "Stół dębowy", 1600, "", 21000, "EUR", inco="DAP", origin="PL", fx="4.24", mat="M-300", partner="C-LT01", region="30"),
        line(p, "PL-FV-2003", "1", "dispatch", "2026-11-20", "PL", "CZ", CZ, "39269097", "Elementy z tworzyw", 900, "", 88000, "PLN", inco="", origin="PL", mat="M-440", partner="C-CZ05", scenario="DELIVERY_TERMS_MISSING on dispatch"),
        line(p, "PL-FV-2004", "1", "dispatch", "2026-11-24", "PL", "DE", DEV, "22011011", "Woda mineralna 1.5l", 30000, 28000, 52000, "PLN", inco="FCA", origin="PL", mat="M-450", partner="C-DE01"),
    ]
    # ---- v3.6.1: document keys, flow derivation, services, net mass / units of measure ----
    keys_a = dict(invoice_number="DE-2026-004711", fi_document="1400000150", delivery_id="80000150")
    keys_b = dict(invoice_number="DE-2026-004712", fi_document="1400000140", delivery_id="80000140")
    L += [
        line(d, "9000150", "10", "dispatch", "2026-11-26", "DE", "FR", FR, "84713000", "Laptop 14in", 22, 10, 22000, "EUR", mat="M-100", partner="C-FR01",
             quantity=10, quantity_uom="PC", base_uom="PC", net_weight_per_unit=2.2, gross_weight_per_unit=2.6, weight_unit="KG", delivery_net_weight=31,
             delivery_item="10", scenario="KG_MATCH: invoice 9000150 / DE-2026-004711 (invoice no. differs from document no.), reported via invoice number + CN8", **keys_a),
        line(d, "9000150", "20", "dispatch", "2026-11-26", "DE", "FR", FR, "85171300", "Smartphone 128GB", 9, 50, 22500, "EUR", origin="CN", mat="M-110", partner="C-FR01",
             quantity=50, quantity_uom="PC", base_uom="PC", net_weight_per_unit=0.18, gross_weight_per_unit=0.25, weight_unit="KG", delivery_net_weight=31,
             delivery_item="20", scenario="KG_MATCH: second CN8 on the same invoice", **keys_a),
        line(d, "9000140", "10", "dispatch", "2026-11-27", "DE", "AT", AT, "84713000", "Laptop 14in (box of 4)", 5, 20, 19600, "EUR", mat="M-100", partner="C-AT01",
             quantity=5, quantity_uom="BOX", base_uom="PC", uom_numerator=4, uom_denominator=1, net_weight_per_unit=2.2, gross_weight_per_unit=2.6, weight_unit="KG",
             delivery_net_weight=190, delivery_item="10", scenario="MASS_UOM_CONVERSION: 5 BOX reported as 5 kg (4 PC per box, 2.2 kg each = 44 kg)", **keys_b),
        line(d, "9000140", "20", "dispatch", "2026-11-27", "DE", "AT", AT, "85171300", "Smartphone 128GB", 18000, 100, 45000, "EUR", origin="CN", mat="M-110", partner="C-AT01",
             quantity=100, quantity_uom="PC", base_uom="PC", net_weight_per_unit=180, gross_weight_per_unit=250, weight_unit="G", delivery_net_weight=190,
             delivery_item="20", scenario="MASS_WEIGHT_UNIT: weight maintained in G, reported as kg (18 kg expected)", **keys_b),
        line(d, "9000140", "30", "dispatch", "2026-11-27", "DE", "AT", AT, "85076000", "Li-ion battery pack", 38, 20, 3000, "EUR", origin="CN", mat="M-160", partner="C-AT01",
             quantity=20, quantity_uom="PC", base_uom="PC", net_weight_per_unit=1.5, gross_weight_per_unit=1.9, weight_unit="KG", delivery_net_weight=190,
             delivery_item="30", scenario="MASS_GROSS_USED: gross weight 38 kg reported instead of net 30 kg", **keys_b),
        line(d, "9000140", "40", "dispatch", "2026-11-27", "DE", "AT", AT, "40111000", "Car tyre 205/55 R16", 68, "", 960, "EUR", mat="M-120", partner="C-AT01",
             quantity=8, quantity_uom="PC", base_uom="PC", net_weight_per_unit=8.5, gross_weight_per_unit=9, weight_unit="KG", delivery_net_weight=190,
             delivery_item="40", scenario="CMP_NOT_REPORTED: multi-CN8 invoice, this line is missing in the reported Intrastat lines", **keys_b),
        line(d, "9000140", "50", "dispatch", "2026-11-27", "DE", "AT", AT, "84714100", "Mini PC (carton of 10)", 66, 3, 13500, "EUR", origin="CN", mat="M-170", partner="C-AT01",
             quantity=3, quantity_uom="CAR", base_uom="PC", uom_numerator=10, uom_denominator=1, net_weight_per_unit=2.2, gross_weight_per_unit=3, weight_unit="LB",
             delivery_net_weight=190, delivery_item="50", scenario="MASS_WEIGHT_UNIT + SUPP_UNIT_WRONG_UOM: lb reported as kg; 3 cartons reported as 3 p/st (30 expected)", **keys_b),
        line(d, "9000141", "10", "", "2026-11-27", "DE", "FR", FR, "84713000", "Laptop 14in (purchase)", 4.4, 2, 5000, "EUR", mat="M-100", partner="V-FR01", process="",
             document_type="Goods receipt (101)", quantity=2, quantity_uom="PC", base_uom="PC", net_weight_per_unit=2.2, weight_unit="KG",
             scenario="FLOW_DERIVED: no flow in the file, arrival derived from the document type"),
        line(d, "9000142", "10", "dispatch", "2026-11-27", "DE", "NL", NL, "84713000", "Laptop 14in", 2.2, 1, 2200, "EUR", mat="M-100", partner="V-NL01", process="",
             document_type="Goods receipt (101)", fi_document="", scenario="FLOW_DOC_TYPE_MISMATCH + DOCKEY_LINK_MISSING: goods receipt extracted as dispatch, no accounting document"),
        line(d, "9000143", "10", "dispatch", "2026-11-27", "DE", "FR", FR, "", "Installation service", "", "", 1200, "EUR", nat="", inco="", mot="", origin="", partner="C-FR01", process="",
             document_type="Service", taxcode="A1", esl="N", scenario="SERVICE_LINE: service item in the Intrastat extract - not applicable"),
        line(d, "9000151", "10", "dispatch", "2026-11-28", "DE", "AT", AT, "84713000", "Laptop 14in", 2.2, 1, 2200, "EUR", mat="M-100", partner="C-AT01",
             invoice_number="DE-2026-004712", quantity=1, quantity_uom="PC", base_uom="PC", net_weight_per_unit=2.2, weight_unit="KG",
             scenario="DOCKEY_AMBIGUOUS: invoice number DE-2026-004712 also used on billing document 9000140"),
    ]
    return L


REPORTED_COLS = ["document_id", "line_no", "invoice_number", "fi_document", "company_code", "fiscal_year", "delivery_id", "delivery_item",
                 "material_document", "reporting_country", "flow", "partner_country", "cn8", "invoice_value", "net_mass_kg",
                 "supplementary_qty", "period"]


def build_reported(path_lines: Path) -> list[dict]:
    """Reported Intrastat lines = the lines that require Intrastat, with deliberate completeness errors."""
    from vat_mapper.intrastat.pipeline import SAMPLE_PRIOR_YEAR, run_intrastat
    from vat_mapper.intrastat.schema import read_any

    res = run_intrastat(read_any(str(path_lines)), prior_year=SAMPLE_PRIOR_YEAR)
    raw = {(r["document_id"], r["line_no"]): r for r in csv.DictReader(l for l in open(path_lines, encoding="utf-8") if not l.startswith("#"))}
    rows = []
    req = res.lines[res.lines["intrastat_decision"].isin(["ARRIVAL_REQUIRED", "DISPATCH_REQUIRED"])]
    keep = list(req[["document_id", "line_no"]].itertuples(index=False, name=None)) + [("9000114", "10")]  # domestic line reported by mistake
    for doc, ln in keep:
        if (doc, ln) == ("9000140", "40"):
            continue  # missing line of the multi-CN8 invoice
        r = raw[(doc, ln)]
        row = {c: r.get(c, "") for c in REPORTED_COLS if c != "period"}
        row["flow"] = r["flow"] or "arrival"
        row["period"] = r["document_date"][:7]
        if doc == "9000150":  # Intrastat tool knows only the printed invoice number
            row.update(document_id="", line_no="", fi_document="", delivery_id="", delivery_item="", material_document="")
        if doc == "9000119":  # reported from the delivery
            row.update(document_id="", line_no="", invoice_number="", fi_document="", material_document="")
        if doc == "9000107":
            row["invoice_value"] = "301000"
        if doc == "9000106":
            row["cn8"] = "85171200"
        if doc == "9000110":  # aggregated under a CN8 that is not on the invoice
            row.update(line_no="", cn8="61099020", invoice_number="", fi_document="", delivery_id="", delivery_item="", material_document="")
        rows.append(row)
    rows.append({**{c: "" for c in REPORTED_COLS}, "document_id": "9000199", "line_no": "10", "invoice_number": "DE-2026-09999",
                 "reporting_country": "DE", "flow": "dispatch", "partner_country": "FR", "cn8": "84713000", "invoice_value": "5000",
                 "net_mass_kg": "4.4", "supplementary_qty": "2", "period": "2026-11"})
    return rows


def build_esl(lines: list[dict]) -> list[dict]:
    """ESL derived from the 'true' VAT postings, then perturbed to show typical reconciliation differences."""
    agg = defaultdict(float)
    for r in lines:
        if r["flow"] != "dispatch" or r["esl_flag"] != "Y" or r["partner_country"] in ("DE", "GB", "EL") and r["reporting_country"] == "DE":
            continue
        if r["scenario"].startswith("DUPLICATE_LINE") or r["scenario"].startswith("PARTNER_SAME"):
            continue
        value = float(r["invoice_value"])
        if r["currency"] != ("EUR" if r["reporting_country"] == "DE" else "PLN"):
            if not r["fx_rate"]:
                value = value * 0.86  # USD posted at the VAT rate in the ledger
            else:
                value = value * float(r["fx_rate"])
        vat = r["partner_vat_id"] or "PL5260009999"
        agg[(r["reporting_country"], r["document_date"][:7], vat)] += value
    agg[("DE", "2026-11", FR)] -= 4900.0  # credit note reduces ESL
    rows = [{"reporting_country": k[0], "period": k[1], "partner_vat_id": k[2], "goods_value": round(v, 2),
             "services_value": 0, "triangulation_value": 0} for k, v in sorted(agg.items())]
    for row in rows:
        if row["partner_vat_id"] == IT and row["period"] == "2026-11" and row["reporting_country"] == "DE":
            row["triangulation_value"] = 9800.0
            row["goods_value"] -= 9800.0
    rows.append({"reporting_country": "DE", "period": "2026-11", "partner_vat_id": "BE0123456789", "goods_value": 0,
                 "services_value": 12500.0, "triangulation_value": 0})
    rows.append({"reporting_country": "PL", "period": "2026-11", "partner_vat_id": "SK1234567890", "goods_value": 18400.0,
                 "services_value": 0, "triangulation_value": 0})
    rows = [r for r in rows if not (r["reporting_country"] == "PL" and r["partner_vat_id"] == CZ)]  # missing ESL line
    return rows


def build_vat(lines: list[dict], esl: list[dict]) -> list[dict]:
    tot = defaultdict(float)
    for r in esl:
        tot[(r["reporting_country"], r["period"], "s")] += float(r["goods_value"]) + float(r["triangulation_value"])
    tot[("PL", "2026-11", "s")] += 88000.0  # posted in VAT return though missing in ESL
    for r in lines:
        if r["flow"] == "arrival" and r["process"] in ("STP", "STO"):
            v = float(r["invoice_value"]) * (float(r["fx_rate"]) if r["fx_rate"] else 1.0)
            tot[(r["reporting_country"], r["document_date"][:7], "a")] += v
    tot[("DE", "2026-11", "a")] += 7300.0  # acquisition invoice booked, goods arrived in December (timing)
    keys = sorted({(k[0], k[1]) for k in tot})
    return [{"reporting_country": c, "period": p, "intra_eu_supplies_goods": round(tot[(c, p, "s")], 2),
             "intra_eu_acquisitions_goods": round(tot[(c, p, "a")], 2)} for c, p in keys]


def _write(path: Path, rows: list[dict], header: str) -> None:
    with open(path, "w", newline="", encoding="utf-8") as fh:
        fh.write(header)
        writer = csv.DictWriter(fh, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def main() -> None:
    lines = build_lines()
    esl = build_esl(lines)
    vat = build_vat(lines, esl)
    note = "# EXAMPLE DATA ONLY - fictional company codes DE01 / PL01, fictional VAT IDs. Built by tools/build_intrastat_sample.py\n"
    _write(OUT / "sample_intrastat_lines.csv", lines, note)
    _write(OUT / "sample_esl.csv", esl, note)
    _write(OUT / "sample_vat_return.csv", vat, note)
    reported = build_reported(OUT / "sample_intrastat_lines.csv")
    _write(OUT / "sample_reported_lines.csv", reported, note.replace("Built by", "Reported Intrastat lines (with deliberate gaps). Built by"))
    print(len(lines), "lines,", len(esl), "ESL rows,", len(vat), "VAT rows,", len(reported), "reported lines")


if __name__ == "__main__":
    main()
