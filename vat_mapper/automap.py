"""Smart auto-mapping for files from ANY system (Dynamics, NetSuite, JDE, Business One, own Excel ...).

Two kinds of evidence are combined for every (internal field, file column) pair:

1. Header similarity - the header is split into words (camelCase, snake_case,
   TABLE.FIELD) and compared with synonyms in English, Polish and German and with
   SAP / Oracle / Dynamics / NetSuite / JDE-style field names.
2. Data profiling - a sample of the values (first PROFILE_ROWS rows) is checked
   for ISO country codes, EU VAT number patterns, dates, amounts, VAT-rate-like
   percentages, short tax-code-like strings, Y/N flags, B2B/B2C, sale/purchase,
   goods/services, free text and identifiers.

Every proposal gets a confidence score (0-1) and a plain-English reason. A
greedy one-to-one assignment picks the best pairs; the user confirms or edits
them in the app. Everything is rules + profiling - no API key is needed. An
optional LLM hint (suggest_with_llm) only runs when a key is configured, with a
short timeout and a silent fallback.
"""

from __future__ import annotations

import difflib
import io
import json
import os
import re

import pandas as pd

from vat_mapper.erp_presets import (
    KINDS, PRESETS, VALUE_VOCAB, describe, norm,
)
from vat_mapper.tabular import PROFILE_ROWS, fold, parse_date, parse_number

MIN_CONFIDENCE = 0.35  # below this a column is not proposed

# ---------------------------------------------------------------------------
# Header synonyms (EN / PL / DE + ERP-style names). Lower case, words separated by spaces.
# ---------------------------------------------------------------------------
SYNONYMS: dict[str, list[str]] = {
    "invoice_id": ["invoice id", "invoice number", "invoice no", "invoice num", "document number", "document no", "doc no",
                   "doc number", "voucher", "voucher number", "belnr", "trx number", "invoiceid", "invoice", "document id",
                   "tranid", "transaction number", "document", "doc", "numer faktury", "nr faktury", "numer dokumentu",
                   "nr dokumentu", "rechnungsnummer", "rechnungsnr", "belegnummer", "belegnr", "beleg"],
    "line_no": ["line no", "line number", "line num", "linenum", "line", "item", "item no", "position", "pos", "buzei",
                "docln", "trx line number", "line id", "lnid", "line sequence number", "pozycja", "nr pozycji", "lp",
                "belegposition", "zeile", "positionsnummer"],
    "transaction_type": ["transaction type", "sale or purchase", "sales purchase", "direction", "koart", "account type",
                         "application id", "module", "ledger", "trans type", "transtype", "ar ap", "rodzaj transakcji",
                         "sprzedaz zakup", "kierunek", "buchungsart", "vorgang", "richtung", "tax direction", "invoice type"],
    "document_date": ["document date", "invoice date", "doc date", "date", "bldat", "trx date", "invoicedate", "trandate",
                      "transaction date", "posting date", "budat", "issue date", "data", "data faktury", "data wystawienia",
                      "data dokumentu", "rechnungsdatum", "belegdatum", "datum", "divj"],
    "supplier_country": ["supplier country", "vendor country", "seller country", "seller country region", "supplier country code",
                         "lfa1 land1", "country of supplier", "from party country", "kraj dostawcy", "kraj sprzedawcy",
                         "lieferantenland", "land lieferant", "verkaeuferland"],
    "customer_country": ["customer country", "buyer country", "bill to country", "billing country", "client country",
                         "customer country code", "kna1 land1", "billcountry", "buyer country region", "invoice country",
                         "kraj nabywcy", "kraj klienta", "kundenland", "land kunde", "kaeuferland"],
    "ship_from_country": ["ship from country", "dispatch country", "departure country", "eglld", "supplying country",
                          "ship from country region", "shipping from", "kraj wysylki", "kraj nadania", "versandland",
                          "abgangsland"],
    "ship_to_country": ["ship to country", "destination country", "delivery country", "egbld", "delivery country region",
                        "shipcountry", "ship country", "country of destination", "kraj dostawy", "kraj przeznaczenia",
                        "bestimmungsland", "lieferland", "empfangsland"],
    "b2b_b2c": ["b2b b2c", "b2b", "b2c", "customer type", "customer classification", "business or consumer", "party type",
                "customer category", "typ klienta", "rodzaj klienta", "kundentyp", "kundenart"],
    "goods_or_services": ["goods or services", "goods services", "item type", "product type", "itemtype", "supply type",
                          "line type", "typ pozycji", "towar usluga", "rodzaj dostawy", "warenart", "leistungsart",
                          "lieferung leistung"],
    "description": ["description", "line description", "item description", "text", "line text", "sgtxt", "memo",
                    "trx line description", "item name", "product name", "name", "narrative", "opis", "nazwa",
                    "nazwa towaru", "bezeichnung", "buchungstext", "beschreibung", "positionstext"],
    "net_amount": ["net amount", "amount", "net", "line amount", "lineamount", "taxable amount", "tax base", "base amount",
                   "wrbtr", "wsl", "extended amount", "line amt", "netamount", "net value", "amount excl vat",
                   "amount excluding tax", "kwota netto", "netto", "wartosc netto", "nettobetrag", "betrag netto",
                   "bemessungsgrundlage", "nettowert"],
    "currency": ["currency", "currency code", "curr", "ccy", "waers", "rwcur", "invoice currency code", "trx currency code",
                 "currencycode", "crcd", "waluta", "kod waluty", "waehrung", "wahrung"],
    "counterparty_vat_id": ["vat id", "vat number", "vat no", "vat reg no", "vat registration number", "tax id",
                            "tax registration number", "stceg", "tax reference", "vatnum", "vat num", "vatregnumber",
                            "customer vat", "vendor vat", "counterparty vat", "nip", "nr vat", "numer vat", "nip kontrahenta",
                            "ust idnr", "ust id", "ustid", "umsatzsteuer id", "steuernummer"],
    "is_example_data": ["is example data", "example data", "example"],
    "scenario_id": ["scenario id", "scenario", "test id", "test case", "test case id", "case id", "xblnr", "ct reference",
                    "reference", "external reference", "id scenariusza", "testfall"],
    "actual_tax_code": ["tax code", "vat code", "mwskz", "tax rate code", "taxcode", "tax item group", "sales tax code",
                        "tax group", "exr1", "returned tax code", "actual tax code", "kod vat", "kod podatku",
                        "kod podatkowy", "steuerkennzeichen", "steuerschluessel", "steuercode"],
    "actual_rate": ["tax rate", "vat rate", "rate", "kbetr", "percentage", "tax percent", "vat percent", "rate percent",
                    "returned rate", "actual rate", "tax value", "stawka", "stawka vat", "steuersatz", "mwst satz",
                    "prozentsatz"],
    "actual_reverse_charge": ["reverse charge", "rc", "rc flag", "self assessed", "self assessed flag", "reverse charge flag",
                              "reversecharge", "tax liable customer", "odwrotne obciazenie", "oo", "steuerschuldnerschaft",
                              "reverse charge verfahren", "umkehr"],
}

