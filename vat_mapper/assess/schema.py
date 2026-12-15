"""Extracts, field lists and aliases for the Intrastat assessment (v3.9.0).

Five SAP-like extracts per client (several company codes in one file):

* otc        - Sales (OTC): billing items with their delivery (VBRK / VBRP / LIKP / LIPS-like)
* stp        - Purchasing (STP): PO items with goods receipt and invoice (EKKO / EKPO / MSEG / RSEG-like)
* intrastat  - lines that reached the Intrastat selection / declaration
* materials  - material master per plant (MARA / MARC-like: CN8, net mass, supplementary unit, country of origin)
* partners   - customers and vendors (KNA1 / LFA1 / business partner: country, VAT ID)

Uploaded files may use other column names: matched by alias, every field can be overridden in the UI.
The demo works on extracted data only - it never reads SAP customizing or authorizations.
"""

from __future__ import annotations

import pandas as pd

from vat_mapper.sync.schema import _country, _norm, _text, to_date, to_num

# field -> (description EN, description PL, aliases (first = SAP technical name), required)
OTC_FIELDS: dict[str, tuple[str, str, list[str], bool]] = {
    "company_code": ("Company code (VBRK-BUKRS)", "Spółka (VBRK-BUKRS)", ["BUKRS", "company code", "company"], True),
    "billing_doc": ("Billing document (VBRK-VBELN)", "Dokument fakturowania (VBRK-VBELN)", ["VBELN_VF", "billing document", "invoice", "VBELN"], True),
    "billing_item": ("Billing item (VBRP-POSNR)", "Pozycja faktury (VBRP-POSNR)", ["POSNR_VF", "billing item", "item", "POSNR"], False),
    "billing_type": ("Billing type (VBRK-FKART)", "Rodzaj faktury (VBRK-FKART)", ["FKART", "billing type", "invoice type"], True),
    "billing_date": ("Billing date (VBRK-FKDAT)", "Data faktury (VBRK-FKDAT)", ["FKDAT", "billing date", "date"], True),
    "delivery": ("Delivery (LIKP-VBELN)", "Dostawa (LIKP-VBELN)", ["VBELN_VL", "delivery", "outbound delivery"], False),
    "item_category": ("Item category (VBRP-PSTYV)", "Typ pozycji (VBRP-PSTYV)", ["PSTYV", "item category"], False),
    "plant": ("Plant (VBRP-WERKS)", "Zakład (VBRP-WERKS)", ["WERKS", "plant"], True),
    "shipping_point": ("Shipping point (LIKP-VSTEL)", "Punkt wysyłki (LIKP-VSTEL)", ["VSTEL", "shipping point"], False),
    "material": ("Material (VBRP-MATNR)", "Materiał (VBRP-MATNR)", ["MATNR", "material"], True),
    "partner": ("Ship-to party (KUNWE)", "Odbiorca towaru (KUNWE)", ["KUNWE", "ship-to", "customer", "KUNNR", "KUNAG"], True),
    "partner_country": ("Ship-to / destination country (LAND1)", "Kraj odbiorcy / przeznaczenia (LAND1)", ["LAND1", "country", "destination country"], True),
    "tax_code": ("Tax code (VBRP-MWSKZ)", "Kod VAT (VBRP-MWSKZ)", ["MWSKZ", "tax code", "vat code"], False),
    "value": ("Net value in EUR (VBRP-NETWR)", "Wartość netto w EUR (VBRP-NETWR)", ["NETWR", "net value", "value", "amount"], True),
    "quantity": ("Billed quantity (VBRP-FKIMG)", "Ilość fakturowana (VBRP-FKIMG)", ["FKIMG", "quantity", "qty"], False),
    "incoterms": ("Incoterms (VBRK-INCO1)", "Incoterms (VBRK-INCO1)", ["INCO1", "incoterms", "delivery terms"], False),
    "nature": ("Business transaction type / nature of transaction (EXART)", "Rodzaj transakcji (EXART)", ["EXART", "nature of transaction", "transaction type"], False),
    "transport_mode": ("Mode of transport at the border (EXPVZ)", "Rodzaj transportu na granicy (EXPVZ)", ["EXPVZ", "mode of transport", "transport mode"], False),
    "region": ("Region of origin (plant region, e.g. Bundesland)", "Region pochodzenia (region zakładu, np. Bundesland)", ["HERKR", "region", "region of origin"], False),
}

