"""The allowlisted tools of the assistant. Guided buttons and the optional AI router call exactly the same functions."""

from __future__ import annotations

from dataclasses import dataclass, field
from functools import lru_cache

import pandas as pd

from vat_mapper.close import engine as E
from vat_mapper.close import governance as G
from vat_mapper.close import report as R
from vat_mapper.close import sql as Q
from vat_mapper.close.texts import idx, ui

# module -> (page in the app, next module, source)
MODULES = {
    "mapping": ("country", "vatid", "vat_mapper.pipeline"),
    "vatid": ("vies", "cn8", "vat_mapper.vatid.lines"),
    "cn8": ("cn", "sync", "vat_mapper.cn.nomenclature"),
    "sync": ("sync", "esl", "vat_mapper.sync.engine"),
    "esl": ("esl", "intrastat", "vat_mapper.esl.engine"),
    "intrastat": ("intrastat", "regression", "vat_mapper.intrastat.pipeline"),
    "regression": ("regression", "assess", "vat_mapper.regression"),
    "assess": ("assess", "gl", "vat_mapper.assess.engine"),
    "gl": ("close", "close", "DuckDB · gl_summary"),
}
PROMPTS = {
    "tour": ("tour", {}),
    "sync": ("module", {"module": "sync"}),
    "close": ("close", {"company": "DE01"}),
    "items": ("open_items", {}),
    "sql": ("sql_check", {"check": "vat_by_code"}),
    "gov": ("governance", {}),
}


@dataclass
class Answer:
    tool: str
    title: str
    text: str
    kpis: list = field(default_factory=list)       # (label, value)
    tables: list = field(default_factory=list)     # (caption, frame)
    source: str = ""
    sql: str = ""
    page: str = ""
    next: tuple | None = None                      # (tool, args)
    note: str = ""
    own_sample: bool = False                       # ran on the module's own bundled sample


def _money(x):
    return f"{float(x):,.2f}"


def _scope(df, company):
    return df[df["company_code"] == company] if company and "company_code" in df else df


def _modules_table(lang):
    return pd.DataFrame([{ui("c_module", lang): ui("m_" + m, lang), ui("c_what", lang): ui("d_" + m, lang)} for m in [*MODULES, "close", "sql"]])


@lru_cache(maxsize=1)
def _intrastat():
    from vat_mapper.intrastat.pipeline import run_sample
    return run_sample()[0]


@lru_cache(maxsize=1)
def _regression():
    from vat_mapper import regression as RG
    pack = RG.generate_pack(["DE"])
    return RG.compare_results(pack, RG.sample_actual_results(pack))


@lru_cache(maxsize=1)
def _assess():
    from vat_mapper.assess import engine as AE, sample as AS, schema as ASC
    frames = {k: ASC.apply(v, ASC.propose(list(v.columns), k), k) for k, v in AS.load().items()}
    return AE.assess(frames, AS.REFERENCE, AS.PROBLEM)


def _sql_answer(run, key, lang, company, a: Answer):
    if key not in Q.available(run.present):
        a.note = ui("sql_none", lang)
        return a
    df = _scope(run.workspace(lang).named(key), company)
    a.sql, a.source = Q.code(key, lang), f"DuckDB · {key}"
    a.tables.append((Q.QUERIES[key]["title"][idx(lang)], R.sql_view(run, df.head(Q.ROW_LIMIT), lang)))
    return a, df


