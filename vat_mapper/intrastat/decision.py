"""Per-line Intrastat decision (v3.6.1): derive the flow, then say whether the line must be declared and why.

* derive_flow()   - flow from the document / transaction type (SAP billing type, movement type; Oracle
                    MOVEMENT_TYPE / DOCUMENT_SOURCE_TYPE; free text in EN/PL/DE), the source process and
                    ship-from / ship-to versus the reporting country.
* decide_lines()  - Arrival required / Dispatch required / Below threshold / Not applicable / Check manually,
                    with a reason code. Combines the line facts with the threshold result per country and flow.
* localize()      - decision and reason texts in English or Polish (single source for app, report and tests).
"""

from __future__ import annotations

import re

import pandas as pd

from vat_mapper.intrastat.reference import VALID_PARTNERS, country_rule

# ---------------------------------------------------------------------------
# Document / transaction type -> kind
# ---------------------------------------------------------------------------
# kind -> flow (None = direction follows from ship-from / ship-to or the flow column)
KIND_FLOW = {"sale": "dispatch", "purchase": "arrival", "transfer_out": "dispatch", "transfer_in": "arrival",
             "return_in": "arrival", "return_out": "dispatch", "transfer": None, "return": None, "repair": None,
             "service": None}
# exact codes (upper case): SAP billing / delivery / order types and movement types, Oracle source types
DOC_CODES = {
    "F1": "sale", "F2": "sale", "F8": "sale", "LF": "sale", "TA": "sale", "SO": "sale", "OR": "sale", "D": "sale",
    "DISPATCH": "sale", "WZ": "sale", "601": "sale",
    "NB": "purchase", "PO": "purchase", "WE": "purchase", "PZ": "purchase", "A": "purchase", "ARRIVAL": "purchase",
    "RE": "return_in", "RMA": "return_in", "651": "return_in", "653": "return_in", "LR": "return_in", "AA": "return_in",
    "122": "return_out", "161": "return_out", "RTV": "return_out", "DA": "return_out",
    "NL": "transfer_out", "NLCC": "transfer_out", "UB": "transfer_out", "641": "transfer_out", "643": "transfer_out",
    "351": "transfer_out", "IO": "transfer", "ISO": "transfer", "IR": "transfer", "STO": "transfer",
    "SRV": "service", "SERVICE": "service", "DL": "service",
}
DOC_PATTERNS = [  # order matters: returns and transfers before generic purchase / sale words
    ("return_out", r"return(ed)? to (vendor|supplier)|zwrot do dostawcy|r(ü|ue)cklieferung|lieferantenretoure|rtv"),
    ("return_in", r"customer return|return(ed)? from customer|returns? order|zwrot od klienta|retoure|kundenretoure|rma"),
    ("transfer_out", r"(stock )?transfer (out|issue)|goods issue.*(transfer|sto)|przesuni[eę]cie.*(wy|wydanie)|umlagerung.*(ausgang|warenausgang)"),
    ("transfer_in", r"(stock )?transfer (in|receipt)|receipt.*(transfer|sto)|przesuni[eę]cie.*(przy|przyj)|umlagerung.*(eingang|wareneingang)"),
    ("transfer", r"stock transfer|intercompany transfer|internal order|przesuni[eę]cie|umlagerung|\bsto\b"),
    ("return", r"\breturn|zwrot"),
    ("repair", r"repair|naprawa|reparatur"),
    ("service", r"\bservices?\b|us[lł]ug|dienstleistung|installation|consulting|freight only"),
    ("purchase", r"purchase|goods receipt|vendor invoice|supplier invoice|receipt|zakup|przyj[eę]cie|faktura zakupu|wareneingang|eingangsrechnung|einkauf|\bpo\b"),
    ("sale", r"\bsales?\b|delivery|billing|customer invoice|invoice|sprzeda[zż]|faktura|wydanie|lieferung|ausgangsrechnung|verkauf|faktura sprzeda"),
]
PROCESS_KIND = {"OTC": "sale", "STP": "purchase", "STO": "transfer", "RET": "return", "REP": "repair"}
SOURCE_LABEL = {"document_type": "document type", "process": "process", "ship": "ship-from / ship-to countries"}


