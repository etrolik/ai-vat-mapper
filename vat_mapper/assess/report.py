"""Assessment report: Excel workbook, one-page HTML and Markdown summary (EN / PL, v3.9.0)."""

from __future__ import annotations

import html
import io
import math

import pandas as pd

from vat_mapper import __version__
from vat_mapper.assess import engine as E
from vat_mapper.assess.texts import (CAT_TEXT, DIM_TEXT, DISCLAIMER, FIELD_TEXT, OWNER_TEXT, PHASE_NOTE, PHASE_TEXT, SIDE_TEXT, L,
                                     checklist_frame, days, eur, finding_text, gaps_frame, months_text, render_gap, rule_label, ui)

SHEETS = {"summary": ("Summary", "Podsumowanie"), "comparison": ("Comparison", "Porównanie"), "coverage": ("Coverage", "Pokrycie"),
          "fields": ("Field completeness", "Kompletność pól"), "nature": ("Nature of transaction", "Rodzaj transakcji"), "gaps": ("Gap list", "Lista luk"),
          "effort": ("Effort", "Pracochłonność"), "plan": ("Plan", "Plan"), "auth": ("Authorization checklist", "Lista uprawnień"),
          "docs": ("Affected documents", "Dokumenty"), "assumptions": ("Assumptions & disclaimer", "Założenia i zastrzeżenia")}
CAT_COLOUR = {"CUST": "FCE4D6", "AUTH": "EDE7F6", "MD": "DDEBF7", "FLD": "FFF2CC", "TX": "E2EFDA"}
FINDING_COLOUR = {"ok": "C6EFCE", "partial": "FFEB9C", "zero_vs_ref": "FFC7CE", "zero_new": "FFC7CE", "zero_both": "F2F2F2", "ref_only": "F2F2F2"}

KPI_TEXT = {
    "en": {"lines": "Intrastat-relevant lines", "reached": "Lines with an Intrastat line", "value": "Relevant value (EUR)", "reached_value": "Value in Intrastat (EUR)",
           "line_cov": "Line coverage %", "value_cov": "Value coverage %", "complete_pct": "Complete Intrastat lines %", "otc_cov": "OTC value coverage %",
           "stp_cov": "STP value coverage %", "home": "Country"},
    "pl": {"lines": "Linie istotne dla Intrastat", "reached": "Linie z linią Intrastat", "value": "Wartość istotna (EUR)", "reached_value": "Wartość w Intrastat (EUR)",
           "line_cov": "Pokrycie linii %", "value_cov": "Pokrycie wartości %", "complete_pct": "Kompletne linie Intrastat %", "otc_cov": "Pokrycie wartości OTC %",
           "stp_cov": "Pokrycie wartości STP %", "home": "Kraj"},
}


def comparison_frame(a: E.Assessment, lang: str) -> pd.DataFrame:
    lg = L(lang)
    k = a.kpis.set_index("company_code")
    rows = []
    for key, label in KPI_TEXT[lg].items():
        rows.append({ui("col_check", lg): label, f"{a.ref} ({ui('lbl_ref', lg)})": k.loc[a.ref, key] if a.ref in k.index else "",
                     f"{a.prob} ({ui('lbl_prob', lg)})": k.loc[a.prob, key] if a.prob in k.index else ""})
    return pd.DataFrame(rows)


def coverage_frame(a: E.Assessment, dim: str, lang: str) -> pd.DataFrame:
    lg = L(lang)
    c = a.coverage[dim]
    return pd.DataFrame({
        ui("col_side", lg): c["side"].map(lambda s: SIDE_TEXT[lg].get(s, s)), DIM_TEXT[lg][dim]: c["value"].replace("", "-"),
        f"{a.ref} {ui('col_lines', lg)}": c["ref_lines"], f"{a.ref} {ui('col_reached', lg)}": c["ref_reached"], f"{a.ref} {ui('col_cov', lg)}": c["ref_cov"],
        f"{a.prob} {ui('col_lines', lg)}": c["prob_lines"], f"{a.prob} {ui('col_reached', lg)}": c["prob_reached"], f"{a.prob} {ui('col_cov', lg)}": c["prob_cov"],
        f"{a.prob} {ui('col_value_eur', lg)}": c["prob_value"], ui("col_finding", lg): c["finding"].map(lambda f: finding_text(f, lg))})


