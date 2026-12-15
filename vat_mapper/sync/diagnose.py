"""Automatic root-cause diagnosis of the VAT <-> Intrastat differences (v3.8.0).

Every item that the reconciliation leaves as *to check* or *unexplained* (a bridge source: a match group, an unlinked
VAT line or an unlinked Intrastat line) gets a data-driven diagnosis:

* diagnosis code + plain-language reason (EN / PL) built from the documents themselves,
* evidence (document numbers and the fields that were compared),
* proposed decision: Correct - no correction needed / VAT correction / Intrastat correction / Master-data fix /
  Needs manual investigation (only when no rule fits - then with a checklist),
* concrete action steps, responsible role, a deadline *hint* (general, not legal advice) and a confidence level.

The engine's categories are not changed (the bridge stays exact); a diagnosis with the decision "Correct" moves the
item to *explained* in the diagnosed view (final_class).
"""

from __future__ import annotations

import re

import pandas as pd

from vat_mapper.sync.texts import CHECK, EXPLAINED, UNEXPLAINED, cat_label

CORRECT, VAT_CORR, INT_CORR, MD_FIX, MANUAL = "CORRECT", "VAT_CORRECTION", "INTRASTAT_CORRECTION", "MASTER_DATA_FIX", "MANUAL"
DECISIONS = [CORRECT, VAT_CORR, INT_CORR, MD_FIX, MANUAL]
DECISION_TEXT = {
    "en": {CORRECT: "Correct – no correction needed", VAT_CORR: "VAT correction", INT_CORR: "Intrastat correction",
           MD_FIX: "Master-data fix", MANUAL: "Needs manual investigation"},
    "pl": {CORRECT: "Poprawne – bez korekty", VAT_CORR: "Korekta VAT", INT_CORR: "Korekta Intrastat",
           MD_FIX: "Poprawa danych podstawowych", MANUAL: "Wymaga ręcznej analizy"},
}
DECISION_COLOUR = {CORRECT: "C6EFCE", VAT_CORR: "FFEB9C", INT_CORR: "FFEB9C", MD_FIX: "FFEB9C", MANUAL: "FFC7CE"}
OWNERS = ["tax", "logistics", "master_data", "ap_ar"]
OWNER_TEXT = {
    "en": {"tax": "Tax (VAT team)", "logistics": "Logistics / Intrastat", "master_data": "Master data / SAP SD-MM", "ap_ar": "Accounting AP / AR"},
    "pl": {"tax": "Dział podatkowy (VAT)", "logistics": "Logistyka / Intrastat", "master_data": "Dane podstawowe / SAP SD-MM",
           "ap_ar": "Księgowość AP / AR"},
}
CONF_TEXT = {"en": {"high": "high", "medium": "medium", "low": "low"}, "pl": {"high": "wysoka", "medium": "średnia", "low": "niska"}}

# general deadline hints per decision - hints only, always check the national rules
DEADLINE = {
    CORRECT: ("Hint: document the explanation in this period's reconciliation file before the period close.",
              "Wskazówka: opisz wyjaśnienie w pliku uzgodnienia tego okresu przed zamknięciem miesiąca."),
    VAT_CORR: ("Hint: correct the VAT return / JPK_V7 of the period the transaction belongs to (correction of that period, not of the current one); check the national rules and deadlines.",
               "Wskazówka: korekta deklaracji / JPK_V7 za okres, którego dotyczy transakcja (korekta tamtego okresu, nie bieżącego); sprawdź krajowe przepisy i terminy."),
    INT_CORR: ("Hint: submit a correcting Intrastat declaration for the reference month as soon as the error is found; check the national Intrastat rules (deadlines, correction thresholds).",
               "Wskazówka: złóż zgłoszenie korygujące Intrastat za miesiąc odniesienia niezwłocznie po wykryciu błędu; sprawdź krajowe zasady Intrastat (terminy, progi korekt)."),
    MD_FIX: ("Hint: fix the master data before the next monthly run so the error does not repeat; declarations already filed are corrected separately (check the national rules).",
             "Wskazówka: popraw dane podstawowe przed kolejnym przebiegiem miesięcznym, żeby błąd się nie powtórzył; złożone deklaracje koryguje się osobno (sprawdź krajowe przepisy)."),
    MANUAL: ("Hint: clear before the next filing; until then carry it forward as an open item.",
             "Wskazówka: wyjaśnij przed kolejnym złożeniem deklaracji; do tego czasu przenoś jako pozycję otwartą."),
}

# diagnosis code -> (label EN, label PL)
DIAG_TEXT = {
    "MV_DOMESTIC_CODE": ("Invoice posted with a domestic / out-of-scope tax code", "Faktura zaksięgowana z krajowym / pozazakresowym kodem VAT"),
    "MV_SERVICE_CODE": ("Invoice posted with a service tax code", "Faktura zaksięgowana z kodem usługowym"),
    "MV_UNMAPPED_CODE": ("Invoice posted with a tax code missing in the map", "Faktura z kodem VAT spoza mapy kodów"),
    "MV_OTHER_KIND": ("Invoice posted with a non-WDT / WNT intra-EU code", "Faktura z kodem innym niż WDT / WNT"),
    "MV_OTHER_COMPANY": ("Invoice posted in another company code", "Faktura zaksięgowana w innej spółce"),
    "MV_NOT_POSTED": ("Billing document not released to accounting", "Faktura nieprzekazana do księgowości"),
    "MV_VENDOR_INVOICE": ("Vendor invoice not posted (arrival)", "Brak zaksięgowanej faktury zakupu (przywóz)"),
    "PAIR_NO_KEY": ("Same transaction on both sides, document key missing", "Ta sama transakcja po obu stronach, brak klucza dokumentu"),
    "PAIR_PERIOD": ("Same transaction, different month", "Ta sama transakcja, inny miesiąc"),
    "MI_PLANT_NOT_RELEVANT": ("Plant not flagged Intrastat-relevant", "Zakład nieoznaczony jako istotny dla Intrastat"),
    "MI_BILLING_TYPE": ("Billing type not Intrastat-relevant (customizing)", "Rodzaj faktury nieistotny dla Intrastat (customizing)"),
    "MI_COMPANY_NO_REPORT": ("No Intrastat report for this company and flow", "Brak raportu Intrastat dla spółki i kierunku"),
    "MI_DELIVERY_NOT_REPORTED": ("Delivery not in the Intrastat report", "Dostawa nieujęta w raporcie Intrastat"),
    "VD_STAT_VALUE": ("Statistical value: freight / insurance (Incoterms)", "Wartość statystyczna: fracht / ubezpieczenie (Incoterms)"),
    "VD_FX_RATE": ("Exchange-rate difference", "Różnica kursowa"),
    "VD_QUANTITY": ("Quantity difference", "Różnica ilości"),
    "VD_PRICE": ("Price difference (pricing condition)", "Różnica ceny (warunek cenowy)"),
    "VD_ITEM_MISSING": ("Billing item missing in Intrastat", "Brak pozycji faktury w Intrastat"),
    "VD_MIXED": ("Several value components", "Kilka składników różnicy wartości"),
    "FD_TAX_CODE": ("Tax code with the wrong flow", "Kod VAT z niewłaściwym kierunkiem"),
    "FD_RETURN_NOT_FLAGGED": ("Return not reported as a return", "Zwrot niewykazany jako zwrot"),
    "FD_INTRASTAT_FLOW": ("Wrong flow on the Intrastat line", "Błędny kierunek na linii Intrastat"),
    "CD_SHIP_TO": ("Ship-to country differs from the VAT ID country", "Kraj dostawy inny niż kraj NIP UE"),
    "PD_POSTING_PERIOD": ("Invoice posted in another period than billed", "Faktura zaksięgowana w innym okresie niż wystawiona"),
    "RP_NATURE_MISSING": ("Repair: nature of transaction missing", "Naprawa: brak rodzaju transakcji"),
    "RP_DOCUMENTED": ("Repair documented", "Naprawa udokumentowana"),
    "MD_CN8_MASS": ("CN8 / net mass missing in the material master", "Brak CN8 / masy netto w kartotece materiału"),
    "OT_NO_VAT_DOC": ("Own-goods transfer without a VAT document", "Przemieszczenie własnych towarów bez dokumentu VAT"),
    "UT_MAP": ("Tax code missing in the tax-code map", "Kod VAT poza mapą kodów"),
    "MANUAL": ("No automatic diagnosis – manual checklist", "Brak automatycznej diagnozy – lista kontrolna"),
}

