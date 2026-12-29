"""Streamlit page of the month-end close assistant."""

from __future__ import annotations

import hashlib
import html
import json

import streamlit as st

from vat_mapper import __version__
from vat_mapper.close import ai as AI
from vat_mapper.close import checklist as CK
from vat_mapper.close import engine as E
from vat_mapper.close import fields as FL
from vat_mapper.close import governance as G
from vat_mapper.close import guide as GD
from vat_mapper.close import report as R
from vat_mapper.close import sample as SM
from vat_mapper.close import sql as Q
from vat_mapper.close.texts import idx, ui
from vat_mapper.countries import list_countries
from vat_mapper.erp_presets import read_table
from vat_mapper.ui_theme import LINKEDIN_URL, render_module_card_body, render_section_header, render_subpage_eyebrow

SECTIONS = ("guide", "close", "sql")
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def _lang():
    return "pl" if st.session_state.get("lang") == "pl" else "en"


def L(key, **kw):
    return ui(key, _lang(), **kw)


def _S():
    return st.session_state.setdefault("cl_state", {"section": "guide", "preset": "generic", "src": "sample", "uploads": {},
                                                    "maps": {}, "answer": None, "ai": {"used": 0}, "gen": 0})


def go(section="guide"):
    st.session_state.view = "assistant"
    _S()["section"] = section
    st.session_state.pop("cl_section", None)


def render_entry_card():
    with st.container(border=True):
        a, b = st.columns([4, 1.3], vertical_alignment="center")
        with a:
            render_module_card_body(L("nav_cat"), "teal", L("nav_title"), L("nav_text"), wide=True)
        with b:
            st.button(L("nav_open"), type="primary", key="open_assistant", width="stretch", on_click=go, args=("guide",))
            st.button(L("nav_close"), key="open_close", width="stretch", on_click=go, args=("close",))


def _keep(name, default):
    """Widget key whose value survives leaving the section (stored in cl_state)."""
    key = f"cl_w_{name}"
    if key not in st.session_state:
        st.session_state[key] = _S().get(name, default)
    return key


def _store(name):
    _S()[name] = st.session_state[f"cl_w_{name}"]


def _sel(widget, label, options, name, default, fmt=str, **kw):
    key = _sticky(_keep(name, default))
    if st.session_state[key] not in options:
        st.session_state[key] = default if default in options else options[0]
    return _remember(key, widget(label, options, key=key, format_func=fmt, on_change=_store, args=(name,), **kw))


def _sticky(key):
    """Selectboxes keep their selection by label; re-apply it after a language switch."""
    ss, lang = st.session_state, _lang()
    mark, shadow = f"_clm_{key}", f"_cls_{key}"
    if ss.get(mark) not in (None, lang) and shadow in ss:
        ss[key] = ss[shadow]
    ss[mark] = lang
    return key


def _remember(key, value):
    st.session_state[f"_cls_{key}"] = value
    return value


def _sb(where, label, options, key, **kw):
    options = list(options)
    _sticky(key)
    if key in st.session_state:
        kw.pop("index", None)
    return _remember(key, where.selectbox(label, options, key=key, **kw))


def _table(df, height=None):
    kw = {"height": height} if height else {}
    st.dataframe(df, hide_index=True, width="stretch", **kw)


def _kpis(items):
    if items:
        for c, (k, v) in zip(st.columns(len(items)), items):
            c.metric(k, v)


# ------------------------------------------------------------------ data
def _run():
    S = _S()
    if S["src"] == "upload":
        frames, present, maps = {}, {}, {}
        for k, (_, raw) in S["uploads"].items():
            m = {f: c for f, c in S["maps"].get(k, {}).items() if c}
            if not FL.missing(m, k):
                frames[k], present[k], maps[k] = raw, set(m), m
        if not frames:
            return None
        sig = json.dumps([S["preset"], S.get("period"), S.get("country", ""), maps, [S["uploads"][k][0] for k in frames], S["gen"]], sort_keys=True, default=str)
        if S.get("sig") != sig:
            norm = {k: FL.normalize(frames[k], k, maps[k]) for k in frames}
            ps = E.periods(norm)
            dflt = E.default_period(norm)
            per = S.get("period") if S.get("period") in ps else dflt
            S["periods"], S["dflt_period"] = ps, dflt
            S["run"] = E.run_close(norm, present, per, S["preset"], maps, S.get("country", ""))
            S["sig"] = sig
    else:
        sig = f"sample|{S['preset']}|{S['gen']}"
        if S.get("sig") != sig:
            S["run"] = E.run_close(preset=S["preset"])
            S["sig"] = sig
    return S["run"]


