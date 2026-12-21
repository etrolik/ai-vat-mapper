"""Excel export for the VAT <-> Intrastat sync (v3.7.0; diagnosis & resolution log sheets since v3.8.0): description row above the technical column names."""

from __future__ import annotations

import io

import pandas as pd

from vat_mapper import __version__
from vat_mapper.i18n import tr_reasons
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from vat_mapper.sync import diagnose as dg
from vat_mapper.sync import engine
from vat_mapper.sync import resolution as rl
from vat_mapper.sync.schema import INT_FIELDS, TAX_CODE_TEXT, VAT_FIELDS
from vat_mapper.sync.texts import CLASS_TEXT, FLOW_TEXT, LINK_TEXT, STATUS_TEXT, cat_action, cat_label, cat_reason

HEADER_FILL = PatternFill("solid", fgColor="1F4E79")
HEADER_FONT = Font(color="FFFFFF", bold=True)
DESC_FILL = PatternFill("solid", fgColor="DDEBF7")
DESC_FONT = Font(italic=True, color="1F4E79")
CLASS_FILL = {"explained": "C6EFCE", "check": "FFEB9C", "unexplained": "FFC7CE"}

DESC = {
    "en": {
        "status": "Status", "category": "Category code", "category_text": "Category", "class": "Explained / to check / unexplained",
        "class_text": "Class", "group_id": "Match group (documents linked together)", "match_key": "Key that found the link",
        "match_key_text": "How the documents were linked", "month": "Period (VAT: posting month; Intrastat: goods movement month)",
        "kind": "Transaction kind from the tax-code map", "flow": "Flow (D dispatch / A arrival)", "hint": "Hint",
        "possible_match": "Suggested match (same country and flow, value within 1 %, date within the window)",
        "reason": "Why", "action": "What to do", "country": "Partner country", "vat_value": "VAT register value (EUR)",
        "int_value": "Intrastat value (EUR)", "difference": "Difference Intrastat - VAT (EUR)", "explained": "Explained part (EUR)",
        "to_check": "Part to check (EUR)", "unexplained": "Unexplained part (EUR)", "items": "Documents / lines", "amount": "Amount (EUR, Intrastat - VAT)",
        "abs_amount": "Absolute amount (EUR)", "step": "Step", "relation": "Documents : deliveries", "link_key": "Most precise key in the group",
        "vat_docs": "Invoices / VAT documents", "int_lines": "Intrastat lines", "deliveries": "Deliveries / goods movements",
        "vat_countries": "Countries in VAT", "int_countries": "Countries in Intrastat", "vat_months": "VAT months", "int_months": "Intrastat months",
        "vat_value_period": "VAT value in the period", "int_value_period": "Intrastat value in the period", "difference_period": "Difference in the period",
        "has_timing": "Months differ", "source": "Source line (V = VAT row, I = Intrastat line) or match group", "company_code": "Company code",
        "metric": "Metric", "value": "Value", "tax_code": "Tax code", "description": "Description", "line_key": "Intrastat line id",
        "row_id": "VAT row in the file", "level": "Key level",
        "item_key": "Item key (stable between months - used by the resolution log)", "document": "Document", "diagnosis": "Diagnosis code",
        "diagnosis_text": "Diagnosis", "confidence": "Confidence", "confidence_text": "Confidence", "decision": "Decision code", "decision_text": "Decision",
        "proposed_decision": "Proposed decision code", "proposed_text": "Proposed decision", "owner": "Owner code", "owner_text": "Responsible",
        "evidence": "Evidence (documents and compared fields)", "actions": "Action steps", "deadline": "Deadline hint (general - check the national rules)",
        "final_class": "Class after the diagnosis", "comment": "Comment", "status_text": "Status", "first_seen": "First seen (month)",
        "updated": "Last updated", "carried": "Carried forward from a previous log",
    },
    "pl": {
        "status": "Status", "category": "Kod kategorii", "category_text": "Kategoria", "class": "Wyjaśnione / do sprawdzenia / niewyjaśnione",
        "class_text": "Klasa", "group_id": "Grupa dopasowania (powiązane dokumenty)", "match_key": "Klucz, który znalazł powiązanie",
        "match_key_text": "Jak powiązano dokumenty", "month": "Okres (VAT: miesiąc księgowania; Intrastat: miesiąc ruchu towaru)",
        "kind": "Rodzaj transakcji z mapy kodów VAT", "flow": "Kierunek (D wywóz / A przywóz)", "hint": "Wskazówka",
        "possible_match": "Proponowane dopasowanie (ten sam kraj i kierunek, wartość do 1 %, data w oknie)",
        "reason": "Dlaczego", "action": "Co zrobić", "country": "Kraj kontrahenta", "vat_value": "Wartość w rejestrze VAT (EUR)",
        "int_value": "Wartość w Intrastat (EUR)", "difference": "Różnica Intrastat - VAT (EUR)", "explained": "Część wyjaśniona (EUR)",
        "to_check": "Część do sprawdzenia (EUR)", "unexplained": "Część niewyjaśniona (EUR)", "items": "Dokumenty / linie", "amount": "Kwota (EUR, Intrastat - VAT)",
        "abs_amount": "Kwota bezwzględna (EUR)", "step": "Krok", "relation": "Dokumenty : dostawy", "link_key": "Najdokładniejszy klucz w grupie",
        "vat_docs": "Faktury / dokumenty VAT", "int_lines": "Linie Intrastat", "deliveries": "Dostawy / ruchy towaru",
        "vat_countries": "Kraje w VAT", "int_countries": "Kraje w Intrastat", "vat_months": "Miesiące VAT", "int_months": "Miesiące Intrastat",
        "vat_value_period": "Wartość VAT w okresie", "int_value_period": "Wartość Intrastat w okresie", "difference_period": "Różnica w okresie",
        "has_timing": "Różne miesiące", "source": "Linia źródłowa (V = wiersz VAT, I = linia Intrastat) lub grupa", "company_code": "Spółka",
        "metric": "Miara", "value": "Wartość", "tax_code": "Kod VAT", "description": "Opis", "line_key": "Id linii Intrastat",
        "row_id": "Wiersz VAT w pliku", "level": "Poziom klucza",
        "item_key": "Klucz pozycji (stały między miesiącami - używany przez log)", "document": "Dokument", "diagnosis": "Kod diagnozy",
        "diagnosis_text": "Diagnoza", "confidence": "Pewność", "confidence_text": "Pewność", "decision": "Kod decyzji", "decision_text": "Decyzja",
        "proposed_decision": "Kod proponowanej decyzji", "proposed_text": "Proponowana decyzja", "owner": "Kod odpowiedzialnego", "owner_text": "Odpowiedzialny",
        "evidence": "Dowody (dokumenty i porównane pola)", "actions": "Kroki do wykonania", "deadline": "Wskazówka terminu (ogólna - sprawdź krajowe przepisy)",
        "final_class": "Klasa po diagnozie", "comment": "Komentarz", "status_text": "Status", "first_seen": "Pierwszy raz (miesiąc)",
        "updated": "Ostatnia zmiana", "carried": "Przeniesione z poprzedniego logu",
    },
}
SHEET_NOTE = {
    "en": "Portfolio demo - not legal or tax advice. Example data only. Row 1 = description, row 2 = column name.",
    "pl": "Projekt demo - to nie jest porada prawna ani podatkowa. Dane przykładowe. Wiersz 1 = opis, wiersz 2 = nazwa kolumny.",
}