# manual checklists per engine category (EN, PL)
CHECKLIST = {
    "MISSING_IN_VAT": (["search the billing document / supplier invoice in all company codes and periods (FB03, VF03)", "check the tax code used (BSET-MWSKZ)",
                        "check whether the invoice is blocked for posting (VFX3) or parked (MIR6)", "check the Intrastat line keys (VBELN_VF, EBELN, XBLNR)"],
                       ["wyszukaj fakturę / fakturę zakupu we wszystkich spółkach i okresach (FB03, VF03)", "sprawdź użyty kod VAT (BSET-MWSKZ)",
                        "sprawdź, czy faktura nie jest zablokowana do księgowania (VFX3) lub zaparkowana (MIR6)", "sprawdź klucze linii Intrastat (VBELN_VF, EBELN, XBLNR)"]),
    "MISSING_IN_INTRASTAT": (["check the delivery and goods issue (VL03N)", "check plant / shipping point foreign-trade settings",
                              "check commodity code and net mass of the material (MARC-STAWN, MARA-NTGEW)", "check the Intrastat threshold of the company and flow",
                              "check whether the material is a service-like item (no physical goods)"],
                             ["sprawdź dostawę i wydanie towaru (VL03N)", "sprawdź ustawienia handlu zagranicznego zakładu / punktu wysyłki",
                              "sprawdź kod CN i masę netto materiału (MARC-STAWN, MARA-NTGEW)", "sprawdź próg Intrastat spółki dla kierunku",
                              "sprawdź, czy materiał nie jest pozycją usługową (bez fizycznego towaru)"]),
    "VALUE_DIFF": (["compare quantity and price per item (VBRP vs Intrastat line)", "check freight / insurance conditions and Incoterms",
                    "check exchange rates used for VAT and Intrastat", "check credit / debit memos to the invoice"],
                   ["porównaj ilość i cenę pozycji (VBRP vs linia Intrastat)", "sprawdź warunki frachtu / ubezpieczenia i Incoterms",
                    "sprawdź kursy użyte dla VAT i Intrastat", "sprawdź korekty in minus / in plus do faktury"]),
    "FLOW_DIFF": (["check the billing type and movement type (return? stock transfer?)", "check the tax code against the document type (sales vs purchase)",
                   "check the nature-of-transaction code"],
                  ["sprawdź rodzaj faktury i rodzaj ruchu (zwrot? przesunięcie?)", "sprawdź kod VAT względem rodzaju dokumentu (sprzedaż vs zakup)",
                   "sprawdź kod rodzaju transakcji"]),
}
CHECKLIST_DEFAULT = (["open the documents in the drill-down", "compare country, month, flow and value", "agree the treatment with the tax team"],
                     ["otwórz dokumenty w drill-down", "porównaj kraj, miesiąc, kierunek i wartość", "uzgodnij sposób ujęcia z działem podatkowym"])

DIAG_COLS = ["item_key", "source", "month", "company_code", "country", "flow", "document", "category", "class", "amount", "abs_amount",
             "diagnosis", "confidence", "decision", "owner", "evidence", "reason_en", "reason_pl", "actions_en", "actions_pl",
             "deadline_en", "deadline_pl", "final_class"]


def diag_label(code: str, lang: str = "en") -> str:
    spec = DIAG_TEXT.get(code)
    return spec[1 if lang == "pl" else 0] if spec else code


def decision_label(code: str, lang: str = "en") -> str:
    return DECISION_TEXT["pl" if lang == "pl" else "en"].get(code, code)


def owner_label(code: str, lang: str = "en") -> str:
    return OWNER_TEXT["pl" if lang == "pl" else "en"].get(code, code)


def _n(x: float) -> str:
    return f"{x:,.2f}"


def _steps(items: list[str]) -> str:
    return " ".join(f"{k}) {s}" for k, s in enumerate(items, start=1))


# deadline hint of a diagnosis that differs from the general hint of its decision (used while the decision is the proposed one)
DEADLINE_OVERRIDE = {
    "PD_POSTING_PERIOD": ("Hint: if the VAT belongs to the billing month, correct that month's VAT return; check the national tax-point rules.",
                          "Wskazówka: jeśli VAT należy do miesiąca wystawienia faktury, skoryguj deklarację za ten miesiąc; sprawdź krajowe zasady powstania obowiązku."),
}


def deadline_text(diagnosis: str, decision: str, proposed: str | None = None, lang: str = "en") -> str:
    """Deadline hint in the selected language, resolved at render time from codes (v3.8.1) - follows a changed decision."""
    i = 1 if lang == "pl" else 0
    if diagnosis in DEADLINE_OVERRIDE and (proposed is None or decision == proposed):
        return DEADLINE_OVERRIDE[diagnosis][i]
    spec = DEADLINE.get(decision)
    return spec[i] if spec else ""


def _out(code, decision, owner, conf, reason, actions, evidence="", deadline=None):
    return dict(diagnosis=code, decision=decision, owner=owner, confidence=conf, reason_en=reason[0], reason_pl=reason[1],
                actions_en=_steps(actions[0]), actions_pl=_steps(actions[1]), evidence=evidence,
                deadline_en=(deadline or DEADLINE[decision])[0], deadline_pl=(deadline or DEADLINE[decision])[1])


def _manual(cat: str, evidence: str = "", why: tuple[str, str] | None = None):
    en, pl = CHECKLIST.get(cat, CHECKLIST_DEFAULT)
    reason = why or ("No rule matched the data; work through the checklist and record the cause in the resolution log.",
                     "Żadna reguła nie pasuje do danych; przejdź listę kontrolną i zapisz przyczynę w logu wyjaśnień.")
    return _out("MANUAL", MANUAL, "tax", "low", reason, (en, pl), evidence)


def _d(x) -> str:
    return x.strftime("%Y-%m-%d") if x is not None and pd.notna(x) else "-"


def _s(x) -> str:
    return "" if x is None or (isinstance(x, float) and pd.isna(x)) else str(x)


class _Ctx:
    """Lookups over the full VAT register (all tax codes, all periods) and the Intrastat report."""

    def __init__(self, res):
        self.res = res
        v, i = res.vat, res.intrastat
        self.v, self.i = v, i
        self.by_bill, self.by_ref, self.by_po = {}, {}, {}
        for idx, bd, ref, po in zip(range(len(v)), v["billing_doc"], v["reference"], v["purchase_order"]):
            if bd:
                self.by_bill.setdefault(bd, []).append(idx)
            if ref:
                self.by_ref.setdefault(ref, []).append(idx)
            if po:
                self.by_po.setdefault(po, []).append(idx)
        self.int_plants: dict[str, set] = {}
        for cc, pl in zip(i["company_code"], i.get("plant", pd.Series("", index=i.index))):
            if pl:
                self.int_plants.setdefault(cc, set()).add(pl)
        self.int_btypes: dict[tuple, set] = {}
        for cc, fl, bt in zip(i["company_code"], i["flow"], i["billing_type"]):
            if bt:
                self.int_btypes.setdefault((cc, fl), set()).add(bt)
        self.int_cf = set(zip(i["company_code"], i["flow"]))
        df = res.docflow
        self.flow_docs = set(df["preceding_doc"]) | set(df["subsequent_doc"]) if df is not None and len(df) else set()
        tc = res.settings.get("tax_codes", {})
        self.code_for = {}
        for c, k in tc.items():
            self.code_for.setdefault(k, c)
        self.v_rec = v.to_dict("records")
        self.i_rec = i.to_dict("records")
        self.v_pos = {int(r): n for n, r in enumerate(v["row_id"])}
        self.i_pos = {k2: n for n, k2 in enumerate(i["line_key"])}
        self.v_grp = {g: idx for g, idx in v[v["group_id"] != ""].groupby("group_id").groups.items()}
        self.i_grp = {g: idx for g, idx in i[i["group_id"] != ""].groupby("group_id").groups.items()}
        self.g_pos = {g: k for k, g in zip(res.groups.index, res.groups["group_id"])} if len(res.groups) else {}
        self.tol_abs, self.tol_pct = float(res.settings.get("abs_tol", 5.0)), float(res.settings.get("pct_tol", 0.5))

    def vrow(self, src: str) -> dict:
        return self.v_rec[self.v_pos[int(src[1:])]]

    def irow(self, src: str) -> dict:
        return self.i_rec[self.i_pos[src]]

    def group(self, gid: str):
        return self.v.loc[self.v_grp.get(gid, [])], self.i.loc[self.i_grp.get(gid, [])]

    def tol(self, a: float, b: float) -> float:
        return max(self.tol_abs, self.tol_pct / 100 * max(abs(a), abs(b)))

    def vat_hits(self, keys: list[tuple[str, str]], company: str = "") -> list[dict]:
        """VAT register rows (all tax codes, all periods) found by the keys; same company code first."""
        idx: list = []
        for kind, val in keys:
            if val:
                idx += {"bill": self.by_bill, "ref": self.by_ref, "po": self.by_po}[kind].get(val, [])
        hits = [self.v_rec[k] for k in dict.fromkeys(idx)]
        return sorted(hits, key=lambda h: h["company_code"] != company)


def _vat_doc(h) -> str:
    return f"{h['reference'] or h['fi_document']} (BELNR {h['fi_document'] or '-'}, VBELN {h['billing_doc'] or '-'})"


