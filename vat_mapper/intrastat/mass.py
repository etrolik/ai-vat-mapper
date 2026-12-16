"""Net-mass derivation and unit-of-measure checks (v3.6.1).

expected net kg = quantity -> base unit (alternative-UoM conversion, SAP MARM UMREZ/UMREN, Oracle MTL_UOM_CONVERSIONS)
                  x net weight per base unit (SAP MARA-NTGEW, Oracle UNIT_WEIGHT) -> weight unit to kg (GEWEI / WEIGHT_UOM_CODE)

The expected value is compared with the reported net mass. When they differ, the most likely cause is named:
gross weight used instead of net, wrong weight unit (factor 1000 or 0.4536), missing UoM conversion (a box / carton /
pallet counted as 1 kg or as one base unit, or the quantity used as kg), missing net weight in the material master,
rounding, an implausible kg per unit against other lines of the same material / CN8, and a supplementary quantity
taken from a packaging unit.
"""

from __future__ import annotations

import pandas as pd

from vat_mapper.cn.nomenclature import supplementary_unit
from vat_mapper.intrastat.reference import cn8_sample

WEIGHT_TO_KG = {"KG": 1.0, "KGM": 1.0, "G": 0.001, "GRM": 0.001, "GR": 0.001, "MG": 1e-6, "LB": 0.45359237, "LBS": 0.45359237,
                "LBR": 0.45359237, "OZ": 0.028349523, "TO": 1000.0, "T": 1000.0, "TNE": 1000.0, "TON": 1000.0, "DAG": 0.01}
PACK_UNITS = {"BOX", "BX", "KAR", "CAR", "CT", "CTN", "CS", "CASE", "PAL", "PAK", "PK", "PCK", "PACK", "DZN", "SET", "KRT", "OPK", "KI", "KIS", "ROL"}
PIECE_UNITS = {"PC", "PCE", "ST", "SZT", "EA", "EACH", "P/ST", "PIECE", "STK", "H87", "C62"}
DEFAULT_ABS_KG, DEFAULT_PCT = 0.5, 2.0

# cause code -> (check id or "" when no finding)
CAUSES = ["OK", "GROSS_USED", "WEIGHT_UNIT", "UOM_CONVERSION", "QTY_AS_KG", "NET_WEIGHT_MISSING", "ROUNDING", "OTHER",
          "NOT_COMPUTABLE"]

TEXTS = {
    "en": {
        "cause_OK": "Matches the expected net mass", "cause_GROSS_USED": "Gross weight used instead of net weight",
        "cause_WEIGHT_UNIT": "Wrong weight unit (g / lb / t reported as kg)",
        "cause_UOM_CONVERSION": "Missing unit-of-measure conversion (box / carton / pallet counted as 1 kg or as one piece)",
        "cause_QTY_AS_KG": "Quantity reported as kg", "cause_NET_WEIGHT_MISSING": "Net weight missing in the material master",
        "cause_ROUNDING": "Rounding", "cause_OTHER": "Difference – cause not identified",
        "cause_NOT_COMPUTABLE": "Expected mass cannot be computed (quantity / weight data missing)",
        "cause_MISSING_LINE": "Line missing in the Intrastat report",
        "cause_NOT_REQUIRED": "Line reported but not required",
        "cause_NO_SOURCE": "Reported line without a source invoice line",
    },
    "pl": {
        "cause_OK": "Zgodne z oczekiwaną masą netto", "cause_GROSS_USED": "Użyto masy brutto zamiast netto",
        "cause_WEIGHT_UNIT": "Zła jednostka wagi (g / lb / t wykazane jako kg)",
        "cause_UOM_CONVERSION": "Brak przeliczenia jednostki miary (karton / pudełko / paleta liczone jako 1 kg lub jako jedna sztuka)",
        "cause_QTY_AS_KG": "Ilość wykazana jako kg", "cause_NET_WEIGHT_MISSING": "Brak masy netto w kartotece materiału",
        "cause_ROUNDING": "Zaokrąglenie", "cause_OTHER": "Różnica – przyczyna nieustalona",
        "cause_NOT_COMPUTABLE": "Nie można wyliczyć oczekiwanej masy (brak danych o ilości / wadze)",
        "cause_MISSING_LINE": "Pozycja nie została wykazana w Intrastat",
        "cause_NOT_REQUIRED": "Pozycja wykazana, choć nie jest wymagana",
        "cause_NO_SOURCE": "Wykazana pozycja bez pozycji faktury źródłowej",
    },
}