def _desc(col: str, lang: str) -> str:
    d = DESC["pl" if lang == "pl" else "en"]
    if col in d:
        return d[col]
    for fields in (VAT_FIELDS, INT_FIELDS):
        if col in fields:
            return fields[col][1 if lang == "pl" else 0]
    return col.replace("_", " ").capitalize()


def _sheet(writer, frame: pd.DataFrame, name: str, lang: str) -> None:
    frame = frame.copy()
    for c in frame.columns:
        if pd.api.types.is_datetime64_any_dtype(frame[c]):
            frame[c] = frame[c].dt.strftime("%Y-%m-%d").fillna("")
    frame.to_excel(writer, sheet_name=name, index=False, startrow=1)
    ws = writer.book[name]
    for idx, col in enumerate(frame.columns, start=1):
        d = ws.cell(1, idx, _desc(str(col), lang))
        d.fill, d.font, d.alignment = DESC_FILL, DESC_FONT, Alignment(wrap_text=True, vertical="top")
        h = ws.cell(2, idx)
        h.fill, h.font = HEADER_FILL, HEADER_FONT
        vals = [str(col)] + [str(v) for v in frame[col].head(200).tolist()]
        ws.column_dimensions[get_column_letter(idx)].width = min(max(10, max(len(v) for v in vals) + 2), 48)
    ws.row_dimensions[1].height = 45
    ws.freeze_panes = "A3"
    if len(frame.columns):
        ws.auto_filter.ref = f"A2:{get_column_letter(len(frame.columns))}{2 + len(frame)}"
    fills = {"class": CLASS_FILL, "final_class": CLASS_FILL, "decision": dg.DECISION_COLOUR, "proposed_decision": dg.DECISION_COLOUR,
             "status": rl.STATUS_COLOUR if name == "Resolution log" else {}}
    for col, palette in fills.items():
        if col not in frame.columns or not palette:
            continue
        ci = list(frame.columns).index(col) + 1
        text_col = {"decision": "decision_text", "proposed_decision": "proposed_text", "status": "status_text"}.get(col)
        ti = list(frame.columns).index(text_col) + 1 if text_col in frame.columns else None
        for r in range(3, 3 + len(frame)):
            colour = palette.get(str(ws.cell(r, ci).value))
            if colour:
                ws.cell(r, ci).fill = PatternFill("solid", fgColor=colour)
                if ti:
                    ws.cell(r, ti).fill = PatternFill("solid", fgColor=colour)