# ------------------------------------------------------------------------------------------------------------------
# rules
# ------------------------------------------------------------------------------------------------------------------
def _pair(ctx, own_month: str, pm: str, side: str, ev: str):
    m = re.search(r"\((\d{4}-\d{2})-\d{2}", pm)
    other = m.group(1) if m else own_month
    doc = pm.split(" (")[0]
    if other != own_month:
        return _out("PAIR_PERIOD", INT_CORR if side == "int" else VAT_CORR, "tax", "medium",
                    (f"The same transaction is on the other side as {doc} in {other} (same country, flow and value within 1 %), but in a different month than {own_month}; the document key is missing so the engine could not link it.",
                     f"Ta sama transakcja jest po drugiej stronie jako {doc} w {other} (ten sam kraj, kierunek i wartość do 1 %), ale w innym miesiącu niż {own_month}; brak klucza dokumentu, więc silnik jej nie powiązał."),
                    (["confirm it is the same transaction (value, partner, goods)", "decide the correct month (VAT tax point / Intrastat reference month)",
                      "correct the side that is in the wrong month", "add the document key (billing document / PO) so it links next time"],
                     ["potwierdź, że to ta sama transakcja (wartość, kontrahent, towar)", "ustal właściwy miesiąc (obowiązek VAT / miesiąc odniesienia Intrastat)",
                      "skoryguj stronę w niewłaściwym miesiącu", "uzupełnij klucz dokumentu (faktura / zamówienie), żeby powiązanie działało automatycznie"]),
                    ev + f" · suggested pair {pm}")
    return _out("PAIR_NO_KEY", CORRECT, "logistics", "medium",
                (f"The same transaction is on the other side as {doc} (same country, flow, month and value within 1 %). Both VAT and Intrastat report it; only the document key is missing (typically a manual Intrastat line).",
                 f"Ta sama transakcja jest po drugiej stronie jako {doc} (ten sam kraj, kierunek, miesiąc i wartość do 1 %). VAT i Intrastat ją wykazują; brakuje tylko klucza dokumentu (zwykle ręczna linia Intrastat)."),
                (["confirm the pair (value, partner, goods) and mark it as explained", "add the billing document / purchase order / invoice number to the Intrastat line",
                  "avoid manual Intrastat lines without a document reference"],
                 ["potwierdź parę (wartość, kontrahent, towar) i oznacz jako wyjaśnione", "uzupełnij numer faktury / zamówienia na linii Intrastat",
                  "unikaj ręcznych linii Intrastat bez numeru dokumentu"]),
                ev + f" · suggested pair {pm}")


def _missing_in_vat(ctx: _Ctx, r) -> dict:
    flow = r["flow"]
    ev = (f"Intrastat {('dispatch' if flow == 'D' else 'arrival')} {r['partner_country']} · VBELN_VF {r['billing_ref'] or '-'} · EBELN {r['purchase_order'] or '-'}"
          f" · XBLNR {r['reference'] or '-'} · {_n(r['stat_value'])} EUR")
    hits = ctx.vat_hits([("bill", r["billing_ref"]), ("ref", r["billing_ref"]), ("ref", r["reference"]), ("ref", r["delivery"]), ("po", r["purchase_order"])],
                        r["company_code"])
    if hits:
        h = hits[0]
        want_kind = "goods_supply" if flow == "D" else "goods_acquisition"
        want = ctx.code_for.get(want_kind, "")
        what = ("intra-EU supply (WDT)", "WDT") if flow == "D" else ("intra-EU acquisition (WNT)", "WNT")
        evh = ev + f" · VAT register: {_vat_doc(h)} · BUDAT {_d(h['posting_date'])} · MWSKZ {h['tax_code']} · {_n(h['net_value'])} EUR"
        if h["company_code"] != r["company_code"] and h["eligible"]:
            return _out("MV_OTHER_COMPANY", VAT_CORR, "ap_ar", "medium",
                        (f"Invoice {_vat_doc(h)} is posted in company code {h['company_code']}, the Intrastat line belongs to {r['company_code']}.",
                         f"Faktura {_vat_doc(h)} jest zaksięgowana w spółce {h['company_code']}, a linia Intrastat należy do {r['company_code']}."),
                        (["confirm which company made the supply / acquisition", "repost the invoice in the right company code or move the Intrastat line",
                          "correct the VAT returns of both companies for that period if needed"],
                         ["potwierdź, która spółka dokonała dostawy / nabycia", "przeksięguj fakturę do właściwej spółki albo przenieś linię Intrastat",
                          "w razie potrzeby skoryguj deklaracje VAT obu spółek za ten okres"]), evh)
        from vat_mapper.sync.schema import TAX_CODE_TEXT
        ctext = TAX_CODE_TEXT.get(h["tax_code"], ("", ""))
        if h["kind"] == "exclude":
            return _out("MV_DOMESTIC_CODE", VAT_CORR, "tax", "high",
                        (f"Invoice {_vat_doc(h)} is in the VAT register, posted {_d(h['posting_date'])} with tax code {h['tax_code']}"
                         f" ({ctext[0] or 'domestic / out of scope in the tax-code map'}) – it should carry the {what[0]} code {want or '(intra-EU goods code)'}."
                         f" The goods moved to {r['partner_country']} (Intrastat {('dispatch' if flow == 'D' else 'arrival')}), so the VAT return shows it in the wrong box.",
                         f"Faktura {_vat_doc(h)} jest w rejestrze VAT, zaksięgowana {_d(h['posting_date'])} z kodem {h['tax_code']}"
                         f" ({ctext[1] or 'krajowy / poza zakresem w mapie kodów'}) – powinna mieć kod {what[1]} {want or '(kod towarowy UE)'}."
                         f" Towar faktycznie się przemieścił (kraj {r['partner_country']}, Intrastat {('wywóz' if flow == 'D' else 'przywóz')}), więc deklaracja VAT pokazuje go w złej pozycji."),
                        ([f"confirm the transport evidence ({'goods left the country' if flow == 'D' else 'goods arrived'}) and the partner's valid EU VAT ID {h['vat_id'] or ''}".strip(),
                          f"correct the tax code {h['tax_code']} -> {want or 'intra-EU goods code'} (corrective invoice / reposting in SAP)",
                          f"correct the VAT return / JPK_V7 for {h['month']}: move {_n(abs(h['net_value']))} EUR from the domestic to the {what[1]} box",
                          f"check the EC Sales List (VAT-UE) for {h['month']}" if flow == "D" else f"check the input / output VAT on the {what[1]} for {h['month']}",
                          "root cause: check the tax determination (customer / material tax classification, condition records) so it does not repeat"],
                         [f"potwierdź dowody transportu ({'towar opuścił kraj' if flow == 'D' else 'towar przyjechał'}) i ważny NIP UE kontrahenta {h['vat_id'] or ''}".strip(),
                          f"popraw kod VAT {h['tax_code']} -> {want or 'kod towarowy UE'} (faktura korygująca / przeksięgowanie w SAP)",
                          f"skoryguj deklarację / JPK_V7 za {h['month']}: przenieś {_n(abs(h['net_value']))} EUR z pozycji krajowej do {what[1]}",
                          f"sprawdź informację podsumowującą (VAT-UE) za {h['month']}" if flow == "D" else f"sprawdź VAT należny / naliczony od {what[1]} za {h['month']}",
                          "przyczyna: sprawdź ustalanie podatku (klasyfikacja podatkowa klienta / materiału, rekordy warunków), żeby się nie powtórzyło"]), evh)
        if h["kind"] in ("service_supply", "service_acquisition"):
            return _out("MV_SERVICE_CODE", VAT_CORR, "tax", "high",
                        (f"Invoice {_vat_doc(h)} is posted with the service code {h['tax_code']}, but goods moved (Intrastat line) – it should be {what[0]} code {want}.",
                         f"Faktura {_vat_doc(h)} ma kod usługowy {h['tax_code']}, ale towar się przemieścił (linia Intrastat) – powinien być kod {what[1]} {want}."),
                        (["confirm that goods (not a service) were supplied", f"correct the tax code {h['tax_code']} -> {want}",
                          f"correct the VAT return / JPK_V7 and the EC Sales List for {h['month']} (goods instead of services)"],
                         ["potwierdź, że dostarczono towar (a nie usługę)", f"popraw kod VAT {h['tax_code']} -> {want}",
                          f"skoryguj deklarację / JPK_V7 i informację podsumowującą za {h['month']} (towary zamiast usług)"]), evh)
        if h["kind"] == "unknown":
            return _out("UT_MAP", MD_FIX, "tax", "high",
                        (f"Invoice {_vat_doc(h)} uses tax code {h['tax_code'] or '(blank)'}, which is not in the tax-code map, so it was not treated as intra-EU goods.",
                         f"Faktura {_vat_doc(h)} ma kod VAT {h['tax_code'] or '(pusty)'}, którego nie ma w mapie kodów, więc nie została potraktowana jako towar UE."),
                        ([f"map {h['tax_code']} in Settings (tax-code map); if it is an intra-EU goods code the line links automatically",
                          "if the code is wrong on the invoice, correct the invoice and the VAT return"],
                         [f"zmapuj {h['tax_code']} w Ustawieniach (mapa kodów VAT); jeśli to kod towarowy UE, linia powiąże się automatycznie",
                          "jeśli kod na fakturze jest błędny, skoryguj fakturę i deklarację VAT"]), evh)
        return _out("MV_OTHER_KIND", VAT_CORR, "tax", "medium",
                    (f"Invoice {_vat_doc(h)} is posted with tax code {h['tax_code']} ({h['kind']}), not as {what[0]}.",
                     f"Faktura {_vat_doc(h)} ma kod {h['tax_code']} ({h['kind']}), a nie {what[1]}."),
                    (["check whether the transaction type is right (e.g. triangulation vs own supply)", f"if not, correct the tax code to {want} and the VAT return"],
                     ["sprawdź, czy rodzaj transakcji jest właściwy (np. trójstronna vs własna dostawa)", f"jeśli nie, popraw kod na {want} i deklarację VAT"]), evh)
    if r.get("possible_match"):
        return _pair(ctx, r["month"], r["possible_match"], "int", ev)
    if r["billing_ref"]:
        in_flow = r["billing_ref"] in ctx.flow_docs
        return _out("MV_NOT_POSTED", VAT_CORR, "ap_ar", "high" if in_flow else "medium",
                    (f"Billing document {r['billing_ref']} is in the Intrastat report{' and in the document flow (VBFA)' if in_flow else ''}, but there is no accounting document for it in the full VAT register – not released to accounting (posting block) or not posted.",
                     f"Dokument fakturowania {r['billing_ref']} jest w raporcie Intrastat{' i w przepływie dokumentów (VBFA)' if in_flow else ''}, ale w pełnym rejestrze VAT nie ma do niego dokumentu księgowego – nieprzekazany do księgowości (blokada) albo niezaksięgowany."),
                    ([f"check the accounting status of {r['billing_ref']} (VF03 -> accounting; release with VFX3)", "post the invoice with the intra-EU goods tax code",
                      f"include it in the VAT return / JPK_V7 of the period of the tax point ({r['month']} if that is the tax point – correct that period)",
                      "check why the release failed (account determination, posting period, credit block)"],
                     [f"sprawdź status księgowy {r['billing_ref']} (VF03 -> księgowość; zwolnienie VFX3)", "zaksięguj fakturę z kodem WDT / WNT",
                      f"ujmij ją w deklaracji / JPK_V7 za okres powstania obowiązku ({r['month']}, jeśli to ten okres – korekta tego okresu)",
                      "sprawdź, dlaczego zwolnienie się nie udało (ustalanie kont, okres księgowy, blokada kredytowa)"]), ev)
    if flow == "A" and (r["purchase_order"] or r["reference"]):
        return _out("MV_VENDOR_INVOICE", VAT_CORR, "ap_ar", "medium",
                    (f"Arrival for PO {r['purchase_order'] or '-'} / supplier invoice {r['reference'] or '-'} is in Intrastat, but no vendor invoice is posted in the VAT register.",
                     f"Przywóz do zamówienia {r['purchase_order'] or '-'} / faktury dostawcy {r['reference'] or '-'} jest w Intrastat, ale w rejestrze VAT nie ma faktury zakupu."),
                    (["check MIRO / parked invoices (MIR6) for the PO", "post the vendor invoice with the WNT tax code",
                      "include the WNT in the VAT return of the tax-point period (correct that period if needed)"],
                     ["sprawdź MIRO / faktury zaparkowane (MIR6) dla zamówienia", "zaksięguj fakturę zakupu z kodem WNT",
                      "ujmij WNT w deklaracji za okres powstania obowiązku (w razie potrzeby korekta tego okresu)"]), ev)
    return _manual("MISSING_IN_VAT", ev)