def fields_frame(a: E.Assessment, lang: str) -> pd.DataFrame:
    lg = L(lang)
    f = a.fields
    out = pd.DataFrame({ui("col_check", lg): f["check"].map(lambda c: FIELD_TEXT[lg][c])})
    for cc in (a.ref, a.prob):
        out[f"{cc} %"] = f[f"{cc}_pct"].map(lambda v: "n/a" if v is None or (isinstance(v, float) and math.isnan(v)) else days(v, lg))
        out[f"{cc} (ok / n)"] = f[f"{cc}_ok"].astype(str) + " / " + f[f"{cc}_n"].astype(str)
    return out


def nature_frame(a: E.Assessment, lang: str) -> pd.DataFrame:
    lg = L(lang)
    n = a.nature
    return pd.DataFrame({ui("col_side", lg): n["side"].map(lambda s: SIDE_TEXT[lg].get(s, s)), ui("col_doc_type", lg): n["doc_type"],
                         ui("col_item_cat", lg): n["item_category"].replace("", "-"), ui("col_ref_nature", lg, ref=a.ref): n["ref_nature"].replace("", "-"),
                         ui("col_prob_nature", lg, prob=a.prob): n["prob_nature"].replace("", "-"), ui("col_doc_nature", lg): n["doc_nature"].replace("", "-"),
                         ui("col_status", lg): n["status"].map(lambda s: ui("nat_" + s, lg))})


def effort_frame(gaps: list[dict], effort: pd.DataFrame, lang: str, ref: str, prob: str) -> pd.DataFrame:
    lg = L(lang)
    titles = {g["id"]: render_gap(g, lg, ref, prob)["title"] for g in gaps}
    return pd.DataFrame({ui("col_id", lg): effort["id"], ui("col_title", lg): effort["id"].map(titles),
                         ui("col_category", lg): effort["category"].map(lambda c: CAT_TEXT[lg][c]),
                         ui("col_phase", lg): effort["phase"].map(lambda p: PHASE_TEXT[lg][p]), ui("col_objects", lg): effort["objects"],
                         ui("col_base", lg): effort["base"], ui("col_factor", lg): effort["factor"], ui("col_effort_days", lg): effort["days"]})


def by_category(gaps: list[dict], effort: pd.DataFrame, lang: str) -> pd.DataFrame:
    lg = L(lang)
    rows = []
    for c in E.CATEGORIES:
        ids = [g["id"] for g in gaps if g["category"] == c]
        rows.append({ui("col_category", lg): CAT_TEXT[lg][c], "n": len(ids),
                     ui("col_effort_days", lg): float(effort.loc[effort["id"].isin(ids), "days"].sum())})
    return pd.DataFrame(rows)


def plan_frame(plan: pd.DataFrame, lang: str) -> pd.DataFrame:
    lg = L(lang)
    return pd.DataFrame({ui("col_phase", lg): plan["phase"].map(lambda p: PHASE_TEXT[lg][p]), ui("col_start", lg): plan["start"].astype(str),
                         ui("col_end", lg): plan["end"].astype(str), ui("col_effort_days", lg): plan["effort_days"],
                         ui("col_duration", lg): plan["duration_days"], ui("col_note", lg): plan["phase"].map(lambda p: PHASE_NOTE[lg][p])})