# ISO 3166 alpha-2 (EU + main trading partners) and Greece's VAT prefix EL, Northern Ireland XI.
COUNTRIES = set(
    "AT BE BG CY CZ DE DK EE ES FI FR GR EL HR HU IE IT LT LU LV MT NL PL PT RO SE SI SK "
    "GB XI CH NO IS LI US CA CN JP KR IN TR UA RS BA MK AL ME MD BY RU AU NZ BR MX SG HK AE SA IL ZA".split()
)
CURRENCIES = set("EUR PLN CZK HUF SEK DKK RON BGN USD GBP CHF NOK JPY CNY CAD AUD".split())
VAT_RATES = {0, 2.1, 3, 4, 5, 5.5, 6, 7, 8, 9, 9.5, 10, 12, 13, 13.5, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 25.5, 27}
VAT_ID_RE = re.compile(
    r"^(ATU\d{8}|BE[01]\d{9}|BG\d{9,10}|CY\d{8}[A-Z]|CZ\d{8,10}|DE\d{9}|DK\d{8}|EE\d{9}|EL\d{9}|ES[A-Z0-9]\d{7}[A-Z0-9]"
    r"|FI\d{8}|FR[A-Z0-9]{2}\d{9}|HR\d{11}|HU\d{8}|IE\d{7}[A-Z]{1,2}|IE\d[A-Z+*]\d{5}[A-Z]|IT\d{11}|LT(\d{9}|\d{12})"
    r"|LU\d{8}|LV\d{11}|MT\d{8}|NL\d{9}B\d{2}|PL\d{10}|PT\d{9}|RO\d{2,10}|SE\d{12}|SI\d{8}|SK\d{10}|(GB|XI)\d{9}(\d{3})?"
    r"|CHE\d{9}(MWST|TVA|IVA)?)$"
)
FLAGS = {"y", "n", "yes", "no", "true", "false", "1", "0", "x", "t", "f", "tak", "nie", "ja", "nein", "-"}
SCENARIO_RE = re.compile(r"^[A-Z]{2}-\d{3}-[A-Z0-9-]+$")