def _module(run, lang, module, company=None):
    page, nxt, src = MODULES[module]
    a = Answer("module", ui("m_" + module, lang), ui("e_" + module, lang), source=src, page=page,
               next=("close", {}) if nxt == "close" else ("module", {"module": nxt}))
    L = lambda k: ui(k, lang)
    if module == "intrastat":
        from vat_mapper.intrastat.decision import decision_summary
        r = _intrastat()
        a.own_sample = True
        a.kpis = [(L("kp_lines"), str(len(r.lines))), (L("kp_errors"), str(int((r.findings["severity"] == "ERROR").sum())))]
        a.tables = [("", decision_summary(r.lines, lang).rename(columns={"reporting_country": L("c_reporting_country"), "flow": L("c_flow"), "total": L("c_total")}))]
        return a
    if module == "regression":
        r = _regression()
        a.own_sample = True
        bad = r[r["status"] != "PASS"]
        a.kpis = [(L("kp_scen"), str(len(r))), (L("kp_pass"), str(len(r) - len(bad))), (L("kp_fail"), str(len(bad)))]
        cause = lambda x: L("rc_none") if x["status"] != "FAIL" else L("rc_code") if not x["code_ok"] else L("rc_rate") if not x["rate_ok"] else L("rc_rc")
        df = pd.DataFrame([{L("c_scenario_id"): x["scenario_id"], L("c_status"): R.st_(x["status"], lang),
                            L("c_expected_tax_code"): x["expected_tax_code"], L("c_actual_tax_code"): x["actual_tax_code"],
                            L("c_expected_rate"): x["expected_rate"], L("c_actual_rate"): x["actual_rate"], L("c_cause"): cause(x)}
                           for x in bad.to_dict("records")])
        a.tables = [("", df)]
        return a
    if module == "assess":
        from vat_mapper.assess.report import comparison_frame
        r = _assess()
        a.own_sample = True
        a.kpis = [(L("kp_gaps"), str(len(r.gaps)))]
        a.tables = [("", comparison_frame(r, lang))]
        return a
    if module == "gl":
        res = _sql_answer(run, "gl_summary", lang, company, a)
        if isinstance(res, tuple):
            a.kpis = [(L("kp_unexpl"), _money(res[1]["unexplained_difference"].abs().sum()))]
        return a
    steps = [s for s in run.steps if s.key == module and company in (None, s.company_code)]
    done = [s for s in steps if s.status != "SKIPPED"]
    if not done:
        a.note = f"{L('st_SKIPPED')}: " + (L(steps[0].reason) if steps else L("skip_no_vat"))
        return a
    a.kpis = [(L("kp_checked"), str(sum(s.checked for s in done))), (L("kp_issues"), str(sum(s.issues for s in done)))]
    first = done[0]
    if module == "esl":
        a.kpis = [(L("kp_checked"), str(first.checked)), (L("kp_issues"), str(first.issues))]
    if module == "sync":
        from vat_mapper.sync import engine as SE, texts as SX
        k = first.kpis
        a.kpis = [(L("kp_vat"), _money(k["vat_value"])), (L("kp_int"), _money(k["int_value"])), (L("kp_diff"), _money(k["difference"])),
                  (L("kp_issues"), str(first.issues))]
        c = SE.causes(first.detail)
        lg = "pl" if lang == "pl" else "en"
        a.tables.append((first.company_code, pd.DataFrame({L("c_category"): [SX.cat_label(x, lg) for x in c["category"]],
                         L("c_class"): [SX.CLASS_TEXT[lg].get(x, x) for x in c["class"]], L("c_items"): list(c["items"]), L("c_amount"): list(c["amount"])})))
    elif module == "esl":
        from vat_mapper.esl.report import localized_recon_frame
        a.tables.append((first.company_code, localized_recon_frame(first.detail, lang).drop(columns="_status")))
    else:
        items = [d for d in run.decisions if d["step"].key == module and company in (None, d["company_code"])]
        items.sort(key=lambda d: d["ok"])
        a.tables.append(("", R.decisions(run, lang, items[:50]).drop(columns=[L("c_step")])))
    q = R.queue(run, lang, company, module)
    if len(q) and module in ("sync", "esl"):
        a.tables.append((L("t_queue"), q[[run.flabel("vat", "document_no", lang), L("c_issue"), L("c_fix"), L("c_field")]]))
    return a


def _close(run, lang, company=None):
    L = lambda k: ui(k, lang)
    steps = [s for s in run.steps if company in (None, s.company_code)]
    bl = R.blockers(run, lang, company)
    openq = sum(p.status in (G.PENDING, G.AWAITING_SECOND) for p in run.workflow.proposals if company in (None, p.company_code))
    a = Answer("close", f"{L('m_close')} · {company or L('all')} · {run.period}", L("e_close"), source="vat_mapper.close.engine", page="close",
               next=("open_items", {}))
    a.kpis = [(L("kp_steps"), f"{sum(s.status != 'SKIPPED' for s in steps)}/{len(steps)}"), (L("kp_blockers"), str(len(bl))), (L("kp_queue"), str(openq))]
    a.tables = [(L("panel"), R.panel(run, lang, company)), (L("t_steps"), R.steps(run, lang, company))]
    if len(bl):
        a.tables.append((L("blocking"), bl))
    else:
        a.note = L("no_block")
    return a


