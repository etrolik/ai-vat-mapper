"""Invoice-level completeness and net-kg reconciliation (v3.6.1).

Source = ERP invoice / billing / goods-receipt lines (the Intrastat lines file, with the per-line decision).
Reported = the Intrastat lines actually reported (optional upload). In SAP the document number is not the invoice
number, so several document keys are kept side by side and matched in a cascade, most precise first:

1. billing / source document + item      document_id + line_no            (SAP VBRK/VBRP-VBELN + POSNR)
2. accounting document + CN8             fi_document (+ company_code, fiscal_year) + cn8   (BKPF-BELNR, BUKRS, GJAHR)
3. external / legal invoice number + CN8 invoice_number + cn8             (XBLNR / ODN, Oracle TRX_NUMBER / INVOICE_NUM)
4. delivery + item                       delivery_id + delivery_item      (LIKP/LIPS-VBELN + POSNR)
5. delivery + CN8, material document + CN8, source document + CN8         (fallbacks)
"""

from __future__ import annotations

import re

import pandas as pd

from vat_mapper.intrastat.checks import add_national_value
from vat_mapper.intrastat.mass import WEIGHT_TO_KG
from vat_mapper.intrastat.schema import _clean_cn8, _clean_text, _key, _lookup, to_number

KEY_FIELDS = ["document_id", "line_no", "invoice_number", "fi_document", "company_code", "fiscal_year", "delivery_id",
              "delivery_item", "material_document"]
CASCADE = [  # (key id, columns)
    ("doc_item", ["document_id", "line_no"]),
    ("fi_doc_cn8", ["fi_document", "company_code", "fiscal_year", "cn8"]),
    ("fi_doc_cn8", ["fi_document", "cn8"]),
    ("invoice_no_cn8", ["invoice_number", "cn8"]),
    ("delivery_item", ["delivery_id", "delivery_item"]),
    ("delivery_cn8", ["delivery_id", "cn8"]),
    ("material_doc_cn8", ["material_document", "cn8"]),
    ("doc_cn8", ["document_id", "cn8"]),
]
REPORTED_FIELDS = KEY_FIELDS + ["reporting_country", "flow", "partner_country", "cn8", "invoice_value", "net_mass_kg",
                                "supplementary_qty", "period"]
REPORTED_DESC = {
    "document_id": "Source document number (SAP VBRK-VBELN / RBKP-BELNR; Oracle CUSTOMER_TRX_ID / INVOICE_ID)",
    "line_no": "Item of the source document (SAP POSNR)",
    "invoice_number": "External / legal invoice number (SAP XBLNR / ODN; Oracle TRX_NUMBER / INVOICE_NUM)",
    "fi_document": "Accounting document (SAP BKPF-BELNR; Oracle voucher / document sequence)",
    "company_code": "Company code (SAP BUKRS)", "fiscal_year": "Fiscal year (SAP GJAHR)",
    "delivery_id": "Delivery (SAP LIKP-VBELN; Oracle shipment reference)", "delivery_item": "Delivery item (SAP LIPS-POSNR)",
    "material_document": "Material document (SAP MKPF-MBLNR; Oracle movement id)",
    "reporting_country": "Reporting Member State", "flow": "Flow (arrival / dispatch)", "partner_country": "Partner Member State",
    "cn8": "CN8 code as reported *", "invoice_value": "Reported invoice value (document currency) *",
    "net_mass_kg": "Reported net mass (kg)", "supplementary_qty": "Reported supplementary quantity", "period": "Reference period (YYYY-MM)",
}
VALUE_TOL_PCT, VALUE_TOL_ABS = 1.0, 1.0

