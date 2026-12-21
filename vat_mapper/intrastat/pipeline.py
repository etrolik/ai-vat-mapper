"""End-to-end Intrastat pipeline and the sample run."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd

from vat_mapper.intrastat.checks import ROOT_CAUSES, add_national_value, validate_lines
from vat_mapper.intrastat.completeness import normalize_reported, reconcile
from vat_mapper.intrastat.decision import decide_lines, decision_summary, localize
from vat_mapper.intrastat.mass import DEFAULT_ABS_KG, DEFAULT_PCT, derive_mass, mass_findings, mass_summary
from vat_mapper.intrastat.declaration import build_declaration
from vat_mapper.intrastat.reconcile import reconcile_esl, reconcile_vat_return
from vat_mapper.intrastat.reference import DATA_DIR
from vat_mapper.intrastat.schema import normalize_lines, read_any
from vat_mapper.intrastat.thresholds import check_thresholds

SAMPLE_LINES = DATA_DIR / "sample_intrastat_lines.csv"
SAMPLE_ESL = DATA_DIR / "sample_esl.csv"
SAMPLE_VAT = DATA_DIR / "sample_vat_return.csv"
SAMPLE_REPORTED = DATA_DIR / "sample_reported_lines.csv"
SAMPLE_PRIOR_YEAR = {("PL", "arrival"): 7_500_000.0, ("DE", "arrival"): 1_200_000.0}


@dataclass
class IntrastatResult:
    lines: pd.DataFrame
    findings: pd.DataFrame
    thresholds: pd.DataFrame
    declaration: pd.DataFrame
    esl_recon: pd.DataFrame | None = None
    vat_recon: pd.DataFrame | None = None
    input_errors: list[str] = field(default_factory=list)
    input_warnings: list[str] = field(default_factory=list)
    decisions: pd.DataFrame | None = None          # count of lines per country, flow and decision (EN labels)
    mass: pd.DataFrame | None = None               # reported vs expected kg per country and flow
    completeness: dict = field(default_factory=dict)  # invoices, coverage, kg_invoices, kg_cn8, kg_lines, reported

    @property
    def ok(self) -> bool:
        return not self.input_errors

    @property
    def root_cause_summary(self) -> pd.DataFrame:
        f = self.findings
        rows = []
        for cause in ROOT_CAUSES:
            sub = f[f["root_cause"] == cause]
            rows.append({"root_cause": cause, "errors": int((sub["severity"] == "ERROR").sum()),
                         "warnings": int((sub["severity"] == "WARNING").sum()), "infos": int((sub["severity"] == "INFO").sum()),
                         "lines": int(sub["row_id"].nunique()),
                         "top_checks": ", ".join(sub["check_id"].value_counts().head(4).index)})
        th = self.thresholds
        if th is not None and not th.empty:
            obligated = th[th["obligation"].str.startswith("Obligated")]
            rows[-1]["infos"] += len(th)
            rows[-1]["top_checks"] = "; ".join(f"{r.reporting_country} {r.flow}: {r.obligation}" for r in obligated.itertuples()) or "no obligation triggered"
        return pd.DataFrame(rows)


def run_intrastat(raw: pd.DataFrame, esl: pd.DataFrame | None = None, vat_return: pd.DataFrame | None = None,
                  prior_year=None, exclude_errors: bool = False, reported: pd.DataFrame | None = None,
                  mass_abs_kg: float = DEFAULT_ABS_KG, mass_pct: float = DEFAULT_PCT,
                  invoice_abs_kg: float = 1.0, invoice_pct: float = 2.0, vies: dict | None = None) -> IntrastatResult:
    """Run normalisation, flow derivation, checks, net-mass derivation, thresholds, per-line decision, reconciliations
    (ESL, VAT return, reported Intrastat lines) and aggregation. Never raises on bad input data: missing required
    columns are returned in input_errors with empty results."""
    norm = normalize_lines(raw)
    empty = pd.DataFrame()
    if not norm.ok:
        return IntrastatResult(norm.frame, validate_lines(pd.DataFrame()), check_thresholds(empty),
                               build_declaration(empty), None, None, norm.errors, norm.warnings,
                               decision_summary(empty), mass_summary(empty), {})
    lines = derive_mass(norm.frame, mass_abs_kg, mass_pct)
    findings = validate_lines(lines, vies)
    extra = mass_findings(lines)
    errors, warnings = list(norm.errors), list(norm.warnings)
    esl_recon = vat_recon = None
    try:
        esl_recon = reconcile_esl(lines, esl) if esl is not None else None
    except ValueError as exc:
        errors.append(str(exc))
    try:
        vat_recon = reconcile_vat_return(lines, vat_return) if vat_return is not None else None
    except ValueError as exc:
        errors.append(str(exc))
    thresholds = check_thresholds(lines, prior_year)
    enriched = add_national_value(lines).drop(columns=["period"])
    enriched = localize(decide_lines(enriched, findings, thresholds), "en")
    rep_norm = None
    if reported is not None:
        rep_norm, rep_errors = normalize_reported(reported)
        if rep_errors:
            warnings.extend(rep_errors)
            rep_norm = None
    comp = reconcile(enriched, rep_norm, invoice_abs_kg, invoice_pct)
    extra += comp["findings"]
    if rep_norm is not None:
        from vat_mapper.intrastat.completeness import reported_cn8_findings
        extra += reported_cn8_findings(rep_norm)
    if extra:
        findings = pd.concat([findings, pd.DataFrame(extra, columns=findings.columns)], ignore_index=True)
        order = {"ERROR": 0, "WARNING": 1, "INFO": 2}
        findings = findings.sort_values(["severity", "row_id"], key=lambda c: c.map(order) if c.name == "severity" else c,
                                        kind="stable").reset_index(drop=True)
    issues = findings.dropna(subset=["row_id"]).groupby("row_id")["severity"].agg(lambda s: "ERROR" if "ERROR" in set(s) else ("WARNING" if "WARNING" in set(s) else "INFO"))
    enriched["worst_severity"] = enriched["row_id"].map(issues).astype(object).fillna("OK")
    enriched["checks"] = enriched["row_id"].map(findings.dropna(subset=["row_id"]).groupby("row_id")["check_id"].agg(", ".join)).astype(object).fillna("")
    cmp_lines = comp["lines"].set_index("row_id")
    for col in ("line_status", "matched_key", "reported_cn8", "reported_value", "reported_kg"):
        enriched[col] = enriched["row_id"].map(cmp_lines[col]) if col in cmp_lines else None
    completeness = {k: comp[k] for k in ("invoices", "coverage", "kg_invoices", "kg_cn8", "kg_lines", "reported", "have_reported")}
    return IntrastatResult(enriched, findings, thresholds,
                           build_declaration(lines, findings, exclude_errors), esl_recon, vat_recon, errors, warnings,
                           decision_summary(enriched, "en"), mass_summary(enriched), completeness)


def load_reported_sample() -> pd.DataFrame:
    return pd.read_csv(SAMPLE_REPORTED, dtype=str, comment="#")


def load_sample() -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    return read_any(SAMPLE_LINES), pd.read_csv(SAMPLE_ESL, dtype=str, comment="#"), pd.read_csv(SAMPLE_VAT, dtype=str, comment="#")


def run_sample(output_dir: str | Path | None = None) -> tuple[IntrastatResult, Path | None]:
    """Run the full pipeline on the bundled example data; optionally write Excel + CSV to output_dir."""
    from vat_mapper.intrastat.declaration import declaration_csv
    from vat_mapper.intrastat.report import write_intrastat_report

    lines, esl, vat = load_sample()
    result = run_intrastat(lines, esl, vat, prior_year=SAMPLE_PRIOR_YEAR, reported=load_reported_sample())
    path = None
    if output_dir:
        out = Path(output_dir)
        out.mkdir(parents=True, exist_ok=True)
        path = out / "intrastat_sample_report.xlsx"
        write_intrastat_report(result, path)
        (out / "intrastat_sample_declaration.csv").write_bytes(declaration_csv(result.declaration))
    return result, path