def _missing_in_intrastat(ctx: _Ctx, r) -> dict:
    flow, cc = r["flow"], r["company_code"]
    ev = (f"VAT {_vat_doc(r)} · BUDAT {_d(r['posting_date'])} · MWSKZ {r['tax_code']} · FKART {r['billing_type'] or '-'} · plant {r.get('plant') or '-'}"
          f" · {r['partner_country']} · {_n(r['net_value'])} EUR")
    if r.get("possible_match"):
        return _pair(ctx, r["month"], r["possible_match"], "vat", ev)
    plants = ctx.int_plants.get(cc, set())
    if r.get("plant") and plants and r["plant"] not in plants:
        return _out("MI_PLANT_NOT_RELEVANT", MD_FIX, "master_data", "high",
                    (f"Plant {r['plant']} never appears in the Intrastat report (reported plants of {cc}: {', '.join(sorted(plants))}) – the plant / shipping point is not set up as Intrastat-relevant, so its invoices are not selected.",
                     f"Zakład {r['plant']} w ogóle nie występuje w raporcie Intrastat (zakłady {cc} w raporcie: {', '.join(sorted(plants))}) – zakład / punkt wysyłki nie jest ustawiony jako istotny dla Intrastat, więc jego faktury nie są wybierane."),
                    ([f"maintain the foreign-trade / Intrastat settings of plant {r['plant']} and its shipping points", f"re-run the Intrastat selection for {r['month']}",
                      f"submit a correcting / supplementary Intrastat declaration for {r['month']} with the missing {_n(abs(r['net_value']))} EUR",
                      "check the other months since the plant went live"],
                     [f"uzupełnij ustawienia handlu zagranicznego / Intrastat zakładu {r['plant']} i jego punktów wysyłki", f"uruchom ponownie selekcję Intrastat za {r['month']}",
                      f"złóż zgłoszenie korygujące Intrastat za {r['month']} z brakującymi {_n(abs(r['net_value']))} EUR",
                      "sprawdź pozostałe miesiące od uruchomienia zakładu"]), ev)
    btypes = ctx.int_btypes.get((cc, flow), set())
    if r["billing_type"] and btypes and r["billing_type"] not in btypes:
        return _out("MI_BILLING_TYPE", INT_CORR, "master_data", "high",
                    (f"Billing type {r['billing_type']} never appears in the Intrastat report (billing types reported: {', '.join(sorted(btypes))}) – it is not Intrastat-relevant in customizing, so the invoice was not selected.",
                     f"Rodzaj faktury {r['billing_type']} w ogóle nie występuje w raporcie Intrastat (rodzaje w raporcie: {', '.join(sorted(btypes))}) – nie jest istotny dla Intrastat w customizingu, więc faktura nie została wybrana."),
                    ([f"submit a correcting / supplementary Intrastat declaration for {r['month']} with this invoice ({_n(abs(r['net_value']))} EUR)",
                      f"set billing type {r['billing_type']} as Intrastat-relevant in the foreign-trade customizing (SAP SD)",
                      f"list all {r['billing_type']} invoices since the type was created and check them"],
                     [f"złóż zgłoszenie korygujące Intrastat za {r['month']} z tą fakturą ({_n(abs(r['net_value']))} EUR)",
                      f"ustaw rodzaj faktury {r['billing_type']} jako istotny dla Intrastat w customizingu handlu zagranicznego (SAP SD)",
                      f"wylistuj wszystkie faktury {r['billing_type']} od utworzenia rodzaju i je sprawdź"]), ev)
    if (cc, flow) not in ctx.int_cf:
        return _out("MI_COMPANY_NO_REPORT", INT_CORR, "tax", "low",
                    (f"Company {cc} has no {'dispatch' if flow == 'D' else 'arrival'} lines in the Intrastat report at all – either it is below the Intrastat threshold for this flow or the report is not set up for it.",
                     f"Spółka {cc} nie ma w raporcie Intrastat żadnych linii {'wywozu' if flow == 'D' else 'przywozu'} – albo jest poniżej progu dla tego kierunku, albo raport nie jest dla niej ustawiony."),
                    ([f"check the cumulative value of {cc} against the national threshold for this flow",
                      "if below the threshold: mark the company x flow as exempt in Settings (the line becomes explained)",
                      "if above: set up the Intrastat report for the company and file the missing declarations"],
                     [f"sprawdź narastającą wartość {cc} względem krajowego progu dla tego kierunku",
                      "jeśli poniżej progu: oznacz spółkę x kierunek jako zwolnione w Ustawieniach (linia stanie się wyjaśniona)",
                      "jeśli powyżej: ustaw raport Intrastat dla spółki i złóż brakujące zgłoszenia"]), ev)
    if r.get("hint"):
        return _out("MI_DELIVERY_NOT_REPORTED", INT_CORR, "logistics", "medium",
                    (f"The document flow has the delivery ({r['hint']}), but the invoice is not in the Intrastat report – typically an item without commodity code / net mass or an item category not relevant for Intrastat.",
                     f"Przepływ dokumentów zawiera dostawę ({r['hint']}), ale faktury nie ma w raporcie Intrastat – zwykle pozycja bez kodu CN / masy netto albo typ pozycji nieistotny dla Intrastat."),
                    (["check the items of the delivery: CN8 (MARC-STAWN), net mass (MARA-NTGEW), item category", f"complete the data and submit a correcting Intrastat declaration for {r['month']}"],
                     ["sprawdź pozycje dostawy: CN8 (MARC-STAWN), masa netto (MARA-NTGEW), typ pozycji", f"uzupełnij dane i złóż zgłoszenie korygujące Intrastat za {r['month']}"]), ev)
    return _manual("MISSING_IN_INTRASTAT", ev)


def _num(s: pd.Series) -> pd.Series:
    return pd.to_numeric(s, errors="coerce").fillna(0.0) if len(s) else s