def text(key: str, lang: str = "en") -> str:
    return TEXTS.get(lang, TEXTS["en"]).get(key, TEXTS["en"].get(key, key))


def _num(v) -> float | None:
    if v is None:
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return None if pd.isna(f) else f


def _close(a: float | None, b: float | None, abs_kg: float, pct: float) -> bool:
    if a is None or b is None:
        return False
    return abs(a - b) <= max(abs_kg, abs(b) * pct / 100.0)


def expected_mass(row: dict) -> dict:
    """-> {qty_base, expected_net_kg, expected_gross_kg, conversion_missing, weight_unit_unknown}"""
    qty = _num(row.get("quantity"))
    q_uom = str(row.get("quantity_uom") or "").strip().upper()
    b_uom = str(row.get("base_uom") or "").strip().upper()
    num, den = _num(row.get("uom_numerator")), _num(row.get("uom_denominator"))
    w_unit = str(row.get("weight_unit") or "").strip().upper() or "KG"
    factor = WEIGHT_TO_KG.get(w_unit)
    out = {"qty_base": None, "expected_net_kg": None, "expected_gross_kg": None, "conversion_missing": False,
           "weight_unit_unknown": factor is None}
    if qty is None:
        return out
    if q_uom and b_uom and q_uom != b_uom:
        if num:
            qty_base = qty * num / (den or 1.0)
        else:
            out["conversion_missing"] = True
            qty_base = None
    elif q_uom in PACK_UNITS and not b_uom and not num:
        out["conversion_missing"] = True
        qty_base = None
    else:
        qty_base = qty * (num / (den or 1.0) if num and q_uom != b_uom else 1.0)
    out["qty_base"] = qty_base
    net, gross = _num(row.get("net_weight_per_unit")), _num(row.get("gross_weight_per_unit"))
    if qty_base is not None and factor is not None:
        if net:
            out["expected_net_kg"] = round(qty_base * net * factor, 3)
        if gross:
            out["expected_gross_kg"] = round(qty_base * gross * factor, 3)
    return out


def classify(row: dict, exp: dict, abs_kg: float = DEFAULT_ABS_KG, pct: float = DEFAULT_PCT) -> str:
    reported = _num(row.get("net_mass_kg"))
    expected = exp["expected_net_kg"]
    qty = _num(row.get("quantity"))
    net = _num(row.get("net_weight_per_unit"))
    if exp["conversion_missing"]:
        return "UOM_CONVERSION"
    if qty is not None and exp["qty_base"] is not None and net in (None, 0.0) and row.get("net_weight_per_unit") is not None and _num(row.get("net_weight_per_unit")) == 0.0:
        return "NET_WEIGHT_MISSING"
    if expected is None:
        if qty is not None and exp["qty_base"] is not None and not net and (reported in (None, 0.0) or _close(reported, qty, 0.01, 0.1)):
            return "NET_WEIGHT_MISSING"
        return "NOT_COMPUTABLE"
    if reported is None:
        return "OTHER"
    if _close(reported, expected, abs_kg, pct):
        return "OK"
    if abs(reported - expected) < 1.0:
        return "ROUNDING"
    if _close(reported, exp["expected_gross_kg"], abs_kg, pct):
        return "GROSS_USED"
    for f in (1000.0, 0.001, 1 / 0.45359237, 0.45359237):
        if _close(reported, expected * f, abs_kg, pct):
            return "WEIGHT_UNIT"
    q_uom, b_uom = str(row.get("quantity_uom") or "").upper(), str(row.get("base_uom") or "").upper()
    conv = _num(row.get("uom_numerator"))
    if qty is not None and _close(reported, qty, 0.01, 0.5):
        return "UOM_CONVERSION" if q_uom in PACK_UNITS or (q_uom and q_uom != b_uom) else "QTY_AS_KG"
    if qty is not None and net and conv and q_uom != b_uom:
        w = WEIGHT_TO_KG.get(str(row.get("weight_unit") or "KG").upper(), 1.0)
        if _close(reported, qty * net * w, abs_kg, pct):  # alternative unit treated as one base unit
            return "UOM_CONVERSION"
    return "OTHER"