def doc_kind(value) -> str:
    """Classify a document / transaction type into sale, purchase, transfer_out/in, return_in/out, transfer,
    return, repair, service - or '' when unknown."""
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return ""
    text = str(value).strip()
    if not text:
        return ""
    code = text.upper()
    if code in DOC_CODES:
        return DOC_CODES[code]
    first = re.split(r"[\s/()\-:]+", code)[0]
    lowered = text.lower()
    for kind, pattern in DOC_PATTERNS:
        if re.search(pattern, lowered):
            return kind
    return DOC_CODES.get(first, "")


def _ship_flow(rc: str, sf: str, st: str) -> str:
    if sf and st and sf == rc and st != rc:
        return "dispatch"
    if sf and st and st == rc and sf != rc:
        return "arrival"
    return ""


def derive_flow(frame: pd.DataFrame) -> pd.DataFrame:
    """Adds doc_kind, flow_derived, flow_derived_from (document_type / process / ship) and flow_source
    ('file' or the derivation source). Fills blank flow values with the derived flow."""
    out = frame.copy()
    for col in ("document_type", "process", "ship_from_country", "ship_to_country", "flow", "reporting_country"):
        if col not in out.columns:
            out[col] = ""
    kinds, derived, sources, final, fsource = [], [], [], [], []
    for doc, proc, sf, st, flow, rc in zip(out["document_type"], out["process"], out["ship_from_country"],
                                           out["ship_to_country"], out["flow"], out["reporting_country"]):
        sf, st, rc = (str(x or "") for x in (sf, st, rc))
        kind = doc_kind(doc)
        pkind = PROCESS_KIND.get(str(proc or ""), "")
        ship = _ship_flow(rc, sf, st)
        d, src = "", ""
        if kind and KIND_FLOW.get(kind):
            d, src = KIND_FLOW[kind], "document_type"
        elif pkind and KIND_FLOW.get(pkind):
            d, src = KIND_FLOW[pkind], "process"
        elif ship:
            d, src = ship, "ship"
        kinds.append(kind or pkind)
        derived.append(d)
        sources.append(src)
        valid = flow in ("arrival", "dispatch")
        blank = not str(flow or "").strip()
        final.append(flow if valid else (d if blank else flow))  # an unrecognised value stays (FLOW_INVALID)
        fsource.append("file" if valid else (src if (d and blank) else ""))
    out["doc_kind"] = kinds
    out["flow_derived"] = derived
    out["flow_derived_from"] = sources
    out["flow"] = final
    out["flow_source"] = fsource
    return out


# ---------------------------------------------------------------------------
# Decision
# ---------------------------------------------------------------------------
ARRIVAL_REQUIRED, DISPATCH_REQUIRED = "ARRIVAL_REQUIRED", "DISPATCH_REQUIRED"
BELOW_THRESHOLD, NOT_APPLICABLE, CHECK_MANUALLY = "BELOW_THRESHOLD", "NOT_APPLICABLE", "CHECK_MANUALLY"
DECISIONS = [ARRIVAL_REQUIRED, DISPATCH_REQUIRED, BELOW_THRESHOLD, NOT_APPLICABLE, CHECK_MANUALLY]