def _value_diff(ctx: _Ctx, a: pd.DataFrame, b: pd.DataFrame) -> dict:
    V, I = float(a["net_value"].sum()), float(b["stat_value"].sum())
    diff, tol = I - V, ctx.tol(V, I)
    inv_s = _num(b["invoice_value"]) if "invoice_value" in b else pd.Series(dtype=float)
    inv = float(inv_s.sum()) if len(inv_s) and (inv_s > 0).all() else None
    stat_adj = I - inv if inv is not None else 0.0
    base = inv if inv is not None else I
    rv = float(_num(a["fx_rate"]).replace(0, pd.NA).dropna().iloc[0]) if "fx_rate" in a and (_num(a["fx_rate"]) > 0).any() else 0.0
    ri = float(_num(b["fx_rate"]).replace(0, pd.NA).dropna().iloc[0]) if "fx_rate" in b and (_num(b["fx_rate"]) > 0).any() else 0.0
    fx = base - base * rv / ri if rv and ri and abs(rv - ri) > 1e-9 else 0.0
    rest = diff - stat_adj - fx
    qv = float(_num(a["quantity"]).sum()) if "quantity" in a else 0.0
    qi = float(_num(b["quantity"]).sum()) if "quantity" in b else 0.0
    have_q = qv > 0 and qi > 0
    pv = V / qv if have_q else 0.0
    q_eff = (qi - qv) * pv if have_q else 0.0
    p_eff = rest - q_eff
    docs = ", ".join(sorted({x for x in a["reference"].tolist() + a["fi_document"].tolist() if x})[:3])
    bill = ", ".join(sorted({x for x in b["billing_ref"] if x})) or ", ".join(sorted({x for x in b["delivery"] if x}))
    items = sorted({int(x) for x in b["billing_item"] if str(x).isdigit()})
    gaps = [g for g in range(10, (max(items) if items else 0), 10) if g not in items] if items and all(x % 10 == 0 for x in items) else []
    inco = ", ".join(sorted({x for x in b.get("incoterms", pd.Series(dtype=str)) if x})) or "-"
    cur = ", ".join(sorted({x for x in list(b.get("currency", [])) + list(a.get("currency", [])) if x})) or "EUR"
    ev = (f"VAT {docs} = {_n(V)} EUR · Intrastat {bill} stat. value = {_n(I)} EUR · invoice value (NETWR) = {_n(inv) if inv is not None else '-'}"
          f" · Incoterms {inco} · {cur} rate VAT {rv or '-'} / Intrastat {ri or '-'}" + (f" · qty VAT {qv:g} / Intrastat {qi:g}" if have_q else "")
          + (f" · items {', '.join(str(x).zfill(6) for x in items)}" if items else ""))
    comp = [("stat", stat_adj), ("fx", fx), ("qty", q_eff), ("price", p_eff if have_q else 0.0), ("rest", 0.0 if have_q else rest)]
    if inv is not None and abs(stat_adj) > tol and abs(diff - stat_adj) <= tol:
        up = stat_adj > 0
        return _out("VD_STAT_VALUE", CORRECT, "logistics", "high",
                    (f"Intrastat reports the statistical value {_n(I)} EUR = invoice value {_n(inv)} EUR {'+' if up else '-'} {_n(abs(stat_adj))} EUR "
                     f"{'freight / insurance up to the border' if up else 'costs beyond the border'} (Incoterms {inco}). The VAT base is the invoice value, so the difference is legitimate.",
                     f"Intrastat wykazuje wartość statystyczną {_n(I)} EUR = wartość faktury {_n(inv)} EUR {'+' if up else '-'} {_n(abs(stat_adj))} EUR "
                     f"{'fracht / ubezpieczenie do granicy' if up else 'koszty poza granicą'} (Incoterms {inco}). Podstawą VAT jest wartość faktury, więc różnica jest uzasadniona."),
                    (["keep the freight / insurance calculation (condition or % of value) as evidence", "check that the Incoterms on the invoice match the transport documents",
                      "check the national rule on when the statistical value is required"],
                     ["zachowaj wyliczenie frachtu / ubezpieczenia (warunek lub % wartości) jako dowód", "sprawdź, czy Incoterms na fakturze zgadzają się z dokumentami transportowymi",
                      "sprawdź krajową zasadę, kiedy wymagana jest wartość statystyczna"]), ev)
    if fx and abs(rest) <= tol:
        return _out("VD_FX_RATE", INT_CORR, "tax", "medium",
                    (f"{cur} invoice: VAT converted at {rv} (posting date), Intrastat at {ri} (billing document rate); the rate difference explains {_n(fx)} EUR of the {_n(diff)} EUR.",
                     f"Faktura w {cur}: VAT przeliczony po kursie {rv} (data księgowania), Intrastat po kursie {ri} (kurs z faktury); różnica kursów wyjaśnia {_n(fx)} EUR z {_n(diff)} EUR."),
                    (["check which exchange rate the national rules require for VAT and for Intrastat", "if Intrastat should use the VAT rate: correct the Intrastat value (correcting declaration)",
                      "if the VAT rate is wrong: correct the VAT return instead", "align the rate type used by the Intrastat selection with the VAT posting"],
                     ["sprawdź, jaki kurs wymagają krajowe przepisy dla VAT i dla Intrastat", "jeśli Intrastat powinien mieć kurs VAT: popraw wartość w Intrastat (zgłoszenie korygujące)",
                      "jeśli błędny jest kurs VAT: skoryguj deklarację VAT", "ujednolić typ kursu w selekcji Intrastat z księgowaniem VAT"]), ev)
    if have_q and abs(q_eff) > tol and abs(p_eff) <= tol:
        return _out("VD_QUANTITY", INT_CORR, "logistics", "high",
                    (f"Intrastat quantity {qi:g} vs billed quantity {qv:g} at {_n(pv)} EUR per unit = {_n(q_eff)} EUR; in an invoice-based report the line should carry the billed quantity – the line was changed or partly reported.",
                     f"Ilość w Intrastat {qi:g} vs ilość zafakturowana {qv:g} po {_n(pv)} EUR za sztukę = {_n(q_eff)} EUR; w raporcie z faktur linia powinna mieć ilość z faktury – linię zmieniono albo wykazano częściowo."),
                    ([f"check the billing document {bill} (VBRP-FKIMG) and the Intrastat line", f"correct the Intrastat line to {qv:g} units / {_n(V)} EUR (correcting declaration for the month)",
                      "check who changed the declaration file and why (manual edits)"],
                     [f"sprawdź fakturę {bill} (VBRP-FKIMG) i linię Intrastat", f"popraw linię Intrastat na {qv:g} szt. / {_n(V)} EUR (zgłoszenie korygujące za miesiąc)",
                      "sprawdź, kto i dlaczego zmienił plik deklaracji (ręczne zmiany)"]), ev)
    if have_q and abs(p_eff) > tol and abs(q_eff) <= tol:
        pi = (base * (rv / ri if rv and ri else 1.0)) / qi
        return _out("VD_PRICE", INT_CORR, "logistics", "high",
                    (f"Same quantity ({qi:g}); unit value in Intrastat {_n(pi)} EUR vs invoice {_n(pv)} EUR = {_n(p_eff)} EUR – a pricing condition (discount / surcharge) of the invoice is not in the Intrastat value.",
                     f"Ta sama ilość ({qi:g}); wartość jednostkowa w Intrastat {_n(pi)} EUR vs faktura {_n(pv)} EUR = {_n(p_eff)} EUR – warunek cenowy faktury (rabat / dopłata) nie trafił do wartości Intrastat."),
                    ([f"compare the pricing conditions of {bill} with the value taken by the Intrastat selection", f"correct the Intrastat value to the invoice value {_n(V)} EUR (correcting declaration)",
                      "include the condition type in the Intrastat value determination"],
                     [f"porównaj warunki cenowe {bill} z wartością pobraną przez selekcję Intrastat", f"popraw wartość w Intrastat na wartość faktury {_n(V)} EUR (zgłoszenie korygujące)",
                      "dodaj ten typ warunku do ustalania wartości Intrastat"]), ev)
    if rest < -tol and (gaps or (inv is not None and not have_q)):
        miss = -rest
        gap_txt = ", ".join(str(g).zfill(6) for g in gaps)
        return _out("VD_ITEM_MISSING", MD_FIX, "master_data", "high" if gaps else "medium",
                    ((f"Billing item(s) {gap_txt} of {bill} are not in the Intrastat report; " if gaps else f"The Intrastat lines of {bill} cover {_n(base)} EUR of the invoice {_n(V)} EUR; ")
                     + f"{_n(miss)} EUR is missing. Typical cause: a material without commodity code (MARC-STAWN) or net mass, or an item category not relevant for Intrastat.",
                     (f"Pozycje {gap_txt} faktury {bill} nie są w raporcie Intrastat; " if gaps else f"Linie Intrastat faktury {bill} obejmują {_n(base)} EUR z {_n(V)} EUR; ")
                     + f"brakuje {_n(miss)} EUR. Typowa przyczyna: materiał bez kodu CN (MARC-STAWN) lub masy netto albo typ pozycji nieistotny dla Intrastat."),
                    ([f"open {bill} (VF03) and find the material of item {gap_txt or 'missing'}", "maintain the CN8 and net mass in the material master (MARC-STAWN, MARA-NTGEW)",
                      f"submit a correcting / supplementary Intrastat declaration with the missing {_n(miss)} EUR", "run a check for other materials without CN8"],
                     [f"otwórz {bill} (VF03) i znajdź materiał pozycji {gap_txt or 'brakującej'}", "uzupełnij CN8 i masę netto w kartotece materiału (MARC-STAWN, MARA-NTGEW)",
                      f"złóż zgłoszenie korygujące Intrastat z brakującymi {_n(miss)} EUR", "sprawdź inne materiały bez CN8"]), ev)
    big = max(comp, key=lambda c: abs(c[1]))
    if abs(big[1]) > 0.004:
        names = {"stat": ("freight / insurance", "fracht / ubezpieczenie"), "fx": ("exchange rate", "kurs"), "qty": ("quantity", "ilość"),
                 "price": ("price", "cena"), "rest": ("item / price", "pozycja / cena")}
        parts_en = ", ".join(f"{names[k][0]} {_n(x)}" for k, x in comp if abs(x) > 0.004)
        parts_pl = ", ".join(f"{names[k][1]} {_n(x)}" for k, x in comp if abs(x) > 0.004)
        dec = CORRECT if big[0] == "stat" else INT_CORR
        return _out("VD_MIXED", dec, "logistics", "low",
                    (f"The {_n(diff)} EUR value difference splits into: {parts_en} EUR. The largest driver is {names[big[0]][0]}.",
                     f"Różnica wartości {_n(diff)} EUR rozkłada się na: {parts_pl} EUR. Największy składnik: {names[big[0]][1]}."),
                    ([f"check the largest component first ({names[big[0]][0]})", "compare the invoice items with the Intrastat lines",
                      "correct the Intrastat value for the components that are errors; document the legitimate ones"],
                     [f"zacznij od największego składnika ({names[big[0]][1]})", "porównaj pozycje faktury z liniami Intrastat",
                      "popraw wartość Intrastat dla składników będących błędem; udokumentuj uzasadnione"]), ev)
    return _manual("VALUE_DIFF", ev)


