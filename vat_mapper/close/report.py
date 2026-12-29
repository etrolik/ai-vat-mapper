"""Localized tables and the Excel close pack."""

from __future__ import annotations

import io

import pandas as pd

from vat_mapper.close import engine as E
from vat_mapper.close import fields as FL
from vat_mapper.close import governance as G
from vat_mapper.close import sample as SM
from vat_mapper.close import sql as Q
from vat_mapper.close.texts import idx, opt, ui
from vat_mapper.sync import texts as SX

ICON = {"READY": "🟢", "CLOSED": "🔒", "BLOCKED": "🔴", "REVIEW": "🟡", "PARTIAL": "🟠", "SKIPPED": "⚪"}
_CODED = {"vat_side", "match_status", "close_check", "status", "posting_type", "side"}
TABLE_KIND = {"vat_report": "vat", "gl_postings": "gl", "intrastat_report": "intrastat"}


def st_(code, lang):
    return opt(f"st_{code}", str(code), lang)


def actor(a, lang):
    if a == "system":
        return "System"
    return f"{ui('c_agent', lang)}: {ui('m_' + a, lang)}" if a in G.AGENTS else a


def _frame(rows, cols, lang, run=None):
    names = {c: ui("c_" + c, lang) for c in cols}
    if run is not None:
        for c, f in (("company_code", "company_code"), ("document", "document_no")):
            if c in names:
                names[c] = run.flabel("vat", f, lang)
    return pd.DataFrame(rows, columns=cols).rename(columns=names)


def col_label(run, col, lang, kind=None):
    if kind and col in FL.SCHEMAS[kind]:
        return run.flabel(kind, col, lang)
    if col in ("company_code", "document_no", "gl_account", "tax_code"):
        k = "gl" if col == "gl_account" else "vat"
        return run.flabel(k, col, lang)
    return opt("c_" + col, col, lang)


def panel(run, lang, company=None, icons=True):
    rows = []
    for r in run.panel():
        if company and r["company_code"] != company:
            continue
        f = lambda s: (ICON[s] + " " if icons else "") + st_(s, lang)
        rows.append({col_label(run, "company_code", lang): r["company_code"], **{ui("a_" + a, lang): f(r[a]) for a in E.AREAS},
                     ui("c_blockers", lang): r["blockers"], ui("c_overall", lang): f(r["overall"])})
    return pd.DataFrame(rows)


def blockers(run, lang, company=None):
    i = idx(lang)
    rows = [[b["ref"], b["company_code"], ui("a_" + b["area"], lang), b["document"], b["issue"][i], round(b["amount"], 2), b["rule"]]
            for b in run.blockers(company)]
    return _frame(rows, ["ref", "company_code", "area", "document", "issue", "amount", "rule"], lang, run)


def steps(run, lang, company=None):
    rows = [[s.company_code, ui("m_" + s.key, lang), st_(s.status, lang), s.checked, s.issues, ui(s.reason, lang) if s.reason else ""]
            for s in run.steps if company in (None, s.company_code)]
    return _frame(rows, ["company_code", "step", "status", "checked", "issues", "reason"], lang, run)


def queue(run, lang, company=None, agent=None):
    i, wf = idx(lang), run.workflow
    rows = [[p.id, p.company_code, ui("m_" + p.agent, lang), st_(p.severity, lang), st_(p.status, lang), p.document, p.issue[i], p.fix[i],
             p.amount, run.flabel(p.field_kind, p.field, lang), p.evidence, p.rule, f"{len(p.approvals)}/{wf.required(p)}", p.decided_by, p.comment]
            for p in wf.proposals if company in (None, p.company_code) and agent in (None, p.agent)]
    return _frame(rows, ["ref", "company_code", "agent", "severity", "status", "document", "issue", "fix", "amount", "field", "evidence",
                         "rule", "approvals", "decided_by", "comment"], lang, run)


def decisions(run, lang, items=None):
    i = idx(lang)
    items = run.decisions if items is None else items
    rows = [[d["company_code"], ui("m_" + d["step"].key, lang), d["document"], d["rule"], d["outcome"][i], d["fields"], d["text"][i], d["legal"][i]]
            for d in items]
    return _frame(rows, ["company_code", "step", "document", "rule", "outcome", "fields", "text", "legal"], lang, run)


