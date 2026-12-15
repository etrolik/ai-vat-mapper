"""Field lists, aliases and normalisation for the VAT <-> Intrastat sync (v3.7.0).

Three inputs, each with SAP-style technical names in the sample files:

* VAT register extract  - BKPF / BSEG / BSET-like: one row per tax line of an accounting document.
* Intrastat report      - one row per Intrastat line, built from invoiced billing documents VBRK / VBRP (SAP standard,
                          default) or from deliveries / goods movements LIKP / LIPS / MKPF / MSEG.
* Document flow         - VBFA / EKBE-like: preceding -> subsequent document links (optional).

Uploaded files may use other column names: columns are matched by alias (SAP, Oracle, generic English / Polish)
and the user can override every field in the UI.
"""

from __future__ import annotations

import re
import unicodedata

import pandas as pd

# field -> (description EN, description PL, aliases, required)
VAT_FIELDS: dict[str, tuple[str, str, list[str], bool]] = {
    "company_code": ("Company code (SAP BKPF-BUKRS; Oracle legal entity)", "Jednostka gospodarcza / spółka (SAP BKPF-BUKRS; Oracle legal entity)",
                     ["BUKRS", "company code", "company", "legal_entity", "LEGAL_ENTITY_ID", "spolka", "jednostka"], False),
    "fi_document": ("Accounting document number (SAP BKPF-BELNR; Oracle GL / XLA voucher)", "Numer dokumentu księgowego (SAP BKPF-BELNR; Oracle dowód GL / XLA)",
                    ["BELNR", "accounting document", "fi document", "document number", "doc_no", "VOUCHER", "DOC_SEQUENCE_VALUE", "numer dokumentu"], False),
    "fiscal_year": ("Fiscal year (SAP BKPF-GJAHR)", "Rok obrotowy (SAP BKPF-GJAHR)", ["GJAHR", "fiscal year", "year", "rok"], False),
    "line_item": ("Tax line item (SAP BSET-BUZEI)", "Pozycja podatkowa (SAP BSET-BUZEI)", ["BUZEI", "line", "line item", "item", "pozycja"], False),
    "doc_type": ("Accounting document type (SAP BKPF-BLART: RV billing, RE vendor invoice, SA internal)", "Rodzaj dokumentu księgowego (SAP BKPF-BLART: RV faktura SD, RE faktura zakupu, SA dokument wewnętrzny)",
                 ["BLART", "document type", "doc type", "rodzaj dokumentu"], False),
    "posting_date": ("Posting date - decides the VAT period (SAP BKPF-BUDAT)", "Data księgowania - decyduje o okresie VAT (SAP BKPF-BUDAT)",
                     ["BUDAT", "posting date", "GL_DATE", "tax point date", "data ksiegowania", "date"], True),
    "reference": ("External reference / legal invoice number (SAP BKPF-XBLNR; Oracle TRX_NUMBER / INVOICE_NUM)", "Referencja / numer faktury (SAP BKPF-XBLNR; Oracle TRX_NUMBER / INVOICE_NUM)",
                  ["XBLNR", "reference", "invoice number", "invoice_no", "TRX_NUMBER", "INVOICE_NUM", "numer faktury"], False),
    "billing_doc": ("SD billing document (SAP VBRK-VBELN, BSEG-VBELN; Oracle CUSTOMER_TRX_ID)", "Dokument fakturowania SD (SAP VBRK-VBELN, BSEG-VBELN; Oracle CUSTOMER_TRX_ID)",
                    ["VBELN", "VBELN_VF", "billing document", "billing doc", "CUSTOMER_TRX_ID", "dokument sprzedazy"], False),
    "purchase_order": ("Purchase order (SAP BSEG-EBELN / EKBE; Oracle PO_HEADER_ID)", "Zamówienie zakupu (SAP BSEG-EBELN / EKBE; Oracle PO_HEADER_ID)",
                       ["EBELN", "purchase order", "PO", "PO_NUMBER", "PO_HEADER_ID", "zamowienie"], False),
    "billing_type": ("Billing type (SAP VBRK-FKART: F2 invoice, G2 credit memo, L2 debit memo, RE returns credit)", "Rodzaj faktury (SAP VBRK-FKART: F2 faktura, G2 korekta in minus, L2 korekta in plus, RE korekta ze zwrotu)",
                     ["FKART", "billing type", "invoice type", "TRX_TYPE", "rodzaj faktury"], False),
    "tax_code": ("VAT tax code (SAP BSET-MWSKZ; Oracle TAX_RATE_CODE)", "Kod podatku VAT (SAP BSET-MWSKZ; Oracle TAX_RATE_CODE)",
                 ["MWSKZ", "tax code", "vat code", "TAX_RATE_CODE", "TAX_CODE", "kod vat", "kod podatku"], False),
    "vat_kind": ("Transaction kind (optional - else derived from the tax code map): goods_supply, goods_acquisition, call_off_supply, service_supply, service_acquisition, triangulation, exclude",
                 "Rodzaj transakcji (opcjonalnie - inaczej z mapy kodów VAT): goods_supply (WDT), goods_acquisition (WNT), call_off_supply, service_supply, service_acquisition, triangulation, exclude",
                 ["vat kind", "transaction kind", "kind", "rodzaj transakcji"], False),
    "partner_country": ("Partner country (SAP KNA1/LFA1-LAND1 or the VAT ID prefix)", "Kraj kontrahenta (SAP KNA1/LFA1-LAND1 lub prefiks NIP UE)",
                        ["LAND1", "partner country", "country", "customer country", "COUNTRY", "kraj"], True),
    "vat_id": ("Partner VAT ID (SAP BSEG-STCEG)", "NIP UE kontrahenta (SAP BSEG-STCEG)", ["STCEG", "vat id", "vat number", "TAX_REFERENCE", "nip", "nip ue"], False),
    "partner": ("Customer / vendor number (SAP KUNNR / LIFNR)", "Numer klienta / dostawcy (SAP KUNNR / LIFNR)", ["PARTNER", "KUNNR", "LIFNR", "customer", "vendor", "kontrahent"], False),
    "net_value": ("Taxable base in EUR / reporting currency (SAP BSET-HWBAS)", "Podstawa opodatkowania w EUR / walucie raportowania (SAP BSET-HWBAS)",
                  ["HWBAS", "net value", "net amount", "taxable amount", "base", "TAXABLE_AMT", "wartosc netto", "podstawa"], True),
    "plant": ("Plant (SAP BSEG-WERKS / VBRP-WERKS) - optional, used by the diagnosis", "Zakład (SAP BSEG-WERKS / VBRP-WERKS) - opcjonalnie, dla diagnozy",
              ["WERKS", "plant", "site", "ORGANIZATION_ID", "zaklad"], False),
    "currency": ("Document currency (SAP BKPF-WAERS) - optional", "Waluta dokumentu (SAP BKPF-WAERS) - opcjonalnie", ["WAERS", "currency", "doc currency", "CURRENCY_CODE", "waluta"], False),
    "fx_rate": ("Exchange rate used for VAT (SAP BKPF-KURSF) - optional", "Kurs waluty użyty dla VAT (SAP BKPF-KURSF) - opcjonalnie",
                ["KURSF", "exchange rate", "fx rate", "EXCHANGE_RATE", "kurs"], False),
    "quantity": ("Billed quantity (SAP VBRP-FKIMG / BSEG-MENGE, when the extract has it) - optional", "Ilość zafakturowana (SAP VBRP-FKIMG / BSEG-MENGE, jeśli jest w wyciągu) - opcjonalnie",
                 ["MENGE", "FKIMG", "quantity", "qty", "QUANTITY_INVOICED", "ilosc"], False),
}