def _guide_run():
    run = _run()
    if run is None:
        S = _S()
        if "fallback" not in S:
            S["fallback"] = E.run_close()
        return S["fallback"]
    return run


# ------------------------------------------------------------------ page
def render(navigate):
    S, lang = _S(), _lang()
    st.button(L("back"), key="cl_back", on_click=navigate, args=("dashboard",))
    render_subpage_eyebrow(L("nav_cat"), "teal")
    st.title(L("title"))
    with st.container(border=True):
        st.markdown(L("pitch"))
        st.markdown(f"[in · {L('linkedin')}]({LINKEDIN_URL})")
    if "cl_section" not in st.session_state:
        st.session_state["cl_section"] = S["section"]

    def _chg():
        if st.session_state.get("cl_section"):
            S["section"] = st.session_state["cl_section"]
        else:
            st.session_state["cl_section"] = S["section"]
    st.segmented_control(L("sec_label"), SECTIONS, key="cl_section", format_func=lambda s: ui("sec_" + s, lang), on_change=_chg,
                         label_visibility="collapsed")
    if S["section"] == "close":
        _close_page()
    elif S["section"] == "sql":
        run = _run()
        if run is None:
            st.info(L("no_data"))
            st.button(L("nav_close"), key="cl_to_close", on_click=go, args=("close",))
        else:
            _sql_page(run)
    else:
        _guide_page(navigate)
    st.divider()
    st.markdown(f"{L('closing')} [{L('linkedin')}]({LINKEDIN_URL})")
    st.caption(f"{L('footer')} · v{__version__}")


# ------------------------------------------------------------------ guide
def _ask(tool, args):
    _S()["answer"] = {"mode": "guided", "calls": [(tool, dict(args))]}


def _open(page, navigate):
    if page in ("close", "sql"):
        go(page)
    else:
        navigate(page)


def _quote(text):
    """The visitor's request, shown as a discreet quote above the answer."""

    return ("<div style='border-left:3px solid #38BDF8;padding:2px 0 2px 12px;margin:4px 0 10px;color:#334155;"
            "font-style:italic'>" + html.escape(str(text)) + "</div>")


def _tool_label(tool, args):
    try:
        label = GD.label(tool, args, _lang())
    except (KeyError, ValueError, TypeError):
        label = tool
    company = (args or {}).get("company")
    return f"{label} ({company})" if company and company not in label else label