MASS_COLUMNS = ["qty_base", "expected_net_kg", "expected_gross_kg", "mass_diff_kg", "mass_diff_pct", "mass_cause", "kg_per_base_unit"]
INPUT_FIELDS = ("quantity", "quantity_uom", "base_uom", "uom_numerator", "uom_denominator", "net_weight_per_unit",
                "gross_weight_per_unit", "weight_unit")


def derive_mass(lines: pd.DataFrame, abs_kg: float = DEFAULT_ABS_KG, pct: float = DEFAULT_PCT) -> pd.DataFrame:
    """Adds expected / difference / cause columns. Lines without quantity data get NOT_COMPUTABLE."""
    out = lines.copy()
    for c in INPUT_FIELDS:
        if c not in out:
            out[c] = None
    rows = out[list(INPUT_FIELDS) + ["net_mass_kg"]].to_dict("records")
    res = {c: [] for c in MASS_COLUMNS}
    for row in rows:
        exp = expected_mass(row)
        cause = classify(row, exp, abs_kg, pct)
        rep, e = _num(row.get("net_mass_kg")), exp["expected_net_kg"]
        diff = None if (rep is None or e is None) else round(rep - e, 3)
        res["qty_base"].append(exp["qty_base"])
        res["expected_net_kg"].append(e)
        res["expected_gross_kg"].append(exp["expected_gross_kg"])
        res["mass_diff_kg"].append(diff)
        res["mass_diff_pct"].append(None if diff is None or not e else round(diff / e * 100, 1))
        res["mass_cause"].append(cause)
        res["kg_per_base_unit"].append(None if (rep is None or not exp["qty_base"]) else rep / exp["qty_base"])
    for c in MASS_COLUMNS:
        out[c] = pd.Series(res[c], index=out.index, dtype="float64" if c not in ("mass_cause",) else object)
    return out


