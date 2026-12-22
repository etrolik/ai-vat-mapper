"""Realistic fictional SAP/ERP demo dataset for EC Sales List & 3-Way Reconciliation (v3.12.0).

Fictional German company code DE01, period 2026-11, currency EUR.
Contains clean ICS goods (G), B2B EU services (S), simplified triangulation (T),
domestic/non-EU/B2C exclusions, plus three deliberate real-world defects:
  1. One ICS goods line with an invalid customer VAT ID (bad checksum PL5260009991) -> ESL filing blocker.
  2. One B2B EU service line (INV-2026-1107) accidentally included in Intrastat Dispatches -> SERVICES_IN_INTRASTAT.
  3. One freight/timing variance on Goods (2,450 EUR) between VAT/ESL and Intrastat -> INTRASTAT_EXCEEDS_VAT_ESL.
"""

from __future__ import annotations

import pandas as pd


def sample_sales_lines() -> pd.DataFrame:
    rows = [
        # Clean ICS Goods (G)
        {"document_number": "INV-2026-1101", "posting_date": "2026-11-04", "period": "2026-11", "company_code": "DE01",
         "customer_name": "Atelier Lyon SAS", "customer_vat_id": "FR11123456782", "customer_country": "FR",
         "customer_type": "B2B", "transaction_type": "goods", "vat_code": "A0_ICS", "net_amount": 85000.00,
         "currency": "EUR", "flow": "sales", "description": "Industrial sensors — ICS dispatch DE -> FR"},
        {"document_number": "INV-2026-1102", "posting_date": "2026-11-08", "period": "2026-11", "company_code": "DE01",
         "customer_name": "Atelier Lyon SAS", "customer_vat_id": "FR11123456782", "customer_country": "FR",
         "customer_type": "B2B", "transaction_type": "goods", "vat_code": "A0_ICS", "net_amount": 42000.00,
         "currency": "EUR", "flow": "sales", "description": "Control valves — ICS dispatch DE -> FR"},
        {"document_number": "INV-2026-1103", "posting_date": "2026-11-11", "period": "2026-11", "company_code": "DE01",
         "customer_name": "Rotterdam Automation BV", "customer_vat_id": "NL123456782B01", "customer_country": "NL",
         "customer_type": "B2B", "transaction_type": "goods", "vat_code": "A0_ICS", "net_amount": 64500.00,
         "currency": "EUR", "flow": "sales", "description": "PLC modules — ICS dispatch DE -> NL"},
        {"document_number": "INV-2026-1104", "posting_date": "2026-11-15", "period": "2026-11", "company_code": "DE01",
         "customer_name": "Wien Technik GmbH", "customer_vat_id": "ATU12345675", "customer_country": "AT",
         "customer_type": "B2B", "transaction_type": "goods", "vat_code": "A0_ICS", "net_amount": 38500.00,
         "currency": "EUR", "flow": "sales", "description": "Hydraulic pumps — ICS dispatch DE -> AT"},
        # Deliberate defect #1: invalid check digit on customer VAT ID (PL5260009991)
        {"document_number": "INV-2026-1105", "posting_date": "2026-11-18", "period": "2026-11", "company_code": "DE01",
         "customer_name": "Krakow Industrial Sp. z o.o.", "customer_vat_id": "PL5260009991", "customer_country": "PL",
         "customer_type": "B2B", "transaction_type": "goods", "vat_code": "A0_ICS", "net_amount": 29000.00,
         "currency": "EUR", "flow": "sales", "description": "Spare parts — ICS dispatch DE -> PL (typo in STCEG)"},
        # Clean B2B EU Services (S)
        {"document_number": "INV-2026-1106", "posting_date": "2026-11-19", "period": "2026-11", "company_code": "DE01",
         "customer_name": "Rotterdam Automation BV", "customer_vat_id": "NL123456782B01", "customer_country": "NL",
         "customer_type": "B2B", "transaction_type": "services", "vat_code": "AS_RC", "net_amount": 18000.00,
         "currency": "EUR", "flow": "sales", "description": "Remote SCADA engineering — Art. 44/196 B2B service"},
        # Deliberate defect #2: this B2B service line is also leaked into Intrastat Dispatches below
        {"document_number": "INV-2026-1107", "posting_date": "2026-11-22", "period": "2026-11", "company_code": "DE01",
         "customer_name": "Antwerp Logistics NV", "customer_vat_id": "BE0123456749", "customer_country": "BE",
         "customer_type": "B2B", "transaction_type": "services", "vat_code": "AS_RC", "net_amount": 14500.00,
         "currency": "EUR", "flow": "sales", "description": "Annual software maintenance — Art. 44/196 B2B service"},
        # Clean Simplified Triangulation (T)
        {"document_number": "INV-2026-1108", "posting_date": "2026-11-24", "period": "2026-11", "company_code": "DE01",
         "customer_name": "Milano Componenti S.r.l.", "customer_vat_id": "IT01234560157", "customer_country": "IT",
         "customer_type": "B2B", "transaction_type": "triangulation", "vat_code": "AT_TRI", "net_amount": 51000.00,
         "currency": "EUR", "flow": "sales", "description": "Simplified triangulation (goods shipped CZ -> IT, Art. 141)"},
        # Clean Exclusions (Domestic DE, Non-EU CH export, B2C)
        {"document_number": "INV-2026-1109", "posting_date": "2026-11-25", "period": "2026-11", "company_code": "DE01",
         "customer_name": "Munchen Maschinenbau GmbH", "customer_vat_id": "DE987654328", "customer_country": "DE",
         "customer_type": "B2B", "transaction_type": "goods", "vat_code": "A1_19", "net_amount": 47000.00,
         "currency": "EUR", "flow": "sales", "description": "Domestic German supply (19% VAT, excluded from ESL)"},
        {"document_number": "INV-2026-1110", "posting_date": "2026-11-26", "period": "2026-11", "company_code": "DE01",
         "customer_name": "Zurich Precision AG", "customer_vat_id": "CHE123456789", "customer_country": "CH",
         "customer_type": "B2B", "transaction_type": "goods", "vat_code": "AE_EXP", "net_amount": 62000.00,
         "currency": "EUR", "flow": "sales", "description": "Non-EU export to Switzerland (excluded from ESL)"},
        {"document_number": "INV-2026-1111", "posting_date": "2026-11-27", "period": "2026-11", "company_code": "DE01",
         "customer_name": "Private Online Buyer (FR)", "customer_vat_id": "", "customer_country": "FR",
         "customer_type": "B2C", "transaction_type": "goods", "vat_code": "OSS_FR", "net_amount": 1200.00,
         "currency": "EUR", "flow": "sales", "description": "B2C distance sale (OSS, excluded from ESL)"},
    ]
    return pd.DataFrame(rows)