def _guide_page(navigate):
    S, lang = _S(), _lang()
    run = _guide_run()
    server = AI.load_config("", st.secrets)
    cfg = AI.load_config(S.get("vkey", ""), st.secrets)
    left = AI.remaining(cfg, S["ai"]["used"]) if cfg.key else 0
    ai_on = bool(cfg.key) and left > 0 and not S.get("ai_failed")

    if cfg.key and left <= 0:
        st.warning(L("ai_limit"))
    elif cfg.key and S.get("ai_failed"):
        st.warning(L("ai_error"))
        st.button(L("ai_retry"), key="cl_ai_retry", on_click=lambda: S.update(ai_failed=False))
    if ai_on:
        st.info(L("mode_ai", model=cfg.model))
        with st.form("cl_ai_form", clear_on_submit=True):
            c_in, c_send = st.columns([6, 1], vertical_alignment="bottom")
            q = c_in.text_input(L("ai_input"), max_chars=AI.MAX_CHARS, key="cl_ai_q")
            sent = c_send.form_submit_button(L("ai_send"), type="primary", width="stretch")
        privacy = L("ai_key_help") if cfg.visitor_key else L("ai_privacy")
        st.caption(L("ai_left", n=left) + " · " + privacy)
        if sent and not q.strip():
            S["ai_empty"] = True
        elif sent:
            S["ai_empty"] = False
            with st.spinner(L("ai_wait")):
                r = AI.route(run, q, cfg, S["ai"], lang)
            if r.status == "error":
                S["ai_failed"] = True
                S["ai_last_q"] = q.strip()
            elif r.status == "limit":
                S["ai_limited"] = True
            elif r.status in ("ok", "unsupported"):
                S["answer"] = {"mode": "ai", "q": q.strip(), "calls": r.calls}
            st.rerun()
        if S.get("ai_empty"):
            st.caption(L("ai_empty"))
    else:
        st.caption("ℹ️ " + L("mode_guided"))
        if S.get("ai_failed") and S.get("ai_last_q"):
            st.markdown(_quote(S["ai_last_q"]), unsafe_allow_html=True)

    def _show_answer():
        ans = S.get("answer")
        if ans:
            if ans["mode"] == "ai":
                st.markdown(_quote(ans["q"]), unsafe_allow_html=True)
                if not ans["calls"]:
                    st.info(L("ai_unsupported"))
                else:
                    st.caption(L("ai_tools") + ": " + " · ".join(_tool_label(t, a) for t, a in ans["calls"]))
            for n, (tool, args) in enumerate(ans["calls"]):
                try:
                    a = GD.call(run, tool, args, lang)
                except (KeyError, ValueError):
                    st.info(L("ai_unsupported"))
                    continue
                _answer(a, n, run, navigate)
        else:
            render_section_header(L("about_title"))
            st.write(L("about"))
            with st.expander(L("modules_title"), expanded=True):
                st.markdown("\n".join(f"- **{L('m_' + m)}** – {L('d_' + m)}" for m in [*GD.MODULES, "close", "sql"]))

    # An AI answer is shown right under the input; guided answers stay below the prepared prompts.
    ai_answer = bool(S.get("answer")) and S["answer"].get("mode") == "ai"
    if ai_answer:
        _show_answer()

    render_section_header(L("prompts_title"))
    cols = st.columns(3)
    for n, (p, (tool, args)) in enumerate(GD.PROMPTS.items()):
        cols[n % 3].button(L("p_" + p), key=f"cl_p_{p}", width="stretch", on_click=_ask, args=(tool, args))

    def _pick():
        m = st.session_state.get("cl_pick")
        if m:
            _ask("module", {"module": m})
            st.session_state["cl_pick"] = None
    st.selectbox(L("pick_module"), list(GD.MODULES), index=None, placeholder=L("pick_ph"), key="cl_pick",
                 format_func=lambda m: ui("m_" + m, lang), on_change=_pick)

    if not ai_answer:
        _show_answer()

    if not server.key:
        with st.expander(L("ai_box")):
            def _setkey():
                S["vkey"] = st.session_state.get("cl_vkey", "").strip()
                S["ai_failed"] = False
            if "cl_vkey" not in st.session_state:
                st.session_state["cl_vkey"] = S.get("vkey", "")
            st.text_input(L("ai_key"), type="password", key="cl_vkey", on_change=_setkey, help=L("ai_key_help"))
            st.caption(L("ai_key_help"))


_SOURCES = {
    "vat_mapper.pipeline": "src_mapping", "vat_mapper.vatid.lines": "src_vatid", "vat_mapper.cn.nomenclature": "src_cn8",
    "vat_mapper.sync.engine": "src_sync", "vat_mapper.esl.engine": "src_esl", "vat_mapper.intrastat.pipeline": "src_intrastat",
    "vat_mapper.regression": "src_regression", "vat_mapper.assess.engine": "src_assess",
    "vat_mapper.close.engine": "src_close", "vat_mapper.close.governance": "src_gov",
}


def _source_label(src):
    if src in _SOURCES:
        return L(_SOURCES[src])
    if src.startswith("DuckDB"):
        table = src.split("·")[-1].strip()
        kind = R.TABLE_KIND.get(table)
        if kind:
            return L("src_sql", t=L("k_" + kind))
        if table in Q.QUERIES:
            return L("src_sql", t=Q.QUERIES[table]["title"][idx(_lang())])
        return L("src_sql", t=table.replace("_", " "))
    return src


def _answer(a, n, run, navigate):
    lang = _lang()
    with st.container(border=True):
        st.subheader(a.title)
        st.write(a.text)
        if a.note:
            st.info(a.note)
        if a.kpis:
            st.caption(L("result_on" if run.is_sample or a.own_sample else "result_up") + (f" · {L('source')}: {_source_label(a.source)}" if a.source else ""))
        if a.tool == "close" and any(c not in run.workflow.closed for c in run.companies):
            st.info(L("ck_pointer"))
        _kpis(a.kpis)
        for cap, df in a.tables:
            if cap:
                st.markdown(f"**{cap}**")
            if df.empty:
                st.caption(L("sql_empty"))
            else:
                _table(df)
        if a.sql:
            with st.expander(L("sql_code")):
                st.code(a.sql, language="sql")
        c1, c2 = st.columns(2)
        if a.page:
            c1.button(L("open_module"), key=f"cl_open_{n}", on_click=_open, args=(a.page, navigate), width="stretch")
        if a.next:
            c2.button(f"{L('next')}: {GD.label(*a.next, lang)} →", key=f"cl_next_{n}", type="primary", on_click=_ask, args=a.next, width="stretch")