def totals(plan: pd.DataFrame) -> dict:
    total = float(plan["effort_days"].sum())
    weeks = 0
    if len(plan):
        n_days = int(pd.bdate_range(plan["start"].min(), plan["end"].max()).size)
        weeks = math.ceil(n_days / 5)
    return dict(total=total, weeks=weeks, fixes=float(plan.loc[plan["phase"].str.startswith("FIX"), "effort_days"].sum()),
                testing=float(plan.loc[plan["phase"].isin(["SIT", "UAT"]), "effort_days"].sum()),
                golive_end=str(plan.loc[plan["phase"] == "GOLIVE", "end"].iloc[0]) if (plan["phase"] == "GOLIVE").any() else "")


def recommendation(a: E.Assessment, gaps: list[dict], effort: pd.DataFrame, plan: pd.DataFrame, lang: str) -> list[str]:
    lg = L(lang)
    k = a.kpis.set_index("company_code")
    cov_p = k.loc[a.prob, "value_cov"] if a.prob in k.index else 0
    cov_r = k.loc[a.ref, "value_cov"] if a.ref in k.index else 0
    comp = k.loc[a.prob, "complete_pct"] if a.prob in k.index else 0
    missing = float(k.loc[a.prob, "value"] - k.loc[a.prob, "reached_value"]) if a.prob in k.index else 0.0
    cust = [g for g in gaps if g["category"] == "CUST" and g["rule"] != "CUST_NATURE"]
    cust_value = sum(g["value"] for g in cust)
    counts = ", ".join(f"{CAT_TEXT[lg][c]} {sum(1 for g in gaps if g['category'] == c)}" for c in E.CATEGORIES)
    tt = totals(plan)
    titles = "; ".join(render_gap(g, lg, a.ref, a.prob)["title"] for g in gaps if g["category"] == "CUST") or "-"
    md = "; ".join(render_gap(g, lg, a.ref, a.prob)["title"] for g in gaps if g["category"] in ("MD", "FLD")) or "-"
    months = months_text(a.months)
    if lg == "pl":
        return [
            f"{a.prob}: do Intrastat trafia {days(cov_p, lg)}% wartości istotnej dla Intrastat (spółka referencyjna {a.ref}: {days(cov_r, lg)}%); kompletnych linii Intrastat: {days(comp, lg)}%.",
            f"Luki: {len(gaps)} ({counts}).",
            f"Główne przyczyny źródłowe - customizing (wniosek z danych, do potwierdzenia w SPRO): {titles}. Wyjaśniają {eur(cust_value, lg)} z {eur(missing, lg)} brakującej wartości.",
            f"Dane podstawowe i pola istotne: {md}.",
            f"Rekomendacja: poprawki customizingu i danych podstawowych równolegle, poprawa otwartych dokumentów i mapowania pól, potem SIT i UAT; pierwsza zgodna z przepisami deklaracja ok. {tt['golive_end']}; korekty za okres {months} zgodnie z krajowymi zasadami.",
            f"Pracochłonność: łącznie {days(tt['total'], lg)} osobodni (poprawki {days(tt['fixes'], lg)}, testy {days(tt['testing'], lg)}); czas trwania ok. {tt['weeks']} tyg.",
        ]
    return [
        f"{a.prob}: {days(cov_p)}% of the Intrastat-relevant value reaches Intrastat (reference company code {a.ref}: {days(cov_r)}%); {days(comp)}% of the Intrastat lines are complete.",
        f"Gaps: {len(gaps)} ({counts}).",
        f"Main root causes - customizing (inferred from data, to confirm in SPRO): {titles}. They explain {eur(cust_value)} of {eur(missing)} missing value.",
        f"Master data and relevant fields: {md}.",
        f"Recommendation: fix customizing and master data in parallel, correct open documents and the field mapping, then SIT and UAT; first legally compliant declaration around {tt['golive_end']}; submit corrections for {months} per the national rules.",
        f"Effort: {days(tt['total'])} person-days in total (fixes {days(tt['fixes'])}, testing {days(tt['testing'])}); duration about {tt['weeks']} weeks.",
    ]