# check id -> (title EN, title PL, root cause, severity, where to fix EN, where to fix PL)
MASS_CHECKS = {
    "MASS_GROSS_USED": ("Gross weight reported instead of net mass", "Wykazano masę brutto zamiast netto", "Customizing / mapping", "ERROR",
                        "Intrastat extract / foreign-trade data take BRGEW (gross) instead of NTGEW (net); fix the field mapping",
                        "Ekstrakt / dane handlu zagranicznego biorą BRGEW (brutto) zamiast NTGEW (netto); popraw mapowanie pola"),
    "MASS_WEIGHT_UNIT": ("Wrong weight unit (g / lb / t reported as kg)", "Zła jednostka wagi (g / lb / t wykazane jako kg)", "Material master", "ERROR",
                         "Material master weight unit GEWEI (MARA) / Oracle WEIGHT_UOM_CODE; convert to kg in the extract",
                         "Jednostka wagi w kartotece materiału GEWEI (MARA) / Oracle WEIGHT_UOM_CODE; przeliczaj na kg w ekstrakcie"),
    "MASS_UOM_CONVERSION": ("Missing unit-of-measure conversion (box / carton / pallet)", "Brak przeliczenia jednostki miary (karton / pudełko / paleta)", "Material master", "ERROR",
                            "Alternative units of measure (SAP MARM UMREZ/UMREN per MEINH; Oracle MTL_UOM_CONVERSIONS) for the sales / order unit",
                            "Alternatywne jednostki miary (SAP MARM UMREZ/UMREN dla MEINH; Oracle MTL_UOM_CONVERSIONS) dla jednostki sprzedaży / zamówienia"),
    "MASS_QTY_AS_KG": ("Quantity reported as net mass", "Ilość wykazana jako masa netto", "Customizing / mapping", "ERROR",
                       "Extract maps the quantity field (FKIMG / MENGE) to net mass",
                       "Ekstrakt mapuje pole ilości (FKIMG / MENGE) na masę netto"),
    "MASS_NET_WEIGHT_MISSING": ("Net weight per unit missing in the material master", "Brak masy netto na jednostkę w kartotece materiału", "Material master", "ERROR",
                                "Material master basic data: net weight NTGEW (MARA) / Oracle UNIT_WEIGHT",
                                "Dane podstawowe materiału: masa netto NTGEW (MARA) / Oracle UNIT_WEIGHT"),
    "MASS_DIFF": ("Net mass differs from the expected value (cause not identified)", "Masa netto różni się od oczekiwanej (przyczyna nieustalona)", "Material master", "WARNING",
                  "Compare quantity, unit conversion and net weight per unit for the line",
                  "Porównaj ilość, przeliczenie jednostki i masę netto na jednostkę dla pozycji"),
    "MASS_ROUNDING": ("Net mass differs by rounding only", "Masa netto różni się tylko zaokrągleniem", "Customizing / mapping", "INFO",
                      "Rounding of kg in the extract (national rules: round to whole kg, minimum 1 kg in some countries)",
                      "Zaokrąglanie kg w ekstrakcie (przepisy krajowe: do pełnych kg, w niektórych krajach minimum 1 kg)"),
    "MASS_KG_PER_UNIT_OUTLIER": ("Implausible kg per unit vs other lines of the same material / CN8", "Nieprawdopodobna masa na jednostkę wobec innych pozycji tego materiału / CN8", "Material master", "WARNING",
                                 "Material master weight and unit of measure; compare with other plants / documents",
                                 "Waga i jednostka miary w kartotece materiału; porównaj z innymi zakładami / dokumentami"),
    "SUPP_UNIT_WRONG_UOM": ("Supplementary quantity taken from a packaging unit", "Ilość w jednostce uzupełniającej wzięta z jednostki opakowania", "Material master", "ERROR",
                            "Supplementary unit conversion: use the CN unit (p/st, l, m2 ...) via MARM, not the sales unit (BOX, CAR, PAL)",
                            "Przeliczenie na jednostkę uzupełniającą: użyj jednostki CN (p/st, l, m2 ...) przez MARM, a nie jednostki sprzedaży (BOX, CAR, PAL)"),
}
CAUSE_CHECK = {"GROSS_USED": "MASS_GROSS_USED", "WEIGHT_UNIT": "MASS_WEIGHT_UNIT", "UOM_CONVERSION": "MASS_UOM_CONVERSION",
               "QTY_AS_KG": "MASS_QTY_AS_KG", "NET_WEIGHT_MISSING": "MASS_NET_WEIGHT_MISSING", "OTHER": "MASS_DIFF",
               "ROUNDING": "MASS_ROUNDING"}


def _finding(check_id: str, row: dict, field: str, value, message: str) -> dict:
    title, _, cause, sev, fix, _ = MASS_CHECKS[check_id]
    return {"check_id": check_id, "title": title, "severity": sev, "root_cause": cause, "row_id": row.get("row_id"),
            "document_id": row.get("document_id", ""), "line_no": row.get("line_no", ""),
            "reporting_country": row.get("reporting_country", ""), "flow": row.get("flow", ""), "field": field,
            "value": "" if value is None or (isinstance(value, float) and pd.isna(value)) else str(value),
            "message": message, "where_to_fix": fix}