STP_FIELDS: dict[str, tuple[str, str, list[str], bool]] = {
    "company_code": ("Company code (EKKO-BUKRS)", "Spółka (EKKO-BUKRS)", ["BUKRS", "company code", "company"], True),
    "purchase_order": ("Purchase order (EKKO-EBELN)", "Zamówienie zakupu (EKKO-EBELN)", ["EBELN", "purchase order", "PO"], False),
    "po_item": ("PO item (EKPO-EBELP)", "Pozycja zamówienia (EKPO-EBELP)", ["EBELP", "po item"], False),
    "item_category": ("PO item category (EKPO-PSTYP)", "Typ pozycji zamówienia (EKPO-PSTYP)", ["PSTYP", "item category"], False),
    "movement_type": ("Movement type (MSEG-BWART)", "Rodzaj ruchu (MSEG-BWART)", ["BWART", "movement type"], True),
    "material_doc": ("Material document (MSEG-MBLNR)", "Dokument materiałowy (MSEG-MBLNR)", ["MBLNR", "material document", "goods receipt"], True),
    "material_doc_item": ("Material document item (MSEG-ZEILE)", "Pozycja dokumentu materiałowego (MSEG-ZEILE)", ["ZEILE", "material document item"], False),
    "posting_date": ("Posting date of the goods movement (MKPF-BUDAT)", "Data księgowania ruchu (MKPF-BUDAT)", ["BUDAT", "posting date", "date"], True),
    "invoice_doc": ("Supplier invoice (RBKP-BELNR, MIRO)", "Faktura zakupu (RBKP-BELNR, MIRO)", ["BELNR", "invoice document", "MIRO"], False),
    "plant": ("Plant (MSEG-WERKS)", "Zakład (MSEG-WERKS)", ["WERKS", "plant"], True),
    "material": ("Material (MSEG-MATNR)", "Materiał (MSEG-MATNR)", ["MATNR", "material"], True),
    "partner": ("Vendor (LIFNR)", "Dostawca (LIFNR)", ["LIFNR", "vendor", "supplier"], True),
    "partner_country": ("Vendor / dispatch country (LAND1)", "Kraj dostawcy / wysyłki (LAND1)", ["LAND1", "country"], True),
    "tax_code": ("Tax code (EKPO-MWSKZ)", "Kod VAT (EKPO-MWSKZ)", ["MWSKZ", "tax code"], False),
    "value": ("Value in EUR (MSEG-DMBTR)", "Wartość w EUR (MSEG-DMBTR)", ["DMBTR", "value", "amount"], True),
    "quantity": ("Quantity (MSEG-MENGE)", "Ilość (MSEG-MENGE)", ["MENGE", "quantity"], False),
    "incoterms": ("Incoterms (EKKO-INCO1)", "Incoterms (EKKO-INCO1)", ["INCO1", "incoterms"], False),
    "nature": ("Business transaction type / nature of transaction (EXART)", "Rodzaj transakcji (EXART)", ["EXART", "nature of transaction"], False),
    "transport_mode": ("Mode of transport at the border (EXPVZ)", "Rodzaj transportu na granicy (EXPVZ)", ["EXPVZ", "mode of transport"], False),
    "region": ("Region of destination (plant region)", "Region przeznaczenia (region zakładu)", ["HERKR", "region"], False),
}

INTRASTAT_FIELDS: dict[str, tuple[str, str, list[str], bool]] = {
    "company_code": ("Company code", "Spółka", ["BUKRS", "company code"], True),
    "flow": ("Flow: D dispatch / A arrival", "Kierunek: D wywóz / A przywóz", ["FLOW", "flow", "direction"], True),
    "period": ("Reporting month (YYYY-MM)", "Miesiąc sprawozdawczy (RRRR-MM)", ["PERIOD", "period", "month"], True),
    "ref_doc": ("Reference document: billing document or material document", "Dokument źródłowy: faktura lub dokument materiałowy", ["REFDOC", "reference document", "VBELN", "MBLNR"], True),
    "ref_item": ("Reference item", "Pozycja dokumentu źródłowego", ["REFITEM", "reference item", "POSNR", "ZEILE"], False),
    "cn8": ("Commodity code CN8", "Kod CN8", ["STAWN", "cn8", "commodity code"], False),
    "partner_country": ("Partner Member State", "Kraj partnera", ["LAND1", "partner country", "country"], False),
    "partner_vat": ("Partner VAT ID (dispatches)", "NIP VAT UE partnera (wywóz)", ["STCEG", "partner vat", "vat id"], False),
    "origin": ("Country of origin", "Kraj pochodzenia", ["HERKL", "country of origin", "origin"], False),
    "value": ("Invoice value in EUR", "Wartość fakturowa w EUR", ["WERT", "value", "invoice value"], True),
    "net_mass": ("Net mass in kg", "Masa netto w kg", ["NTGEW", "net mass", "weight"], False),
    "supp_qty": ("Quantity in supplementary unit", "Ilość w jednostce uzupełniającej", ["MENGE_BES", "supplementary quantity", "supp qty"], False),
    "nature": ("Nature of transaction", "Rodzaj transakcji", ["EXART", "nature of transaction"], False),
    "transport_mode": ("Mode of transport", "Rodzaj transportu", ["EXPVZ", "mode of transport"], False),
    "region": ("Region of origin / destination", "Region pochodzenia / przeznaczenia", ["HERKR", "region"], False),
}