INT_FIELDS: dict[str, tuple[str, str, list[str], bool]] = {
    "company_code": ("Company code (SAP BUKRS of the plant / shipping point)", "Spółka (SAP BUKRS zakładu / punktu wysyłki)", ["BUKRS", "company code", "company", "legal_entity", "spolka"], False),
    "delivery": ("Delivery number (SAP LIKP-VBELN; Oracle shipment / delivery)", "Numer dostawy (SAP LIKP-VBELN; Oracle shipment / delivery)",
                 ["VBELN_VL", "delivery", "delivery number", "SHIPMENT_REFERENCE", "DELIVERY_ID", "dostawa"], False),
    "delivery_item": ("Delivery item (SAP LIPS-POSNR)", "Pozycja dostawy (SAP LIPS-POSNR)", ["POSNR_VL", "POSNR", "delivery item", "item", "pozycja"], False),
    "material_doc": ("Material document / goods movement (SAP MKPF-MBLNR; Oracle MTL transaction)", "Dokument materiałowy / ruch towaru (SAP MKPF-MBLNR; Oracle transakcja MTL)",
                     ["MBLNR", "material document", "goods movement", "MOVEMENT_ID", "TRANSACTION_ID", "dokument materialowy"], False),
    "movement_type": ("Movement type (SAP MSEG-BWART: 601 GI delivery, 101 GR, 641 stock transfer, 631 consignment / call-off fill-up, 651 return, Y41 repair - customer-specific)",
                      "Rodzaj ruchu (SAP MSEG-BWART: 601 WZ do dostawy, 101 PZ, 641 przesunięcie, 631 konsygnacja / call-off, 651 zwrot, Y41 naprawa - własny)",
                      ["BWART", "movement type", "TRANSACTION_TYPE", "rodzaj ruchu"], False),
    "movement_date": ("Date that decides the Intrastat month: billing date (SAP VBRK-FKDAT, invoice-based report) or goods issue / receipt date (LIKP-WADAT_IST / MKPF-BUDAT, goods-movement based)",
                      "Data decydująca o miesiącu Intrastat: data faktury (SAP VBRK-FKDAT, raport z faktur) albo data wydania / przyjęcia (LIKP-WADAT_IST / MKPF-BUDAT, raport z ruchów towaru)",
                      ["FKDAT", "WADAT_IST", "BUDAT_MKPF", "billing date", "goods issue date", "movement date", "receipt date", "TRANSACTION_DATE", "data wydania", "date"], True),
    "material": ("Material (SAP MATNR)", "Materiał (SAP MATNR)", ["MATNR", "material", "item number", "INVENTORY_ITEM_ID", "material_id", "indeks"], False),
    "cn8": ("CN8 commodity code (SAP MARC-STAWN)", "Kod CN8 (SAP MARC-STAWN)", ["STAWN", "cn8", "commodity code", "hs code", "kod cn"], False),
    "net_kg": ("Net mass kg (SAP LIPS-NTGEW in KG)", "Masa netto kg (SAP LIPS-NTGEW w KG)", ["NTGEW", "net mass", "net weight", "net_mass_kg", "masa netto"], False),
    "stat_value": ("Statistical / invoice value in EUR as reported in Intrastat", "Wartość statystyczna / fakturowa w EUR jak w Intrastat",
                   ["STAT_VALUE", "statistical value", "invoice value", "value", "stat value", "wartosc statystyczna", "wartosc"], True),
    "flow": ("Flow: D = dispatch, A = arrival (SAP report direction)", "Kierunek: D = wywóz (dispatch), A = przywóz (arrival)", ["FLOW", "flow", "direction", "kierunek"], True),
    "partner_country": ("Partner Member State (dispatch: destination; arrival: consignment)", "Kraj partnerski (wywóz: przeznaczenia; przywóz: wysyłki)",
                        ["LAND1", "partner country", "country", "member state", "kraj"], True),
    "transaction_nature": ("Nature of transaction (SAP EXART), e.g. 11 sale, 21 return", "Rodzaj transakcji (SAP EXART), np. 11 sprzedaż, 21 zwrot",
                           ["EXART", "nature of transaction", "transaction nature", "rodzaj transakcji"], False),
    "billing_type": ("Billing type of the billing document (SAP VBRK-FKART: F2 invoice, RE returns credit, F8 pro-forma)", "Rodzaj dokumentu fakturowania (SAP VBRK-FKART: F2 faktura, RE korekta ze zwrotu, F8 pro-forma)",
                     ["FKART", "billing type", "invoice type", "rodzaj faktury"], False),
    "billing_item": ("Billing item (SAP VBRP-POSNR)", "Pozycja faktury (SAP VBRP-POSNR)", ["POSNR_VF", "billing item", "invoice item", "pozycja faktury"], False),
    "billing_ref": ("Billing document (SAP VBRK-VBELN) - on every line of an invoice-based report", "Dokument fakturowania (SAP VBRK-VBELN) - na każdej linii raportu z faktur",
                    ["VBELN_VF", "billing ref", "billing document", "invoice ref", "CUSTOMER_TRX_ID", "referencja faktury"], False),
    "purchase_order": ("Purchase order (SAP MSEG-EBELN)", "Zamówienie zakupu (SAP MSEG-EBELN)", ["EBELN", "purchase order", "PO", "PO_NUMBER", "zamowienie"], False),
    "reference": ("External reference (SAP LIKP-XABLN / MKPF-XBLNR: delivery note or supplier invoice)", "Referencja zewnętrzna (SAP LIKP-XABLN / MKPF-XBLNR: WZ dostawcy lub numer faktury)",
                  ["XBLNR", "XABLN", "reference", "delivery note", "referencja"], False),
    "plant": ("Plant (SAP VBRP-WERKS / LIPS-WERKS) - optional, used by the diagnosis", "Zakład (SAP VBRP-WERKS / LIPS-WERKS) - opcjonalnie, dla diagnozy",
              ["WERKS", "plant", "site", "ORGANIZATION_ID", "zaklad"], False),
    "invoice_value": ("Invoice value of the item in EUR before statistical-value adjustments (SAP VBRP-NETWR converted) - optional", "Wartość fakturowa pozycji w EUR przed korektą do wartości statystycznej (SAP VBRP-NETWR po przeliczeniu) - opcjonalnie",
                      ["NETWR", "invoice net value", "net invoice value", "NETWR_VF", "wartosc fakturowa"], False),
    "incoterms": ("Delivery terms / Incoterms (SAP VBKD-INCO1) - optional", "Warunki dostawy / Incoterms (SAP VBKD-INCO1) - opcjonalnie",
                  ["INCO1", "incoterms", "delivery terms", "FOB_POINT", "warunki dostawy"], False),
    "quantity": ("Quantity on the Intrastat line (SAP VBRP-FKIMG / LIPS-LFIMG) - optional", "Ilość na linii Intrastat (SAP VBRP-FKIMG / LIPS-LFIMG) - opcjonalnie",
                 ["FKIMG", "LFIMG", "quantity", "qty", "MENGE", "ilosc"], False),
    "currency": ("Billing document currency (SAP VBRK-WAERK) - optional", "Waluta faktury (SAP VBRK-WAERK) - opcjonalnie", ["WAERK", "currency", "doc currency", "waluta"], False),
    "fx_rate": ("Exchange rate used for Intrastat (SAP VBRK-KURRF) - optional", "Kurs waluty użyty dla Intrastat (SAP VBRK-KURRF) - opcjonalnie",
                ["KURRF", "exchange rate", "fx rate", "kurs"], False),
}