def _action(a, lang):
    if a.startswith("read:"):
        return f"{ui('act_read', lang)}: {ui('k_' + a[5:], lang)}"
    return ui("act_run" if a.startswith("run:") else "act_" + a, lang)


def permissions(lang):
    rows = [[ui("m_" + a, lang), "; ".join(_action(x, lang) for x in sorted(acts)), "; ".join(_action(x, lang) for x in G.FORBIDDEN)]
            for a, acts in G.AGENTS.items()]
    return _frame(rows, ["agent", "allowed", "forbidden"], lang)


def audit(run, lang):
    df = run.workflow.audit_frame()
    df["actor"] = df["actor"].map(lambda a: actor(a, lang))
    df["data"] = [ui(r, lang) if e == "SKIPPED" else d for d, r, e in zip(df["data"], df["rule"], df["event"])]
    df["event"] = df["event"].map(lambda e: ui("ev_" + e, lang))
    df["decision"] = df["decision"].map(lambda d: st_(d, lang))
    return df.rename(columns={c: ui("c_" + c, lang) for c in df.columns})


def sql_view(run, df, lang, table=None, translate=True):
    out = df.copy()
    kind = TABLE_KIND.get(table)
    for c in out.columns:
        if pd.api.types.is_datetime64_any_dtype(out[c]):
            out[c] = out[c].dt.strftime("%Y-%m-%d")
        elif translate and c in _CODED:
            out[c] = out[c].map(lambda v: st_(v, lang))
        elif translate and c == "flow":
            out[c] = out[c].map(lambda v: SX.FLOW_TEXT["pl" if lang == "pl" else "en"].get(v, v))
    return out.rename(columns={c: col_label(run, c, lang, kind) for c in out.columns})


def inputs(run, kind, lang):
    f = run.frames[kind]
    if run.is_sample:
        f = SM.localize(f, lang)
    f = f[[c for c in FL.SCHEMAS[kind] if c in run.present[kind] or c in ("company_code",)]]
    ext = FL.to_external(f, kind, run.preset)
    ext.columns = [run.flabel(kind, c, lang) for c in f.columns]
    return ext


def safe_csv(df: pd.DataFrame) -> bytes:
    """CSV with spreadsheet formulas neutralised."""
    out = df.copy()
    for c in out.columns:
        if not pd.api.types.is_numeric_dtype(out[c]):
            out[c] = out[c].map(lambda v: "'" + v if isinstance(v, str) and v[:1] in ("=", "+", "@", "\t", "\r") or (isinstance(v, str) and v[:1] == "-" and len(v) > 1) else v)
    return out.to_csv(index=False).encode("utf-8-sig")


def excel(run, lang="en") -> bytes:
    sheets = {"sh_panel": panel(run, lang, icons=False), "sh_block": blockers(run, lang), "sh_steps": steps(run, lang),
              "sh_queue": queue(run, lang)}
    avail = Q.available(run.present)
    ws = run.workspace(lang)
    if "gl_summary" in avail:
        sheets["sh_gl"] = sql_view(run, ws.named("gl_summary"), lang)
    if "open_items" in avail:
        sheets["sh_items"] = sql_view(run, ws.named("open_items"), lang)
    sheets["sh_dec"] = decisions(run, lang)
    sheets["sh_audit"] = audit(run, lang)
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as xw:
        from openpyxl.styles import Font, PatternFill
        for key, df in sheets.items():
            name = ui(key, lang)[:31]
            df.to_excel(xw, sheet_name=name, index=False)
            sh = xw.sheets[name]
            sh.freeze_panes = "A2"
            for row in sh.iter_rows():
                for cell in row:
                    if cell.data_type == "f":
                        cell.data_type = "s"  # never export live formulas from uploaded text
            for cell in sh[1]:
                cell.font, cell.fill = Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor="0F3D6E")
            for n, c in enumerate(df.columns, start=1):
                width = max([len(str(c))] + [len(str(v)) for v in df.iloc[:200, n - 1]])
                sh.column_dimensions[sh.cell(1, n).column_letter].width = min(60, width + 2)
    return buf.getvalue()
