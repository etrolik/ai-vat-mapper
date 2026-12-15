"""Intrastat data-quality, reconciliation and declaration module (EU-27).

Portfolio demo - not legal or tax advice. Pipeline:
    normalize_lines -> validate_lines -> check_thresholds -> reconcile_esl / reconcile_vat_return
    -> build_declaration -> write_intrastat_report
"""

from vat_mapper.intrastat.schema import FIELDS, REQUIRED_FIELDS, normalize_lines
from vat_mapper.intrastat.checks import validate_lines, CHECKS, ROOT_CAUSES
from vat_mapper.intrastat.thresholds import check_thresholds
from vat_mapper.intrastat.reconcile import reconcile_esl, reconcile_vat_return
from vat_mapper.intrastat.declaration import build_declaration, declaration_csv
from vat_mapper.intrastat.report import write_intrastat_report
from vat_mapper.intrastat.pipeline import IntrastatResult, run_intrastat, run_sample

__all__ = [
    "FIELDS", "REQUIRED_FIELDS", "normalize_lines", "validate_lines", "CHECKS", "ROOT_CAUSES",
    "check_thresholds", "reconcile_esl", "reconcile_vat_return", "build_declaration", "declaration_csv",
    "write_intrastat_report", "IntrastatResult", "run_intrastat", "run_sample",
]