def words(header: str) -> list[str]:
    """'SellerCountryRegionId' -> ['seller', 'country', 'region', 'id']; 'LFA1-LAND1' -> ['lfa1', 'land1']."""
    text = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", str(header))
    text = re.sub(r"([A-Z]+)([A-Z][a-z])", r"\1 \2", text)
    return [w for w in re.split(r"[^a-z0-9%]+", fold(text)) if w]


_SYN_WORDS = {k: [s.split() for s in v] for k, v in SYNONYMS.items()}
_ALL_CODES: dict[str, list[str]] = {}
for _p in PRESETS.values():
    for _internal, _f in _p.fields.items():
        _ALL_CODES.setdefault(_internal, []).extend([_f.code, *_f.aliases])


def name_score(header: str, internal: str) -> tuple[float, str]:
    """Header similarity 0-1 and why."""
    hw = words(header)
    if not hw:
        return 0.0, ""
    compact = "".join(hw)
    if norm(header) == norm(internal):
        return 1.0, f"header is the app's own field name '{internal}'"
    for code in _ALL_CODES.get(internal, []):
        if norm(header) == norm(code):
            return 0.95, f"header '{header}' is the ERP field {code}"
    best, why = 0.0, ""
    for syn in _SYN_WORDS.get(internal, []):
        s_compact = "".join(syn)
        if compact == s_compact:
            return 0.9, f"header '{header}' = synonym '{' '.join(syn)}'"
        if len(syn) >= 2 and set(syn) <= set(hw):
            score = 0.8 * (len(syn) / len(hw)) ** 0.25
            if score > best:
                best, why = score, f"header '{header}' contains '{' '.join(syn)}'"
        elif len(syn) == 1 and len(s_compact) >= 5 and s_compact in hw and len(hw) <= 3:
            score = 0.6
            if score > best:
                best, why = score, f"header '{header}' contains the word '{s_compact}'"
        if len(s_compact) >= 6 and len(compact) >= 6:
            ratio = difflib.SequenceMatcher(None, compact, s_compact).ratio()
            if ratio >= 0.85 and 0.7 * ratio > best:
                best, why = 0.7 * ratio, f"header '{header}' resembles '{' '.join(syn)}'"
    return best, why


