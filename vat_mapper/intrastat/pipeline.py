"""End-to-end Intrastat pipeline and the sample run."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd

from vat_mapper.intrastat.checks import ROOT_CAUSES, add_national_value, validate_lines
from vat_mapper.intrastat.declaration import build_declaration
from vat_mapper.intrastat.reconcile import reconcile_esl, reconcile_vat_return
from vat_mapper.intrastat.reference import DATA_DIR
from vat_mapper.intrastat.schema import normalize_lines, read_any
from vat_mapper.intrastat.thresholds import check_thresholds

SAMPLE_LINES = DATA_DIR / "sample_intrastat_lines.csv"
SAMPLE_ESL = DATA_DIR / "sample_esl.csv"
SAMPLE_VAT = DATA_DIR / "sample_vat_return.csv"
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
                  prior_year=None, exclude_errors: bool = False) -> IntrastatResult:
    """Run normalisation, checks, thresholds, reconciliations and aggregation. Never raises on bad input data:
    missing required columns are returned in input_errors with empty results."""
    norm = normalize_lines(raw)
    empty = pd.DataFrame()
    if not norm.ok:
        return IntrastatResult(norm.frame, validate_lines(pd.DataFrame()), check_thresholds(empty),
                               build_declaration(empty), None, None, norm.errors, norm.warnings)
    lines = norm.frame
    findings = validate_lines(lines)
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
    enriched = add_national_value(lines).drop(columns=["period"])
    issues = findings.groupby("row_id")["severity"].agg(lambda s: "ERROR" if "ERROR" in set(s) else ("WARNING" if "WARNING" in set(s) else "INFO"))
    enriched["worst_severity"] = enriched["row_id"].map(issues).astype(object).fillna("OK")
    enriched["checks"] = enriched["row_id"].map(findings.groupby("row_id")["check_id"].agg(", ".join)).astype(object).fillna("")
    return IntrastatResult(enriched, findings, check_thresholds(lines, prior_year),
                           build_declaration(lines, findings, exclude_errors), esl_recon, vat_recon, errors, warnings)


def load_sample() -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    return read_any(SAMPLE_LINES), pd.read_csv(SAMPLE_ESL, dtype=str, comment="#"), pd.read_csv(SAMPLE_VAT, dtype=str, comment="#")


def run_sample(output_dir: str | Path | None = None) -> tuple[IntrastatResult, Path | None]:
    """Run the full pipeline on the bundled example data; optionally write Excel + CSV to output_dir."""
    from vat_mapper.intrastat.declaration import declaration_csv
    from vat_mapper.intrastat.report import write_intrastat_report

    lines, esl, vat = load_sample()
    result = run_intrastat(lines, esl, vat, prior_year=SAMPLE_PRIOR_YEAR)
    path = None
    if output_dir:
        out = Path(output_dir)
        out.mkdir(parents=True, exist_ok=True)
        path = out / "intrastat_sample_report.xlsx"
        write_intrastat_report(result, path)
        (out / "intrastat_sample_declaration.csv").write_bytes(declaration_csv(result.declaration))
    return result, path