TEXTS: dict[str, dict[str, str]] = {
    "en": {
        # decisions (required ones by kind of movement)
        "dec_arrival_purchase": "Intrastat required – Arrival (purchase of goods from another EU country)",
        "dec_arrival_transfer": "Intrastat required – Arrival (stock transfer from another EU country)",
        "dec_arrival_return": "Intrastat required – Arrival (goods returned from another EU country)",
        "dec_dispatch_sale": "Intrastat required – Dispatch (sale of goods to another EU country)",
        "dec_dispatch_transfer": "Intrastat required – Dispatch (stock transfer to another EU country)",
        "dec_dispatch_return": "Intrastat required – Dispatch (goods returned to another EU country)",
        "dec_BELOW_THRESHOLD": "Below threshold – no declaration required (still check national rules)",
        "dec_NOT_APPLICABLE": "Not applicable",
        "dec_CHECK_MANUALLY": "Check manually",
        # short labels for summaries
        "short_ARRIVAL_REQUIRED": "Arrival required", "short_DISPATCH_REQUIRED": "Dispatch required",
        "short_BELOW_THRESHOLD": "Below threshold", "short_NOT_APPLICABLE": "Not applicable",
        "short_CHECK_MANUALLY": "Check manually",
        # reasons
        "rsn_REQUIRED": "Goods physically move {frm} → {to} between EU Member States and {rc} {flows} are above the threshold.",
        "rsn_REQUIRED_NO_EXEMPTION": "Goods physically move {frm} → {to} between EU Member States; {rc} has no exemption threshold for {flows}.",
        "rsn_BELOW": "The value of {rc} {flows} in the data stays below the exemption threshold.",
        "rsn_BEFORE_TRIGGER": "{rc} {flows}: threshold exceeded only in {month}; earlier periods are not declared.",
        "rsn_NEXT_YEAR": "{rc} uses the previous year's value: the obligation starts next year.",
        "rsn_NOTIFICATION": "{rc} selects reporters by notification – required only if the statistical office notified the company.",
        "rsn_THRESHOLD_UNKNOWN": "The {rc} threshold for {flows} could not be assessed – check national rules.",
        "rsn_ARRIVALS_NOT_COLLECTED": "{rc} no longer collects Intrastat arrivals.",
        "rsn_SERVICE": "Service or non-goods line – Intrastat covers movements of goods only.",
        "rsn_SERVICE_OR_MISSING_CN8": "No CN8 code and no mass or quantity: either a service (not reported) or goods with missing master data.",
        "rsn_DOMESTIC": "Domestic movement within {rc} – no movement between EU Member States.",
        "rsn_NON_EU": "Partner country {pc} is outside the EU – customs declaration (import / export) instead of Intrastat.",
        "rsn_NO_MOVEMENT": "No physical movement to or from {rc} (goods move {sf} → {st}, e.g. middle party in a triangular / chain transaction).",
        "rsn_TRIANGULATION": "Triangular / chain transaction without ship-from / ship-to – confirm whether the goods physically moved to or from {rc}.",
        "rsn_REPAIR": "Goods for or after repair – excluded from Intrastat since 2022 (Reg. (EU) 2019/2152).",
        "rsn_FLOW_UNKNOWN": "The flow could not be determined (no valid flow, document type, process or ship-from / ship-to).",
        "rsn_FLOW_CONFLICT": "The flow in the file ({flow}) contradicts the flow derived from the {src} ({derived}).",
        "rsn_PARTNER_UNKNOWN": "Partner country missing – the decision cannot be made.",
        "suffix_derived": " Flow derived from the {src}.",
        # flows and sources
        "arrival": "arrival", "dispatch": "dispatch", "arrivals": "arrivals", "dispatches": "dispatches",
        "src_document_type": "document type", "src_process": "process", "src_ship": "ship-from / ship-to countries",
        "src_file": "file",
    },
    "pl": {
        "dec_arrival_purchase": "Intrastat wymagany – Przywóz (zakup towarów z innego kraju UE)",
        "dec_arrival_transfer": "Intrastat wymagany – Przywóz (przesunięcie własnych towarów z innego kraju UE)",
        "dec_arrival_return": "Intrastat wymagany – Przywóz (zwrot towarów z innego kraju UE)",
        "dec_dispatch_sale": "Intrastat wymagany – Wywóz (sprzedaż towarów do innego kraju UE)",
        "dec_dispatch_transfer": "Intrastat wymagany – Wywóz (przesunięcie własnych towarów do innego kraju UE)",
        "dec_dispatch_return": "Intrastat wymagany – Wywóz (zwrot towarów do innego kraju UE)",
        "dec_BELOW_THRESHOLD": "Poniżej progu – zgłoszenie nie jest wymagane (sprawdź jeszcze przepisy krajowe)",
        "dec_NOT_APPLICABLE": "Nie dotyczy",
        "dec_CHECK_MANUALLY": "Do sprawdzenia ręcznie",
        "short_ARRIVAL_REQUIRED": "Przywóz wymagany", "short_DISPATCH_REQUIRED": "Wywóz wymagany",
        "short_BELOW_THRESHOLD": "Poniżej progu", "short_NOT_APPLICABLE": "Nie dotyczy",
        "short_CHECK_MANUALLY": "Do sprawdzenia",
        "rsn_REQUIRED": "Towar fizycznie przemieszcza się {frm} → {to} między państwami UE, a {flows} w {rc} przekraczają próg.",
        "rsn_REQUIRED_NO_EXEMPTION": "Towar fizycznie przemieszcza się {frm} → {to} między państwami UE; {rc} nie ma progu zwolnienia dla kierunku: {flows}.",
        "rsn_BELOW": "Wartość – {flows} w {rc} – w danych nie przekracza progu zwolnienia.",
        "rsn_BEFORE_TRIGGER": "{rc}, {flows}: próg przekroczony dopiero w {month}; wcześniejszych okresów się nie zgłasza.",
        "rsn_NEXT_YEAR": "{rc} liczy próg z wartości za poprzedni rok: obowiązek zaczyna się od przyszłego roku.",
        "rsn_NOTIFICATION": "{rc} wybiera zgłaszających przez powiadomienie – zgłoszenie wymagane tylko, jeśli urząd statystyczny powiadomił firmę.",
        "rsn_THRESHOLD_UNKNOWN": "Nie udało się ocenić progu w {rc} dla kierunku: {flows} – sprawdź przepisy krajowe.",
        "rsn_ARRIVALS_NOT_COLLECTED": "{rc} nie zbiera już danych Intrastat o przywozach.",
        "rsn_SERVICE": "Usługa lub pozycja niebędąca towarem – Intrastat obejmuje tylko przemieszczenia towarów.",
        "rsn_SERVICE_OR_MISSING_CN8": "Brak kodu CN8 oraz masy i ilości: albo usługa (nie zgłasza się), albo towar z brakującymi danymi podstawowymi.",
        "rsn_DOMESTIC": "Ruch krajowy w {rc} – brak przemieszczenia między państwami UE.",
        "rsn_NON_EU": "Kraj partnera {pc} jest poza UE – zamiast Intrastat zgłoszenie celne (import / eksport).",
        "rsn_NO_MOVEMENT": "Brak fizycznego przemieszczenia do lub z {rc} (towar jedzie {sf} → {st}, np. pośrednik w transakcji trójstronnej / łańcuchowej).",
        "rsn_TRIANGULATION": "Transakcja trójstronna / łańcuchowa bez kraju nadania / przeznaczenia – potwierdź, czy towar fizycznie przemieścił się do lub z {rc}.",
        "rsn_REPAIR": "Towary do naprawy lub po naprawie – wyłączone z Intrastat od 2022 r. (rozp. (UE) 2019/2152).",
        "rsn_FLOW_UNKNOWN": "Nie udało się ustalić kierunku (brak poprawnego kierunku, typu dokumentu, procesu oraz krajów nadania / przeznaczenia).",
        "rsn_FLOW_CONFLICT": "Kierunek w pliku ({flow}) nie zgadza się z kierunkiem wynikającym z: {src} ({derived}).",
        "rsn_PARTNER_UNKNOWN": "Brak kraju partnera – nie można podjąć decyzji.",
        "suffix_derived": " Kierunek ustalony na podstawie: {src}.",
        "arrival": "przywóz", "dispatch": "wywóz", "arrivals": "przywozy", "dispatches": "wywozy",
        "src_document_type": "typ dokumentu", "src_process": "proces", "src_ship": "kraje nadania / przeznaczenia",
        "src_file": "plik",
    },
}