def sample_vat_return_totals() -> dict[str, float]:
    """VAT Return sales box totals for DE01 (2026-11) — matches ESL G/S/T."""
    return {
        "G": 259000.00,   # 85,000 + 42,000 + 64,500 + 38,500 + 29,000
        "S": 32500.00,    # 18,000 + 14,500
        "T": 51000.00,    # 51,000
    }


def sample_intrastat_dispatches() -> pd.DataFrame:
    """Intrastat Dispatches extract for DE01 (2026-11) with 2 deliberate defects:
      - INV-2026-1107 (14,500 EUR B2B service) accidentally included in Intrastat Dispatches
      - INV-2026-1103 includes 2,450 EUR ancillary freight surcharge inflating Intrastat vs VAT/ESL
    """
    rows = [
        {"document_number": "INV-2026-1101", "period": "2026-11", "partner_vat_id": "FR11123456782",
         "destination_country": "FR", "supply_type": "goods", "cn8": "90328900", "invoice_value": 85000.00,
         "description": "Industrial sensors"},
        {"document_number": "INV-2026-1102", "period": "2026-11", "partner_vat_id": "FR11123456782",
         "destination_country": "FR", "supply_type": "goods", "cn8": "84818099", "invoice_value": 42000.00,
         "description": "Control valves"},
        # Deliberate defect #3: +2,450 EUR freight/packaging surcharge inflating Intrastat Goods
        {"document_number": "INV-2026-1103", "period": "2026-11", "partner_vat_id": "NL123456782B01",
         "destination_country": "NL", "supply_type": "goods", "cn8": "85371098", "invoice_value": 66950.00,
         "description": "PLC modules (+2,450 EUR freight surcharge in Intrastat)"},
        {"document_number": "INV-2026-1104", "period": "2026-11", "partner_vat_id": "ATU12345675",
         "destination_country": "AT", "supply_type": "goods", "cn8": "84135069", "invoice_value": 38500.00,
         "description": "Hydraulic pumps"},
        {"document_number": "INV-2026-1105", "period": "2026-11", "partner_vat_id": "PL5260009991",
         "destination_country": "PL", "supply_type": "goods", "cn8": "84834090", "invoice_value": 29000.00,
         "description": "Spare parts"},
        # Deliberate defect #2: B2B service leaked into Intrastat Dispatches
        {"document_number": "INV-2026-1107", "period": "2026-11", "partner_vat_id": "BE0123456749",
         "destination_country": "BE", "supply_type": "services", "cn8": "", "invoice_value": 14500.00,
         "description": "Annual software maintenance (service wrongly in Intrastat)"},
    ]
    return pd.DataFrame(rows)
