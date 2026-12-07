"""Streamlit web demo of the AI-assisted VAT tax-code mapper.

Run it with:

    streamlit run app.py

What it does (same pipeline as run.py, with a browser interface):
  1. you pick the country module of the reporting entity (PL / DE / IE / ...),
  2. you upload an invoice CSV/XLSX or use the country's sample file,
  3. you run it in MOCK (offline) or OPENAI mode,
  4. you see the table with statuses and flags and download the Excel report.

This is a DEMO for learning. It is not tax advice.
"""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

import pandas as pd
import streamlit as st
from dotenv import load_dotenv

from vat_mapper.catalog import load_catalog
from vat_mapper.countries import GENERIC_SAMPLE, get_country, list_countries
from vat_mapper.llm import build_llm_client
from vat_mapper.pipeline import map_invoices
from vat_mapper.report import results_to_dataframe, write_report
from vat_mapper.validate import MIN_ACCEPT_CONFIDENCE, STATUS_OK

PROJECT_ROOT = Path(__file__).resolve().parent
load_dotenv(PROJECT_ROOT / ".env")

st.set_page_config(page_title="AI-assisted VAT mapper (demo)", page_icon="🧾", layout="wide")

st.title("🧾 AI-assisted VAT tax-code mapper")
st.warning(
    "**Demo for learning – not tax advice.** Invoice lines and tax-code catalogs are fictional / indicative. "
    "Rates and return boxes must be checked against current law before any real use."
)


def _status_style(value: str) -> str:
    """Cell colour for the status column."""
    if value == STATUS_OK:
        return "background-color: #C6EFCE"
    return "background-color: #FFC7CE"


# ---------------------------------------------------------------------------
# Sidebar: settings
# ---------------------------------------------------------------------------
with st.sidebar:
    st.header("Settings")

    codes = list_countries()
    configs = {cc: get_country(cc) for cc in codes}
    labels = {
        cc: f"{cc} – {cfg.name_en}" + (" · detailed" if cfg.return_boxes_verified else " · indicative")
        for cc, cfg in configs.items()
    }
    country_code = st.selectbox(
        f"Country of the reporting entity ({len(codes)} EU modules)",
        codes,
        index=codes.index("PL") if "PL" in codes else 0,
        format_func=lambda cc: labels[cc],
        help="Selects the country module: tax-code catalog, rates, local rules, return boxes. "
        "'detailed' = return boxes checked against the official form; 'indicative' = generic boxes.",
    )
    country = configs[country_code]
    if country.return_boxes_verified:
        st.success(f"Return boxes: VERIFIED ({country.return_name.split(' – ')[0]})")
    else:
        st.warning("Return boxes: INDICATIVE (generic mapping, not checked against the national form)")

    mode_label = st.radio(
        "LLM mode",
        ["Mock (offline, no API)", "OpenAI (real model)"],
        help="Mock needs no key and sends nothing anywhere. OpenAI sends invoice line text to the OpenAI API.",
    )
    mode = "mock" if mode_label.startswith("Mock") else "openai"

    if mode == "openai":
        st.caption(
            "⚠️ Invoice descriptions are sent to the OpenAI API. Use only example data or data you are "
            "allowed to share (GDPR / RODO)."
        )
        typed_key = st.text_input(
            "OPENAI_API_KEY (optional if set in .env)",
            type="password",
            help="Kept only in this running process; never written to disk by this app.",
        )
        if typed_key:
            os.environ["OPENAI_API_KEY"] = typed_key
        if os.getenv("OPENAI_API_KEY"):
            st.success("An API key is available.")
        else:
            st.error("No OPENAI_API_KEY found. Add it in .env or paste it above, or switch to Mock.")

    min_conf = st.slider(
        "Minimum confidence to auto-accept",
        min_value=0.0,
        max_value=1.0,
        value=float(MIN_ACCEPT_CONFIDENCE),
        step=0.05,
        help="Lines below this are flagged 'do weryfikacji ręcznej'.",
    )

# ---------------------------------------------------------------------------
# Country module panel
# ---------------------------------------------------------------------------
with st.expander(f"Country module: {country.name_en} ({country.code}) – rates, return, source", expanded=False):
    st.markdown(f"**Return / reporting:** {country.return_name}")
    st.dataframe(
        pd.DataFrame(country.rates).rename(columns={"rate": "rate %", "label": "label"}),
        hide_index=True,
        width="stretch",
    )
    source = country.rates_source
    st.markdown(f"**Rates source:** {source.get('url', 'n/a')}  \n**Checked on:** {source.get('checked_on', 'n/a')}")
    if source.get("note"):
        st.caption(source["note"])
    changes = source.get("changes_2025_2026") or []
    if changes:
        st.markdown("**Rate changes 2025–2026 (date-dependent rules):**  \n" + "  \n".join(f"- {c}" for c in changes))
    st.markdown(
        f"**Return boxes:** {'✅ verified' if country.return_boxes_verified else '⚠️ indicative (generic)'} – "
        f"{country.return_boxes_note}"
    )
    if country.unverified:
        st.markdown("**Not verified in this module:**  \n" + "  \n".join(f"- {u}" for u in country.unverified))
    st.warning(f"Check before use: {country.check_before_use}")
    catalog = load_catalog(country.catalog_path)
    st.markdown(f"**Tax-code catalog ({len(catalog)} codes):**")
    st.dataframe(
        pd.DataFrame(
            [
                {
                    "code": c.code,
                    "rate %": c.rate,
                    "side": c.side,
                    "treatment": c.treatment,
                    "return boxes": c.return_boxes,
                    "valid": f"{c.valid_from or ''} – {c.valid_to or ''}" if (c.valid_from or c.valid_to) else "",
                    "description": c.description_en,
                }
                for c in catalog.values()
            ]
        ),
        hide_index=True,
        width="stretch",
    )