def call(run: E.CloseRun, tool: str, args: dict | None, lang: str = "en") -> Answer:
    """Run one allowlisted tool. Raises KeyError / ValueError for anything outside the allowlist."""
    args = dict(args or {})
    if tool not in TOOLS:
        raise KeyError(tool)
    L = lambda k: ui(k, lang)
    company, warn = args.get("company") or None, ""
    if company and company not in run.companies:
        match = [c for c in run.companies if c.lower() == str(company).lower()]
        if match:
            company = match[0]
        else:
            warn = "" if (tool == "close" and company == "DE01" and not run.is_sample) else ui("unknown_company", lang, c=company)
            company = None
    if tool == "tour":
        a = Answer(tool, L("p_tour"), L("tour_text"), tables=[(L("modules_title"), _modules_table(lang))], next=("module", {"module": "mapping"}))
    elif tool == "module":
        if args.get("module") not in MODULES:
            raise KeyError("module")
        a = _module(run, lang, args["module"], company)
    elif tool == "close":
        a = _close(run, lang, company)
    elif tool == "governance":
        a = Answer(tool, L("p_gov"), L("gov_text"), kpis=[(L("c_threshold"), _money(run.workflow.threshold))],
                   tables=[(L("gov_title"), R.permissions(lang))], source="vat_mapper.close.governance", page="close", next=("close", {}))
    elif tool == "open_items":
        a = Answer(tool, L("p_items"), Q.QUERIES["open_items"]["explain"][idx(lang)], page="close", next=("sql_check", {"check": "vat_by_code"}))
        res = _sql_answer(run, "open_items", lang, company, a)
        if isinstance(res, tuple):
            df = res[1]
            a.kpis = [(L("kp_items"), str(len(df))), (L("kp_noexpl"), str(int((df["close_check"] == "BLOCKS_CLOSE").sum())))]
    elif tool == "sql_check":
        key = args.get("check")
        if key not in Q.QUERIES:
            raise KeyError("check")
        q = Q.QUERIES[key]
        a = Answer(tool, q["title"][idx(lang)], q["explain"][idx(lang)], page="sql", next=("governance", {}))
        res = _sql_answer(run, key, lang, company, a)
        if isinstance(res, tuple):
            a.kpis = [(L("kp_rows"), str(len(res[1])))]
    else:  # extract
        spec = {k: args[k] for k in ("table", "columns", "filters", "aggregate", "order_by", "descending", "limit") if args.get(k) not in (None, "")}
        spec.setdefault("table", "")
        spec.setdefault("columns", [])
        shown, df = Q.extract(run.workspace(lang), **spec)
        a = Answer(tool, L("adhoc"), explain_extract(spec, lang), kpis=[(L("kp_rows"), str(len(df)))],
                   tables=[("", R.sql_view(run, df, lang, spec["table"]))], source=f"DuckDB · {spec['table']}", sql=shown, page="sql",
                   next=("governance", {}))
    if warn:
        a.note = (warn + " " + a.note).strip()
    return a


TOOLS = ("tour", "module", "close", "open_items", "sql_check", "extract", "governance")


def explain_extract(spec: dict, lang: str) -> str:
    cols = spec.get("columns") or list(Q.TABLES.get(spec.get("table"), {}))
    fs = [f"{f.get('column')} {ui('op_contains', lang) if f.get('op') == 'contains' else f.get('op', '=')} {f.get('value')}" for f in spec.get("filters") or []]
    try:
        n = max(1, min(int(spec.get("limit") or 100), Q.ROW_LIMIT))
    except (TypeError, ValueError):
        n = 100
    return ui("adhoc_expl", lang, c=", ".join(cols), t=spec.get("table"), n=n,
              f=ui("adhoc_f", lang, f=ui("adhoc_and", lang).join(fs)) if fs else "", g=ui("adhoc_g", lang) if spec.get("aggregate") else "")


def label(tool, args, lang):
    args = args or {}
    if tool == "module":
        return ui("m_" + args["module"], lang)
    if tool == "sql_check":
        return Q.QUERIES[args["check"]]["title"][idx(lang)]
    return ui({"tour": "p_tour", "close": "m_close", "open_items": "p_items", "governance": "p_gov", "extract": "adhoc"}[tool], lang)