# check id -> (title EN, title PL, root cause, severity, where to fix EN, where to fix PL)
CMP_CHECKS = {
    "CMP_NOT_REPORTED": ("Line requires Intrastat but was not reported", "Pozycja wymaga Intrastat, ale nie została wykazana", "Customizing / mapping", "ERROR",
                         "Intrastat extract selection (item categories, plants, movement types, missing commodity code filtered out); add the line to the declaration",
                         "Selekcja ekstraktu Intrastat (kategorie pozycji, zakłady, rodzaje ruchu, odfiltrowany brak kodu CN); dodaj pozycję do zgłoszenia"),
    "CMP_NO_SOURCE": ("Reported line without a source invoice line", "Wykazana pozycja bez pozycji faktury źródłowej", "Transactional document", "ERROR",
                      "Manual adjustment, duplicate or wrong document number in the Intrastat data; document it or remove it",
                      "Korekta ręczna, duplikat lub zły numer dokumentu w danych Intrastat; udokumentuj lub usuń"),
    "CMP_NOT_REQUIRED_REPORTED": ("Line reported although Intrastat is not required for it", "Pozycja wykazana, choć Intrastat nie jest dla niej wymagany", "Process (OTC vs STP)", "WARNING",
                                  "Extract includes domestic, non-EU, service, repair or below-threshold lines",
                                  "Ekstrakt obejmuje pozycje krajowe, spoza UE, usługi, naprawy lub poniżej progu"),
    "CMP_CN8_DIFF": ("CN8 differs between invoice line and reported line", "Kod CN8 różni się między pozycją faktury a pozycją wykazaną", "Material master", "ERROR",
                     "Commodity code changed between billing and the Intrastat run (material master change, manual override in the Intrastat tool)",
                     "Kod CN zmieniony między fakturą a przebiegiem Intrastat (zmiana kartoteki materiału, ręczna zmiana w narzędziu Intrastat)"),
    "CMP_WRONG_CN8_AGGREGATION": ("Invoice lines aggregated under a CN8 that is not on the invoice", "Pozycje faktury zagregowane pod kodem CN8, którego nie ma na fakturze", "Customizing / mapping", "ERROR",
                                  "Aggregation key of the Intrastat tool / manual merge of lines with different commodity codes",
                                  "Klucz agregacji narzędzia Intrastat / ręczne łączenie pozycji z różnymi kodami CN"),
    "CMP_VALUE_DIFF": ("Reported value differs from the invoice (invoice x CN8)", "Wykazana wartość różni się od faktury (faktura x CN8)", "Transactional document", "WARNING",
                       "Credit / debit notes, exchange rate, freight or discounts treated differently in the extract",
                       "Korekty, kurs walut, fracht lub rabaty potraktowane inaczej w ekstrakcie"),
    "CMP_MASS_DIFF": ("Reported net mass differs from the invoice lines (invoice x CN8)", "Wykazana masa netto różni się od pozycji faktury (faktura x CN8)", "Material master", "WARNING",
                      "Net weight source (item vs material master vs delivery) or unit conversion",
                      "Źródło masy netto (pozycja vs kartoteka vs dostawa) lub przeliczenie jednostek"),
    "CMP_SUPP_DIFF": ("Reported supplementary quantity differs from the invoice lines (invoice x CN8)", "Wykazana ilość w jednostce uzupełniającej różni się od faktury (faktura x CN8)", "Material master", "WARNING",
                      "Supplementary unit conversion (MARM) or sales unit used",
                      "Przeliczenie na jednostkę uzupełniającą (MARM) lub użyta jednostka sprzedaży"),
    # v3.11.0: reported Intrastat lines checked against the Combined Nomenclature of the reference year
    "REP_CN8_MISSING": ("Reported line without a CN8 code", "Wykazana pozycja bez kodu CN8", "Material master", "ERROR",
                        "CN8 commodity code of the reported Intrastat line (SAP MARC-STAWN); add the code before filing",
                        "Kod CN8 wykazanej pozycji Intrastat (SAP MARC-STAWN); uzupełnij kod przed złożeniem zgłoszenia"),
    "REP_CN8_FORMAT": ("Reported CN8 code does not have 8 digits", "Wykazany kod CN8 nie ma 8 cyfr", "Material master", "ERROR",
                       "CN8 commodity code of the reported Intrastat line; use the 8-digit CN code",
                       "Kod CN8 wykazanej pozycji Intrastat; użyj 8-cyfrowego kodu CN"),
    "REP_CN8_NOT_IN_CN": ("Reported CN8 code does not exist in the Combined Nomenclature of the reference year", "Wykazany kod CN8 nie istnieje w Nomenklaturze Scalonej roku okresu sprawozdawczego", "Material master", "ERROR",
                          "CN8 commodity code of the reported Intrastat line (SAP MARC-STAWN / Intrastat tool); replace it with a valid CN8 of the reference year",
                          "Kod CN8 wykazanej pozycji Intrastat (SAP MARC-STAWN / narzędzie Intrastat); zastąp prawidłowym kodem CN8 z danego roku"),
    "REP_CN8_EXPIRED": ("Reported CN8 code expired at the annual CN change", "Wykazany kod CN8 wygasł przy corocznej zmianie CN", "Material master", "ERROR",
                        "Replace the reported CN8 with its successor from the CN correlation table",
                        "Zastąp wykazany kod CN8 kodem następczym z tabeli korelacji CN"),
    "REP_CN8_NOT_YET_VALID": ("Reported CN8 code is valid only from a later CN year", "Wykazany kod CN8 obowiązuje dopiero od późniejszego roku CN", "Material master", "ERROR",
                              "Use the predecessor code valid in the reference year (CN correlation table)",
                              "Użyj kodu poprzednika obowiązującego w roku okresu sprawozdawczego (tabela korelacji CN)"),
    "REP_CN8_SUPP_MISSING": ("Reported CN8 requires a supplementary unit, but the reported supplementary quantity is missing", "Wykazany kod CN8 wymaga jednostki uzupełniającej, a brak wykazanej ilości w tej jednostce", "Material master", "WARNING",
                             "Supplementary quantity of the reported line (CN supplementary unit, e.g. p/st); complete it",
                             "Ilość w jednostce uzupełniającej wykazanej pozycji (jednostka uzupełniająca CN, np. szt.); uzupełnij ją"),
    "DOCKEY_LINK_MISSING": ("Document key link missing (e.g. billing document without invoice number or accounting document)", "Brak powiązania numerów dokumentu (np. faktura SD bez numeru faktury lub dokumentu księgowego)", "Transactional document", "WARNING",
                            "Document flow: billing not released to accounting (VFX3), XBLNR not filled, or the extract does not join BKPF / LIKP",
                            "Przepływ dokumentów: faktura nie przekazana do FI (VFX3), brak XBLNR lub ekstrakt nie łączy BKPF / LIKP"),
    "DOCKEY_AMBIGUOUS": ("One document key maps to several other keys", "Jeden numer dokumentu odpowiada kilku innym numerom", "Transactional document", "WARNING",
                         "Duplicate invoice number (XBLNR) across billing documents or wrong join in the extract",
                         "Zdublowany numer faktury (XBLNR) w kilku dokumentach lub błędne złączenie w ekstrakcie"),
}

TEXTS = {
    "en": {"st_COMPLETE": "Complete", "st_PARTIAL": "Partially reported", "st_NOT_REPORTED": "Not reported",
           "st_OVER": "Over-reported", "st_NOT_REQUIRED": "Not required", "st_NO_SOURCE": "Reported – no source invoice",
           "ln_REPORTED": "Reported", "ln_MISSING": "Not reported (required)", "ln_NOT_REQUIRED_REPORTED": "Reported – not required",
           "ln_NOT_REQUIRED": "Not required, not reported", "ln_NO_SOURCE": "Reported – no source line",
           "key_doc_item": "Billing document + item", "key_fi_doc_cn8": "Accounting document + CN8",
           "key_invoice_no_cn8": "Invoice number + CN8", "key_delivery_item": "Delivery + item", "key_delivery_cn8": "Delivery + CN8",
           "key_material_doc_cn8": "Material document + CN8", "key_doc_cn8": "Document + CN8", "key_none": "No match",
           "kg_MATCH": "Match", "kg_DIFFERENCE": "Difference"},
    "pl": {"st_COMPLETE": "Kompletne", "st_PARTIAL": "Wykazane częściowo", "st_NOT_REPORTED": "Niewykazane",
           "st_OVER": "Wykazane w nadmiarze", "st_NOT_REQUIRED": "Niewymagane", "st_NO_SOURCE": "Wykazane – brak faktury źródłowej",
           "ln_REPORTED": "Wykazana", "ln_MISSING": "Niewykazana (wymagana)", "ln_NOT_REQUIRED_REPORTED": "Wykazana – niewymagana",
           "ln_NOT_REQUIRED": "Niewymagana, niewykazana", "ln_NO_SOURCE": "Wykazana – brak pozycji źródłowej",
           "key_doc_item": "Dokument fakturowania + pozycja", "key_fi_doc_cn8": "Dokument księgowy + CN8",
           "key_invoice_no_cn8": "Numer faktury + CN8", "key_delivery_item": "Dostawa + pozycja", "key_delivery_cn8": "Dostawa + CN8",
           "key_material_doc_cn8": "Dokument materiałowy + CN8", "key_doc_cn8": "Dokument + CN8", "key_none": "Brak dopasowania",
           "kg_MATCH": "Zgodne", "kg_DIFFERENCE": "Różnica"},
}
REQUIRED = ("ARRIVAL_REQUIRED", "DISPATCH_REQUIRED")