def localize(frame: pd.DataFrame, lang: str) -> pd.DataFrame:
    """Adds readable text columns next to the codes."""
    f = frame.copy()
    lg = "pl" if lang == "pl" else "en"
    if "status" in f:
        f["status"] = f["status"].map(lambda s: STATUS_TEXT[lg].get(s, s))
    if "category" in f:
        pos = list(f.columns).index("category") + 1
        f.insert(pos, "category_text", f["category"].map(lambda c: cat_label(c, lg)))
        f["reason"] = f["category"].map(lambda c: cat_reason(c, lg))
        f["action"] = f["category"].map(lambda c: cat_action(c, lg))
    if "class" in f:
        f.insert(list(f.columns).index("class") + 1, "class_text", f["class"].map(lambda c: CLASS_TEXT[lg].get(c, c)))
    if "match_key" in f:
        f.insert(list(f.columns).index("match_key") + 1, "match_key_text", f["match_key"].map(lambda k: LINK_TEXT[lg].get(k, k)))
    if "hint" in f:  # engine hints are written in English - shown in the selected language (v3.8.1)
        f["hint"] = f["hint"].map(lambda h: tr_reasons(h, lg))
    return f


DIAG_SHEET_COLS = ["month", "company_code", "country", "flow", "document", "category", "category_text", "class", "amount", "diagnosis", "diagnosis_text",
                   "confidence_text", "decision", "decision_text", "owner_text", "reason", "actions", "deadline", "evidence", "final_class", "item_key"]
LOG_SHEET_COLS = ["month", "company_code", "country", "flow", "document", "category_text", "class", "amount", "diagnosis_text", "confidence_text",
                  "proposed_decision", "proposed_text", "decision", "decision_text", "owner_text", "deadline", "comment", "status", "status_text",
                  "first_seen", "updated", "carried", "item_key"]