# ------------------------------------------------------------------ close
@st.cache_data(show_spinner=False)
def _template(kind, preset, lang):
    return FL.to_external(SM.localize(SM.load()[kind], lang), kind, preset).to_csv(index=False).encode("utf-8-sig")


def _uploads():
    S, lang = _S(), _lang()
    st.caption(L("upload_note", n=FL.MAX_ROWS))
    st.caption(L("sign_note"))
    for col, k in zip(st.columns(3), FL.KINDS):
        with col:
            up = st.file_uploader(L("k_" + k), type=["csv", "txt", "xlsx", "xls"], key=f"cl_up_{k}_{S['gen']}")
            st.download_button(L("tpl", k=L("k_" + k)), _template(k, S["preset"], lang), f"{k}_template_{S['preset']}.csv", "text/csv",
                               key=f"cl_tpl_{k}", width="stretch", on_click="ignore")
            if up is not None:
                data = up.getvalue()
                dig = hashlib.md5(data).hexdigest()
                if S["uploads"].get(k, ("",))[0] != dig:
                    try:
                        raw, _ = read_table(data, up.name)
                        S["uploads"][k] = (dig, raw.head(FL.MAX_ROWS))
                        S["maps"][k] = FL.propose(raw.head(FL.MAX_ROWS), k, S["preset"])
                        S.setdefault("big", {})[k] = len(raw) > FL.MAX_ROWS
                    except Exception as exc:
                        st.error(L("read_err", e=exc))
            elif k in S["uploads"]:
                st.caption(f"✓ {L('k_' + k)} ({len(S['uploads'][k][1])})")
            if S.get("big", {}).get(k) and k in S["uploads"]:
                st.warning(L("too_many", n=FL.MAX_ROWS))
    for k, (dig, raw) in S["uploads"].items():
        m = S["maps"][k]
        miss = FL.missing(m, k)
        if miss:
            st.error(L("missing_cols", k=L("k_" + k), c=", ".join(FL.label(k, f, S["preset"], lang) for f in miss)))
        with st.expander(L("colmap", k=L("k_" + k), n=len([v for v in m.values() if v])), expanded=bool(miss) or S["preset"] == FL.OTHER):
            opts = [""] + [str(c) for c in raw.columns]
            grid = st.columns(4)
            for n, f in enumerate(FL.SCHEMAS[k]):
                key = f"cl_map_{k}_{dig[:8]}_{f}"
                cur = m.get(f, "")
                v = grid[n % 4].selectbox(FL.label(k, f, S["preset"], lang), opts, index=opts.index(cur) if cur in opts else 0, key=key,
                                          format_func=lambda c: c or ui("none", lang))
                m[f] = v


def _act(fn, *a, **kw):
    """Run a governance action from a callback and remember the outcome."""
    S = _S()
    try:
        res = fn(*a, **kw)
        S["flash"] = ("ok", res if isinstance(res, str) else "UPDATED")
    except G.GovernanceError as exc:
        S["flash"] = ("err", exc.args[0])


def _who():
    # language-neutral identity so that switching language cannot create a second approver
    return "Tom Keller" if _S().get("rev") == "rev2" else "Anna Berg"