def assumptions_frame(base: dict, volume, plan_params: dict, lang: str) -> pd.DataFrame:
    lg = L(lang)
    rows = [(ui("base_edit", lg) + ": " + rule_label(r, lg), base.get(r, E.RULES[r][1])) for r in E.RULES]
    rows += [(ui("vol_edit", lg) + f" - {ui('col_up_to', lg)} {('∞' if math.isinf(float(u)) else int(u))}", f) for u, f in (volume or E.DEFAULT_VOLUME)]
    labels = {"assess_days": "assess_days", "sit_pct": "sit_pct", "sit_min": "sit_min", "uat_pct": "uat_pct", "uat_min": "uat_min",
              "golive_days": "golive_days", "correction_days_per_month": "corr_days", "fte": "fte"}
    p = {**E.DEFAULT_PLAN, **(plan_params or {})}
    rows += [(ui(labels[k], lg), p[k]) for k in labels]
    out = pd.DataFrame(rows, columns=[ui("col_check", lg), ui("col_value", lg)])
    out[ui("col_value", lg)] = out[ui("col_value", lg)].astype(str)
    disc = pd.DataFrame({ui("col_check", lg): ["" for _ in DISCLAIMER[lg]], ui("col_value", lg): DISCLAIMER[lg]})
    return pd.concat([out, pd.DataFrame({ui("col_check", lg): [""], ui("col_value", lg): [""]}), disc], ignore_index=True)


def docs_frame(gaps: list[dict], lang: str, ref: str, prob: str) -> pd.DataFrame:
    lg = L(lang)
    rows = []
    for g in gaps:
        title = render_gap(g, lg, ref, prob)["title"]
        for d in g["docs"]:
            rows.append({ui("col_id", lg): g["id"], ui("col_title", lg): title, ui("documents", lg): d})
    return pd.DataFrame(rows, columns=[ui("col_id", lg), ui("col_title", lg), ui("documents", lg)])