SALES_DOC_TYPES = {"RV", "DR"}
PURCHASE_DOC_TYPES = {"RE", "KR", "KG"}


def _flow_diff(ctx: _Ctx, a: pd.DataFrame, b: pd.DataFrame) -> dict:
    vf = ", ".join(sorted(set(a["flow"])))
    inf = ", ".join(sorted(set(b["flow"])))
    h = a.iloc[0]
    ev = (f"VAT {_vat_doc(h)} · BLART {h['doc_type'] or '-'} · FKART {h['billing_type'] or '-'} · MWSKZ {h['tax_code']} -> flow {vf}"
          f" · Intrastat flow {inf} · BWART {', '.join(sorted({x for x in b['movement_type'] if x})) or '-'} · EXART {', '.join(sorted({x for x in b['transaction_nature'] if x})) or '-'}")
    is_sales = h["doc_type"] in SALES_DOC_TYPES or bool(h["billing_doc"])
    is_purch = h["doc_type"] in PURCHASE_DOC_TYPES or (bool(h["purchase_order"]) and not h["billing_doc"])
    if a["is_credit"].any() or b["is_return"].any():
        return _out("FD_RETURN_NOT_FLAGGED", INT_CORR, "logistics", "medium",
                    ("The VAT side is a credit memo / return, but the Intrastat line is reported in the original flow without a return nature-of-transaction code.",
                     "Po stronie VAT jest korekta / zwrot, a linia Intrastat jest wykazana w pierwotnym kierunku bez kodu rodzaju transakcji dla zwrotu."),
                    (["confirm the physical return of the goods", "report the return in the opposite flow with the return nature-of-transaction code (e.g. 21; check national rules)",
                      "submit a correcting Intrastat declaration for the month"],
                     ["potwierdź fizyczny zwrot towaru", "wykaż zwrot w przeciwnym kierunku z kodem rodzaju transakcji dla zwrotu (np. 21; sprawdź krajowe zasady)",
                      "złóż zgłoszenie korygujące Intrastat za miesiąc"]), ev)
    want = ctx.code_for.get("goods_supply" if inf == "D" else "goods_acquisition", "")
    if (vf == "A" and inf == "D" and is_sales) or (vf == "D" and inf == "A" and is_purch):
        kind_en, kind_pl = ("sales billing document", "faktura sprzedaży") if is_sales else ("vendor invoice", "faktura zakupu")
        return _out("FD_TAX_CODE", VAT_CORR, "tax", "high",
                    (f"{kind_en.capitalize()} {_vat_doc(h)} is posted with tax code {h['tax_code']}, which the tax-code map treats as {'an acquisition (WNT)' if vf == 'A' else 'a supply (WDT)'}; the goods moved as a {'dispatch' if inf == 'D' else 'arrival'} – the code should be {want}.",
                     f"{kind_pl.capitalize()} {_vat_doc(h)} ma kod VAT {h['tax_code']}, który mapa kodów traktuje jako {'WNT' if vf == 'A' else 'WDT'}; towar przemieścił się jako {'wywóz' if inf == 'D' else 'przywóz'} – kod powinien być {want}."),
                    ([f"correct the tax code {h['tax_code']} -> {want} (corrective document / reposting)", f"correct the VAT return / JPK_V7 for {h['month']}: move {_n(abs(h['net_value']))} EUR to the {'WDT' if inf == 'D' else 'WNT'} box",
                      "check the EC Sales List for the month" if inf == "D" else "check input / output VAT on the WNT",
                      "root cause: tax determination for this customer / vendor"],
                     [f"popraw kod VAT {h['tax_code']} -> {want} (dokument korygujący / przeksięgowanie)", f"skoryguj deklarację / JPK_V7 za {h['month']}: przenieś {_n(abs(h['net_value']))} EUR do pozycji {'WDT' if inf == 'D' else 'WNT'}",
                      "sprawdź informację podsumowującą za miesiąc" if inf == "D" else "sprawdź VAT należny / naliczony od WNT",
                      "przyczyna: ustalanie podatku dla tego klienta / dostawcy"]), ev)
    if (inf == "A" and is_sales) or (inf == "D" and is_purch):
        return _out("FD_INTRASTAT_FLOW", INT_CORR, "logistics", "medium",
                    (f"The document is a {'sale' if is_sales else 'purchase'} and the VAT flow is {vf}, but the Intrastat line is reported as {'arrival' if inf == 'A' else 'dispatch'}.",
                     f"Dokument to {'sprzedaż' if is_sales else 'zakup'}, kierunek VAT {vf}, a linia Intrastat jest wykazana jako {'przywóz' if inf == 'A' else 'wywóz'}."),
                    (["check the movement type / billing type that drove the Intrastat flow", "correct the flow on the Intrastat line (correcting declaration)"],
                     ["sprawdź rodzaj ruchu / rodzaj faktury, który ustalił kierunek Intrastat", "popraw kierunek na linii Intrastat (zgłoszenie korygujące)"]), ev)
    return _manual("FLOW_DIFF", ev)


def _country_diff(ctx: _Ctx, a: pd.DataFrame, b: pd.DataFrame) -> dict:
    h = a.iloc[0]
    vc, ic = ", ".join(sorted(set(a["partner_country"]))), ", ".join(sorted(set(b["partner_country"])))
    vid = h["vat_id"] or ""
    ev = f"VAT {_vat_doc(h)} · country {vc} · VAT ID {vid or '-'} · Intrastat country {ic} · {_n(float(a['net_value'].sum()))} EUR"
    if vid[:2].upper().replace("EL", "GR") == h["partner_country"] and ic != vc:
        return _out("CD_SHIP_TO", CORRECT, "logistics", "medium",
                    (f"The customer uses VAT ID {vid} ({vc}), the goods were shipped to {ic}. VAT / EC Sales List follow the VAT ID country, Intrastat the country of destination – consistent if the ship-to is really {ic}.",
                     f"Klient używa NIP UE {vid} ({vc}), towar wysłano do {ic}. VAT / informacja podsumowująca idą za krajem NIP, Intrastat za krajem przeznaczenia – poprawne, jeśli adres dostawy to faktycznie {ic}."),
                    ([f"confirm the ship-to address and the transport documents (CMR) show {ic}", "keep the evidence with the reconciliation",
                      f"check whether supplies into {ic} need anything else (e.g. registration; check the national rules)"],
                     [f"potwierdź adres dostawy i dokumenty transportowe (CMR) z {ic}", "dołącz dowody do uzgodnienia",
                      f"sprawdź, czy dostawy do {ic} nie wymagają czegoś więcej (np. rejestracji; sprawdź krajowe przepisy)"]), ev)
    return _out("CD_SHIP_TO", MD_FIX, "master_data", "low",
                (f"VAT country {vc} (VAT ID {vid or '-'}) and Intrastat country {ic} differ and the VAT ID does not explain it – likely ship-to / sold-to master data.",
                 f"Kraj VAT {vc} (NIP UE {vid or '-'}) i kraj Intrastat {ic} się różnią, a NIP tego nie wyjaśnia – prawdopodobnie dane podstawowe odbiorcy / nabywcy."),
                (["check sold-to / ship-to master data and the VAT ID on the invoice", "correct the master data and the declaration that is wrong"],
                 ["sprawdź dane nabywcy / odbiorcy i NIP UE na fakturze", "popraw dane podstawowe i błędną deklarację"]), ev)


def _period_diff(ctx: _Ctx, a: pd.DataFrame, b: pd.DataFrame) -> dict:
    h = a.iloc[0]
    bd = b["movement_date"].min()
    vm, im = h["month"], (bd.strftime("%Y-%m") if pd.notna(bd) else "")
    ev = (f"VAT {_vat_doc(h)} · BUDAT {_d(h['posting_date'])} (VAT {vm}) · Intrastat billing date {_d(bd)} ({im}) · {_n(float(a['net_value'].sum()))} EUR"
          if pd.notna(bd) else f"VAT {_vat_doc(h)} · BUDAT {_d(h['posting_date'])}")
    return _out("PD_POSTING_PERIOD", VAT_CORR, "tax", "medium",
                (f"Billed on {_d(bd)} (Intrastat {im}) but posted to accounting on {_d(h['posting_date'])} (VAT {vm}). For an intra-EU supply the VAT tax point usually follows the invoice date (in PL at the latest the 15th of the following month – check), so the VAT probably belongs to {im}.",
                 f"Wystawiona {_d(bd)} (Intrastat {im}), a zaksięgowana {_d(h['posting_date'])} (VAT {vm}). Przy WDT obowiązek VAT zwykle wiąże się z datą faktury (w PL najpóźniej 15. dzień następnego miesiąca – sprawdź), więc VAT prawdopodobnie należy do {im}."),
                ([f"confirm the issue date of the invoice and the VAT tax point", f"if the tax point is in {im}: include it in the VAT return / JPK_V7 for {im} (correction of {im}) and keep it out of {vm}",
                  f"if the tax point is in {vm}: document it – the Intrastat month stays {im}", "set the period-end cut-off: release billing documents to accounting on the billing date"],
                 ["potwierdź datę wystawienia faktury i moment powstania obowiązku VAT", f"jeśli obowiązek powstał w {im}: ujmij ją w deklaracji / JPK_V7 za {im} (korekta {im}) i nie ujmuj w {vm}",
                  f"jeśli obowiązek powstał w {vm}: udokumentuj – miesiąc Intrastat zostaje {im}", "ustaw cut-off na koniec miesiąca: przekazuj faktury do księgowości w dniu wystawienia"]), ev,
                deadline=DEADLINE_OVERRIDE["PD_POSTING_PERIOD"])