# ---------------------------------------------------------------------------
# Data profiling (vectorised, on a sample)
# ---------------------------------------------------------------------------
def profile_column(values: pd.Series) -> dict[str, float]:
    """Share of non-empty sample values that look like each kind of content."""
    s = values.astype("string").str.strip()
    s = s[s.notna() & (s != "")]
    n = len(s)
    if n == 0:
        return {"empty": 1.0}
    up = s.str.upper()
    low = s.str.lower()
    num = parse_number(s)
    is_num = num.notna()
    numeric = float(is_num.mean())
    p: dict[str, float] = {"empty": 0.0, "numeric": numeric}
    p["country"] = float(up.isin(COUNTRIES).mean())
    p["currency"] = float(up.isin(CURRENCIES).mean())
    p["vat_id"] = float(up.str.replace(r"[\s.\-]", "", regex=True).str.match(VAT_ID_RE).fillna(False).mean())
    p["date"] = float(parse_date(s).notna().mean()) if numeric < 0.95 or s.str.len().median() >= 8 else 0.0
    p["flag"] = float(low.isin(FLAGS).mean())
    for field, vocab in VALUE_VOCAB.items():
        p[field] = float(low.isin(set(vocab)).mean())
    rates = num[is_num]
    p["rate"] = float(rates.round(2).isin(VAT_RATES).sum() / n) if len(rates) else 0.0
    has_dec = s.str.contains(r"\d[.,]\d{1,2}$", regex=True).fillna(False)
    p["amount"] = float((is_num & (has_dec | (num.abs() >= 30))).mean())
    small_int = is_num & (num == num.round()) & (num >= 0) & (num < 10000)
    p["small_int"] = float(small_int.mean())
    lengths = s.str.len()
    p["text"] = float(((lengths >= 12) & s.str.contains(" ", regex=False)).mean())
    p["code_like"] = float((s.str.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_\-./]{0,11}") & (lengths <= 12)).fillna(False).mean())
    unique = s.nunique() / n
    p["unique"] = float(unique)
    p["id_like"] = float((s.str.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_\-/.]{1,29}").fillna(False) & ~s.str.contains(" ")).mean()) * min(1.0, unique * 1.2)
    p["scenario_like"] = float(up.str.match(SCENARIO_RE).fillna(False).mean())
    return p


def profile_score(p: dict[str, float], internal: str) -> tuple[float, str]:
    """How well a column's content fits an internal field (0-1) and why."""
    if p.get("empty"):
        return 0.0, ""
    pct = lambda v: f"{v * 100:.0f}%"  # noqa: E731
    if internal in ("supplier_country", "customer_country", "ship_from_country", "ship_to_country"):
        return p["country"] * 0.6, f"{pct(p['country'])} of values are ISO country codes"
    if internal == "counterparty_vat_id":
        return p["vat_id"] * 0.9, f"{pct(p['vat_id'])} of values match EU VAT number patterns"
    if internal == "document_date":
        return p["date"] * 0.8, f"{pct(p['date'])} of values are dates"
    if internal == "currency":
        return p["currency"] * 0.85, f"{pct(p['currency'])} of values are currency codes"
    if internal == "net_amount":
        score = p["amount"] * 0.7 * (1 - 0.6 * p["rate"]) * (1 - 0.5 * p["small_int"] * (1 - p["amount"]))
        return score, f"{pct(p['amount'])} of values are amounts"
    if internal in ("actual_rate", "suggested_rate"):
        return p["rate"] * 0.75, f"{pct(p['rate'])} of values are common VAT rates"
    if internal == "actual_reverse_charge":
        return p["flag"] * 0.7, f"{pct(p['flag'])} of values are Y/N flags"
    if internal in VALUE_VOCAB:
        return p[internal] * 0.85, f"{pct(p[internal])} of values look like {describe(internal).lower()} values"
    if internal == "description":
        return p["text"] * 0.7, f"{pct(p['text'])} of values are free text"
    if internal == "line_no":
        return p["small_int"] * 0.5 * (1 - p["rate"] * 0.5) * (1 - p["unique"] * 0.3), f"{pct(p['small_int'])} of values are small whole numbers"
    if internal == "scenario_id":
        score = max(p["scenario_like"] * 0.9, p["id_like"] * 0.45)
        return score, f"{pct(max(p['scenario_like'], p['id_like']))} of values look like scenario IDs"
    if internal == "invoice_id":
        score = p["id_like"] * 0.5 * (1 - p["amount"]) * (1 - p["country"]) * (1 - p["currency"]) * (1 - 0.5 * p["date"])
        return score, f"{pct(p['id_like'])} of values look like document numbers"
    if internal in ("actual_tax_code", "suggested_tax_code"):
        score = p["code_like"] * 0.5 * (1 - p["country"]) * (1 - p["numeric"] * 0.6) * (1 - p["unique"] * 0.5) * (1 - p["flag"])
        return score, f"{pct(p['code_like'])} of values are short code-like strings"
    return 0.0, ""


def combine(name: float, prof: float) -> float:
    """Combine header and content evidence into one confidence (0-0.99)."""
    if name and prof:
        conf = max(name, prof) + 0.35 * min(name, prof)
    else:
        conf = max(name, prof)
    return round(min(conf, 0.99), 2)


def propose_mapping(frame: pd.DataFrame, kind: str = "invoice", sample_rows: int = PROFILE_ROWS,
                    hints: dict[str, str] | None = None) -> list[dict]:
    """Proposed column for every internal field: file_column ("" if none), confidence, reason.

    hints (internal -> column, e.g. from an LLM or a saved mapping) add confidence to that pair.
    """
    required, optional = KINDS[kind]
    internals = required + optional
    sample = frame.head(sample_rows)
    profiles = {c: profile_column(sample[c]) for c in frame.columns}
    pairs = []
    for col in frame.columns:
        for internal in internals:
            ns, nwhy = name_score(col, internal)
            ps, pwhy = profile_score(profiles[col], internal)
            conf = combine(ns, ps)
            reasons = [r for r, v in ((nwhy, ns), (pwhy, ps)) if r and v >= 0.15]
            if hints and hints.get(internal) == col:
                conf = round(min(0.99, conf + 0.25), 2)
                reasons.append("suggested by the AI hint / saved mapping")
            if conf >= MIN_CONFIDENCE:
                pairs.append((conf, ns, internal, col, "; ".join(reasons)))
    pairs.sort(key=lambda x: (-x[0], -x[1]))
    chosen: dict[str, tuple[str, float, str]] = {}
    used: set[str] = set()
    for conf, _, internal, col, why in pairs:
        if internal in chosen or col in used:
            continue
        chosen[internal] = (col, conf, why)
        used.add(col)
    out = []
    for internal in internals:
        col, conf, why = chosen.get(internal, ("", 0.0, "no matching column found"))
        out.append({
            "internal_field": internal,
            "description": describe(internal),
            "required": internal in required,
            "file_column": col,
            "confidence": conf,
            "reason": why,
        })
    return out


def confidence_label(conf: float) -> str:
    return "high" if conf >= 0.75 else ("medium" if conf >= 0.5 else ("low" if conf > 0 else "-"))


# ---------------------------------------------------------------------------
# Optional LLM hint (only with a key; short timeout; silent fallback)
# ---------------------------------------------------------------------------
def suggest_with_llm(columns: list[str], kind: str, system_name: str, sample: pd.DataFrame | None = None,
                     timeout: float = 8.0, api_key: str | None = None, allow_env_key: bool = True) -> dict[str, str]:
    """Ask a language model which column holds each field, for the named system. {} when no key / any error.

    allow_env_key=False (the Streamlit app) uses only the given session key, never OPENAI_API_KEY."""
    key = api_key or (os.getenv("OPENAI_API_KEY") if allow_env_key else "")
    if not key or not columns:
        return {}
    try:
        from openai import OpenAI

        required, optional = KINDS[kind]
        fields = {i: describe(i) for i in required + optional}
        preview = sample.head(3).to_dict(orient="records") if sample is not None else []
        prompt = (
            f"Source system: {system_name or 'unknown'}. File columns: {json.dumps(columns)}. "
            f"First rows: {json.dumps(preview, default=str)[:3000]}. Map each target field to one column name "
            f"from the list or \"\". Target fields: {json.dumps(fields)}. Answer with a JSON object only."
        )
        client = OpenAI(timeout=timeout, max_retries=0, api_key=key)
        response = client.chat.completions.create(
            model=os.getenv("OPENAI_MODEL", "gpt-4o-mini"),
            messages=[{"role": "user", "content": prompt}],
            response_format={"type": "json_object"},
            temperature=0,
        )
        data = json.loads(response.choices[0].message.content or "{}")
        return {k: v for k, v in data.items() if k in fields and isinstance(v, str) and v in columns}
    except Exception:  # noqa: BLE001 - optional helper, never blocks the app
        return {}


# ---------------------------------------------------------------------------
# Reusable mapping files (JSON or Excel)
# ---------------------------------------------------------------------------
MAPPING_FORMAT = "ai-vat-mapper/column-mapping"


def mapping_to_json(mapping: dict[str, str], kind: str, system_name: str = "", preset: str = "other") -> bytes:
    payload = {"format": MAPPING_FORMAT, "version": 1, "kind": kind, "preset": preset, "system": system_name,
               "fields": {k: v for k, v in mapping.items() if v},
               "descriptions": {k: describe(k) for k in mapping}}
    return json.dumps(payload, indent=2, ensure_ascii=False).encode("utf-8")


def mapping_to_excel(mapping: dict[str, str], kind: str, system_name: str = "", preset: str = "other") -> bytes:
    required, optional = KINDS[kind]
    rows = pd.DataFrame([{"internal_field": i, "description": describe(i), "file_column": mapping.get(i, ""),
                          "required": "yes" if i in required else "no"} for i in required + optional])
    meta = pd.DataFrame({"item": ["format", "kind", "preset", "system"], "value": [MAPPING_FORMAT, kind, preset, system_name]})
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as writer:
        rows.to_excel(writer, sheet_name="Mapping", index=False)
        meta.to_excel(writer, sheet_name="About", index=False)
    return buf.getvalue()


def load_mapping_file(data: bytes, filename: str = "mapping.json") -> dict:
    """Read a mapping file saved by the app. Returns {kind, preset, system, fields}."""
    try:
        if filename.lower().endswith((".xlsx", ".xls")):
            book = pd.read_excel(io.BytesIO(data), sheet_name=None, dtype=str)
            rows = book["Mapping"].fillna("")
            meta = dict(zip(book["About"]["item"], book["About"]["value"].fillna(""))) if "About" in book else {}
            fields = {r["internal_field"]: r["file_column"] for r in rows.to_dict("records") if r["file_column"]}
            return {"kind": meta.get("kind", "invoice"), "preset": meta.get("preset", "other"),
                    "system": meta.get("system", ""), "fields": fields}
        payload = json.loads(data.decode("utf-8-sig"))
    except Exception as exc:  # noqa: BLE001
        raise ValueError(f"This is not a mapping file saved by the app ({exc}).") from exc
    if payload.get("format") != MAPPING_FORMAT or not isinstance(payload.get("fields"), dict):
        raise ValueError("This is not a mapping file saved by the app (format marker missing).")
    return {"kind": payload.get("kind", "invoice"), "preset": payload.get("preset", "other"),
            "system": payload.get("system", ""), "fields": payload["fields"]}