def write_assessment_report(a: E.Assessment, gaps: list[dict], effort: pd.DataFrame, plan: pd.DataFrame, lang: str = "en",
                            base: dict | None = None, volume=None, plan_params: dict | None = None) -> bytes:
    from openpyxl.styles import Alignment, Font, PatternFill
    lg = L(lang)
    i = 1 if lg == "pl" else 0
    sn = {k: v[i] for k, v in SHEETS.items()}
    buf = io.BytesIO()
    rec = recommendation(a, gaps, effort, plan, lg)
    tt = totals(plan)
    summary = [(ui("summary_title", lg), ""), (ui("ref", lg), a.ref), (ui("prob", lg), a.prob), (ui("period", lg), months_text(a.months)),
               (ui("total_effort", lg), f"{days(tt['total'], lg)} {ui('days_unit', lg)}"), (ui("duration", lg), ui("weeks", lg, n=tt["weeks"])), ("", "")]
    summary += [(ui("rec_head", lg) if n == 0 else "", r) for n, r in enumerate(rec)]
    summary += [("", ""), ("Demo", DISCLAIMER[lg][0]), ("", DISCLAIMER[lg][1]), ("", f"AI VAT mapper v{__version__}")]
    gf = gaps_frame(gaps, effort, lg, a.ref, a.prob, with_text=True)
    cov = pd.concat([coverage_frame(a, d, lg).rename(columns={DIM_TEXT[lg][d]: ui("col_value", lg)}).assign(**{ui("dim", lg): DIM_TEXT[lg][d]})
                     for d in E.DIMENSIONS], ignore_index=True)
    cov = cov[[ui("dim", lg)] + [c for c in cov.columns if c != ui("dim", lg)]]
    eff = effort_frame(gaps, effort, lg, a.ref, a.prob)
    cat = by_category(gaps, effort, lg)
    with pd.ExcelWriter(buf, engine="openpyxl") as xw:
        pd.DataFrame(summary, columns=["", " "]).to_excel(xw, sheet_name=sn["summary"], index=False, header=False)
        comparison_frame(a, lg).to_excel(xw, sheet_name=sn["comparison"], index=False)
        cov.to_excel(xw, sheet_name=sn["coverage"], index=False)
        fields_frame(a, lg).to_excel(xw, sheet_name=sn["fields"], index=False)
        nature_frame(a, lg).to_excel(xw, sheet_name=sn["nature"], index=False)
        gf.to_excel(xw, sheet_name=sn["gaps"], index=False)
        eff.to_excel(xw, sheet_name=sn["effort"], index=False)
        cat.to_excel(xw, sheet_name=sn["effort"], index=False, startrow=len(eff) + 3)
        plan_frame(plan, lg).to_excel(xw, sheet_name=sn["plan"], index=False)
        checklist_frame(lg, a.ref, a.prob).to_excel(xw, sheet_name=sn["auth"], index=False)
        docs_frame(gaps, lg, a.ref, a.prob).to_excel(xw, sheet_name=sn["docs"], index=False)
        assumptions_frame(base or {}, volume, plan_params or {}, lg).to_excel(xw, sheet_name=sn["assumptions"], index=False)
        wb = xw.book
        head = PatternFill("solid", fgColor="1F4E78")
        for ws in wb.worksheets:
            for col in ws.columns:
                width = max((len(str(c.value)) for c in col if c.value is not None), default=8)
                ws.column_dimensions[col[0].column_letter].width = min(max(10, width + 2), 70)
                for c in col:
                    c.alignment = Alignment(wrap_text=True, vertical="top")
            if ws.title != sn["summary"]:
                for c in ws[1]:
                    c.font = Font(bold=True, color="FFFFFF")
                    c.fill = head
            ws.freeze_panes = "A2" if ws.title != sn["summary"] else None
        ws = wb[sn["summary"]]
        ws["A1"].font = Font(bold=True, size=14)
        ws = wb[sn["gaps"]]
        inv = {CAT_TEXT[lg][c]: c for c in CAT_TEXT[lg]}
        for row in ws.iter_rows(min_row=2):
            code = inv.get(row[1].value)
            if code:
                for c in row:
                    c.fill = PatternFill("solid", fgColor=CAT_COLOUR[code])
        ws = wb[sn["coverage"]]
        finv = {finding_text(f, lg): f for f in FINDING_COLOUR}
        last = ws.max_column
        for row in ws.iter_rows(min_row=2):
            f = finv.get(row[last - 1].value)
            if f:
                row[last - 1].fill = PatternFill("solid", fgColor=FINDING_COLOUR[f])
    return buf.getvalue()


def summary_markdown(a: E.Assessment, gaps: list[dict], effort: pd.DataFrame, plan: pd.DataFrame, lang: str = "en") -> str:
    lg = L(lang)
    rec = recommendation(a, gaps, effort, plan, lg)
    out = [f"# {ui('summary_title', lg)}: {a.prob} vs {a.ref}", "", f"*{DISCLAIMER[lg][0]}*", "", f"## {ui('rec_head', lg)}", ""]
    out += [f"- {r}" for r in rec]
    cat = by_category(gaps, effort, lg)
    out += ["", f"## {ui('by_cat', lg)}", "", "| " + " | ".join(cat.columns) + " |", "|" + "---|" * len(cat.columns)]
    out += ["| " + " | ".join(str(v) for v in r) + " |" for r in cat.itertuples(index=False)]
    out += ["", f"## {ui('gaps_head', lg, prob=a.prob)}", ""]
    eff = dict(zip(effort["id"], effort["days"]))
    for g in gaps:
        r = render_gap(g, lg, a.ref, a.prob)
        tag = f" ({ui('inferred_flag', lg)})" if g["inferred"] else ""
        out.append(f"- **{g['id']} {r['title']}** - {CAT_TEXT[lg][g['category']]}, {SIDE_TEXT[lg].get(g['side'], g['side'])}, {days(eff.get(g['id'], 0), lg)} {ui('days_unit', lg)}{tag}. {r['recommendation']}")
    pf = plan_frame(plan, lg)
    out += ["", f"## {ui('timeline', lg)}", "", "| " + " | ".join(pf.columns[:5]) + " |", "|" + "---|" * 5]
    out += ["| " + " | ".join(str(v) for v in r[:5]) + " |" for r in pf.itertuples(index=False)]
    out += ["", "---"] + [f"*{d}*" for d in DISCLAIMER[lg][1:]]
    return "\n".join(out) + "\n"


