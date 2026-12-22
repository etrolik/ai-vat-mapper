"""EC Sales List (ESL / VAT-UE / Zusammenfassende Meldung) & 3-way reconciliation (v3.12.0).

Reconciles EU-27 cross-border B2B sales across:
  1. VAT Return (ICS goods, B2B EU services, simplified triangulation)
  2. EC Sales List (categories G, S, T aggregated by counterparty VAT ID)
  3. Intrastat Dispatches (physical goods movements only; services & triangulation excluded)
"""

from vat_mapper.esl.engine import (
    EslFinding,
    EslResult,
    aggregate_esl,
    reconcile_three_way,
    run_esl_check,
)
from vat_mapper.esl.rules import (
    CAT_EXCLUDED,
    CAT_GOODS,
    CAT_SERVICES,
    CAT_TRIANGULATION,
    ESL_FORM_NAMES,
    EU27_COUNTRIES,
    classify_line,
    form_name_for,
)

__all__ = [
    "CAT_EXCLUDED",
    "CAT_GOODS",
    "CAT_SERVICES",
    "CAT_TRIANGULATION",
    "ESL_FORM_NAMES",
    "EU27_COUNTRIES",
    "EslFinding",
    "EslResult",
    "aggregate_esl",
    "classify_line",
    "form_name_for",
    "reconcile_three_way",
    "run_esl_check",
]