FLOW_FIELDS: dict[str, tuple[str, str, list[str], bool]] = {
    "preceding_doc": ("Preceding document (SAP VBFA-VBELV)", "Dokument poprzedzający (SAP VBFA-VBELV)", ["VBELV", "preceding document", "from document", "dokument poprzedzajacy"], True),
    "preceding_type": ("Preceding document category (SAP VBFA-VBTYP_V: C order, J delivery, T returns delivery, M invoice)", "Kategoria dokumentu poprzedzającego (SAP VBFA-VBTYP_V: C zlecenie, J dostawa, T dostawa zwrotna, M faktura)",
                       ["VBTYP_V", "preceding type", "from type"], False),
    "subsequent_doc": ("Subsequent document (SAP VBFA-VBELN)", "Dokument następny (SAP VBFA-VBELN)", ["VBELN", "subsequent document", "to document", "dokument nastepny"], True),
    "subsequent_type": ("Subsequent document category (SAP VBFA-VBTYP_N: J delivery, M invoice, O credit memo, P debit memo, R goods movement)", "Kategoria dokumentu następnego (SAP VBFA-VBTYP_N: J dostawa, M faktura, O korekta minus, P korekta plus, R ruch towaru)",
                        ["VBTYP_N", "subsequent type", "to type"], False),
}