def mass_findings(lines: pd.DataFrame) -> list[dict]:
    """Findings for lines that went through derive_mass()."""
    found = []
    if lines.empty or "mass_cause" not in lines:
        return found
    sample = cn8_sample()
    cols = [c for c in ("row_id", "document_id", "line_no", "reporting_country", "flow", "cn8", "net_mass_kg", "expected_net_kg",
                        "mass_diff_kg", "mass_cause", "quantity", "quantity_uom", "supplementary_qty", "qty_base") if c in lines]
    pack = lines["quantity_uom"].fillna("").astype(str).str.upper().isin(PACK_UNITS)
    for row in lines.loc[lines["mass_cause"].isin(list(CAUSE_CHECK)) | pack, cols].to_dict("records"):
        cause = row["mass_cause"]
        rep, exp = row.get("net_mass_kg"), row.get("expected_net_kg")
        if cause in CAUSE_CHECK:
            msg = (f"Reported {rep:g} kg, expected {exp:g} kg ({row['mass_diff_kg']:+g} kg)" if (exp is not None and not pd.isna(exp) and rep is not None and not pd.isna(rep))
                   else f"Reported {rep} kg; quantity {row.get('quantity')} {row.get('quantity_uom') or ''} without usable conversion / net weight")
            found.append(_finding(CAUSE_CHECK[cause], row, "net_mass_kg", rep, msg))
        unit = supplementary_unit(row.get("cn8"))
        if unit is None:
            unit = (sample.get(str(row.get("cn8") or "")) or {}).get("supplementary_unit", "")
        q_uom = str(row.get("quantity_uom") or "").upper()
        supp, qty, qb = row.get("supplementary_qty"), row.get("quantity"), row.get("qty_base")
        if (unit and unit not in ("-", "") and q_uom in PACK_UNITS and supp is not None and not pd.isna(supp)
                and qty is not None and not pd.isna(qty) and abs(float(supp) - float(qty)) < 1e-9
                and qb is not None and not pd.isna(qb) and abs(float(qb) - float(qty)) > 1e-9):
            found.append(_finding("SUPP_UNIT_WRONG_UOM", row, "supplementary_qty", supp,
                                  f"{supp:g} {q_uom} reported as {unit}; expected {qb:g} {unit}"))
    # kg per base unit outlier vs other lines of the same material (else CN8)
    frame = lines[lines["kg_per_base_unit"].notna() & (lines["kg_per_base_unit"] > 0)]
    if not frame.empty:
        key = frame["material_id"].where(frame["material_id"].fillna("") != "", frame["cn8"])
        med = frame.groupby(key)["kg_per_base_unit"].transform("median")
        cnt = frame.groupby(key)["kg_per_base_unit"].transform("size")
        ratio = frame["kg_per_base_unit"] / med
        flagged = frame[(cnt >= 3) & ((ratio > 5) | (ratio < 0.2)) & (frame["mass_cause"] == "OK")]
        for row, r in zip(flagged.to_dict("records"), ratio[flagged.index]):
            found.append(_finding("MASS_KG_PER_UNIT_OUTLIER", row, "net_mass_kg", row.get("net_mass_kg"),
                                  f"{row['kg_per_base_unit']:.3f} kg per unit is {r:.1f}x the median of the same material / CN8"))
    return found


def mass_summary(lines: pd.DataFrame) -> pd.DataFrame:
    """Total reported vs expected kg per reporting country and flow (lines where the expected mass is computable)."""
    cols = ["reporting_country", "flow", "lines_checked", "lines_with_difference", "reported_kg", "expected_kg",
            "over_reported_kg", "under_reported_kg", "net_difference_kg"]
    if lines.empty or "expected_net_kg" not in lines:
        return pd.DataFrame(columns=cols)
    f = lines[lines["expected_net_kg"].notna()].copy()
    if f.empty:
        return pd.DataFrame(columns=cols)
    f["diff"] = f["mass_diff_kg"].fillna(0.0)
    g = f.groupby(["reporting_country", "flow"])
    out = pd.DataFrame({
        "lines_checked": g.size(),
        "lines_with_difference": g["mass_cause"].agg(lambda s: int((~s.isin(["OK", "ROUNDING"])).sum())),
        "reported_kg": g["net_mass_kg"].sum().round(3), "expected_kg": g["expected_net_kg"].sum().round(3),
        "over_reported_kg": g["diff"].agg(lambda s: s[s > 0].sum()).round(3),
        "under_reported_kg": g["diff"].agg(lambda s: s[s < 0].sum()).round(3),
    }).reset_index()
    out["net_difference_kg"] = (out["over_reported_kg"] + out["under_reported_kg"]).round(3)
    return out[cols]