def text(key: str, lang: str = "en") -> str:
    return TEXTS.get(lang, TEXTS["en"]).get(key, TEXTS["en"].get(key, key))


def normalize_reported(raw: pd.DataFrame | None) -> tuple[pd.DataFrame, list[str]]:
    """Map a reported Intrastat extract to REPORTED_FIELDS. Needs cn8 and at least one document key."""
    if raw is None or not isinstance(raw, pd.DataFrame) or raw.empty:
        return pd.DataFrame(columns=REPORTED_FIELDS + ["rep_id"]), ["No reported lines."]
    lookup = _lookup()
    lookup.update({_key(k): k for k in REPORTED_FIELDS})
    rename, seen = {}, set()
    for col in raw.columns:
        c = lookup.get(_key(col))
        if c in REPORTED_FIELDS and c not in seen:
            rename[col] = c
            seen.add(c)
    frame = raw[list(rename)].rename(columns=rename).reset_index(drop=True) if rename else pd.DataFrame(index=raw.index)
    errors = []
    if "cn8" not in frame:
        errors.append("Reported lines: CN8 column missing.")
    if not set(frame.columns) & {"document_id", "invoice_number", "fi_document", "delivery_id", "material_document"}:
        errors.append("Reported lines: no document key (document, invoice number, accounting document, delivery, material document).")
    for c in REPORTED_FIELDS:
        if c not in frame:
            frame[c] = None
    out = pd.DataFrame(index=frame.index)
    for c in REPORTED_FIELDS:
        if c in ("invoice_value", "net_mass_kg", "supplementary_qty"):
            out[c] = frame[c].map(to_number).astype("float64")
        elif c == "cn8":
            out[c] = frame[c].map(_clean_cn8)
        else:
            out[c] = frame[c].map(_clean_text)
    out["flow"] = out["flow"].str.lower()
    out["reporting_country"] = out["reporting_country"].str.upper()
    out["rep_id"] = range(1, len(out) + 1)
    return out, errors


def _strip(series: pd.Series) -> pd.Series:
    return series.fillna("").astype(str).str.strip().str.lstrip("0")


def _keyframe(frame: pd.DataFrame, cols: list[str]) -> pd.Series:
    parts = [(_strip(frame[c]) if c not in ("cn8",) else frame[c].fillna("").astype(str)) for c in cols]
    ok = pd.concat([p != "" for p in parts], axis=1).all(axis=1)
    key = parts[0]
    for p in parts[1:]:
        key = key + "|" + p
    return key.where(ok, "")