def text(key: str, lang: str = "en") -> str:
    return TEXTS.get(lang, TEXTS["en"]).get(key, TEXTS["en"][key])


def _blank(v) -> bool:
    return v is None or (isinstance(v, float) and pd.isna(v)) or (isinstance(v, str) and not v.strip())


def _threshold_status(thresholds: pd.DataFrame | None) -> dict:
    status = {}
    if thresholds is None or thresholds.empty:
        return status
    for r in thresholds.itertuples(index=False):
        status[(r.reporting_country, r.flow)] = (str(r.obligation or ""), r.triggered_month)
    return status


def _from_threshold(obligation: str, trigger, period: str | None) -> tuple[str, str, str]:
    """-> (decision class: required / below / na / check, reason code, month)."""
    ob = obligation
    if ob.startswith("Obligated all year"):
        return "required", "REQUIRED", ""
    if ob.startswith("Obligated (no exemption"):
        return "required", "REQUIRED_NO_EXEMPTION", ""
    if ob.startswith("Obligated next year"):
        return "below", "NEXT_YEAR", ""
    if ob.startswith("Obligated from") or ob.startswith("Monthly statistical list"):
        month = str(trigger or "")
        if month and period:
            if "Q" in month:  # IT quarterly test: monthly lists from the quarter after the trigger quarter
                q = pd.Period(period, freq="M").asfreq("Q")
                if q <= pd.Period(month, freq="Q"):
                    return "below", "BEFORE_TRIGGER", month
            elif period < month:
                return "below", "BEFORE_TRIGGER", month
        return "required", "REQUIRED", ""
    if ob.startswith("Below"):
        return "below", "BELOW", ""
    if ob.startswith("Not collected"):
        return "na", "ARRIVALS_NOT_COLLECTED", ""
    if ob.startswith("Selection by notification"):
        return "check", "NOTIFICATION", ""
    return "check", "THRESHOLD_UNKNOWN", ""