def _close_page():
    S, lang = _S(), _lang()
    with st.container(border=True):
        c1, c2, c3 = st.columns([3, 2.4, 1.4])
        _sel(c1.selectbox, L("erp"), FL.PRESET_KEYS, "preset", "generic", lambda k: FL.preset_label(k, lang))
        _sel(c2.radio, L("src"), ["sample", "upload"], "src", "sample", lambda s: ui("src_" + s, lang), horizontal=True)
        if S["src"] == "sample":
            c3.selectbox(L("period"), [SM.PERIOD], key="cl_per_s", disabled=True)
            st.info(L("sample_note"))
        else:
            _uploads()
            _run()
            if S.get("periods") and S["uploads"]:
                _sel(c3.selectbox, L("period"), S["periods"], "period", S["dflt_period"])
            d1, d2 = st.columns([2, 1], vertical_alignment="bottom")
            _sel(d1.selectbox, L("def_country"), [""] + list_countries(), "country", "", lambda c: c or ui("none", lang), help=L("def_country_help"))
            d2.button(L("reset"), key="cl_clear", on_click=lambda: S.update(uploads={}, maps={}, big={}, gen=S["gen"] + 1), width="stretch")
    run = _run()
    if run is None:
        st.info(L("no_data"))
        return
    wf = run.workflow
    with st.container(border=True):
        c1, c2, c3, c4 = st.columns([3, 2, 1.2, 1.5], vertical_alignment="bottom")
        _sel(c1.selectbox, L("reviewer"), ["rev1", "rev2"], "rev", "rev1", lambda r: ui(r, lang), help=L("reviewer_help"))
        tkey = f"cl_thr_{abs(hash(S['sig']))}"
        c2.number_input(L("threshold"), min_value=0.0, value=float(wf.threshold), step=1000.0, key=tkey, help=L("threshold_help"))
        c3.button(L("apply"), key="cl_thr_apply", on_click=lambda: _act(wf.set_threshold, st.session_state[tkey], _who()), width="stretch")
        c4.button(L("reset"), key="cl_reset", on_click=lambda: S.update(gen=S["gen"] + 1), width="stretch")
    fl = S.pop("flash", None)
    if fl:
        (st.success if fl[0] == "ok" else st.error)(L("saved", s=R.st_(fl[1], lang)) if fl[0] == "ok" else L(fl[1]))

    render_section_header(L("panel"), run.period)
    bl = run.blockers()
    _kpis([(L("kp_companies"), str(len(run.companies))), (L("kp_steps"), f"{sum(s.status != 'SKIPPED' for s in run.steps)}/{len(run.steps)}"),
           (L("kp_blockers"), str(len(bl))), (L("kp_queue"), str(sum(p.status in (G.PENDING, G.AWAITING_SECOND) for p in wf.proposals)))])
    _table(R.panel(run, lang))
    st.markdown(f"**{L('blocking')}**")
    if bl:
        _table(R.blockers(run, lang))
    else:
        st.success(L("no_block"))
    if run.companies:
        cols = st.columns(min(4, len(run.companies)))
        for n, c in enumerate(run.companies):
            with cols[n % len(cols)]:
                if c in wf.closed:
                    st.success(L("closed_by", c=c, w=wf.closed[c]))
                else:
                    blocked = any(b["company_code"] == c for b in bl)
                    st.button(("🔒 " if blocked else "") + L("close_btn", p=run.period, c=c), key=f"cl_close_{c}", type="secondary" if blocked else "primary", disabled=blocked,
                              on_click=lambda c=c: _act(lambda: (run.close_period(c, _who()), "CLOSED")[1]), width="stretch")

    _checklist(run)

    labels = [L(t) for t in ("t_steps", "t_queue", "t_gl", "t_dec", "t_input", "t_audit")]
    jump = S.pop("tab_jump", None)
    if jump:
        st.session_state["cl_tabs"] = L(jump)
    tabs = st.tabs(labels, key="cl_tabs", on_change="rerun")
    with tabs[0]:
        _table(R.steps(run, lang))
    with tabs[1]:
        _queue(run)
    with tabs[2]:
        _gl(run)
    with tabs[3]:
        _decisions(run)
    with tabs[4]:
        for k in run.frames:
            st.markdown(f"**{L('k_' + k)}**")
            _table(R.inputs(run, k, lang))
    with tabs[5]:
        st.write(L("gov_text"))
        st.markdown(f"**{L('gov_title')}**")
        _table(R.permissions(lang))
        st.markdown(f"**{L('audit_title')}**")
        _table(R.audit(run, lang).iloc[::-1], 360)
        stamp = (S["sig"], len(wf.audit), lang)
        if S.get("xlsx", (None,))[0] != stamp:
            S["xlsx"] = (stamp, R.excel(run, lang))
        st.download_button(L("dl_xlsx"), S["xlsx"][1], f"month_end_close_{run.period}.xlsx", XLSX, key="cl_xlsx", type="primary", on_click="ignore")


def _jump(tab, prop=None, item=None):
    S = _S()
    S["tab_jump"] = tab
    if prop:
        S["pick_prop"] = prop
    if item:
        S["pick_item"] = item


def _switch_reviewer():
    S = _S()
    S["rev"] = "rev1" if S.get("rev") == "rev2" else "rev2"
    st.session_state["cl_w_rev"] = S["rev"]


_CK_ICON = {"done": "✅", "next": "▶️", "todo": "○", "closed": "✅"}