NUM_FIELDS = ("net_value", "stat_value", "net_kg", "quantity", "invoice_value", "fx_rate")
SCHEMAS = {"vat": VAT_FIELDS, "intrastat": INT_FIELDS, "docflow": FLOW_FIELDS}
KINDS = ["goods_supply", "goods_acquisition", "call_off_supply", "service_supply", "service_acquisition", "triangulation", "exclude"]
# Sample-company tax codes (customising differs per company - editable in the app).
DEFAULT_TAX_CODES = {
    "E1": "goods_supply",        # intra-EU supply of goods 0 % (WDT)
    "E2": "call_off_supply",     # intra-EU supply from call-off stock (art. 17a)
    "S1": "service_supply",      # B2B services, reverse charge at the customer (art. 44 / 196)
    "T1": "triangulation",       # simplified triangulation, intermediary (art. 141)
    "V1": "goods_acquisition",   # intra-EU acquisition of goods (WNT)
    "V2": "service_acquisition", # services received, reverse charge (import of services)
    "A1": "exclude",             # domestic supply 23 % - out of the intra-EU scope, kept in the register for the diagnosis
}
TAX_CODE_TEXT = {
    "E1": ("Intra-EU supply of goods 0 % (WDT)", "Wewnątrzwspólnotowa dostawa towarów 0 % (WDT)"),
    "E2": ("Intra-EU supply from call-off stock", "WDT z magazynu call-off stock"),
    "S1": ("B2B services to EU customers (reverse charge)", "Usługi B2B dla kontrahentów z UE (odwrotne obciążenie)"),
    "T1": ("Triangulation - intermediary", "Transakcja trójstronna - pośrednik"),
    "V1": ("Intra-EU acquisition of goods (WNT)", "Wewnątrzwspólnotowe nabycie towarów (WNT)"),
    "V2": ("Services received from EU (reverse charge)", "Import usług z UE (odwrotne obciążenie)"),
    "A1": ("Domestic supply 23 % – out of the intra-EU scope", "Dostawa krajowa 23 % – poza zakresem wewnątrzwspólnotowym"),
}
KIND_FLOW = {"goods_supply": "D", "call_off_supply": "D", "service_supply": "D", "triangulation": "D",
             "goods_acquisition": "A", "service_acquisition": "A"}