def decide_lines(lines: pd.DataFrame, findings: pd.DataFrame | None = None, thresholds: pd.DataFrame | None = None) -> pd.DataFrame:
    """Adds intrastat_decision (code), decision_reason (code), decision_kind and decision_month to the lines."""
    out = lines.copy()
    if out.empty:
        for c in ("intrastat_decision", "decision_reason", "decision_kind", "decision_month"):
            out[c] = pd.Series(dtype=object)
        return out
    status = _threshold_status(thresholds)
    conflict = set()
    if findings is not None and not findings.empty:
        conflict = set(findings.loc[findings["check_id"] == "FLOW_DOC_TYPE_MISMATCH", "row_id"])
    periods = out["document_date"].dt.strftime("%Y-%m") if "document_date" in out else pd.Series([None] * len(out))
    decisions, reasons, kinds, months = [], [], [], []
    for row, period in zip(out.itertuples(index=False), periods):
        flow, rc = row.flow, str(row.reporting_country or "")
        pc = "GR" if row.partner_country == "EL" else str(row.partner_country or "")
        sf, st = str(getattr(row, "ship_from_country", "") or ""), str(getattr(row, "ship_to_country", "") or "")
        kind = str(getattr(row, "doc_kind", "") or "")
        desc = str(getattr(row, "description", "") or "")
        no_goods = _blank(row.cn8) and (_blank(row.net_mass_kg) or row.net_mass_kg == 0) and _blank(row.supplementary_qty)
        dec, rsn, month = CHECK_MANUALLY, "", ""
        if flow not in ("arrival", "dispatch"):
            rsn = "FLOW_UNKNOWN"
        elif row.row_id in conflict:
            rsn = "FLOW_CONFLICT"
        elif kind == "service":
            dec, rsn = NOT_APPLICABLE, "SERVICE"
        elif kind == "repair" or row.process == "REP" or re.search(r"\brepair|reparatur|naprawa", desc, re.I):
            dec, rsn = NOT_APPLICABLE, "REPAIR"
        elif not pc:
            rsn = "PARTNER_UNKNOWN"
        elif pc == rc or (sf and st and sf == st):
            dec, rsn = NOT_APPLICABLE, "DOMESTIC"
        elif pc not in VALID_PARTNERS:
            dec, rsn = NOT_APPLICABLE, "NON_EU"
        elif sf and st and sf != rc and st != rc:
            dec, rsn = NOT_APPLICABLE, "NO_MOVEMENT"
        elif row.triangulation is True and not (sf and st):
            rsn = "TRIANGULATION"
        elif no_goods:
            rsn = "SERVICE_OR_MISSING_CN8"
        else:
            rule = country_rule(rc) or {}
            if flow == "arrival" and rule and not rule.get("arrivals_collected", True):
                cls, rsn, month = "na", "ARRIVALS_NOT_COLLECTED", ""
            else:
                ob, trigger = status.get((rc, flow), ("", None))
                cls, rsn, month = _from_threshold(ob, trigger, period)
            dec = {"required": ARRIVAL_REQUIRED if flow == "arrival" else DISPATCH_REQUIRED, "below": BELOW_THRESHOLD,
                   "na": NOT_APPLICABLE, "check": CHECK_MANUALLY}[cls]
        decisions.append(dec)
        reasons.append(rsn)
        kinds.append(kind)
        months.append(month)
    out["intrastat_decision"] = decisions
    out["decision_reason"] = reasons
    out["decision_kind"] = kinds
    out["decision_month"] = months
    return out


