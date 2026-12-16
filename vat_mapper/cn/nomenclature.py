"""CN8 validation against the bundled Combined Nomenclature (CN 2026 and CN 2027) - v3.10.0.

Data (data/cn/, built by tools/build_cn_data.py from official files - see data/cn/SOURCES.md):
  cn2026.csv.gz   all 9 791 CN 2026 subheadings: code, supplementary unit, official EN and PL text (Eurostat SKOS)
  cn2027.csv.gz   all 9 809 CN 2027 subheadings (Finnish Customs official texts; PL text from CN 2026 where unchanged)
  correlation_2025_2026.csv / correlation_2026_2027.csv   old code -> new code(s), "partial" = ex (content split)
  supplementary_units.csv   unit abbreviations, EN / PL labels, UN/ECE Rec. 20 code

check_code(code, year, supplementary_qty) -> CnCheck with status
  VALID          code exists in CN <year>
  EXPIRED        code was valid in the previous CN and was deleted in <year> (successors from the correlation table)
  NOT_YET_VALID  code is a new code of the next CN (<year>+1), not valid yet in the reference period
  NOT_IN_CN      code does not exist in CN <year> (typo, chapter / HS6 only, invented code); codes of the same HS6 suggested
  FORMAT         not 8 digits
  YEAR_NOT_BUNDLED  reference year outside the bundled CN versions (format checked only)
"""

from __future__ import annotations

import csv
import gzip
import io
import re
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

import pandas as pd

DATA = Path(__file__).resolve().parents[2] / "data" / "cn"
BUNDLED_YEARS = (2026, 2027)
VALID, EXPIRED, NOT_YET_VALID, NOT_IN_CN, FORMAT, YEAR_NOT_BUNDLED = (
    "VALID", "EXPIRED", "NOT_YET_VALID", "NOT_IN_CN", "FORMAT", "YEAR_NOT_BUNDLED")
SUPP_OK, SUPP_MISSING, SUPP_NOT_EXPECTED, SUPP_NA = "OK", "MISSING", "NOT_EXPECTED", ""
STATUSES = (VALID, EXPIRED, NOT_YET_VALID, NOT_IN_CN, FORMAT, YEAR_NOT_BUNDLED)


def _read(path: Path) -> list[dict]:
    raw = gzip.decompress(path.read_bytes()).decode("utf-8") if path.suffix == ".gz" else path.read_text(encoding="utf-8")
    return list(csv.DictReader(line for line in io.StringIO(raw) if not line.startswith("#")))


@lru_cache(maxsize=4)
def codes(year: int) -> dict[str, dict]:
    """{cn8: {"su": "p/st" or "", "desc_en": ..., "desc_pl": ...}} for a bundled CN year."""
    path = DATA / f"cn{int(year)}.csv.gz"
    if not path.exists():
        return {}
    return {r["cn8"]: r for r in _read(path)}


@lru_cache(maxsize=4)
def correlation(from_year: int) -> list[dict]:
    path = DATA / f"correlation_{int(from_year)}_{int(from_year) + 1}.csv"
    return _read(path) if path.exists() else []


@lru_cache(maxsize=1)
def units() -> dict[str, dict]:
    """{cn abbreviation (e.g. "p/st"): {eurostat_code, abbrev_pl, label_en, label_pl, unece_code}}."""
    return {r["cn_abbrev"]: r for r in _read(DATA / "supplementary_units.csv")}


def unit_label(abbrev: str, lang: str = "en") -> str:
    u = units().get(abbrev or "")
    if not u:
        return abbrev or ""
    return f"{u['abbrev_pl']} ({u['label_pl']})" if lang == "pl" else f"{abbrev} ({u['label_en']})"


def normalize_code(code) -> str:
    text = str(code if code is not None else "").strip()
    if re.fullmatch(r"\d+\.0", text):  # Excel turned it into a float
        text = text[:-2]
    text = re.sub(r"[\s.\-]", "", text)
    if re.fullmatch(r"\d{7}", text):  # leading zero lost in Excel (chapters 01-09)
        text = "0" + text
    return text


def year_of(value, default: int = 2026) -> int:
    try:
        ts = pd.to_datetime(value, errors="coerce")
    except (TypeError, ValueError):
        ts = pd.NaT
    if pd.isna(ts):
        try:
            return int(str(value)[:4])
        except (TypeError, ValueError):
            return default
    return int(ts.year)


@dataclass
class CnCheck:
    code: str
    year: int
    status: str
    su: str = ""                        # supplementary unit required by the CN (abbreviation), "" = none
    supp_status: str = SUPP_NA          # OK / MISSING / NOT_EXPECTED / "" (not checked)
    desc_en: str = ""
    desc_pl: str = ""
    successors: list[tuple[str, bool]] = field(default_factory=list)    # (code, partial) in CN <year> (EXPIRED)
    predecessors: list[tuple[str, bool]] = field(default_factory=list)  # (code, partial) in CN <year> (NOT_YET_VALID)
    next_year_successors: list[tuple[str, bool]] = field(default_factory=list)  # VALID but deleted in <year>+1
    similar: list[str] = field(default_factory=list)                    # codes with the same HS6 (NOT_IN_CN)
    checked_year: int | None = None     # the CN version actually used

    @property
    def ok(self) -> bool:
        return self.status == VALID and self.supp_status in (SUPP_OK, SUPP_NA)

    def desc(self, lang: str = "en") -> str:
        return self.desc_pl if lang == "pl" else self.desc_en