MATERIAL_FIELDS: dict[str, tuple[str, str, list[str], bool]] = {
    "material": ("Material (MARA-MATNR)", "Materiał (MARA-MATNR)", ["MATNR", "material"], True),
    "plant": ("Plant (MARC-WERKS) - empty = all plants", "Zakład (MARC-WERKS) - puste = wszystkie zakłady", ["WERKS", "plant"], False),
    "cn8": ("Commodity code (MARC-STAWN)", "Kod CN (MARC-STAWN)", ["STAWN", "cn8", "commodity code"], False),
    "net_mass": ("Net weight in kg (MARA-NTGEW)", "Masa netto w kg (MARA-NTGEW)", ["NTGEW", "net weight", "net mass"], False),
    "supp_unit": ("Supplementary unit (e.g. p/st, pa, l)", "Jednostka uzupełniająca (np. p/st, pa, l)", ["BEMEH", "supplementary unit", "supp unit"], False),
    "origin": ("Country of origin (MARC-HERKL)", "Kraj pochodzenia (MARC-HERKL)", ["HERKL", "country of origin", "origin"], False),
    "description": ("Material description (MAKT-MAKTX)", "Opis materiału (MAKT-MAKTX)", ["MAKTX", "description"], False),
}

PARTNER_FIELDS: dict[str, tuple[str, str, list[str], bool]] = {
    "partner": ("Customer / vendor number (KUNNR / LIFNR)", "Numer klienta / dostawcy (KUNNR / LIFNR)", ["PARTNER", "KUNNR", "LIFNR", "partner"], True),
    "role": ("Role: customer / vendor", "Rola: klient / dostawca", ["ROLE", "role"], False),
    "country": ("Country (LAND1)", "Kraj (LAND1)", ["LAND1", "country"], False),
    "vat_id": ("EU VAT ID (STCEG)", "NIP VAT UE (STCEG)", ["STCEG", "vat id", "vat number"], False),
    "name": ("Name (NAME1)", "Nazwa (NAME1)", ["NAME1", "name"], False),
}

SCHEMAS = {"otc": OTC_FIELDS, "stp": STP_FIELDS, "intrastat": INTRASTAT_FIELDS, "materials": MATERIAL_FIELDS, "partners": PARTNER_FIELDS}
KINDS = list(SCHEMAS)
NUMERIC = {"value", "quantity", "net_mass", "supp_qty"}
DATES = {"billing_date", "posting_date"}
COUNTRIES = {"partner_country", "country", "origin"}
UPPER = {"company_code", "billing_type", "item_category", "plant", "shipping_point", "tax_code", "incoterms", "movement_type", "flow", "transport_mode"}
FLOW_VALUES = {"d": "D", "dispatch": "D", "2": "D", "wywoz": "D", "a": "A", "arrival": "A", "1": "A", "przywoz": "A"}


def field_label(kind: str, field: str, lang: str = "en") -> str:
    spec = SCHEMAS[kind].get(field)
    return field if not spec else (spec[1] if lang == "pl" else spec[0])


def propose(columns: list[str], kind: str) -> dict[str, str]:
    """field -> column: the field name or its technical alias first, then the other aliases; each column used once."""
    by_norm: dict[str, str] = {}
    for c in columns:
        by_norm.setdefault(_norm(c), c)
    used: set[str] = set()
    out: dict[str, str] = {}
    for rnd in (0, 1):
        for f, (_en, _pl, aliases, _req) in SCHEMAS[kind].items():
            if f in out:
                continue
            for a in ([f, aliases[0]] if rnd == 0 else aliases[1:]):
                c = by_norm.get(_norm(a))
                if c is not None and c not in used:
                    out[f] = c
                    used.add(c)
                    break
    return out


def missing(mapping: dict[str, str], kind: str) -> list[str]:
    return [f for f, spec in SCHEMAS[kind].items() if spec[3] and not mapping.get(f)]


def apply(df: pd.DataFrame, mapping: dict[str, str], kind: str) -> pd.DataFrame:
    """Canonical frame: one column per field (empty when not mapped), typed."""
    out = pd.DataFrame(index=df.index)
    for f in SCHEMAS[kind]:
        col = mapping.get(f)
        s = df[col] if col and col in df.columns else pd.Series([""] * len(df), index=df.index, dtype="object")
        if f in NUMERIC:
            out[f] = to_num(s) if col else 0.0
        elif f in DATES:
            out[f] = to_date(s)
        elif f in COUNTRIES:
            out[f] = _country(s)
        else:
            t = _text(s)
            out[f] = t.str.upper() if f in UPPER else t
    if kind == "intrastat":
        out["flow"] = out["flow"].map(lambda v: FLOW_VALUES.get(str(v).strip().lower(), str(v).strip().upper()[:1]))
        p = out["period"].astype(str)
        d = to_date(p.where(p.str.len() > 7, p + "-01"))
        out["period"] = d.dt.strftime("%Y-%m").fillna(p)
    if kind == "partners":
        out["role"] = out["role"].str.lower().map(lambda v: "vendor" if v.startswith(("v", "l", "d", "s")) and v else ("customer" if v else ""))
    if kind == "materials":
        out["supp_unit"] = out["supp_unit"].str.lower()
    return out.reset_index(drop=True)