def _checklist(run):
    lang = _lang()
    companies = CK.companies_to_show(run)
    render_section_header(L("ck_title"))
    if not companies:
        st.success(L("ck_all_closed", p=run.period))
        return
    st.caption(L("ck_intro"))
    me = _who()
    for c in companies:
        ck = CK.company_checklist(run, c)
        head = L("ck_company_ready", c=c) if ck["ready"] else L("ck_company", c=c, n=ck["blockers"])
        with st.expander(head, expanded=True):
            if ck["limit"]:
                st.warning(L("ck_limit", n=ck["limit"]))
            for n, s in enumerate(ck["steps"], 1):
                state = s["state"]
                text = f"{_CK_ICON[state]} **{n}. {L('ck_s_' + s['key'])}**"
                tail = []
                if s["key"] != "close" and s["count"]:
                    tail.append(L("ck_left", n=s["count"]))
                if s["key"] == "approve" and ck["rejected"]:
                    tail.append(L("ck_rejected", n=len(ck["rejected"])))
                tail.append(L("ck_done") if state in ("done", "closed") else L("ck_" + state))
                line = text + "  \n" + " · ".join(tail)
                if state == "next":
                    with st.container(border=True):
                        st.markdown(line)
                        _checklist_actions(run, c, ck, s["key"], me)
                else:
                    st.markdown(line)


def _checklist_actions(run, c, ck, key, me):
    lang = _lang()
    if key in ("approve", "second"):
        ids = ck["rejected"] + ck["pending"] if key == "approve" else ck["second"]
        cols = st.columns([1.4, 1.6, 2])
        cols[0].button(L("ck_go_queue"), key=f"ck_q_{c}", type="primary", width="stretch", on_click=_jump,
                       args=("t_queue", ids[0] if ids else None))
        if key == "second":
            first = ck["first_approvers"]
            if first:
                st.caption(L("ck_first", w=", ".join(first)))
            if me in first:
                other = "rev1" if _S().get("rev") == "rev2" else "rev2"
                st.caption(L("ck_you_first", w=me))
                cols[1].button(L("ck_switch", w=ui("rev" + other[-1], lang)), key=f"ck_sw_{c}", width="stretch", on_click=_switch_reviewer)
    elif key == "explain":
        st.button(L("ck_go_gl"), key=f"ck_gl_{c}", type="primary", on_click=_jump, args=("t_gl", None, ck["items"][0] if ck["items"] else None))
    elif key == "close":
        st.button(L("close_btn", p=run.period, c=c), key=f"ck_close_{c}", type="primary",
                  on_click=lambda c=c: _act(lambda: (run.close_period(c, _who()), "CLOSED")[1]))


def _queue(run):
    lang, i, wf = _lang(), idx(_lang()), run.workflow
    st.caption(L("queue_help"))
    if not wf.proposals:
        st.success(L("queue_empty"))
        return
    _table(R.queue(run, lang))
    by = {p.id: p for p in wf.proposals}
    order = sorted(by, key=lambda x: (by[x].severity != "ERROR", x))
    key = f"cl_prop_{abs(hash(_S()['sig']))}"
    want = _S().pop("pick_prop", None)
    if want in order:
        st.session_state[key] = want
    pid = _sb(st, L("pick_prop"), order, key=key, format_func=lambda x: f"{x} · {by[x].company_code} · {by[x].document} · {R.st_(by[x].status, lang)}")
    p = by[pid]
    with st.container(border=True):
        st.markdown(f"**{p.id} · {R.st_(p.severity, lang)} · {R.st_(p.status, lang)}** — {L('needs', a=len(p.approvals), n=wf.required(p))}"
                    + (f" ({p.decided_by})" if p.decided_by else ""))
        st.markdown(f"**{L('c_issue')}:** {p.issue[i]}")
        st.markdown(f"**{L('c_fix')}:** {p.fix[i]}")
        st.markdown(f"**{L('c_field')}:** {run.flabel(p.field_kind, p.field, lang)} · **{L('c_amount')}:** {p.amount:,.2f} · **{L('c_rule')}:** \x60{p.rule}\x60")
        st.caption(f"{L('c_agent')}: {L('m_' + p.agent)} · {L('c_evidence')}: {p.evidence}")
        ck = f"cl_cmt_{pid}"
        if p.status in (G.PENDING, G.AWAITING_SECOND):
            st.text_input(L("comment"), key=ck, max_chars=300)
            a, b, _ = st.columns([1, 1, 3])
            a.button(L("approve"), key="cl_approve", type="primary", width="stretch", on_click=lambda: _act(wf.approve, pid, _who(), st.session_state.get(ck, "")))
            b.button(L("reject"), key="cl_reject", width="stretch", on_click=lambda: _act(wf.reject, pid, _who(), st.session_state.get(ck, "")))
        else:
            st.button(L("reopen"), key="cl_reopen", on_click=lambda: _act(wf.reopen, pid, _who()))


