"""Annual threshold check per reporting country and flow -> obligation status and trigger month."""

from __future__ import annotations

import pandas as pd

from vat_mapper.intrastat.checks import add_national_value
from vat_mapper.intrastat.declaration import eligible_mask
from vat_mapper.intrastat.reference import country_rule

COLUMNS = ["reporting_country", "flow", "currency", "threshold", "threshold_year", "threshold_data_status", "basis",
           "prior_year_value", "cumulative_value", "first_month", "last_month", "triggered_month", "obligation", "note"]


def _prior(prior_year, country: str, flow: str) -> float | None:
    if prior_year is None:
        return None
    if isinstance(prior_year, pd.DataFrame):
        hit = prior_year[(prior_year["reporting_country"] == country) & (prior_year["flow"] == flow)]
        return float(hit["value"].sum()) if not hit.empty else None
    value = prior_year.get((country, flow))
    return None if value is None else float(value)


def check_thresholds(lines: pd.DataFrame, prior_year=None) -> pd.DataFrame:
    """lines: normalised lines. prior_year: {(country, flow): value in national currency} or DataFrame
    with reporting_country, flow, value. Values in national currency; negative lines are ignored."""
    if lines is None or lines.empty:
        return pd.DataFrame(columns=COLUMNS)
    frame = add_national_value(lines)
    frame = frame[eligible_mask(frame)]  # only intra-EU movements of goods count towards the threshold
    frame = frame[frame["flow"].isin(["arrival", "dispatch"]) & frame["period"].notna()]
    frame = frame[frame["value_nat"].fillna(0) > 0]
    rows = []
    for (country, flow), grp in frame.groupby(["reporting_country", "flow"]):
        rule = country_rule(country)
        monthly = grp.groupby("period")["value_nat"].sum().sort_index()
        cumulative = monthly.cumsum()
        prior = _prior(prior_year, country, flow)
        base = {"reporting_country": country, "flow": flow, "cumulative_value": round(float(cumulative.iloc[-1]), 2),
                "first_month": monthly.index[0], "last_month": monthly.index[-1], "prior_year_value": prior,
                "triggered_month": None, "note": ""}
        if rule is None:
            rows.append({**base, "currency": None, "threshold": None, "threshold_year": None, "threshold_data_status": "unknown country",
                         "basis": "", "obligation": "Unknown - not an EU-27 reporting country"})
            continue
        threshold = rule["arrivals_threshold"] if flow == "arrival" else rule["dispatches_threshold"]
        basis = rule.get("threshold_basis", "")
        base.update({"currency": rule["currency"], "threshold": threshold, "threshold_year": rule["threshold_year"],
                     "threshold_data_status": rule["threshold_status"], "basis": basis})
        if flow == "arrival" and not rule.get("arrivals_collected", True):
            rows.append({**base, "obligation": "Not collected", "note": rule.get("special_rule") or ""})
            continue
        if basis == "selection_by_notification":
            rows.append({**base, "obligation": "Selection by notification", "note": rule.get("special_rule") or ""})
            continue
        if country == "IT":
            if flow == "dispatch":
                rows.append({**base, "obligation": "Obligated (no exemption threshold)", "note": rule.get("special_rule") or ""})
            else:
                quarterly = grp.assign(q=grp["document_date"].dt.to_period("Q").astype(str)).groupby("q")["value_nat"].sum()
                hit = quarterly[quarterly >= rule.get("arrivals_quarterly_threshold", 2000000)]
                status = (f"Monthly statistical list from the quarter after {hit.index[0]}" if not hit.empty
                          else "Below quarterly threshold - no monthly arrivals list")
                rows.append({**base, "threshold": rule.get("arrivals_quarterly_threshold"), "obligation": status,
                             "triggered_month": hit.index[0] if not hit.empty else None, "note": rule.get("special_rule") or ""})
            continue
        if country == "MT":
            both = frame[frame["reporting_country"] == "MT"].groupby("period")["value_nat"].sum().sort_index().cumsum()
            cumulative = both
            base["note"] = "Malta threshold applied to arrivals + dispatches combined (secondary source - to verify)"
        if threshold is None:
            rows.append({**base, "obligation": "No threshold data - to verify"})
            continue
        if prior is not None and prior > threshold and basis != "rolling_12_months":
            rows.append({**base, "obligation": "Obligated all year (prior-year value above threshold)"})
            continue
        over = cumulative[cumulative > threshold]
        if basis == "previous_year":
            obligation = ("Obligated next year (current-year value above threshold; threshold based on previous year)"
                          if not over.empty else "Below threshold")
            rows.append({**base, "triggered_month": over.index[0] if not over.empty else None, "obligation": obligation})
            continue
        if over.empty:
            rows.append({**base, "obligation": "Below threshold" + (" (data covers part of the year only)" if len(monthly) < 12 else "")})
            continue
        month = over.index[0]
        note = base["note"]
        if basis == "rolling_12_months":
            note = (note + " " if note else "") + "SE uses a rolling 12-month value; cumulative value of the data used as approximation."
        if country == "DE":
            note = (note + " " if note else "") + "Germany: obligation also covers the whole following year."
        rows.append({**base, "triggered_month": month, "obligation": f"Obligated from {month}", "note": note.strip()})
    return pd.DataFrame(rows, columns=COLUMNS)