def diagnosis_sheet(diag: pd.DataFrame, lang: str) -> pd.DataFrame:
    if diag is None or diag.empty:
        return pd.DataFrame(columns=DIAG_SHEET_COLS)
    return dg.localize(diag, lang)[DIAG_SHEET_COLS]


def log_sheet(log: pd.DataFrame, lang: str) -> pd.DataFrame:
    lg = "pl" if lang == "pl" else "en"
    if log is None or log.empty:
        return pd.DataFrame(columns=LOG_SHEET_COLS)
    f = rl.localize(rl.normalise(log), "pl" if lang == "pl" else "en")
    f["category_text"] = f["category"].map(lambda c: cat_label(c, lg))
    f["diagnosis_text"] = f["diagnosis"].map(lambda c: dg.diag_label(c, lg))
    f["confidence_text"] = f["confidence"].map(lambda c: dg.CONF_TEXT[lg].get(c, c))
    f["proposed_text"] = f["proposed_decision"].map(lambda c: dg.decision_label(c, lg))
    f["decision_text"] = f["decision"].map(lambda c: dg.decision_label(c, lg))
    f["owner_text"] = f["owner"].map(lambda c: dg.owner_label(c, lg))
    f["status_text"] = f["status"].map(lambda c: rl.STATUS_TEXT[lg].get(c, c))
    order = {rl.OPEN: 0, rl.CARRIED: 1, rl.RESOLVED: 2}
    f = f.assign(_o=f["status"].map(order)).sort_values(["_o", "month"]).drop(columns="_o")
    return f[LOG_SHEET_COLS]


def vid_sheet(res: engine.SyncResult, lang: str = "en", vies: dict | None = None) -> pd.DataFrame:
    """v3.11.0: VAT ID check (format + check digits, optional VIES) on the VAT register lines where the VAT ID matters."""
    from vat_mapper.vatid import lines as vid
    lg = "pl" if lang == "pl" else "en"
    frame = vid.sync_checks(res.vat, vies, lg)
    cols = ["company_code", "fi_document", "reference", "month", "tax_code", "kind", "partner_country", "vat_id"] + vid.COLUMNS[1:]
    if frame.empty:
        return pd.DataFrame(columns=cols)
    return frame[frame["_relevant"]][cols].reset_index(drop=True)