def match(source: pd.DataFrame, reported: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Cascade matching. Returns (source with matched_key / rep_ids, reported with matched_key / src_ids)."""
    src = source.copy()
    rep = reported.copy()
    for c in KEY_FIELDS + ["cn8"]:
        for f in (src, rep):
            if c not in f:
                f[c] = ""
    src["matched_key"] = ""
    rep["matched_key"] = ""
    rep["src_ids"] = [[] for _ in range(len(rep))]
    src_rep: dict[int, list[int]] = {}
    for key_id, cols in CASCADE:
        open_rep = rep[rep["matched_key"] == ""]
        if open_rep.empty:
            break
        rk = _keyframe(open_rep, cols)
        sk = _keyframe(src, cols)
        if (rk == "").all() or (sk == "").all():
            continue
        index: dict[str, list[int]] = {}
        for rid, k in zip(src["row_id"], sk):
            if k:
                index.setdefault(k, []).append(rid)
        for pos, k in zip(open_rep.index, rk):
            hits = index.get(k) if k else None
            if hits:
                rep.at[pos, "matched_key"] = key_id
                rep.at[pos, "src_ids"] = hits
                for h in hits:
                    src_rep.setdefault(h, []).append(int(rep.at[pos, "rep_id"]))
    # CN8 differs on a line-level match is still a match (doc + item); cn8 compared later
    src["rep_ids"] = src["row_id"].map(lambda r: src_rep.get(r, []))
    first_key = {}
    for keys, k in zip(rep["src_ids"], rep["matched_key"]):
        for s in keys:
            first_key.setdefault(s, k)
    src["matched_key"] = src["row_id"].map(lambda r: first_key.get(r, ""))
    return src, rep


def _finding(check_id: str, row: dict, field: str = "", value="", message: str = "") -> dict:
    title, _, cause, sev, fix, _ = CMP_CHECKS[check_id]
    return {"check_id": check_id, "title": title, "severity": sev, "root_cause": cause, "row_id": row.get("row_id"),
            "document_id": row.get("document_id", ""), "line_no": row.get("line_no", ""),
            "reporting_country": row.get("reporting_country", ""), "flow": row.get("flow", ""), "field": field,
            "value": "" if value is None or (isinstance(value, float) and pd.isna(value)) else str(value),
            "message": message or title, "where_to_fix": fix}


def key_findings(lines: pd.DataFrame) -> list[dict]:
    """Missing links between document keys and keys that map to several others (source side)."""
    out = []
    if lines.empty:
        return out
    present = [c for c in ("document_id", "invoice_number", "fi_document", "delivery_id") if c in lines and (lines[c].fillna("") != "").any()]
    if len(present) < 2:
        return out
    first = lines.drop_duplicates("document_id")
    blank = pd.concat([first[c].fillna("").astype(str).str.strip() == "" for c in present if c != "document_id"], axis=1).any(axis=1)
    for row in first[blank].to_dict("records"):
        missing = [c for c in present if c != "document_id" and not str(row.get(c) or "").strip()]
        if missing:
            out.append(_finding("DOCKEY_LINK_MISSING", row, ", ".join(missing), "",
                                f"Document {row.get('document_id')}: no {', '.join(missing)}"))
    pairs = [(a, b) for a in ("document_id", "invoice_number", "fi_document") for b in ("document_id", "invoice_number", "fi_document")
             if a != b and a in present and b in present]
    for a, b in pairs:
        f = lines[(lines[a].fillna("") != "") & (lines[b].fillna("") != "")]
        many = f.groupby(a)[b].nunique()
        bad = f[f[a].isin(many[many > 1].index)]
        if bad.empty:
            continue
        others = bad.groupby(a)[b].agg(lambda x: ", ".join(sorted(set(x))))
        for row in bad.drop_duplicates(a).to_dict("records"):
            out.append(_finding("DOCKEY_AMBIGUOUS", row, a, row[a], f"{a} {row[a]} maps to several {b}: {others[row[a]]}"))
    return out


def _close(a, b, pct, absolute) -> bool:
    a, b = float(a or 0), float(b or 0)
    return abs(a - b) <= max(absolute, abs(b) * pct / 100.0)


def reconcile(lines: pd.DataFrame, reported: pd.DataFrame | None, abs_kg: float = 1.0, pct_kg: float = 2.0) -> dict:
    """lines: decided + mass-derived lines from the pipeline. reported: normalize_reported() frame or None.
    Returns dict with lines, reported, invoices, coverage, kg_invoices, kg_cn8, kg_lines, findings (list)."""
    findings = key_findings(lines)
    src = add_national_value(lines) if "value_nat" not in lines else lines.copy()
    src["required"] = src["intrastat_decision"].isin(REQUIRED)
    src["invoice_key"] = src["document_id"].where(src["document_id"].fillna("") != "", src.get("invoice_number", ""))
    have_reported = reported is not None and not reported.empty
    if have_reported:
        src, rep = match(src, reported)
    else:  # the lines file itself is what gets reported
        rep = pd.DataFrame(columns=REPORTED_FIELDS + ["rep_id", "matched_key", "src_ids"])
        src["matched_key"] = ""
        src["rep_ids"] = [[] for _ in range(len(src))]
    src_by_id = src.set_index("row_id")
    # ---- line status ----
    if have_reported:
        is_rep = src["rep_ids"].map(bool)
        src["line_status"] = [("REPORTED" if r else "MISSING") if q else ("NOT_REQUIRED_REPORTED" if r else "NOT_REQUIRED")
                              for q, r in zip(src["required"], is_rep)]
    else:
        src["line_status"] = ""
    # reported values per source line (split group matches proportionally to source value)
    rep_cn8 = {}
    if have_reported:
        rep_val = dict(zip(rep["rep_id"], rep["invoice_value"]))
        rep_kg = dict(zip(rep["rep_id"], rep["net_mass_kg"]))
        rep_su = dict(zip(rep["rep_id"], rep["supplementary_qty"]))
        rep_cn8 = dict(zip(rep["rep_id"], rep["cn8"]))
        alloc_v, alloc_k, alloc_s = {}, {}, {}
        src_val = dict(zip(src["row_id"], src["invoice_value"].fillna(0.0).abs()))
        for r in rep[rep["src_ids"].map(bool)].to_dict("records"):
            ids = r["src_ids"]
            weights = [float(src_val.get(i, 0.0)) for i in ids]
            total = sum(weights) or float(len(ids))
            for i, w in zip(ids, weights):
                share = (w / total) if sum(weights) else 1 / len(ids)
                alloc_v[i] = alloc_v.get(i, 0.0) + (r["invoice_value"] or 0.0) * share
                alloc_k[i] = alloc_k.get(i, 0.0) + (r["net_mass_kg"] or 0.0) * share
                alloc_s[i] = alloc_s.get(i, 0.0) + (r["supplementary_qty"] or 0.0) * share
        src["reported_value"] = src["row_id"].map(alloc_v)
        src["reported_kg"] = src["row_id"].map(alloc_k)
        src["reported_supp"] = src["row_id"].map(alloc_s)
        src["reported_cn8"] = src["rep_ids"].map(lambda ids: ", ".join(sorted({rep_cn8[i] for i in ids})) if ids else "")
    else:
        src["reported_value"] = src["invoice_value"]
        src["reported_kg"] = src["net_mass_kg"]
        src["reported_supp"] = src["supplementary_qty"]
        src["reported_cn8"] = src["cn8"]
    # ---- findings ----
    if have_reported:
        for row in src[src["line_status"] == "MISSING"].to_dict("records"):
            findings.append(_finding("CMP_NOT_REPORTED", row, "cn8", row.get("cn8"),
                                     f"Invoice {row.get('invoice_number') or row.get('document_id')} line {row.get('line_no')} (CN8 {row.get('cn8')}, value {row.get('invoice_value')}) not in the Intrastat report"))
        for row in src[src["line_status"] == "NOT_REQUIRED_REPORTED"].to_dict("records"):
            findings.append(_finding("CMP_NOT_REQUIRED_REPORTED", row, "intrastat_decision", row.get("intrastat_decision")))
        src_rec = {r["row_id"]: r for r in src[["row_id", "document_id", "line_no", "reporting_country", "flow", "cn8"]].to_dict("records")}
        for r in rep[rep["matched_key"] == "doc_item"].to_dict("records"):
            s = src_rec[r["src_ids"][0]]
            if r["cn8"] and s["cn8"] and r["cn8"] != s["cn8"]:
                findings.append(_finding("CMP_CN8_DIFF", s, "cn8", r["cn8"], f"Invoice line CN8 {s['cn8']}, reported CN8 {r['cn8']}"))
        # unmatched reported lines: wrong CN8 aggregation if a document key exists on the source side, else no source
        doc_index = {}
        for c in ("document_id", "invoice_number", "fi_document", "delivery_id", "material_document"):
            for rid, v in zip(src["row_id"], _strip(src[c])):
                if v:
                    doc_index.setdefault((c, v), []).append(rid)
        rep["status"] = ""
        for pos, r in rep[rep["matched_key"] == ""].iterrows():
            hits = []
            for c in ("document_id", "invoice_number", "fi_document", "delivery_id", "material_document"):
                v = str(r[c] or "").strip().lstrip("0")
                if v and (c, v) in doc_index:
                    hits = doc_index[(c, v)]
                    break
            row = {"row_id": None, "document_id": r["document_id"] or r["invoice_number"], "line_no": r["line_no"],
                   "reporting_country": r["reporting_country"], "flow": r["flow"]}
            if hits:
                cn8s = sorted({src_by_id.at[h, "cn8"] for h in hits})
                unreported = sorted({src_by_id.at[h, "cn8"] for h in hits if not src_by_id.at[h, "rep_ids"]})
                rep.at[pos, "status"] = "WRONG_CN8"
                row.update({"row_id": hits[0], "document_id": src_by_id.at[hits[0], "document_id"]})
                findings.append(_finding("CMP_WRONG_CN8_AGGREGATION", row, "cn8", r["cn8"],
                                         f"Reported under CN8 {r['cn8']} ({r['invoice_value']}); invoice CN8 codes: {', '.join(cn8s)}; not reported: {', '.join(unreported) or '-'}"))
            else:
                rep.at[pos, "status"] = "NO_SOURCE"
                findings.append(_finding("CMP_NO_SOURCE", row, "document_id", row["document_id"],
                                         f"Reported line {r['document_id'] or r['invoice_number'] or r['delivery_id']} / CN8 {r['cn8']} has no source line"))
        # value / mass / supplementary differences per invoice x CN8 (matched lines only)
        m = src[src["rep_ids"].map(bool)]
        if not m.empty:
            g = m.groupby(["invoice_key", "cn8"], dropna=False).agg(
                invoice_value=("invoice_value", "sum"), reported_value=("reported_value", "sum"),
                net_mass_kg=("net_mass_kg", "sum"), reported_kg=("reported_kg", "sum"),
                supp=("supplementary_qty", "sum"), reported_supp=("reported_supp", "sum"),
                row_id=("row_id", "first"), reporting_country=("reporting_country", "first"), flow=("flow", "first"),
                line_no=("line_no", "first"), document_id=("document_id", "first")).reset_index()
            for row in g.to_dict("records"):
                if not _close(row["reported_value"], row["invoice_value"], VALUE_TOL_PCT, VALUE_TOL_ABS):
                    findings.append(_finding("CMP_VALUE_DIFF", row, "invoice_value", row["reported_value"],
                                             f"Invoice {row['invoice_key']} CN8 {row['cn8']}: invoice {row['invoice_value']:,.2f}, reported {row['reported_value']:,.2f}"))
                if not _close(row["reported_kg"], row["net_mass_kg"], pct_kg, abs_kg):
                    findings.append(_finding("CMP_MASS_DIFF", row, "net_mass_kg", row["reported_kg"],
                                             f"Invoice {row['invoice_key']} CN8 {row['cn8']}: invoice lines {row['net_mass_kg']:,.3f} kg, reported {row['reported_kg']:,.3f} kg"))
                if not _close(row["reported_supp"], row["supp"], 1.0, 0.5):
                    findings.append(_finding("CMP_SUPP_DIFF", row, "supplementary_qty", row["reported_supp"],
                                             f"Invoice {row['invoice_key']} CN8 {row['cn8']}: invoice lines {row['supp']:g}, reported {row['reported_supp']:g}"))
    # ---- per-invoice status ----
    invoices = _invoice_status(src, rep, have_reported)
    coverage = _coverage(src, rep, have_reported)
    kg_inv, kg_cn8, kg_lines = invoice_kg(src, rep, have_reported, abs_kg, pct_kg)
    return {"lines": src, "reported": rep, "invoices": invoices, "coverage": coverage, "kg_invoices": kg_inv,
            "kg_cn8": kg_cn8, "kg_lines": kg_lines, "findings": findings, "have_reported": have_reported}


def _join(values) -> str:
    vals = [str(v) for v in values if str(v or "").strip()]
    return ", ".join(dict.fromkeys(vals))


def _joinagg(series: pd.Series) -> str:
    return ", ".join(dict.fromkeys(str(v) for v in series if str(v or "").strip()))


def _join_by(f: pd.DataFrame, key: str, col: str) -> pd.Series:
    """Distinct non-blank values of col per key, joined - fast path for the usual single value."""
    d = f[[key, col]].copy()
    d[col] = d[col].fillna("").astype(str).str.strip()
    d = d[d[col] != ""].drop_duplicates()
    counts = d.groupby(key).size()
    first = d.drop_duplicates(key).set_index(key)[col]
    multi = counts[counts > 1].index
    if len(multi):
        joined = d[d[key].isin(multi)].groupby(key)[col].agg(", ".join)
        first = first.copy()
        first.loc[joined.index] = joined
    return first


def _invoice_status(src: pd.DataFrame, rep: pd.DataFrame, have_reported: bool) -> pd.DataFrame:
    cols = ["invoice_key", "document_id", "invoice_number", "fi_document", "delivery_id", "material_document", "reporting_country",
            "flow", "required_lines", "reported_lines", "required_value", "reported_value", "status", "matched_by"]
    if src.empty or not have_reported:
        return pd.DataFrame(columns=cols)
    f = src.copy()
    f["has_rep"] = f["rep_ids"].map(bool)
    f["req_value"] = f["invoice_value"].fillna(0.0).where(f["required"], 0.0)
    f["rv_req"] = f["reported_value"].fillna(0.0).where(f["required"], 0.0)
    f["req_rep"] = f["required"] & f["has_rep"]
    f["notreq_rep"] = ~f["required"] & f["has_rep"]
    g = f.groupby("invoice_key", sort=False)
    out = pd.DataFrame({
        "required_lines": g["required"].sum().astype(int), "req_rep": g["req_rep"].sum().astype(int),
        "required_value": g["req_value"].sum(), "rv_req": g["rv_req"].sum(), "notreq_rep": g["notreq_rep"].any(),
    })
    for c in ("document_id", "invoice_number", "fi_document", "delivery_id", "material_document", "reporting_country", "flow", "matched_key"):
        out[c] = pd.Series(out.index.map(_join_by(f, "invoice_key", c)), index=out.index, dtype=object).fillna("") if c in f else ""
    # reported value: unique reported rows per invoice
    ex = f[["invoice_key", "rep_ids"]].explode("rep_ids").dropna(subset=["rep_ids"]).drop_duplicates()
    ex["v"] = ex["rep_ids"].map(dict(zip(rep["rep_id"], rep["invoice_value"].fillna(0.0))))
    rep_val = ex.groupby("invoice_key")["v"].sum()
    rep_cnt = ex.groupby("invoice_key").size()
    # reported rows aggregated under a wrong CN8, linked through the document number
    status_col = rep["status"] if "status" in rep else pd.Series("", index=rep.index)
    wrong = rep[status_col == "WRONG_CN8"]
    doc_to_inv = dict(zip(_strip(f["document_id"]), f["invoice_key"]))
    w = pd.DataFrame({"invoice_key": _strip(wrong["document_id"]).map(doc_to_inv), "v": wrong["invoice_value"].fillna(0.0)}).dropna(subset=["invoice_key"])
    w_val, w_cnt = w.groupby("invoice_key")["v"].sum(), w.groupby("invoice_key").size()
    out["reported_value"] = out.index.map(rep_val).fillna(0.0) + out.index.map(w_val).fillna(0.0)
    extra = out.index.map(w_cnt).fillna(0).astype(int)
    out["reported_lines"] = out.index.map(rep_cnt).fillna(0).astype(int) + extra
    tol = (out["required_value"] * VALUE_TOL_PCT / 100).clip(lower=VALUE_TOL_ABS)
    over = out["notreq_rep"] | (out["reported_value"] > out["required_value"] + tol)
    complete = (out["req_rep"] == out["required_lines"]) & ((out["rv_req"] - out["required_value"]).abs() <= tol)
    import numpy as np
    out["status"] = np.select(
        [(out["required_lines"] == 0) & (out["reported_lines"] == 0),
         (out["required_lines"] > 0) & (out["req_rep"] == 0) & (extra == 0), over, complete],
        ["NOT_REQUIRED", "NOT_REPORTED", "OVER", "COMPLETE"], default="PARTIAL")
    out["required_value"] = out["required_value"].round(2)
    out["reported_value"] = out["reported_value"].round(2)
    out = out.rename(columns={"matched_key": "matched_by"}).reset_index()
    rows = [out[cols]]
    nos = rep[status_col == "NO_SOURCE"]
    if not nos.empty:
        rows.append(pd.DataFrame({
            "invoice_key": nos["document_id"].where(nos["document_id"] != "", nos["invoice_number"].where(nos["invoice_number"] != "", nos["delivery_id"])),
            "document_id": nos["document_id"], "invoice_number": nos["invoice_number"], "fi_document": nos["fi_document"],
            "delivery_id": nos["delivery_id"], "material_document": nos["material_document"],
            "reporting_country": nos["reporting_country"], "flow": nos["flow"], "required_lines": 0, "reported_lines": 1,
            "required_value": 0.0, "reported_value": nos["invoice_value"], "status": "NO_SOURCE", "matched_by": "none"}))
    return pd.concat(rows, ignore_index=True)[cols]


def _coverage(src: pd.DataFrame, rep: pd.DataFrame, have_reported: bool) -> pd.DataFrame:
    cols = ["reporting_country", "flow", "required_lines", "reported_required_lines", "required_value_nat",
            "reported_value_nat", "coverage_pct", "not_reported_value_nat", "over_reported_value_nat"]
    if src.empty or not have_reported:
        return pd.DataFrame(columns=cols)
    f = src.copy()
    ratio = (f["value_nat"] / f["invoice_value"]).where(f["invoice_value"].fillna(0) != 0, 1.0).fillna(1.0)
    f["rep_nat"] = f["reported_value"].fillna(0) * ratio
    req = f[f["required"]]
    rows = []
    for (rc, flow), g in req.groupby(["reporting_country", "flow"]):
        need = float(g["value_nat"].fillna(0).sum())
        got = float(g.loc[g["rep_ids"].map(bool), "rep_nat"].sum())
        missing = float(g.loc[~g["rep_ids"].map(bool), "value_nat"].fillna(0).sum())
        extra = float(f[(f["reporting_country"] == rc) & (f["flow"] == flow) & ~f["required"]]["rep_nat"].sum())
        rows.append({"reporting_country": rc, "flow": flow, "required_lines": len(g), "reported_required_lines": int(g["rep_ids"].map(bool).sum()),
                     "required_value_nat": round(need, 2), "reported_value_nat": round(got, 2),
                     "coverage_pct": round(got / need * 100, 1) if need else None, "not_reported_value_nat": round(missing, 2),
                     "over_reported_value_nat": round(extra, 2)})
    return pd.DataFrame(rows, columns=cols)


def invoice_kg(src: pd.DataFrame, rep: pd.DataFrame, have_reported: bool, abs_kg: float = 1.0, pct_kg: float = 2.0):
    """Invoice total -> CN8 -> line net-kg drill-down. Invoice kg = expected net kg when computable, else the line's
    net mass; delivery net weight (header) shown when provided. Reported kg from the reported extract (or, without an
    upload, the net mass in the lines file)."""
    f = src.copy()
    if f.empty:
        empty = pd.DataFrame()
        return empty, empty, empty
    exp = f["expected_net_kg"] if "expected_net_kg" in f else pd.Series(index=f.index, dtype=float)
    f["invoice_kg"] = exp.where(exp.notna(), f["net_mass_kg"])
    f["reported_kg_line"] = f["reported_kg"].fillna(0.0) if have_reported else f["net_mass_kg"].fillna(0.0)
    if have_reported:
        f.loc[~f["rep_ids"].map(bool), "reported_kg_line"] = 0.0
    # only lines that matter: required, or reported
    f = f[f["required"] | (f["rep_ids"].map(bool) if have_reported else False)]
    if f.empty:
        empty = pd.DataFrame()
        return empty, empty, empty
    f["kg_diff"] = (f["reported_kg_line"] - f["invoice_kg"].fillna(0)).round(3)

    def cause(r):
        if have_reported and r["required"] and not r["rep_ids"]:
            return "MISSING_LINE"
        if have_reported and not r["required"] and r["rep_ids"]:
            return "NOT_REQUIRED"
        c = r.get("mass_cause") or "NOT_COMPUTABLE"
        if c in ("OK", "NOT_COMPUTABLE") and not _close(r["reported_kg_line"], r["invoice_kg"], pct_kg, abs_kg):
            return "ROUNDING" if abs(r["kg_diff"]) < 1 else "OTHER"
        return c
    need = [c for c in ("required", "rep_ids", "mass_cause", "reported_kg_line", "invoice_kg", "kg_diff") if c in f]
    f["kg_cause"] = [cause(r) for r in f[need].to_dict("records")]
    line_cols = ["invoice_key", "document_id", "invoice_number", "line_no", "cn8", "reported_cn8", "quantity", "quantity_uom",
                 "invoice_kg", "reported_kg_line", "kg_diff", "kg_cause", "matched_key", "row_id"]
    for c in line_cols:
        if c not in f:
            f[c] = None
    kg_lines = f[line_cols].rename(columns={"reported_kg_line": "reported_kg"}).reset_index(drop=True)
    kg_cn8 = kg_lines.groupby(["invoice_key", "cn8"], sort=False).agg(
        lines=("row_id", "size"), invoice_kg=("invoice_kg", "sum"), reported_kg=("reported_kg", "sum"),
        ).reset_index()
    cc = kg_lines[~kg_lines["kg_cause"].isin(["OK", "NOT_COMPUTABLE"])][["invoice_key", "cn8", "kg_cause"]].drop_duplicates().sort_values("kg_cause")
    cmap = cc.groupby(["invoice_key", "cn8"])["kg_cause"].agg(", ".join)
    kg_cn8["causes"] = [cmap.get((k, c), "") for k, c in zip(kg_cn8["invoice_key"], kg_cn8["cn8"])]
    kg_cn8["kg_diff"] = (kg_cn8["reported_kg"] - kg_cn8["invoice_kg"]).round(3)
    kg_cn8["status"] = ["MATCH" if _close(r, i, pct_kg, abs_kg) else "DIFFERENCE" for r, i in zip(kg_cn8["reported_kg"], kg_cn8["invoice_kg"])]
    g = f.groupby("invoice_key", sort=False)
    kg_inv = pd.DataFrame({
        "document_id": _join_by(f, "invoice_key", "document_id"),
        "invoice_number": _join_by(f, "invoice_key", "invoice_number") if "invoice_number" in f else "",
        "reporting_country": _join_by(f, "invoice_key", "reporting_country"), "flow": _join_by(f, "invoice_key", "flow"),
        "cn8_codes": g["cn8"].nunique(), "lines": g.size(),
        "invoice_kg": g["invoice_kg"].sum(min_count=1).fillna(0.0).round(3),
        "reported_kg": g["reported_kg_line"].sum().round(3),
    })
    kg_inv = kg_inv.reindex(g.size().index)
    c = f[~f["kg_cause"].isin(["OK", "NOT_COMPUTABLE"])][["invoice_key", "kg_cause"]].drop_duplicates().sort_values("kg_cause")
    kg_inv["causes"] = pd.Series(kg_inv.index.map(c.groupby("invoice_key")["kg_cause"].agg(", ".join)), index=kg_inv.index, dtype=object).fillna("")
    kg_inv["delivery_net_kg"] = None
    if "delivery_net_weight" in f and f["delivery_net_weight"].notna().any():
        d = f[f["delivery_net_weight"].notna()].drop_duplicates(["invoice_key", "delivery_id"] if "delivery_id" in f else ["invoice_key"])
        unit = d["weight_unit"].fillna("").astype(str).str.upper().replace("", "KG") if "weight_unit" in d else "KG"
        d = d.assign(dkg=d["delivery_net_weight"] * pd.Series(unit, index=d.index).map(lambda u: WEIGHT_TO_KG.get(u, 1.0)))
        kg_inv["delivery_net_kg"] = kg_inv.index.map(d.groupby("invoice_key")["dkg"].sum().round(3))
    kg_inv["kg_diff"] = (kg_inv["reported_kg"] - kg_inv["invoice_kg"]).round(3)
    kg_inv["kg_diff_pct"] = (kg_inv["kg_diff"] / kg_inv["invoice_kg"].where(kg_inv["invoice_kg"] != 0) * 100).round(1)
    tol = (kg_inv["invoice_kg"].abs() * pct_kg / 100).clip(lower=abs_kg)
    kg_inv["status"] = ((kg_inv["reported_kg"] - kg_inv["invoice_kg"]).abs() <= tol).map({True: "MATCH", False: "DIFFERENCE"})
    kg_inv = kg_inv.reset_index()[["invoice_key", "document_id", "invoice_number", "reporting_country", "flow", "cn8_codes", "lines",
                                   "invoice_kg", "delivery_net_kg", "reported_kg", "kg_diff", "kg_diff_pct", "status", "causes"]]
    return kg_inv, kg_cn8, kg_lines


def reported_template_excel(lang: str = "en", example: pd.DataFrame | None = None) -> bytes:
    """Template for the reported Intrastat lines: row 1 description, row 2 field name, example rows from row 3."""
    import io

    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill

    from vat_mapper.erp_presets import DESC_FILL_COLOR, HEADER_FILL_COLOR

    desc = dict(REPORTED_DESC)
    if lang == "pl":
        desc.update(REPORTED_DESC_PL)
    wb = Workbook()
    ws = wb.active
    ws.title = "Reported_lines"
    for i, c in enumerate(REPORTED_FIELDS, start=1):
        d = ws.cell(1, i, desc[c])
        d.fill, d.font, d.alignment = PatternFill("solid", fgColor=DESC_FILL_COLOR), Font(italic=True, color=HEADER_FILL_COLOR), Alignment(wrap_text=True, vertical="top")
        h = ws.cell(2, i, c)
        h.fill, h.font = PatternFill("solid", fgColor=HEADER_FILL_COLOR), Font(color="FFFFFF", bold=True)
        ws.column_dimensions[h.column_letter].width = 18
    ws.row_dimensions[1].height = 60
    ws.freeze_panes = "A3"
    if example is not None:
        for r, rec in enumerate(example.head(8).to_dict("records"), start=3):
            for i, c in enumerate(REPORTED_FIELDS, start=1):
                v = rec.get(c)
                ws.cell(r, i, None if v is None or (isinstance(v, float) and pd.isna(v)) else v)
    info = wb.create_sheet("About")
    info.append(["Row 1 = description (* = required), row 2 = field name. At least one document key is needed; the more keys, the better the matching."])
    info.append(["Portfolio demo - not legal or tax advice."])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


REPORTED_DESC_PL = {
    "document_id": "Numer dokumentu źródłowego (SAP VBRK-VBELN / RBKP-BELNR; Oracle CUSTOMER_TRX_ID / INVOICE_ID)",
    "line_no": "Pozycja dokumentu źródłowego (SAP POSNR)",
    "invoice_number": "Zewnętrzny / prawny numer faktury (SAP XBLNR / ODN; Oracle TRX_NUMBER / INVOICE_NUM)",
    "fi_document": "Dokument księgowy (SAP BKPF-BELNR; Oracle dowód / sekwencja dokumentu)",
    "company_code": "Jednostka gospodarcza (SAP BUKRS)", "fiscal_year": "Rok obrotowy (SAP GJAHR)",
    "delivery_id": "Dostawa (SAP LIKP-VBELN; Oracle numer wysyłki)", "delivery_item": "Pozycja dostawy (SAP LIPS-POSNR)",
    "material_document": "Dokument materiałowy (SAP MKPF-MBLNR; Oracle id ruchu)",
    "reporting_country": "Państwo zgłaszającego", "flow": "Kierunek (przywóz / wywóz)", "partner_country": "Państwo partnera",
    "cn8": "Kod CN8 jak wykazano *", "invoice_value": "Wykazana wartość fakturowa (waluta dokumentu) *",
    "net_mass_kg": "Wykazana masa netto (kg)", "supplementary_qty": "Wykazana ilość w jednostce uzupełniającej",
    "period": "Okres referencyjny (RRRR-MM)",
}


def kg_drilldown(comp: dict, lang: str = "en") -> pd.DataFrame:
    """One table: invoice total -> CN8 -> line, with the attributed cause (for Excel and the UI)."""
    from vat_mapper.intrastat.mass import text as mass_text

    inv, cn8, ln = comp.get("kg_invoices"), comp.get("kg_cn8"), comp.get("kg_lines")
    cols = ["level", "invoice_key", "invoice_number", "cn8", "line_no", "invoice_kg", "delivery_net_kg", "reported_kg",
            "kg_diff", "status", "cause"]
    if inv is None or inv.empty:
        return pd.DataFrame(columns=cols)
    lv = {"en": ("Invoice", "CN8", "Line"), "pl": ("Faktura", "CN8", "Pozycja")}.get(lang, ("Invoice", "CN8", "Line"))

    def causes(codes: str) -> str:
        return "; ".join(mass_text(f"cause_{c.strip()}", lang) for c in codes.split(",") if c.strip())
    rows = []
    for r in inv.to_dict("records"):
        rows.append({"level": lv[0], "invoice_key": r["invoice_key"], "invoice_number": r["invoice_number"], "cn8": "",
                     "line_no": "", "invoice_kg": r["invoice_kg"], "delivery_net_kg": r["delivery_net_kg"],
                     "reported_kg": r["reported_kg"], "kg_diff": r["kg_diff"], "status": text(f"kg_{r['status']}", lang),
                     "cause": causes(r["causes"])})
        for c in cn8[cn8["invoice_key"] == r["invoice_key"]].to_dict("records"):
            rows.append({"level": lv[1], "invoice_key": r["invoice_key"], "invoice_number": r["invoice_number"], "cn8": c["cn8"],
                         "line_no": "", "invoice_kg": round(c["invoice_kg"], 3), "delivery_net_kg": None,
                         "reported_kg": round(c["reported_kg"], 3), "kg_diff": c["kg_diff"],
                         "status": text(f"kg_{c['status']}", lang), "cause": causes(c["causes"])})
            for l in ln[(ln["invoice_key"] == r["invoice_key"]) & (ln["cn8"] == c["cn8"])].to_dict("records"):
                rows.append({"level": lv[2], "invoice_key": r["invoice_key"], "invoice_number": r["invoice_number"],
                             "cn8": l["cn8"], "line_no": l["line_no"], "invoice_kg": l["invoice_kg"], "delivery_net_kg": None,
                             "reported_kg": l["reported_kg"], "kg_diff": l["kg_diff"], "status": "",
                             "cause": "" if l["kg_cause"] in ("OK", "NOT_COMPUTABLE") else mass_text(f"cause_{l['kg_cause']}", lang)})
    return pd.DataFrame(rows, columns=cols)


def _rep_year(period, fallback: int = 2026) -> int:
    m = re.match(r"\s*(\d{4})", str(period or ""))
    return int(m.group(1)) if m else fallback


def _fmt(pairs) -> str:
    return ", ".join(c + (" (partly)" if p else "") for c, p in pairs) or "see the CN correlation table"


def reported_cn8_findings(reported: pd.DataFrame | None, default_year: int = 2026) -> list[dict]:
    """v3.11.0: check the CN8 of every reported Intrastat line against the Combined Nomenclature of its year."""
    if reported is None or reported.empty:
        return []
    from vat_mapper.cn import nomenclature as cnn
    out = []
    for r in reported.to_dict("records"):
        cn = str(r.get("cn8") or "").strip()
        year = _rep_year(r.get("period"), default_year)
        row = dict(r)
        row["row_id"] = None
        row["document_id"] = r.get("document_id") or r.get("invoice_number") or r.get("fi_document") or r.get("delivery_id") or ""
        doc = row["document_id"]
        if not cn:
            out.append(_finding("REP_CN8_MISSING", row, "cn8", "", f"Reported line {doc}: no CN8 code"))
        elif not re.fullmatch(r"\d{8}", cn):
            out.append(_finding("REP_CN8_FORMAT", row, "cn8", cn, f"Reported line {doc}: CN8 '{cn}' must have exactly 8 digits"))
        else:
            res = cnn.check_code(cn, year, r.get("supplementary_qty"), check_supp=True)
            if res.status == cnn.NOT_IN_CN:
                hint = f"; codes with the same HS6: {', '.join(res.similar[:5])}" if getattr(res, "similar", None) else ""
                out.append(_finding("REP_CN8_NOT_IN_CN", row, "cn8", cn, f"Reported line {doc}: CN8 {cn} does not exist in CN {year}{hint}"))
            elif res.status == cnn.EXPIRED:
                out.append(_finding("REP_CN8_EXPIRED", row, "cn8", cn,
                                    f"Reported line {doc}: CN8 {cn} was deleted from CN {year}; successor(s): {_fmt(res.successors)}"))
            elif res.status == cnn.NOT_YET_VALID:
                out.append(_finding("REP_CN8_NOT_YET_VALID", row, "cn8", cn,
                                    f"Reported line {doc}: CN8 {cn} exists only from CN {year + 1}; in {year} use: {_fmt(res.predecessors)}"))
            elif res.status == cnn.VALID and res.supp_status == cnn.SUPP_MISSING:
                out.append(_finding("REP_CN8_SUPP_MISSING", row, "supplementary_qty", cn,
                                    f"Reported line {doc}: CN8 {cn} requires supplementary unit {res.su}, quantity missing"))
    return out