GOODS_KINDS = {"goods_supply", "goods_acquisition"}
CREDIT_BILLING_TYPES = {"G2", "RE", "S1_CANCEL", "CR"}
DEBIT_BILLING_TYPES = {"L2", "DR"}
FLOW_VALUES = {"d": "D", "2": "D", "dispatch": "D", "dispatches": "D", "wywoz": "D", "wywóz": "D", "out": "D", "x": "D", "e": "D",
               "a": "A", "1": "A", "arrival": "A", "arrivals": "A", "przywoz": "A", "przywóz": "A", "in": "A", "m": "A", "i": "A"}
KEY_ONE_OF = {"vat": ["fi_document", "reference", "billing_doc"], "intrastat": ["delivery", "material_doc", "billing_ref", "purchase_order", "reference"]}


def _norm(name: str) -> str:
    text = unicodedata.normalize("NFKD", str(name).lower().replace("ł", "l"))
    return re.sub(r"[^a-z0-9]", "", "".join(ch for ch in text if not unicodedata.combining(ch)))


def propose(columns: list[str], kind: str) -> dict[str, str]:
    """field -> column, exact technical name first, then aliases. Each column used once."""
    fields = SCHEMAS[kind]
    by_norm = {}
    for c in columns:
        by_norm.setdefault(_norm(c), c)
    used: set[str] = set()
    out: dict[str, str] = {}
    for rnd in (0, 1):  # round 0: field name itself and the first (technical) alias; round 1: other aliases
        for f, (_en, _pl, aliases, _req) in fields.items():
            if f in out:
                continue
            names = [f, aliases[0]] if rnd == 0 else aliases[1:]
            for a in names:
                c = by_norm.get(_norm(a))
                if c is not None and c not in used:
                    out[f] = c
                    used.add(c)
                    break
    return out


def missing(mapping: dict[str, str], kind: str) -> list[str]:
    req = [f for f, spec in SCHEMAS[kind].items() if spec[3]]
    miss = [f for f in req if not mapping.get(f)]
    if kind == "vat" and not (mapping.get("tax_code") or mapping.get("vat_kind")):
        miss.append("tax_code")
    one = KEY_ONE_OF.get(kind)
    if one and not any(mapping.get(f) for f in one):
        miss.append(" / ".join(one))
    return miss


def to_num(s: pd.Series) -> pd.Series:
    if pd.api.types.is_numeric_dtype(s):
        return pd.to_numeric(s, errors="coerce").fillna(0.0).astype(float)
    t = s.astype("string").fillna("").str.replace("\u00a0", "", regex=False).str.replace(" ", "", regex=False)
    comma_dec = t.str.contains(r",\d{1,2}$", regex=True)
    t = t.where(~comma_dec, t.str.replace(".", "", regex=False).str.replace(",", ".", regex=False))
    t = t.str.replace(",", "", regex=False)
    neg = t.str.endswith("-")  # SAP trailing minus
    t = t.str.rstrip("-")
    v = pd.to_numeric(t, errors="coerce").fillna(0.0).astype(float)
    return v.where(~neg, -v)