# ---------------------------------------------------------------------------
# Input data
# ---------------------------------------------------------------------------
st.subheader("1. Invoice lines")
GENERIC_LABEL = "Use the generic EU sample (works for any country)"
COUNTRY_LABEL = f"Use the {country.code} sample file (example data)"
has_own_sample = country.sample_invoices_file != GENERIC_SAMPLE
options = ([COUNTRY_LABEL] if has_own_sample else []) + [GENERIC_LABEL, "Upload my own CSV / XLSX"]
source_choice = st.radio("Data source", options, horizontal=True)

input_path: Path | None = None
if source_choice == COUNTRY_LABEL:
    input_path = country.sample_invoices_path
    st.caption(f"Sample file: `{input_path.relative_to(PROJECT_ROOT)}` – fictional example data.")
elif source_choice == GENERIC_LABEL:
    input_path = PROJECT_ROOT / GENERIC_SAMPLE
    st.caption(
        f"Sample file: `{GENERIC_SAMPLE}` – fictional example data. 'HOME' is replaced by {country.code}, "
        "'EU_OTHER' by another EU country, so the same file runs with every module."
    )
else:
    st.caption(
        "Required columns: invoice_id, line_no, transaction_type (sale/purchase), document_date, supplier_country, "
        "customer_country, b2b_b2c, goods_or_services (goods/services), description, net_amount."
    )
    uploaded = st.file_uploader("Invoice file", type=["csv", "xlsx", "xls"])
    if uploaded is not None:
        suffix = Path(uploaded.name).suffix.lower()
        with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as handle:
            handle.write(uploaded.getvalue())
            input_path = Path(handle.name)

# ---------------------------------------------------------------------------
# Run
# ---------------------------------------------------------------------------
st.subheader("2. Run")
run_clicked = st.button("▶ Map tax codes", type="primary", disabled=input_path is None)

if run_clicked and input_path is not None:
    try:
        client = build_llm_client(mode)
        with st.spinner("Applying rules, asking the LLM layer, validating..."):
            results, _, client = map_invoices(
                invoices_path=input_path,
                country=country,
                llm_client=client,
                min_confidence=min_conf,
                write=False,
            )
            with tempfile.TemporaryDirectory() as tmp:
                report_file = write_report(
                    results, Path(tmp) / "vat_mapping_report.xlsx", llm_mode=client.mode, country=country
                )
                report_bytes = report_file.read_bytes()
        st.session_state["run"] = {
            "country": country.code,
            "mode": client.mode,
            "frame": results_to_dataframe(results, country),
            "boxes_verified": country.return_boxes_verified,
            "excel": report_bytes,
            "sample": source_choice.startswith("Use"),
        }
    except Exception as exc:  # show a friendly message instead of a stack trace
        st.session_state.pop("run", None)
        st.error(f"Could not run the mapping: {exc}")

# ---------------------------------------------------------------------------
# Results
# ---------------------------------------------------------------------------
run = st.session_state.get("run")
if run:
    frame: pd.DataFrame = run["frame"]
    st.subheader("3. Results")
    if run["mode"] == "MOCK":
        st.info("MOCK mode: no AI model was called. Suggestions come from rules plus a small keyword helper.")
    ok_count = int((frame["status"] == STATUS_OK).sum())
    review_count = len(frame) - ok_count
    col1, col2, col3, col4, col5 = st.columns(5)
    col1.metric("Country", run["country"])
    col2.metric("Lines", len(frame))
    col3.metric("Accepted (OK)", ok_count)
    col4.metric("Manual review", review_count)
    col5.metric("Return boxes", "verified" if run.get("boxes_verified") else "indicative")

    show = st.radio("Show", ["All", "Only manual review", "Only OK"], horizontal=True)
    view = frame
    if show == "Only manual review":
        view = frame[frame["status"] != STATUS_OK]
    elif show == "Only OK":
        view = frame[frame["status"] == STATUS_OK]

    columns = ["invoice_id", "description", "net_amount", "rule_treatment", "suggested_tax_code",
               "suggested_rate", "return_boxes", "return_boxes_status", "confidence", "status", "flags"]
    st.dataframe(
        view[columns]
        .style.map(_status_style, subset=["status"])
        .format({"net_amount": "{:,.2f}", "suggested_rate": "{:g}", "confidence": "{:.2f}"}, na_rep=""),
        hide_index=True,
        width="stretch",
    )

    st.download_button(
        "⬇ Download Excel report",
        data=run["excel"],
        file_name=f"vat_mapping_report_{run['country'].lower()}.xlsx",
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )

    with st.expander("Inspect one line (justification and flags)"):
        choice = st.selectbox("Invoice", list(frame["invoice_id"]))
        row = frame[frame["invoice_id"] == choice].iloc[0]
        st.markdown(f"**Description:** {row['description']}")
        st.markdown(f"**Rule engine treatment:** `{row['rule_treatment']}`")
        st.markdown(f"**Suggested code:** `{row['suggested_tax_code']}` ({row['suggested_rate']}%) – boxes: {row['return_boxes']}")
        st.markdown(f"**Justification:** {row['justification']}")
        st.markdown(f"**Flags:** {row['flags'] or '—'}")

    with st.expander("What the LLM layer gets as country context"):
        st.json(get_country(run["country"]).prompt_context())

st.caption("Demo / educational project – not tax advice. Rates and return boxes are indicative: check before use.")