def _corr(from_year: int, *, old: str | None = None, new: str | None = None) -> list[tuple[str, bool]]:
    out = []
    for r in correlation(from_year):
        if old is not None and r["old"] == old:
            out.append((r["new"], r["partial"] == "Y"))
        elif new is not None and r["new"] == new:
            out.append((r["old"], r["partial"] == "Y"))
    return out


def _qty(value) -> float | None:
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    try:
        q = float(str(value).replace(",", "."))
    except ValueError:
        return None
    return None if pd.isna(q) else q


def check_code(code, year: int = 2026, supplementary_qty=None, check_supp: bool | None = None) -> CnCheck:
    """Validate one CN8 code for a reference year; check_supp (default: when a quantity column is given)."""
    cn = normalize_code(code)
    year = int(year)
    if not re.fullmatch(r"\d{8}", cn):
        return CnCheck(cn, year, FORMAT)
    if year not in BUNDLED_YEARS:
        nearest = min(BUNDLED_YEARS, key=lambda y: abs(y - year))
        ref = codes(nearest).get(cn) or {}
        return CnCheck(cn, year, YEAR_NOT_BUNDLED, ref.get("su", ""), desc_en=ref.get("desc_en", ""),
                       desc_pl=ref.get("desc_pl", ""), checked_year=nearest)
    table = codes(year)
    ref = table.get(cn)
    if ref is not None:
        res = CnCheck(cn, year, VALID, ref["su"], desc_en=ref["desc_en"], desc_pl=ref["desc_pl"], checked_year=year)
        if (year + 1) in BUNDLED_YEARS and cn not in codes(year + 1):
            res.next_year_successors = _corr(year, old=cn)
        q = _qty(supplementary_qty)
        if check_supp is None:
            check_supp = supplementary_qty is not None
        if check_supp:
            if res.su and (q is None or q <= 0):
                res.supp_status = SUPP_MISSING
            elif not res.su and q is not None and q > 0:
                res.supp_status = SUPP_NOT_EXPECTED
            else:
                res.supp_status = SUPP_OK
        return res
    succ = _corr(year - 1, old=cn)
    prev = codes(year - 1).get(cn) if (year - 1) in BUNDLED_YEARS else None
    if succ or prev:
        src = prev or {}
        return CnCheck(cn, year, EXPIRED, src.get("su", ""), desc_en=src.get("desc_en", ""), desc_pl=src.get("desc_pl", ""),
                       successors=succ, checked_year=year)
    if (year + 1) in BUNDLED_YEARS and cn in codes(year + 1):
        nxt = codes(year + 1)[cn]
        return CnCheck(cn, year, NOT_YET_VALID, nxt["su"], desc_en=nxt["desc_en"], desc_pl=nxt["desc_pl"],
                       predecessors=_corr(year, new=cn), checked_year=year)
    similar = sorted(c for c in table if c[:6] == cn[:6])[:8]
    return CnCheck(cn, year, NOT_IN_CN, similar=similar, checked_year=year)


def check_frame(frame: pd.DataFrame, code_col: str = "cn8", year: int | None = None, date_col: str | None = None,
                year_col: str | None = None, qty_col: str | None = None) -> pd.DataFrame:
    """Bulk check: one row per input row with status, unit, supplementary check, successors, descriptions (EN + PL)."""
    rows = []
    for _, r in frame.iterrows():
        y = year or 2026
        if year_col and year_col in frame and str(r.get(year_col) or "").strip():
            y = year_of(r[year_col], y)
        elif date_col and date_col in frame and str(r.get(date_col) or "").strip():
            y = year_of(r[date_col], y)
        qty = r.get(qty_col) if qty_col and qty_col in frame else None
        res = check_code(r.get(code_col), y, qty, check_supp=bool(qty_col and qty_col in frame))
        rows.append({
            "input_code": "" if pd.isna(r.get(code_col)) else str(r.get(code_col)), "cn8": res.code, "cn_year": y,
            "status": res.status, "supplementary_unit": res.su, "supplementary_qty": qty if qty is not None else "",
            "supplementary_check": res.supp_status,
            "successors": ", ".join(c + (" (ex)" if p else "") for c, p in res.successors),
            "predecessors": ", ".join(c + (" (ex)" if p else "") for c, p in res.predecessors),
            "changes_next_year": ", ".join(c + (" (ex)" if p else "") for c, p in res.next_year_successors),
            "similar_codes": ", ".join(res.similar), "desc_en": res.desc_en, "desc_pl": res.desc_pl,
        })
    return pd.DataFrame(rows)


def find(query: str, year: int = 2026, lang: str = "en", limit: int = 50) -> pd.DataFrame:
    """Lookup by code prefix (digits) or words in the official description of the chosen language."""
    q = str(query or "").strip()
    table = codes(year)
    if not q or not table:
        return pd.DataFrame(columns=["cn8", "su", "desc"])
    digits = re.sub(r"[\s.]", "", q)
    if digits.isdigit():
        hits = [c for c in table if c.startswith(digits)]
    else:
        words = [w.lower() for w in q.split()]
        col = "desc_pl" if lang == "pl" else "desc_en"
        hits = [c for c, r in table.items() if all(w in r[col].lower() for w in words)]
    col = "desc_pl" if lang == "pl" else "desc_en"
    return pd.DataFrame([{"cn8": c, "su": table[c]["su"], "desc": table[c][col]} for c in hits[:limit]])


def supplementary_unit(cn8, year: int = 2026) -> str | None:
    """Unit abbreviation required by the CN ("" = none); None when the code is unknown in that CN year."""
    y = year if year in BUNDLED_YEARS else min(BUNDLED_YEARS, key=lambda b: abs(b - year))
    ref = codes(y).get(normalize_code(cn8))
    return None if ref is None else ref["su"]