def to_date(s: pd.Series) -> pd.Series:
    t = s.astype("string").fillna("").str.strip()
    iso = pd.to_datetime(t.where(t.str.match(r"^\d{4}-?\d{2}-?\d{2}")), errors="coerce", format="mixed")
    other = pd.to_datetime(t.where(~t.str.match(r"^\d{4}-?\d{2}-?\d{2}")), errors="coerce", dayfirst=True, format="mixed")
    return iso.fillna(other)


def _text(s: pd.Series) -> pd.Series:
    t = s.astype("string").fillna("").str.strip()
    return t.str.replace(r"\.0$", "", regex=True)


def _country(s: pd.Series) -> pd.Series:
    t = _text(s).str.upper().str[:2]
    return t.replace({"EL": "GR", "UK": "GB"})


def apply(raw: pd.DataFrame, mapping: dict[str, str], kind: str) -> pd.DataFrame:
    """Raw frame + mapping -> internal frame with every field present (empty when not mapped)."""
    fields = SCHEMAS[kind]
    out = pd.DataFrame(index=raw.index)
    for f in fields:
        col = mapping.get(f)
        out[f] = raw[col] if col and col in raw.columns else ""
    out = out.reset_index(drop=True)
    for f in fields:
        if f in NUM_FIELDS:
            out[f] = to_num(out[f]) if mapping.get(f) else 0.0
        elif f in ("posting_date", "movement_date"):
            out[f] = to_date(out[f])
        elif f in ("partner_country",):
            out[f] = _country(out[f])
        else:
            out[f] = _text(out[f])
    if kind == "intrastat":
        fl = out["flow"].str.lower().map(FLOW_VALUES)
        out["flow"] = fl.fillna(out["flow"].str.upper())
    if kind == "vat":
        for c in ("tax_code", "billing_type", "doc_type"):
            out[c] = out[c].str.upper()
    out.insert(0, "row_id", range(1, len(out) + 1))
    return out


def template_excel(kind: str, lang: str = "en", example: pd.DataFrame | None = None) -> bytes:
    """Upload template: row 1 description (* = required), row 2 SAP-style column name, example rows from row 3."""
    import io

    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill

    fields = SCHEMAS[kind]
    wb = Workbook()
    ws = wb.active
    ws.title = {"vat": "VAT_register", "intrastat": "Intrastat_report", "docflow": "Doc_flow"}[kind]
    cols = list(fields)
    for i, f in enumerate(cols, start=1):
        en, pl, aliases, req = fields[f]
        d = ws.cell(1, i, ("* " if req else "") + (pl if lang == "pl" else en) + f"  [{f}]")
        d.fill, d.font, d.alignment = PatternFill("solid", fgColor="DDEBF7"), Font(italic=True, color="1F4E79"), Alignment(wrap_text=True, vertical="top")
        h = ws.cell(2, i, aliases[0] if kind != "docflow" or f != "subsequent_doc" else "VBELN")
        h.fill, h.font = PatternFill("solid", fgColor="1F4E79"), Font(color="FFFFFF", bold=True)
        ws.column_dimensions[h.column_letter].width = 20
    ws.row_dimensions[1].height = 75
    ws.freeze_panes = "A3"
    if example is not None:
        heads = [ws.cell(2, i).value for i in range(1, len(cols) + 1)]
        for r, rec in enumerate(example.head(12).to_dict("records"), start=3):
            for i, h in enumerate(heads, start=1):
                v = rec.get(h)
                ws.cell(r, i, None if v is None or (isinstance(v, float) and pd.isna(v)) else v)
    info = wb.create_sheet("About")
    msg = {"en": ["Row 1 = description (* = required), row 2 = column name used by the app (SAP technical name). Other names are also recognised and can be mapped in the app.",
                  "Values in EUR (or one reporting currency). Dates as YYYY-MM-DD or DD.MM.YYYY.",
                  "Portfolio demo - not legal or tax advice."],
           "pl": ["Wiersz 1 = opis (* = wymagane), wiersz 2 = nazwa kolumny (nazwa techniczna SAP). Inne nazwy też są rozpoznawane i można je zmapować w aplikacji.",
                  "Kwoty w EUR (lub jednej walucie raportowania). Daty RRRR-MM-DD lub DD.MM.RRRR.",
                  "Projekt demo - to nie jest porada prawna ani podatkowa."]}[lang if lang == "pl" else "en"]
    for m in msg:
        info.append([m])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