def _repair(ctx: _Ctx, r) -> dict:
    v = ctx.v
    svc = v[(v["kind"] == "service_supply") & (v["partner_country"] == r["partner_country"]) & v["posting_date"].notna()]
    if pd.notna(r["movement_date"]):
        svc = svc[(svc["posting_date"] - r["movement_date"]).dt.days.abs() <= 60]
    rel = f" · related service invoice {_vat_doc(svc.iloc[0])} {_n(float(svc.iloc[0]['net_value']))} EUR" if len(svc) else ""
    ev = (f"Intrastat {r['billing_type'] or '-'} {r['billing_ref'] or r['delivery'] or '-'} · BWART {r['movement_type']} · EXART {r['transaction_nature'] or '(empty)'}"
          f" · {r['partner_country']} · {_n(r['stat_value'])} EUR" + rel)
    if not r["transaction_nature"]:
        return _out("RP_NATURE_MISSING", INT_CORR, "logistics", "medium",
                    (f"Goods sent for repair on a pro-forma ({r['billing_type'] or '-'} {r['billing_ref'] or ''}, movement type {r['movement_type']}) are in Intrastat without a nature-of-transaction code"
                     + (", the repair service is invoiced separately" if len(svc) else "") + ". Repair treatment in Intrastat differs by Member State.",
                     f"Towar wysłany do naprawy na pro-formie ({r['billing_type'] or '-'} {r['billing_ref'] or ''}, rodzaj ruchu {r['movement_type']}) jest w Intrastat bez kodu rodzaju transakcji"
                     + (", usługa naprawy zafakturowana osobno" if len(svc) else "") + ". Traktowanie napraw w Intrastat różni się między krajami."),
                    (["confirm it is a repair (no change of ownership, goods come back)", "check the national Intrastat rule for goods sent for / returned after repair",
                      "if reportable: add the repair nature-of-transaction code; if not: remove the line (correcting declaration)", "track the return of the repaired goods (arrival)"],
                     ["potwierdź, że to naprawa (bez przeniesienia własności, towar wraca)", "sprawdź krajową zasadę Intrastat dla towarów wysyłanych do / po naprawie",
                      "jeśli podlega: dodaj kod rodzaju transakcji dla naprawy; jeśli nie: usuń linię (zgłoszenie korygujące)", "śledź powrót naprawionego towaru (przywóz)"]), ev)
    return _out("RP_DOCUMENTED", CORRECT, "logistics", "medium",
                (f"Repair movement {r['movement_type']} with nature of transaction {r['transaction_nature']} – consistent with a repair; VAT has at most the repair service.",
                 f"Ruch naprawy {r['movement_type']} z rodzajem transakcji {r['transaction_nature']} – zgodne z naprawą; po stronie VAT co najwyżej usługa naprawy."),
                (["keep the repair order / pro-forma as evidence", "check the national rule for repairs once a year"],
                 ["zachowaj zlecenie naprawy / pro-formę jako dowód", "raz w roku sprawdź krajową zasadę dla napraw"]), ev)


def _master_data(ctx: _Ctx, b: pd.DataFrame) -> dict:
    bad = b[b["dq"] != ""]
    mats = ", ".join(sorted({x for x in bad["material"] if x})) or "-"
    ev = f"Intrastat {', '.join(sorted({x for x in b['billing_ref'] if x})) or '-'} · material {mats} · CN8 '{', '.join(bad['cn8'])}' · net kg {', '.join(f'{x:g}' for x in bad['net_kg'])}"
    return _out("MD_CN8_MASS", MD_FIX, "master_data", "high",
                (f"Invoice and Intrastat agree on value, but material {mats} has no valid CN8 code / net mass, so the declaration line is incomplete.",
                 f"Faktura i Intrastat zgadzają się co do wartości, ale materiał {mats} nie ma poprawnego kodu CN8 / masy netto, więc linia deklaracji jest niepełna."),
                ([f"maintain the commodity code (MARC-STAWN) and net weight (MARA-NTGEW) of {mats}", "correct the CN8 / net mass on the declaration line (correcting declaration)",
                  "add a monthly check for materials without CN8 before the Intrastat run"],
                 [f"uzupełnij kod CN (MARC-STAWN) i masę netto (MARA-NTGEW) materiału {mats}", "popraw CN8 / masę netto na linii deklaracji (zgłoszenie korygujące)",
                  "dodaj comiesięczną kontrolę materiałów bez CN8 przed przebiegiem Intrastat"]), ev)


def _own_transfer(ctx: _Ctx, r) -> dict:
    ev = f"Intrastat {r['billing_type'] or '-'} {r['billing_ref'] or r['delivery'] or '-'} · BWART {r['movement_type']} · {r['partner_country']} · {_n(r['stat_value'])} EUR"
    want = ctx.code_for.get("goods_supply", "")
    return _out("OT_NO_VAT_DOC", VAT_CORR, "tax", "high",
                (f"Own goods moved to {r['partner_country']} (movement type {r['movement_type']}) – a deemed intra-EU supply for VAT, but no internal VAT document refers to it.",
                 f"Własny towar przemieszczony do {r['partner_country']} (rodzaj ruchu {r['movement_type']}) – dla VAT to WDT (przemieszczenie), ale nie ma dokumentu wewnętrznego VAT."),
                ([f"post the internal VAT document (deemed supply, code {want}) referring to {r['billing_ref'] or r['delivery']}", "include it in the VAT return and EC Sales List of the month",
                  f"check the VAT registration in {r['partner_country']} (acquisition there)"],
                 [f"zaksięguj dokument wewnętrzny VAT (WDT z przemieszczenia, kod {want}) z odwołaniem do {r['billing_ref'] or r['delivery']}", "ujmij go w deklaracji i informacji podsumowującej za miesiąc",
                  f"sprawdź rejestrację VAT w {r['partner_country']} (nabycie po tamtej stronie)"]), ev)


def _unknown_code(ctx: _Ctx, r) -> dict:
    ev = f"VAT {_vat_doc(r)} · MWSKZ {r['tax_code'] or '(blank)'} · {_n(r['net_value'])} EUR"
    return _out("UT_MAP", MD_FIX, "tax", "high",
                (f"Tax code {r['tax_code'] or '(blank)'} is not in the tax-code map, so the line cannot be classified.",
                 f"Kodu {r['tax_code'] or '(pusty)'} nie ma w mapie kodów VAT, więc linii nie da się sklasyfikować."),
                ([f"map {r['tax_code']} in Settings (tax-code map)", "re-run the reconciliation"],
                 [f"zmapuj {r['tax_code']} w Ustawieniach (mapa kodów VAT)", "uruchom uzgodnienie ponownie"]), ev)


# ------------------------------------------------------------------------------------------------------------------
# items and the public API
# ------------------------------------------------------------------------------------------------------------------
def item_key(res, src: str, ctx: "_Ctx | None" = None) -> str:
    """Stable business key of an item (survives a re-run and the next month's data) - used by the resolution log."""
    ctx = ctx or _Ctx(res)
    if src.startswith("V"):
        r = ctx.vrow(src)
        return f"VAT|{r['company_code']}|{r['fi_document'] or r['reference'] or 'row' + str(r['row_id'])}|{r['fiscal_year']}|{r['line_item']}"
    if src.startswith("I"):
        r = ctx.irow(src)
        doc = r["billing_ref"] or r["delivery"] or r["material_doc"] or r["purchase_order"] or r["reference"]
        if doc:
            return f"INT|{r['company_code']}|{doc}|{r['billing_item'] or r['delivery_item']}|{r['material']}"
        return f"INT|{r['company_code']}|{r['partner_country']}|{r['month']}|{r['flow']}|{r['stat_value']:.2f}"
    a, _b = ctx.group(src)
    return f"GRP|{'+'.join(sorted(set(a['doc_key'])))}"


def _document(ctx: "_Ctx", src: str, goods: bool) -> str:
    res = ctx.res
    if src.startswith("V"):
        r = ctx.vrow(src)
        return r["reference"] or r["fi_document"]
    if src.startswith("I"):
        r = ctx.irow(src)
        first = r["billing_ref"] if not goods else ""
        return first or r["delivery"] or r["material_doc"] or r["billing_ref"] or r["reference"] or f"Intrastat {src}"
    g = res.groups.loc[ctx.g_pos[src]]
    return f"{g['vat_docs']} → {g['deliveries']}"