def _sql_block(run, key, prefix, expanded=False):
    lang = _lang()
    q = Q.QUERIES[key]
    df = run.workspace(lang).named(key, Q.ROW_LIMIT)
    st.markdown(f"**{q['title'][idx(lang)]}**")
    st.caption(q["explain"][idx(lang)])
    if df.empty:
        st.info(L("sql_empty"))
    else:
        _table(R.sql_view(run, df, lang))
    with st.expander(L("sql_code"), expanded=expanded):
        st.code(Q.code(key, lang), language="sql")
    _downloads(df, Q.code(key, lang), key, prefix)


def _downloads(df, sql, name, prefix):
    a, b, _ = st.columns([1.3, 1, 2])
    a.download_button(L("dl_csv"), R.safe_csv(df), f"{name}.csv", "text/csv", key=f"{prefix}_{name}_csv", on_click="ignore", width="stretch")
    b.download_button(L("dl_sql"), sql + ";\n", f"{name}.sql", "text/plain", key=f"{prefix}_{name}_sql", on_click="ignore", width="stretch")


def _gl(run):
    lang = _lang()
    if "gl" not in run.present:
        st.info(L("skip_no_gl"))
        return
    st.caption(L("sign_note"))
    skipped = [s for s in run.steps if s.key == "gl" and s.status == "SKIPPED"]
    for s in skipped:
        st.info(f"{s.company_code}: {L(s.reason)}")
    full = "vat" in run.present and "vat_amount" in run.present["vat"]
    if full:
        _sql_block(run, "gl_summary", "gl")
    _gl_items(run)
    if full:
        st.divider()
        _sql_block(run, "gl_documents", "gl")


def _gl_items(run):
    lang = _lang()
    st.markdown(f"#### {L('gl_items')}")
    items = run.open_items(lang)
    if items.empty:
        st.success(L("gl_none"))
        return
    _table(R.sql_view(run, items, lang))
    by = {r["item_id"]: r for r in items.to_dict("records")}
    order = list(by)
    ikey = f"cl_item_{abs(hash(_S()['sig']))}"
    want = _S().pop("pick_item", None)
    if want in order:
        st.session_state[ikey] = want
    iid = _sb(st, L("pick_item"), order, key=ikey,
                       format_func=lambda x: f"{x} · {by[x]['company_code']} · {by[x]['document_no']} · {by[x]['amount']:,.2f} · {R.st_(by[x]['close_check'], lang)}")
    r = by[iid]
    with st.form(f"cl_item_form_{iid}_{lang}_{len(run.workflow.audit)}"):
        expl = st.text_area(L("c_explanation"), r["explanation"], max_chars=500)
        a, b = st.columns(2)
        owner = a.text_input(L("c_owner"), r["owner"], max_chars=80)
        sts = ["open", "in_progress", "explained"]
        status = b.selectbox(L("c_status"), sts, index=sts.index(r["status"]) if r["status"] in sts else 0, format_func=lambda s: R.st_(s, lang))
        if st.form_submit_button(L("save"), type="primary"):
            ch = {"owner": owner, "status": "explained" if expl.strip() and not r["explanation"].strip() and status == "open" else status}
            if expl.strip() != r["explanation"].strip():
                ch["explanation"] = expl
            _act(run.workflow.edit_item, iid, r["company_code"], _who(), **ch)
            st.rerun()
    with st.expander(L("sql_code")):
        st.code(Q.code("open_items", lang), language="sql")