def write_sync_report(res: engine.SyncResult, lang: str = "en", log: pd.DataFrame | None = None, vies: dict | None = None) -> bytes:
    """log = the resolution log edited in the app (optional); without it the log is the diagnosis proposals, all open."""
    lg = "pl" if lang == "pl" else "en"
    k = engine.kpis(res)
    diag = dg.diagnose(res)
    ds = dg.summary(diag)
    log = rl.build(diag, lang=lg) if log is None else log
    lk = rl.kpis(log)
    k = dict(k, unexplained_diagnosed=ds["unexplained_diagnosed"], unexplained_no_diagnosis=ds["unexplained_no_diagnosis"],
             check_diagnosed=ds["check_diagnosed"], diagnosed_correct=ds["correct_abs"], log_resolved=lk["resolved_abs"], log_open=lk["open_abs"],
             without_action=lk["without_action"])
    labels = {"en": {"vat_docs": "VAT documents analysed", "vat_lines": "VAT lines analysed", "int_lines": "Intrastat lines analysed",
                     "matched_pct": "Intra-EU goods VAT lines linked to Intrastat (%)", "matched_value_pct": "Linked value (%)",
                     "int_linked_pct": "Intrastat lines linked to VAT (%)", "vat_value": "VAT register value (EUR)", "int_value": "Intrastat value (EUR)",
                     "difference": "Difference Intrastat - VAT (EUR)", "explained": "Explained difference (EUR, net)",
                     "to_check_abs": "Difference to check (EUR, absolute)", "unexplained_abs": "Unexplained difference (EUR, absolute)",
                     "unexplained": "Unexplained difference (EUR, net)", "master_data": "Master-data issues (CN8 / net mass), groups or lines",
                     "unexplained_diagnosed": "Unexplained - diagnosed with action (EUR, absolute)", "unexplained_no_diagnosis": "Unexplained - no diagnosis (EUR, absolute)",
                     "check_diagnosed": "To check - diagnosed (EUR, absolute)", "diagnosed_correct": "Diagnosed as correct - no correction (EUR, absolute)",
                     "log_resolved": "Resolution log - resolved (EUR, absolute)", "log_open": "Resolution log - open (EUR, absolute)",
                     "without_action": "Unexplained without action (EUR, goal 0)"},
              "pl": {"vat_docs": "Przeanalizowane dokumenty VAT", "vat_lines": "Przeanalizowane linie VAT", "int_lines": "Przeanalizowane linie Intrastat",
                     "matched_pct": "Linie towarowe WDT/WNT powiązane z Intrastat (%)", "matched_value_pct": "Powiązana wartość (%)",
                     "int_linked_pct": "Linie Intrastat powiązane z VAT (%)", "vat_value": "Wartość w rejestrze VAT (EUR)", "int_value": "Wartość w Intrastat (EUR)",
                     "difference": "Różnica Intrastat - VAT (EUR)", "explained": "Różnica wyjaśniona (EUR, netto)",
                     "to_check_abs": "Różnica do sprawdzenia (EUR, bezwzględnie)", "unexplained_abs": "Różnica niewyjaśniona (EUR, bezwzględnie)",
                     "unexplained": "Różnica niewyjaśniona (EUR, netto)", "master_data": "Błędy danych podstawowych (CN8 / masa netto), grupy lub linie",
                     "unexplained_diagnosed": "Niewyjaśnione - z diagnozą i działaniem (EUR, bezwzględnie)", "unexplained_no_diagnosis": "Niewyjaśnione - bez diagnozy (EUR, bezwzględnie)",
                     "check_diagnosed": "Do sprawdzenia - z diagnozą (EUR, bezwzględnie)", "diagnosed_correct": "Zdiagnozowane jako poprawne - bez korekty (EUR, bezwzględnie)",
                     "log_resolved": "Log wyjaśnień - rozwiązane (EUR, bezwzględnie)", "log_open": "Log wyjaśnień - otwarte (EUR, bezwzględnie)",
                     "without_action": "Niewyjaśnione bez działania (EUR, cel 0)"}}[lg]
    kp = pd.DataFrame([(labels.get(key, key), val) for key, val in k.items()], columns=["metric", "value"])
    period = f"{res.period[0]} - {res.period[1]}"
    about = pd.DataFrame({"description": [
        {"en": f"VAT register <-> Intrastat sync (ai-vat-mapper v{__version__})", "pl": f"Synchronizacja rejestr VAT <-> Intrastat (ai-vat-mapper v{__version__})"}[lg],
        {"en": f"Analysis period: {period}", "pl": f"Okres analizy: {period}"}[lg],
        ({"en": "Intrastat source: invoice-based (SAP standard - invoiced billing documents VBRK / VBRP, MIRO for arrivals). VAT and Intrastat cover the same invoices in the same month; the difference per country x month x flow is split into explained causes, items to check and unexplained items.",
          "pl": "Źródło Intrastat: z faktur (standard SAP - zafakturowane dokumenty VBRK / VBRP, MIRO dla przywozów). VAT i Intrastat obejmują te same faktury w tym samym miesiącu; różnica w podziale kraj x miesiąc x kierunek jest rozbita na przyczyny wyjaśnione, pozycje do sprawdzenia i niewyjaśnione."}
         if res.settings.get("source", "invoice") == "invoice" else
         {"en": "Intrastat source: goods-movement based (deliveries / goods movements), VAT from invoices: the difference per country x month x flow is split into explained causes (incl. timing), items to check and unexplained items.",
          "pl": "Źródło Intrastat: z ruchów towaru (dostawy / ruchy magazynowe), VAT z faktur: różnica w podziale kraj x miesiąc x kierunek jest rozbita na przyczyny wyjaśnione (w tym różnice czasowe), pozycje do sprawdzenia i niewyjaśnione."})[lg],
        {"en": f"Tolerance: {res.settings.get('abs_tol')} EUR or {res.settings.get('pct_tol')} %; exempt company x flow: {res.settings.get('exempt')}",
         "pl": f"Tolerancja: {res.settings.get('abs_tol')} EUR lub {res.settings.get('pct_tol')} %; zwolnione spółka x kierunek: {res.settings.get('exempt')}"}[lg],
        SHEET_NOTE[lg]]})
    wf = engine.waterfall(res)
    wf["step"] = wf["step"].map(lambda s: {"VAT": "VAT", "INTRASTAT": "Intrastat"}.get(s, cat_label(s, lg)))
    cs = localize(engine.causes(res), lg)
    summ = engine.summary(res)
    summ["flow"] = summ["flow"].map(lambda f: FLOW_TEXT[lg].get(f, f))
    groups = localize(res.groups, lg) if len(res.groups) else res.groups
    vat = localize(res.vat[engine.VAT_VIEW + ["class"]], lg)
    intr = localize(res.intrastat[engine.INT_VIEW + ["class"]], lg)
    ov = localize(engine.only_in_vat(res), lg)
    oi = localize(engine.only_in_intrastat(res), lg)
    tm = localize(engine.timing(res), lg) if len(res.groups) else res.groups
    br = localize(res.bridge, lg)
    tc = pd.DataFrame([(c, kd, TAX_CODE_TEXT.get(c, ("", ""))[1 if lg == "pl" else 0]) for c, kd in res.settings.get("tax_codes", {}).items()],
                      columns=["tax_code", "kind", "description"])
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as w:
        for frame, name in ((about, "About"), (kp, "KPIs"), (summ, "Country_month_flow"), (cs, "Causes"), (diagnosis_sheet(diag, lg), "Diagnosis & actions"),
                            (log_sheet(log, lg), "Resolution log"), (wf, "Bridge_VAT_to_Intrastat"),
                            (ov, "Only_in_VAT"), (oi, "Only_in_Intrastat"), (tm, "Timing_differences"), (groups, "Match_groups"),
                            (vat, "VAT_register"), (vid_sheet(res, lg, vies), "VAT_ID_check"),
                            (intr, "Intrastat_report"), (br, "Bridge_rows"), (tc, "Tax_code_map")):
            _sheet(w, frame, name, lg)
    return buf.getvalue()


DESC.setdefault("en", {}).update({
    "vat_id_offline": "Offline check: format + check digit", "vat_id_vies": "Live VIES result", "vat_id_vies_date": "VIES request date",
    "vat_id_consultation": "VIES consultation number", "vat_id_result": "VAT ID check result code", "vat_id_severity": "VAT ID flag",
    "vat_id_explanation": "VAT ID check explanation", "vat_id_root_cause": "VAT ID root cause", "vat_id_fix": "VAT ID fix"})
DESC.setdefault("pl", {}).update({
    "vat_id_offline": "Kontrola offline: format + cyfra kontrolna", "vat_id_vies": "Wynik VIES na żywo", "vat_id_vies_date": "Data zapytania VIES",
    "vat_id_consultation": "Numer potwierdzenia VIES", "vat_id_result": "Kod wyniku kontroli numeru VAT", "vat_id_severity": "Flaga numeru VAT",
    "vat_id_explanation": "Wyjaśnienie kontroli numeru VAT", "vat_id_root_cause": "Przyczyna problemu z numerem VAT", "vat_id_fix": "Poprawka numeru VAT"})