def summary_html(a: E.Assessment, gaps: list[dict], effort: pd.DataFrame, plan: pd.DataFrame, lang: str = "en") -> str:
    lg = L(lang)
    esc = html.escape
    rec = recommendation(a, gaps, effort, plan, lg)
    cat = by_category(gaps, effort, lg)
    pf = plan_frame(plan, lg)
    eff = dict(zip(effort["id"], effort["days"]))

    def table(df, cols=None):
        cols = list(df.columns) if cols is None else cols
        h = "".join(f"<th>{esc(str(c))}</th>" for c in cols)
        b = "".join("<tr>" + "".join(f"<td>{esc(str(r[c]))}</td>" for c in cols) + "</tr>" for r in df.to_dict("records"))
        return f"<table><tr>{h}</tr>{b}</table>"
    top = [g for g in gaps if g["priority"] == "high"]
    items = "".join(f"<li><b>{esc(g['id'])} {esc(render_gap(g, lg, a.ref, a.prob)['title'])}</b> ({esc(CAT_TEXT[lg][g['category']])}, "
                    f"{esc(days(eff.get(g['id'], 0), lg))} {esc(ui('days_unit', lg))}{', ' + esc(ui('inferred_flag', lg)) if g['inferred'] else ''}) - "
                    f"{esc(render_gap(g, lg, a.ref, a.prob)['recommendation'])}</li>" for g in top)
    css = ("body{font-family:Arial,Helvetica,sans-serif;max-width:900px;margin:24px auto;color:#222;font-size:13px}h1{font-size:20px;color:#1F4E78}"
           "h2{font-size:15px;color:#1F4E78;margin-top:18px}table{border-collapse:collapse;width:100%;margin:6px 0}th{background:#1F4E78;color:#fff;text-align:left}"
           "th,td{border:1px solid #ccc;padding:4px 6px;vertical-align:top}.note{color:#666;font-size:11px}")
    return (f"<!doctype html><html lang='{lg}'><head><meta charset='utf-8'><title>{esc(ui('summary_title', lg))}</title><style>{css}</style></head><body>"
            f"<h1>{esc(ui('summary_title', lg))}: {esc(a.prob)} vs {esc(a.ref)}</h1><p class='note'>{esc(DISCLAIMER[lg][0])}</p>"
            f"<h2>{esc(ui('rec_head', lg))}</h2><ul>{''.join(f'<li>{esc(r)}</li>' for r in rec)}</ul>"
            f"<h2>{esc(ui('by_cat', lg))}</h2>{table(cat)}<h2>{esc(ui('gaps_head', lg, prob=a.prob))} - {esc(PRIORITY_HIGH[lg])}</h2><ul>{items}</ul>"
            f"<h2>{esc(ui('timeline', lg))}</h2>{table(pf, list(pf.columns[:5]))}"
            + "".join(f"<p class='note'>{esc(d)}</p>" for d in DISCLAIMER[lg][1:]) + "</body></html>")


PRIORITY_HIGH = {"en": "high priority", "pl": "wysoki priorytet"}
