"""Month-end close orchestration. Every step calls an existing engine; this module only adapts data and collects results."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from functools import lru_cache

import pandas as pd

from vat_mapper.catalog import load_catalog
from vat_mapper.close import fields as FL
from vat_mapper.close import governance as G
from vat_mapper.close import sample as SM
from vat_mapper.close import sql as Q
from vat_mapper.close.texts import both
from vat_mapper.cn import nomenclature as CN
from vat_mapper.cn import texts as CNX
from vat_mapper.countries import get_country, list_countries
from vat_mapper.esl import engine as ESL
from vat_mapper.esl import texts as ESLX
from vat_mapper.i18n import tr
from vat_mapper.llm import build_llm_client
from vat_mapper.models import InvoiceLine
from vat_mapper.pipeline import map_lines
from vat_mapper.sync import diagnose as SD
from vat_mapper.sync import engine as SE
from vat_mapper.sync import schema as SS
from vat_mapper.sync import texts as SX
from vat_mapper.validate import STATUS_OK
from vat_mapper.vatid import lines as VL

STEPS = ("mapping", "vatid", "cn8", "sync", "esl", "gl")
AREAS = ("vat", "esl", "intrastat", "gl")
STEP_AREA = {"mapping": "vat", "vatid": "vat", "cn8": "intrastat", "sync": "intrastat", "esl": "esl", "gl": "gl"}
DEFAULT_COMPANY = "ALL"
MAX_PROPOSALS = 200

TREATMENT_KIND = {"wdt": "goods_supply", "triangulation": "triangulation", "art_28b_sale": "service_supply",
                  "wnt": "goods_acquisition", "import_services_28b": "service_acquisition"}
KIND_TREATMENT = {v: k for k, v in TREATMENT_KIND.items()} | {"call_off_supply": "wdt"}
KIND_ESL = {"goods_supply": "G", "call_off_supply": "G", "service_supply": "S", "triangulation": "T"}
SELF_ASSESSED = {"wnt", "import_services_28b", "import_services_third", "domestic_reverse_charge"}
ESL_INTRASTAT_CODES = {"GOODS_MISSING_FROM_INTRASTAT", "INTRASTAT_EXCEEDS_VAT_ESL", "SERVICES_IN_INTRASTAT", "TRIANGULATION_IN_INTRASTAT"}


@lru_cache(maxsize=32)
def _catalog(cc: str):
    return load_catalog(get_country(cc).catalog_path)


def legal_ref(cc: str, treatment: str) -> tuple:
    """Legal reference stored in the country module; empty when the rules have none."""
    ref = get_country(cc).legal_refs.get(treatment, "") if cc in list_countries() else ""
    return (tr(ref, "en"), tr(ref, "pl")) if ref else ("", "")


def esl_ref(cat: str) -> tuple:
    """The article quoted in the existing ESL category labels."""
    out = []
    for lg in ("en", "pl"):
        m = re.search(r"art\.\s*[\d/]+", ESLX.cat_label(cat, lg), re.IGNORECASE) if cat in ("G", "S", "T") else None
        out.append(m.group(0) if m else "")
    return tuple(out)


def _tr2(text) -> tuple:
    return (str(tr(text, "en") or ""), str(tr(text, "pl") or ""))


def _join(*pairs, sep=" ") -> tuple:
    return tuple(sep.join(p[i] for p in pairs if p[i]) for i in (0, 1))


def _same(x) -> tuple:
    return (str(x), str(x))


@dataclass
class Step:
    key: str
    company_code: str
    status: str = "DONE"          # DONE / SKIPPED / PARTIAL
    reason: str = ""              # text key
    checked: int = 0
    issues: int = 0
    kpis: dict = field(default_factory=dict)
    detail: object = None


@dataclass
class CloseRun:
    period: str
    preset: str
    is_sample: bool
    frames: dict
    present: dict                 # kind -> set of mapped fields
    mappings: dict
    companies: list
    countries: dict
    steps: list
    decisions: list
    workflow: G.Workflow
    tables: dict
    tolerance: float = 1.0
    truncated: dict = field(default_factory=dict)
    _ws: dict = field(default_factory=dict)

    def fname(self, kind: str, name: str) -> str:
        return FL.field_name(kind, name, self.preset, self.mappings.get(kind))

    def flabel(self, kind: str, name: str, lang: str) -> str:
        return FL.label(kind, name, self.preset, lang, self.mappings.get(kind))

    def sql_tables(self, lang: str = "en") -> dict:
        t = dict(self.tables)
        gl = t["gl_postings"].copy()
        if self.is_sample:
            gl = SM.localize(gl, lang)
        for iid, ch in self.workflow.edits.items():
            for k, v in ch.items():
                gl.loc[gl["item_id"] == iid, k] = v
        t["gl_postings"] = gl
        return t

    def workspace(self, lang: str = "en") -> Q.SqlWorkspace:
        stamp = repr(sorted((k, sorted(v.items())) for k, v in self.workflow.edits.items()))
        hit = self._ws.get(lang)
        if not hit or hit[0] != stamp:
            if hit:
                hit[1].close()
            hit = self._ws[lang] = (stamp, Q.SqlWorkspace(self.sql_tables(lang)))
        return hit[1]

    def open_items(self, lang: str = "en") -> pd.DataFrame:
        return self.workspace(lang).named("open_items")

    def blockers(self, company: str | None = None) -> list[dict]:
        out = [{"company_code": p.company_code, "area": p.area, "ref": p.id, "document": p.document, "rule": p.rule,
                "issue": p.issue, "amount": p.amount, "kind": "proposal"} for p in self.workflow.proposals if p.blocking]
        for c, n in self.truncated.items():
            out.append({"company_code": c, "area": "vat", "ref": "-", "document": "-", "rule": "QUEUE_LIMIT",
                        "issue": both("issue_truncated", n=n), "amount": 0.0, "kind": "limit"})
        if "gl" in self.present:
            items = self.open_items()
            for r in items[items["close_check"] == "BLOCKS_CLOSE"].to_dict("records"):
                out.append({"company_code": r["company_code"], "area": "gl", "ref": r["item_id"], "document": r["document_no"],
                            "rule": "GL_OPEN_ITEM", "issue": both("issue_no_expl"), "amount": float(r["amount"]), "kind": "item"})
        return [b for b in out if company in (None, b["company_code"])]

    def area_status(self, company: str, area: str, blockers: list | None = None) -> str:
        steps = [s for s in self.steps if s.company_code == company and STEP_AREA[s.key] == area]
        blockers = self.blockers() if blockers is None else blockers
        if any(b["company_code"] == company and b["area"] == area for b in blockers):
            return "BLOCKED"
        if all(s.status == "SKIPPED" for s in steps):
            return "SKIPPED"
        if any(p.company_code == company and p.area == area and p.status in (G.PENDING, G.AWAITING_SECOND) for p in self.workflow.proposals):
            return "REVIEW"
        if any(s.status != "DONE" for s in steps):
            return "PARTIAL"
        return "READY"

    def panel(self) -> list[dict]:
        bl = self.blockers()
        rows = []
        for c in self.companies:
            row = {"company_code": c, **{a: self.area_status(c, a, bl) for a in AREAS}}
            row["blockers"] = sum(b["company_code"] == c for b in bl)
            row["overall"] = "CLOSED" if c in self.workflow.closed else ("BLOCKED" if row["blockers"] else "READY")
            rows.append(row)
        return rows

    def close_period(self, company: str, who: str) -> None:
        self.workflow.close_period(company, who, len(self.blockers(company)))


def periods(frames: dict) -> list[str]:
    for kind, col in (("vat", "posting_date"), ("intrastat", "movement_date"), ("gl", "posting_date")):
        f = frames.get(kind)
        if f is not None and len(f):
            ms = sorted(set(f[col].dropna().dt.strftime("%Y-%m")))
            if ms:
                return ms
    return []


def default_period(frames: dict) -> str | None:
    """The month with the most rows in the first available report."""
    for kind, col in (("vat", "posting_date"), ("intrastat", "movement_date"), ("gl", "posting_date")):
        f = frames.get(kind)
        if f is not None and f[col].notna().any():
            return f[col].dropna().dt.strftime("%Y-%m").value_counts().index[0]
    return None


def _month(s):
    return s.dt.strftime("%Y-%m").fillna("")


def _sync_vat(v: pd.DataFrame) -> pd.DataFrame:
    raw = pd.DataFrame({"company_code": v["company_code"], "fi_document": v["document_no"], "reference": v["document_no"],
                        "billing_doc": v["billing_ref"].where(v["billing_ref"] != "", v["document_no"]), "line_item": v["line_no"], "posting_date": v["posting_date"].dt.strftime("%Y-%m-%d"),
                        "tax_code": v["tax_code"], "vat_kind": v["kind"].where(v["kind"] != "unknown", ""), "partner_country": v["partner_country"],
                        "vat_id": v["vat_id"], "partner": v["partner"], "net_value": v["net_amount"], "currency": v["currency"]})
    return SS.apply(raw, {c: c for c in raw.columns}, "vat")


def _sync_int(i: pd.DataFrame) -> pd.DataFrame:
    raw = pd.DataFrame({"company_code": i["company_code"], "billing_ref": i["billing_ref"].where(i["billing_ref"] != "", i["document_no"]), "reference": i["document_no"],
                        "movement_date": i["movement_date"].dt.strftime("%Y-%m-%d"), "flow": i["flow"], "partner_country": i["partner_country"],
                        "cn8": i["cn8"], "material": i["material"], "net_kg": i["net_kg"], "stat_value": i["value"], "transaction_nature": i["nature"]})
    return SS.apply(raw, {c: c for c in raw.columns}, "intrastat")


def _known_kind(code: str, given: str, cc: str) -> str:
    if given in SS.KINDS:
        return given
    cat = _catalog(cc) if cc else {}
    if code in cat:
        return TREATMENT_KIND.get(cat[code].treatment, "exclude")
    return SS.DEFAULT_TAX_CODES.get(code, "unknown")


def _enrich(v: pd.DataFrame, cc: str) -> pd.DataFrame:
    v = v.copy()
    cat = _catalog(cc) if cc else {}
    kinds, sides, supplies, custs, selfa = [], [], [], [], []
    for r in v.to_dict("records"):
        kind = _known_kind(r["tax_code"], r["vat_kind"], cc)
        tc = cat.get(r["tax_code"])
        side = r["side"] or (tc.side if tc else ("purchase" if kind.endswith("acquisition") else "sale" if kind in KIND_ESL else ""))
        supply = r["supply_type"] or ("services" if kind.startswith("service") else "goods" if kind in KIND_TREATMENT else "")
        cust = r["customer_type"] or ("B2C" if tc and tc.treatment == "oss" else "B2B")
        kinds.append(kind); sides.append(side); supplies.append(supply); custs.append(cust)
        treat = tc.treatment if tc else KIND_TREATMENT.get(kind, "")
        selfa.append("Y" if side == "purchase" and treat in SELF_ASSESSED else "N")
    v["kind"], v["side"], v["supply_type"], v["customer_type"], v["self_assessed"] = kinds, sides, supplies, custs, selfa
    return v


class _Builder:
    def __init__(self, run: CloseRun):
        self.run = run
        self.n = 0

    def ev(self, kind, row, names) -> str:
        parts = []
        for n in names:
            val = row.get(n, "")
            if isinstance(val, float):
                val = f"{val:,.2f}"
            parts.append(f"{self.run.fname(kind, n)}={val if val != '' else '-'}")
        return " · ".join(parts)

    def decide(self, step, cc, doc, rule, outcome, kind, row, names, text, legal=("", ""), ok=True):
        self.run.decisions.append({"company_code": cc, "step": step, "document": doc, "rule": rule, "outcome": outcome,
                                   "fields": self.ev(kind, row, names), "text": text, "legal": legal, "ok": ok})

    def propose(self, step, cc, doc, rule, sev, amount, kind, fld, evidence, issue, fix, area=None):
        step.issues += 1
        wf = self.run.workflow
        if len(wf.proposals) >= MAX_PROPOSALS:
            self.run.truncated[cc] = self.run.truncated.get(cc, 0) + 1
            return
        self.n += 1
        wf.propose(G.Proposal(f"P{self.n:03d}", step.key, area or STEP_AREA[step.key], cc, str(doc), rule, sev,
                              round(float(amount), 2), kind, fld, evidence, issue, fix))


def _skip(run, key, cc, reason):
    run.steps.append(Step(key, cc, "SKIPPED", reason))
    run.workflow.log(key, "SKIPPED", "", reason, "SKIPPED", "", cc)


def _start(run, key, cc, *reads) -> Step:
    G.authorize(key, f"run:{key}")
    for r in reads:
        G.authorize(key, f"read:{r}")
    s = Step(key, cc)
    run.steps.append(s)
    return s


def _done(run, s: Step, data: str):
    run.workflow.log(s.key, "RUN", f"{data}; checked={s.checked}; issues={s.issues}", s.key.upper(), s.status, "", s.company_code)


def _step_mapping(b: _Builder, cc, home, v):
    run = b.run
    if v is None or v.empty:
        return _skip(run, "mapping", cc, "skip_no_vat")
    if not home:
        return _skip(run, "mapping", cc, "skip_no_country")
    if not run.present["vat"] & {"partner_country", "_customer_country", "_supplier_country"}:
        return _skip(run, "mapping", cc, "skip_no_partner_country")
    s = _start(run, "mapping", cc, "vat")
    cfg, cat = get_country(home), _catalog(home)
    names = ("side", "supply_type", "customer_type", "partner_country", "vat_id")
    rows, lines = [], []
    for r in v.to_dict("records"):
        if r["kind"] == "triangulation":  # outside the mapper's scope; the ESL rule covers it
            b.decide(s, cc, r["document_no"], "MAP_TRIANGULATION", (ESLX.cat_label("T", "en"), ESLX.cat_label("T", "pl")), "vat", r,
                     ("vat_kind", "partner_country"), both("dec_tri"), esl_ref("T"))
            continue
        buy = r["side"] == "purchase"
        sup, cus = (r["partner_country"], home) if buy else (home, r["partner_country"])
        rows.append(r)
        lines.append(InvoiceLine(r["document_no"], 1, r["side"], r["posting_date"].strftime("%Y-%m-%d"), sup, cus, sup, cus,
                                 r["customer_type"], r["supply_type"], SM.text(r["description"], "en"), r["net_amount"],
                                 r["currency"] or cfg.currency, r["vat_id"]))
    results = map_lines(lines, cat, cfg, build_llm_client("mock"))
    s.checked = len(v)
    for r, m in zip(rows, results):
        treat, rule = m.rule.treatment, "MAP_" + m.rule.treatment.upper()
        legal = legal_ref(home, treat)
        posted = cat.get(r["tax_code"])
        # A posted code that the rules allow confirms the line when only the rate guess was uncertain.
        confirmed = not m.rule.needs_manual_review and r["tax_code"] in m.rule.allowed_codes
        ok = m.status == STATUS_OK or confirmed
        expected = KIND_TREATMENT.get(r["kind"])
        mismatch = ok and ((posted is not None and m.rule.allowed_codes and r["tax_code"] not in m.rule.allowed_codes)
                           or (posted is None and r["kind"] != "unknown" and (expected or "other") != (treat if treat in TREATMENT_KIND else "other")))
        code, rate = (r["tax_code"], posted.rate) if confirmed else (m.final_code, m.final_rate)
        outcome = _same(f"{code} ({rate:g}%)" if rate is not None else code)
        b.decide(s, cc, r["document_no"], rule, outcome, "vat", r, names, _tr2(m.rule.notes), legal, ok and not mismatch)
        ev = b.ev("vat", r, ("tax_code", "partner_country", "net_amount")) + f" -> {m.final_code}"
        if mismatch:
            b.propose(s, cc, r["document_no"], "MAP_CODE_MISMATCH", "ERROR", r["net_amount"], "vat", "tax_code", ev,
                      both("issue_mismatch", posted=r["tax_code"], expected=m.final_code),
                      _join(_tr2(m.rule.notes), both("fix_mismatch", expected=m.final_code)))
        elif not ok:
            flags = _join(*[_tr2(f) for f in m.flags], sep=" ")
            b.propose(s, cc, r["document_no"], rule, "WARNING", r["net_amount"], "vat", "tax_code", ev,
                      both("issue_review", code=m.final_code), flags if flags[0] else _tr2(m.rule.notes))
    s.kpis = {"lines": s.checked, "issues": s.issues}
    _done(run, s, f"vat_report {cc} {run.period}")


def _step_vatid(b, cc, v):
    run = b.run
    if v is None or v.empty:
        return _skip(run, "vatid", cc, "skip_no_vat")
    if "vat_id" not in run.present["vat"]:
        return _skip(run, "vatid", cc, "skip_no_vatid")
    s = _start(run, "vatid", cc, "vat")
    sv = _sync_vat(v).assign(kind=v["kind"].values, month=run.period)
    en, pl = VL.sync_checks(sv, None, "en"), VL.sync_checks(sv, None, "pl")
    s.kpis = VL.counts(en)
    s.checked = s.kpis["relevant"]
    for r, e, p in zip(v.to_dict("records"), en.to_dict("records"), pl.to_dict("records")):
        if not e["_relevant"]:
            continue
        rule, bad = "VATID_" + e["vat_id_result"], e["_severity"] in (VL.ERROR, VL.WARNING)
        text = (e["vat_id_explanation"], p["vat_id_explanation"])
        b.decide(s, cc, r["document_no"], rule, (e["vat_id_severity"] or "-", p["vat_id_severity"] or "-"), "vat", r,
                 ("vat_id", "tax_code", "partner_country"), text, ok=not bad)
        if bad:
            b.propose(s, cc, r["document_no"], rule, e["_severity"], r["net_amount"], "vat", "vat_id",
                      b.ev("vat", r, ("vat_id", "tax_code", "net_amount")), text, (e["vat_id_fix"], p["vat_id_fix"]))
    _done(run, s, f"vat_report {cc} {run.period}")


def _covered(run, cc, doc, agents):
    return [p for p in run.workflow.proposals if p.company_code == cc and p.agent in agents and doc
            and doc in {d.strip() for d in p.document.split(",")}]


def _step_cn8(b, cc, i):
    run = b.run
    if i is None or i.empty:
        return _skip(run, "cn8", cc, "skip_no_int")
    if "cn8" not in run.present["intrastat"]:
        return _skip(run, "cn8", cc, "skip_no_cn8")
    s = _start(run, "cn8", cc, "intrastat")
    checked = CN.check_frame(i.assign(_d=i["movement_date"].dt.strftime("%Y-%m-%d")), "cn8", date_col="_d")
    s.checked = len(i)
    for r, c in zip(i.to_dict("records"), checked.to_dict("records")):
        st = c["status"]
        cause = CNX.cause_key(st, c["supplementary_check"], c["changes_next_year"])
        lab = (CNX.STATUS["en"][st], CNX.STATUS["pl"][st])
        rule = "CN8_" + st
        b.decide(s, cc, r["document_no"], rule, lab, "intrastat", r, ("cn8",), (c["desc_en"] or lab[0], c["desc_pl"] or lab[1]), ok=cause != "master")
        if cause == "master" and not r["cn8"] and _covered(run, cc, r["document_no"], ("esl",)):
            s.issues += 1  # same defect already queued (service line leaked into Intrastat)
        elif cause == "master":
            hint = c["successors"] or c["similar_codes"]
            fix = (CNX.CAUSE["en"][cause], CNX.CAUSE["pl"][cause])
            if hint:
                fix = _join(fix, both("fix_cn_hint", codes=hint), sep=". ")
            b.propose(s, cc, r["document_no"], rule, "ERROR", r["value"], "intrastat", "cn8",
                      b.ev("intrastat", r, ("cn8", "material", "value")), lab, fix)
    _done(run, s, f"intrastat_report {cc} {run.period}")


def _step_sync(b, cc, v, i):
    run = b.run
    if v is None or v.empty:
        return _skip(run, "sync", cc, "skip_no_vat")
    if i is None or i.empty:
        return _skip(run, "sync", cc, "skip_no_int")
    if "net_amount" not in run.present["vat"]:
        return _skip(run, "sync", cc, "skip_no_net")
    s = _start(run, "sync", cc, "vat", "intrastat")
    home = run.countries.get(cc, "")
    codes = {c: TREATMENT_KIND.get(t.treatment, "exclude") for c, t in (_catalog(home) if home else {}).items()}
    if not any(c in codes for c in v["tax_code"]):
        codes = dict(SS.DEFAULT_TAX_CODES)
    res = SE.reconcile(_sync_vat(v), _sync_int(i), None, period=(run.period, run.period), tax_codes=codes, source="invoice")
    s.detail, s.kpis = res, SE.kpis(res)
    s.checked = len(v) + len(i)
    for r, x in zip(v.to_dict("records"), res.vat.to_dict("records")):
        cat = x["category"]
        if cat in SX.CATS:
            b.decide(s, cc, r["document_no"], "SYNC_" + cat, (SX.cat_label(cat, "en"), SX.cat_label(cat, "pl")), "vat", r,
                     ("document_no", "tax_code", "partner_country", "net_amount"), (SX.cat_reason(cat, "en"), SX.cat_reason(cat, "pl")),
                     ok=SX.cat_class(cat) == SX.EXPLAINED)
    diag = SD.diagnose(res).to_dict("records")
    agg = [p for p in run.workflow.proposals if p.company_code == cc and p.rule in ("GOODS_MISSING_FROM_INTRASTAT", "INTRASTAT_EXCEEDS_VAT_ESL")]
    disp = [d for d in diag if d["flow"] == "D" and not _covered(run, cc, str(d["document"]), ("esl",))]
    merged = agg[0] if agg and disp and abs(abs(sum(float(d["amount"]) for d in disp)) - agg[0].amount) <= 1.0 else None
    if merged is not None:  # the document-level sync items carry the same difference
        run.workflow.proposals.remove(merged)
        run.workflow.log("esl", "MERGED", f"{merged.evidence} -> sync", merged.rule, "MERGED", "", cc, merged.id)
    for d in diag:
        cat, src = d["category"], str(d["source"])
        if _covered(run, cc, str(d["document"]), ("esl",)):
            s.issues += 1
            continue
        if cat == "UNKNOWN_TAX_CODE":
            kind, fld = "vat", "tax_code"
        elif cat == "COUNTRY_DIFF":
            kind, fld = "intrastat", "partner_country"
        elif cat == "MISSING_IN_INTRASTAT":
            kind, fld = "vat", "document_no"
        else:
            kind, fld = "intrastat", ("document_no" if src.startswith("I") else "value")
        sev = "ERROR" if d["class"] == SX.UNEXPLAINED and d["final_class"] != SX.EXPLAINED else "WARNING"
        ev = f"VAT↔Intrastat {d['document']} · {d['country']} · {d['flow']} · {float(d['amount']):,.2f}"
        clean = lambda t: re.sub(r" \(BELNR ([^,()]+), VBELN \1\)", "", str(t))
        issue = (clean(f"{SD.diag_label(d['diagnosis'], 'en')}: {d['reason_en']}"), clean(f"{SD.diag_label(d['diagnosis'], 'pl')}: {d['reason_pl']}"))
        if merged is not None and any(d is x for x in disp):
            sev, issue, ev = "ERROR", _join(issue, merged.issue), ev + f" · {merged.rule}"
        doc = " → ".join(dict.fromkeys(str(d["document"]).split(" → ")))
        b.propose(s, cc, doc, "SYNC_" + str(d["diagnosis"]), sev, d["abs_amount"], kind, fld, ev, issue, (d["actions_en"], d["actions_pl"]))
    _done(run, s, f"vat_report + intrastat_report {cc} {run.period}")


def _step_esl(b, cc, home, v, i):
    run = b.run
    if v is None or v.empty:
        return _skip(run, "esl", cc, "skip_no_vat")
    if not home:
        return _skip(run, "esl", cc, "skip_no_country")
    if "net_amount" not in run.present["vat"]:
        return _skip(run, "esl", cc, "skip_no_net")
    has_int = i is not None and not i.empty
    s = _start(run, "esl", cc, "vat", *(["intrastat"] if has_int else []))
    tx = {"G": "goods", "S": "services", "T": "triangulation"}
    sales = pd.DataFrame({
        "document_number": v["document_no"], "posting_date": v["posting_date"].dt.strftime("%Y-%m-%d"), "period": run.period,
        "company_code": cc, "customer_name": v["partner"], "customer_vat_id": v["vat_id"], "customer_country": v["partner_country"],
        "customer_type": v["customer_type"],
        "transaction_type": [tx.get(KIND_ESL.get(k), "excluded" if k == "exclude" else "") for k in v["kind"]],
        "vat_code": [c if k == "unknown" else "" for c, k in zip(v["tax_code"], v["kind"])],
        "net_amount": v["net_amount"], "currency": v["currency"].replace("", "EUR"),
        "flow": ["purchase" if x == "purchase" else "sales" for x in v["side"]], "description": v["description"]})
    # VAT return side: totals by the tax code's transaction kind, independent of the ESL line classification.
    totals = {"G": 0.0, "S": 0.0, "T": 0.0}
    for k, amt in zip(v["kind"], v["net_amount"]):
        if k in KIND_ESL:
            totals[KIND_ESL[k]] += float(amt)
    vat_return = None if (v["kind"] == "unknown").any() else totals
    disp = None
    if has_int:
        d = i[i["flow"] == "D"]
        link = {b: n for b, n in zip(v["billing_ref"], v["document_no"]) if b}
        disp = pd.DataFrame({"document_number": [link.get(b, n) for b, n in zip(d["billing_ref"], d["document_no"])], "period": run.period, "partner_vat_id": d["vat_id"],
                             "destination_country": d["partner_country"], "cn8": d["cn8"], "invoice_value": d["value"]})
    else:
        s.status, s.reason = "PARTIAL", "partial_no_int"
    res = ESL.run_esl_check(sales, home, vat_return, disp, tolerance_abs=1.0, tolerance_pct=0.005)
    s.detail, s.kpis, s.checked = res, res.kpis, len(v)
    for r, x in zip(v.to_dict("records"), res.lines.to_dict("records")):
        cat = x["esl_category"]
        rule = f"ESL_{cat}" if cat in tx else f"ESL_EXCL_{x['exclusion_reason']}"
        text = ((ESLX.vat_status_label(x["vat_id_status"], "en"), ESLX.vat_status_label(x["vat_id_status"], "pl")) if cat in tx
                else (ESLX.excl_label(x["exclusion_reason"], "en"), ESLX.excl_label(x["exclusion_reason"], "pl")))
        b.decide(s, cc, r["document_no"], rule, (ESLX.cat_label(cat, "en"), ESLX.cat_label(cat, "pl")), "vat", r,
                 ("tax_code", "partner_country", "customer_type", "vat_id"), text, esl_ref(cat), ok=not x["filing_blocker"])
    vatid_ran = any(t.key == "vatid" and t.company_code == cc and t.status == "DONE" for t in run.steps)
    for f in res.findings:
        if f.severity == "INFO" or (not has_int and f.code in ESL_INTRASTAT_CODES):
            continue
        kind, fld = ("intrastat", "value") if f.code in ESL_INTRASTAT_CODES else ("vat", "tax_code")
        if f.code == "ESL_VAT_ID_BLOCKER":
            fld = "vat_id"
            docs = {d.strip() for d in f.documents.split(",")}
            covered = [p for p in run.workflow.proposals if p.agent == "vatid" and p.company_code == cc and p.document in docs]
            if vatid_ran and covered and len(covered) >= len(docs):
                for p in covered:  # one queue item per defect; an ESL filing blocker always blocks
                    p.severity, p.area = "ERROR", "esl"
                s.issues += 1
                continue
        b.propose(s, cc, f.documents or f"ESL {f.category}", f.code, f.severity, abs(f.amount_impact), kind, fld,
                  f"ESL {f.category} · {f.documents or '-'} · {f.amount_impact:,.2f}", (f.root_cause_en, f.root_cause_pl), (f.fix_en, f.fix_pl))
    _done(run, s, f"vat_report {cc} {run.period}")


def _step_gl(b, cc, v, g, docs):
    run = b.run
    if g is None or g.empty:
        return _skip(run, "gl", cc, "skip_no_gl")
    if v is None or v.empty:
        return _skip(run, "gl", cc, "skip_no_vat")
    if "vat_amount" not in run.present["vat"]:
        return _skip(run, "gl", cc, "skip_no_vat_amount")
    s = _start(run, "gl", cc, "vat", "gl")
    mine = docs[docs["company_code"] == cc]
    s.checked = len(mine)
    for r in mine.to_dict("records"):
        st = r["match_status"]
        row = {"document_no": r["document_no"], "vat_side": r["vat_side"], "amount": float(r["gl_amount"])}
        rule = "GL_" + st
        b.decide(s, cc, r["document_no"], rule, both("st_" + st), "gl", row, ("document_no", "vat_side", "amount"),
                 both("dec_gl", vat=f"{r['vat_report_amount']:,.2f}", gl=f"{r['gl_amount']:,.2f}"), ok=st == "MATCHED")
        if st != "MATCHED":
            b.propose(s, cc, r["document_no"], rule, "ERROR", abs(r["difference"]), "gl", "amount",
                      b.ev("gl", row, ("document_no", "vat_side", "amount")) + f" · VAT={r['vat_report_amount']:,.2f}",
                      both("issue_" + st, diff=f"{r['difference']:,.2f}"), both("fix_" + st))
    _done(run, s, f"gl_postings + vat_report {cc} {run.period}")


def run_close(frames: dict | None = None, present: dict | None = None, period: str | None = None, preset: str = "generic",
              mappings: dict | None = None, default_country: str = "", threshold: float = G.DEFAULT_THRESHOLD,
              tolerance: float = 1.0) -> CloseRun:
    is_sample = frames is None
    if is_sample:
        frames = SM.load()
        period = period or SM.PERIOD
    frames = {k: f for k, f in frames.items() if f is not None and len(f)}
    present = {k: set(present[k]) if present and k in present else set(FL.SCHEMAS[k]) for k in frames}
    period = period or default_period(frames) or SM.PERIOD
    end = (pd.Period(period, "M").end_time).normalize()

    sel = {}
    for k, f in frames.items():
        f = f.copy()
        f["company_code"] = f["company_code"].replace("", DEFAULT_COMPANY)
        if k == "vat":
            f = f[_month(f["posting_date"]) == period]
        elif k == "intrastat":
            f = f[_month(f["movement_date"]) == period]
        else:  # invoices of the period plus every non-invoice item still open at period end
            inv = f["posting_type"] == "invoice"
            f = f[(inv & (_month(f["posting_date"]) == period)) | (~inv & (f["posting_date"] <= end))]
        sel[k] = f.reset_index(drop=True)
    companies = sorted({c for f in sel.values() for c in f["company_code"]})
    known = set(list_countries())
    countries = {}
    for c in companies:
        given = []
        if "vat" in sel:
            given = [x for x in sel["vat"].loc[sel["vat"]["company_code"] == c, "reporting_country"] if x in known]
        countries[c] = given[0] if given else (c[:2].upper() if c[:2].upper() in known else (default_country if default_country in known else ""))
    if "vat" in sel and len(sel["vat"]):
        sel["vat"] = pd.concat([_enrich(g, countries[c]) for c, g in sel["vat"].groupby("company_code")], ignore_index=True)

    empty = lambda t: pd.DataFrame(columns=list(Q.TABLES[t]))
    tables = {"close_params": pd.DataFrame([{"period": period, "period_end": end, "tolerance": float(tolerance)}]),
              "vat_report": sel["vat"] if "vat" in sel and len(sel["vat"]) else empty("vat_report"),
              "intrastat_report": sel.get("intrastat", empty("intrastat_report")), "gl_postings": empty("gl_postings")}
    if "gl" in sel:
        g = sel["gl"].copy()
        g["item_id"] = [f"GL{n:03d}" for n in range(1, len(g) + 1)]
        g["settled"] = ["Y" if c else "N" for c in g["clearing_doc"]]
        g["status"] = [st or ("explained" if e else "open") for st, e in zip(g["status"], g["explanation"])]
        tables["gl_postings"] = g

    run = CloseRun(period, preset, is_sample, sel, present, mappings or {}, companies, countries, [], [],
                   G.Workflow(threshold=float(threshold)), tables, tolerance)
    run.workflow.log("system", "START", f"period={period}; preset={preset}; " + ", ".join(f"{k}={len(f)}" for k, f in sel.items()), "CLOSE", "STARTED")
    b = _Builder(run)
    docs = run.workspace().named("gl_documents")
    part = lambda k, c: sel[k][sel[k]["company_code"] == c].reset_index(drop=True) if k in sel else None
    for c in companies:
        v, i, g, home = part("vat", c), part("intrastat", c), part("gl", c), countries[c]
        _step_mapping(b, c, home, v)
        _step_vatid(b, c, v)
        _step_esl(b, c, home, v, i)  # before CN8 and sync so that one defect gives one queue item
        _step_cn8(b, c, i)
        _step_sync(b, c, v, i)
        _step_gl(b, c, v, g, docs)
    run.steps.sort(key=lambda s: (s.company_code, STEPS.index(s.key)))
    return run