def items(res, months=None) -> pd.DataFrame:
    """Items left to check / unexplained in the selected months (one row per bridge source) + zero-amount master-data groups."""
    br = res.bridge[res.bridge["class"].isin([CHECK, UNEXPLAINED])]
    if months:
        br = br[br["month"].isin(months)]
    cols = ["source", "month", "company_code", "country", "flow", "category", "class", "amount", "abs_amount"]
    if len(br):
        out = br.groupby("source").agg(month=("month", lambda s: ", ".join(sorted(set(s)))), company_code=("company_code", "first"),
                                       country=("country", lambda s: ", ".join(sorted(set(s)))), flow=("flow", lambda s: ", ".join(sorted(set(s)))),
                                       category=("category", "first"), cls=("class", "first"), amount=("amount", "sum"),
                                       abs_amount=("amount", lambda s: s.abs().sum())).reset_index().rename(columns={"cls": "class"})
    else:
        out = pd.DataFrame(columns=cols)
    g = res.groups
    if len(g):
        md = g[g["category"] == "MASTER_DATA"]
        extra = []
        for r in md.to_dict("records"):
            ms = [m for m in r["int_months"].split(", ") if m in res.months and (not months or m in months)]
            if not ms or r["group_id"] in set(out["source"]):
                continue
            extra.append(dict(source=r["group_id"], month=", ".join(ms), company_code=res.vat.loc[res.vat["group_id"] == r["group_id"], "company_code"].iloc[0],
                              country=r["int_countries"], flow=", ".join(sorted(set(res.intrastat.loc[res.intrastat["group_id"] == r["group_id"], "flow"])))
                              , category="MASTER_DATA", **{"class": CHECK}, amount=0.0, abs_amount=0.0))
        if extra:
            out = pd.concat([out, pd.DataFrame(extra)], ignore_index=True)
    out["amount"] = out["amount"].astype(float).round(2)
    out["abs_amount"] = out["abs_amount"].astype(float).round(2)
    return out[cols].reset_index(drop=True)


def _diagnose_one(ctx: _Ctx, src: str, cat: str) -> dict:
    if src.startswith("V"):
        r = ctx.vrow(src)
        if cat == "MISSING_IN_INTRASTAT":
            return _missing_in_intrastat(ctx, r)
        if cat == "UNKNOWN_TAX_CODE":
            return _unknown_code(ctx, r)
        return _manual(cat, f"VAT {_vat_doc(r)}")
    if src.startswith("I"):
        r = ctx.irow(src)
        if cat == "MISSING_IN_VAT":
            return _missing_in_vat(ctx, r)
        if cat == "REPAIR":
            return _repair(ctx, r)
        if cat == "OWN_TRANSFER":
            return _own_transfer(ctx, r)
        return _manual(cat, f"Intrastat {r['billing_ref'] or r['delivery']}")
    a, b = ctx.group(src)
    if cat == "VALUE_DIFF":
        return _value_diff(ctx, a, b)
    if cat == "FLOW_DIFF":
        return _flow_diff(ctx, a, b)
    if cat == "COUNTRY_DIFF":
        return _country_diff(ctx, a, b)
    if cat == "PERIOD_DIFF":
        return _period_diff(ctx, a, b)
    if cat == "MASTER_DATA":
        return _master_data(ctx, b)
    return _manual(cat, f"group {src}")


def diagnose(res, months=None) -> pd.DataFrame:
    """One row per open item (to check / unexplained) with diagnosis, decision, actions, owner, deadline hint and confidence."""
    it = items(res, months)
    if it.empty:
        return pd.DataFrame(columns=DIAG_COLS)
    ctx = _Ctx(res)
    goods = res.settings.get("source") == "goods"
    rows = []
    for r in it.to_dict("records"):
        d = _diagnose_one(ctx, r["source"], r["category"])
        r.update(d)
        r["item_key"] = item_key(res, r["source"], ctx)
        r["document"] = _document(ctx, r["source"], goods)
        r["final_class"] = EXPLAINED if d["decision"] == CORRECT else r["class"]
        rows.append(r)
    out = pd.DataFrame(rows)
    order = {UNEXPLAINED: 0, CHECK: 1}
    out = out.assign(_o=out["class"].map(order)).sort_values(["_o", "month", "abs_amount"], ascending=[True, True, False]).drop(columns="_o")
    return out[DIAG_COLS].reset_index(drop=True)


# evidence lines are SAP field names, document numbers and amounts with a few connecting words - those words in Polish
_EVIDENCE_PL = [
    ("Intrastat arrival", "Intrastat przywóz"), ("Intrastat dispatch", "Intrastat wywóz"), ("suggested pair", "proponowana para"),
    ("Intrastat line", "linia Intrastat"), ("stat. value", "wart. stat."), ("invoice value", "wartość faktury"),
    (" rate VAT ", " kurs VAT "), ("qty VAT", "ilość VAT"), ("· items ", "· pozycje "), ("VAT register:", "rejestr VAT:"),
    ("Intrastat country", "kraj Intrastat"), ("· country ", "· kraj "), ("VAT ID", "NIP UE"),
    ("related service invoice", "powiązana faktura za usługę"), ("Intrastat billing date", "data faktury w Intrastat"),
    ("· material ", "· materiał "), ("net kg", "masa netto kg"), ("· plant ", "· zakład "), ("(empty)", "(puste)"),
    ("(blank)", "(puste)"), ("Intrastat flow", "kierunek Intrastat"), ("-> flow", "-> kierunek"),
]


def evidence_text(text: str, lang: str = "en") -> str:
    """Evidence line in the selected language (codes and numbers stay as they are)."""
    if lang != "pl" or not isinstance(text, str):
        return text
    for en, pl in _EVIDENCE_PL:
        text = text.replace(en, pl)
    return text


def localize(diag: pd.DataFrame, lang: str = "en") -> pd.DataFrame:
    """Readable view in one language: category, diagnosis, decision, owner and confidence as text."""
    lg = "pl" if lang == "pl" else "en"
    f = diag.copy()
    f["category_text"] = f["category"].map(lambda c: cat_label(c, lg))
    f["diagnosis_text"] = f["diagnosis"].map(lambda c: diag_label(c, lg))
    f["decision_text"] = f["decision"].map(lambda c: decision_label(c, lg))
    f["owner_text"] = f["owner"].map(lambda c: owner_label(c, lg))
    f["confidence_text"] = f["confidence"].map(lambda c: CONF_TEXT[lg].get(c, c))
    f["reason"] = f[f"reason_{lg}"]
    f["actions"] = f[f"actions_{lg}"]
    f["deadline"] = f[f"deadline_{lg}"]
    f["evidence"] = f["evidence"].map(lambda e: evidence_text(e, lg))
    return f


def summary(diag: pd.DataFrame) -> dict:
    """Unexplained / to check split into diagnosed with action vs no diagnosis, and the decisions."""
    if diag is None or diag.empty:
        z = dict(unexplained_abs=0.0, unexplained_diagnosed=0.0, unexplained_no_diagnosis=0.0, check_abs=0.0, check_diagnosed=0.0,
                 check_no_diagnosis=0.0, correct_abs=0.0, items=0, diagnosed_items=0, by_decision={})
        return z
    u, c = diag[diag["class"] == UNEXPLAINED], diag[diag["class"] == CHECK]
    dg = diag["diagnosis"] != "MANUAL"
    return dict(unexplained_abs=round(float(u["abs_amount"].sum()), 2), unexplained_diagnosed=round(float(u.loc[dg[u.index], "abs_amount"].sum()), 2),
                unexplained_no_diagnosis=round(float(u.loc[~dg[u.index], "abs_amount"].sum()), 2),
                check_abs=round(float(c["abs_amount"].sum()), 2), check_diagnosed=round(float(c.loc[dg[c.index], "abs_amount"].sum()), 2),
                check_no_diagnosis=round(float(c.loc[~dg[c.index], "abs_amount"].sum()), 2),
                correct_abs=round(float(diag.loc[diag["decision"] == CORRECT, "abs_amount"].sum()), 2),
                items=len(diag), diagnosed_items=int(dg.sum()),
                by_decision={k: round(float(v), 2) for k, v in diag.groupby("decision")["abs_amount"].sum().items()})


def waterfall(res, diag: pd.DataFrame, months=None) -> pd.DataFrame:
    """Diagnosed bridge: VAT -> explained categories -> one step per diagnosis -> Intrastat. Reconciles like engine.waterfall."""
    from vat_mapper.sync import engine

    vals = engine._filter(res.values, months)
    start, end = float(vals["vat_value"].sum()), float(vals["int_value"].sum())
    c = engine.causes(res, months)
    rows = [("VAT", "total", "", round(start, 2))]
    rows += [(r["category"], "step", EXPLAINED, r["amount"]) for r in c.to_dict("records") if r["class"] == EXPLAINED and abs(r["amount"]) > 0.004]
    if diag is not None and len(diag):
        d = diag.groupby("diagnosis").agg(amount=("amount", "sum"), decision=("decision", "first")).reset_index()
        d = d.reindex(d["amount"].abs().sort_values(ascending=False).index)
        rows += [(r["diagnosis"], "diagnosis", r["decision"], round(float(r["amount"]), 2)) for r in d.to_dict("records") if abs(r["amount"]) > 0.004]
    rows.append(("INTRASTAT", "total", "", round(end, 2)))
    return pd.DataFrame(rows, columns=["step", "kind", "decision", "amount"])