def _decisions(run):
    lang, i = _lang(), idx(_lang())
    st.caption(L("dec_help"))
    if not run.decisions:
        st.info(L("sql_empty"))
        return
    a, b, c = st.columns(3)
    comp = _sb(a, L("company"), [""] + run.companies, key="cl_d_c", format_func=lambda x: x or ui("all", lang))
    step = _sb(b, L("c_step"), [""] + list(E.STEPS), key="cl_d_s", format_func=lambda x: ui("m_" + x, lang) if x else ui("all", lang))
    only = c.checkbox(L("only_issues"), key="cl_d_o")
    items = [d for d in run.decisions if (not comp or d["company_code"] == comp) and (not step or d["step"].key == step) and (not only or not d["ok"])][:1000]
    if not items:
        st.info(L("sql_empty"))
        return
    _table(R.decisions(run, lang, items), 320)
    if st.session_state.get("cl_d_i", 0) >= len(items):
        st.session_state["cl_d_i"] = 0
    n = st.selectbox(L("pick_dec"), range(len(items)), key="cl_d_i",
                     format_func=lambda n: f"{items[n]['company_code']} · {items[n]['document']} · {items[n]['rule']}")
    d = items[n]
    with st.container(border=True):
        st.markdown(f"**{L('c_rule')}:** \x60{d['rule']}\x60 → **{d['outcome'][i]}**")
        st.markdown(f"**{L('c_fields')}:** \x60{d['fields']}\x60")
        st.markdown(f"**{L('c_text')}:** {d['text'][i]}")
        st.markdown(f"**{L('c_legal')}:** {d['legal'][i] or L('no_legal')}")


# ------------------------------------------------------------------ sql
def _sql_page(run):
    lang = _lang()
    st.write(L("sql_intro", n=Q.ROW_LIMIT))
    if run.is_sample:
        st.caption(L("sample_note"))
    avail = Q.available(run.present)
    render_section_header(L("sql_checks"))
    if avail:
        key = _sb(st, L("sql_pick"), avail, key="cl_sql_pick", format_func=lambda k: Q.QUERIES[k]["title"][idx(lang)])
        _sql_block(run, key, "sql", expanded=True)
    else:
        st.info(L("sql_none"))
    render_section_header(L("adhoc"))
    tables = [t for t, k in R.TABLE_KIND.items() if k in run.present]
    with st.container(border=True):
        t = _sb(st, L("table"), tables, key="cl_x_t", format_func=lambda t: f"{t} · {ui('k_' + R.TABLE_KIND[t], lang)}")
        cols = list(Q.TABLES[t])
        fmt = lambda c: f"{c} · {R.col_label(run, c, lang, R.TABLE_KIND[t])}" if c else ui("none", lang)
        ck = _sticky(f"cl_x_c_{t}")
        chosen = _remember(ck, st.multiselect(L("columns"), cols, key=ck, format_func=fmt, **({} if ck in st.session_state else {"default": cols[:6]})))
        filters = []
        for n in (1, 2):
            a, b, c = st.columns([3, 1.2, 2])
            fc = _sb(a, L("filter", n=n), [""] + cols, key=f"cl_x_f{n}_{t}", format_func=fmt)
            op = _sb(b, L("op"), list(Q.OPERATORS), key=f"cl_x_o{n}_{t}", format_func=lambda o: ui("op_contains", lang) if o == "contains" else o)
            val = c.text_input(L("fval"), key=f"cl_x_v{n}_{t}", max_chars=100)
            if fc and val.strip():
                filters.append({"column": fc, "op": op, "value": val.strip()})
        a, b, c, d = st.columns([2, 2.5, 1.3, 1.3], vertical_alignment="bottom")
        agg = a.checkbox(L("agg"), key="cl_x_agg")
        opts = [""] + (chosen or cols)
        ok_ = _sticky(f"cl_x_ord_{t}")
        if st.session_state.get(ok_, "") not in opts:
            st.session_state[ok_] = ""
        order = _sb(b, L("order"), opts, key=ok_, format_func=fmt)
        desc = c.checkbox(L("desc"), key="cl_x_desc")
        lim = d.number_input(L("limit"), 1, Q.ROW_LIMIT, 100, key="cl_x_lim")
    spec = {"table": t, "columns": chosen, "filters": filters, "aggregate": agg, "order_by": order, "descending": desc, "limit": int(lim)}
    try:
        shown, df = Q.extract(run.workspace(lang), **spec)
        st.caption(GD.explain_extract(spec, lang))
        st.code(shown, language="sql")
        if df.empty:
            st.info(L("sql_empty"))
        else:
            _table(R.sql_view(run, df, lang, t, translate=False))
        _downloads(df, shown, "extract", "x")
    except Q.SqlRejected as exc:
        st.error(L("sql_err", e=exc))
    st.download_button(L("dl_pack"), Q.sql_pack(run.sql_tables(lang), lang), "vat_close_sql_pack.zip", "application/zip", key="cl_pack",
                       type="primary", on_click="ignore")