def _required_key(flow: str, kind: str) -> str:
    if flow == "arrival":
        sub = "transfer" if kind in ("transfer", "transfer_in", "transfer_out") else ("return" if kind in ("return", "return_in", "return_out") else "purchase")
        return f"dec_arrival_{sub}"
    sub = "transfer" if kind in ("transfer", "transfer_in", "transfer_out") else ("return" if kind in ("return", "return_in", "return_out") else "sale")
    return f"dec_dispatch_{sub}"


def decision_text(code: str, flow: str = "", kind: str = "", lang: str = "en") -> str:
    if code in (ARRIVAL_REQUIRED, DISPATCH_REQUIRED):
        return text(_required_key("arrival" if code == ARRIVAL_REQUIRED else "dispatch", kind), lang)
    return text(f"dec_{code}", lang)


def reason_text(row, lang: str = "en") -> str:
    code = row["decision_reason"]
    if not code:
        return ""
    rc, flow = row.get("reporting_country", "") or "", row.get("flow", "") or ""
    pc = row.get("partner_country", "") or ""
    frm, to = (rc, pc) if flow == "dispatch" else (pc, rc)
    derived = row.get("flow_derived", "") or ""
    src_code = row.get("flow_derived_from", "") or ""
    values = {"rc": rc, "pc": pc, "frm": frm, "to": to, "sf": row.get("ship_from_country", "") or "?",
              "st": row.get("ship_to_country", "") or "?", "month": row.get("decision_month", "") or "",
              "flows": text("arrivals" if flow == "arrival" else "dispatches", lang),
              "flow": text(flow, lang) if flow in ("arrival", "dispatch") else flow,
              "derived": text(derived, lang) if derived else "", "src": text(f"src_{src_code}", lang) if src_code else ""}
    msg = text(f"rsn_{code}", lang).format(**values)
    fsrc = row.get("flow_source", "")
    if fsrc and fsrc != "file" and code not in ("FLOW_UNKNOWN", "FLOW_CONFLICT"):
        msg += text("suffix_derived", lang).format(src=text(f"src_{fsrc}", lang))
    return msg


def localize(lines: pd.DataFrame, lang: str = "en") -> pd.DataFrame:
    """Adds decision_text and decision_reason_text in the chosen language (en / pl)."""
    out = lines.copy()
    if out.empty or "intrastat_decision" not in out:
        out["decision_text"] = pd.Series(dtype=object)
        out["decision_reason_text"] = pd.Series(dtype=object)
        return out
    out["decision_text"] = [decision_text(c, f, k, lang) for c, f, k in
                            zip(out["intrastat_decision"], out["flow"], out["decision_kind"])]
    cols = [c for c in ("decision_reason", "reporting_country", "flow", "partner_country", "flow_derived", "flow_derived_from",
                        "ship_from_country", "ship_to_country", "decision_month", "flow_source") if c in out]
    out["decision_reason_text"] = [reason_text(r, lang) for r in out[cols].to_dict("records")]
    return out


def decision_summary(lines: pd.DataFrame, lang: str = "en") -> pd.DataFrame:
    """Count of lines per reporting country, flow and decision (wide: one column per decision)."""
    cols = [text(f"short_{d}", lang) for d in DECISIONS]
    if lines is None or lines.empty or "intrastat_decision" not in lines:
        return pd.DataFrame(columns=["reporting_country", "flow"] + cols + ["total"])
    frame = lines.assign(flow=lines["flow"].replace("", "?"))
    table = pd.crosstab([frame["reporting_country"], frame["flow"]], frame["intrastat_decision"])
    table = table.reindex(columns=DECISIONS, fill_value=0)
    table.columns = cols
    table["total"] = table.sum(axis=1)
    table = table.reset_index()
    table["flow"] = table["flow"].map(lambda f: text(f, lang) if f in ("arrival", "dispatch") else f)
    return table
