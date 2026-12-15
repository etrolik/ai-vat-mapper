"""Robust reading of CSV / Excel files from any system (encodings, delimiters, header rows, numbers, dates).

Everything here is vectorised pandas so that large exports stay fast: no per-row
Python loops. Limits keep the free demo from hanging on huge uploads.
"""

from __future__ import annotations

import csv
import io
import re
import unicodedata
from pathlib import Path

import pandas as pd

MAX_UPLOAD_MB = 50  # bigger files get a friendly message instead of a hang
MAX_ROWS = 200_000  # rows read from one file
PROFILE_ROWS = 2_000  # rows looked at by the auto-mapping profiler
DELIMITERS = [",", ";", "\t", "|"]
ENCODINGS = ["utf-8-sig", "cp1250", "latin-1"]


class FileProblem(ValueError):
    """A problem with an input file, with a message meant for the user."""


def _bytes_of(source) -> bytes:
    if isinstance(source, (bytes, bytearray)):
        return bytes(source)
    if hasattr(source, "getvalue"):
        return source.getvalue()
    path = Path(source)
    if not path.exists():
        raise FileNotFoundError(f"File not found: {path}")
    return path.read_bytes()


def check_size(data: bytes) -> None:
    size_mb = len(data) / 1024 / 1024
    if size_mb > MAX_UPLOAD_MB:
        raise FileProblem(
            f"The file is {size_mb:.0f} MB; the limit is {MAX_UPLOAD_MB} MB. Split it (e.g. per month or company code) "
            "or export only the needed columns."
        )


def decode(data: bytes) -> tuple[str, str]:
    """Text and the encoding used: UTF-8 (with or without BOM), then Windows-1250 (Polish/Central European), then Latin-1."""
    for enc in ENCODINGS:
        try:
            return data.decode(enc), enc
        except UnicodeDecodeError:
            continue
    return data.decode("latin-1", errors="replace"), "latin-1"


def sniff_delimiter(text: str) -> str:
    """Pick , ; tab or | from the first lines (quotes respected)."""
    head = "\n".join(text.splitlines()[:50])
    try:
        return csv.Sniffer().sniff(head, delimiters="".join(DELIMITERS)).delimiter
    except csv.Error:
        counts = {d: sum(line.count(d) for line in head.splitlines()) for d in DELIMITERS}
        best = max(counts, key=counts.get)
        return best if counts[best] else ","


def list_sheets(source, filename: str | None = None) -> list[str]:
    """Sheet names of an Excel file (empty list for CSV)."""
    name = filename or (str(source) if not isinstance(source, (bytes, bytearray)) else "")
    if Path(name).suffix.lower() not in {".xlsx", ".xlsm", ".xls"}:
        return []
    return list(pd.ExcelFile(io.BytesIO(_bytes_of(source))).sheet_names)


def read_raw(source, filename: str | None = None, sheet: str | int | None = None) -> tuple[pd.DataFrame, dict]:
    """Read a file with no header interpretation (all text). Returns (raw grid, info)."""
    data = _bytes_of(source)
    check_size(data)
    name = filename or (str(source) if not isinstance(source, (bytes, bytearray)) and not hasattr(source, "getvalue") else "upload.csv")
    suffix = Path(name).suffix.lower()
    info: dict = {"file": Path(name).name}
    if suffix in {".xlsx", ".xlsm", ".xls"}:
        try:
            book = pd.ExcelFile(io.BytesIO(data))
        except Exception as exc:  # noqa: BLE001
            raise FileProblem(f"Could not open the Excel file ({exc}). Save it again as .xlsx or export to CSV.") from exc
        sheets = book.sheet_names
        if sheet is None:
            sheet = _best_sheet(book)
        raw = pd.read_excel(book, sheet_name=sheet, header=None, dtype=str, nrows=MAX_ROWS + 10)
        info.update({"sheets": sheets, "sheet": sheet})
    elif suffix in {".csv", ".txt", ".tsv", ""}:
        text, enc = decode(data)
        if not text.strip():
            raise FileProblem("The file is empty - no rows were found.")
        delim = "\t" if suffix == ".tsv" else sniff_delimiter(text)
        info.update({"encoding": enc, "delimiter": {"\t": "tab"}.get(delim, delim)})
        try:
            raw = pd.read_csv(io.StringIO(text), header=None, dtype=str, sep=delim, keep_default_na=False,
                              skip_blank_lines=True, nrows=MAX_ROWS + 10, engine="c")
        except pd.errors.ParserError:
            # ragged rows (e.g. a title line with fewer fields): python engine with generous width
            width = max(line.count(delim) for line in text.splitlines()[:200]) + 1
            raw = pd.read_csv(io.StringIO(text), header=None, dtype=str, sep=delim, keep_default_na=False,
                              names=list(range(width)), skip_blank_lines=True, nrows=MAX_ROWS + 10, engine="python")
    else:
        raise FileProblem(f"Unsupported file type '{suffix}'. Please use CSV, TXT or Excel (.xlsx).")
    raw = raw.replace({"": None}).dropna(how="all").dropna(axis=1, how="all")
    if len(raw) > MAX_ROWS + 5:
        raise FileProblem(f"The file has more than {MAX_ROWS:,} rows. Split it into smaller files.")
    return raw.reset_index(drop=True), info


def _best_sheet(book: pd.ExcelFile):
    preferred = ("template", "data", "lines", "actual_results", "results", "export", "sheet1")
    names = book.sheet_names
    for p in preferred:
        for n in names:
            if n.strip().lower() == p:
                return n
    return names[0]


def fold(text: str) -> str:
    """Lower case without diacritics (ś -> s, ü -> u) for comparing headers in PL / DE."""
    text = unicodedata.normalize("NFKD", str(text)).encode("ascii", "ignore").decode()
    return text.lower()


# ---------------------------------------------------------------------------
# Vectorised value parsing
# ---------------------------------------------------------------------------
_NUM_JUNK = re.compile(r"[\s\u00a0'’]|EUR|PLN|USD|GBP|CHF|SEK|DKK|CZK|HUF|RON|NOK|BGN|zł|zl|€|\$|£|%", re.IGNORECASE)


def parse_number(series: pd.Series) -> pd.Series:
    """Numbers stored as text: '1 234,56', '1.234,56', '1,234.56', '12,5', '(100)', '23%' -> float (NaN if not a number)."""
    s = series.astype("string").str.strip()
    neg = s.str.startswith("(") & s.str.endswith(")")
    s = s.str.replace(_NUM_JUNK, "", regex=True).str.strip("()")
    last_comma = s.str.rfind(",")
    last_dot = s.str.rfind(".")
    comma_decimal = last_comma > last_dot
    s = s.where(~comma_decimal, s.str.replace(".", "", regex=False).str.replace(",", ".", regex=False))
    s = s.where(comma_decimal, s.str.replace(",", "", regex=False))
    s = s.str.replace(r"^(-?\d*\.?\d+)-$", r"-\1", regex=True)  # SAP trailing minus: 100.00-
    out = pd.to_numeric(s, errors="coerce")
    return out.where(~neg.fillna(False), -out)


DATE_FORMATS = ["%Y-%m-%d", "%d.%m.%Y", "%d/%m/%Y", "%Y%m%d", "%d-%b-%Y", "%d-%b-%y", "%Y/%m/%d", "%m/%d/%Y", "%d-%m-%Y", "%d.%m.%y"]


def parse_date(series: pd.Series) -> pd.Series:
    """Dates in common ERP formats (ISO, 02.11.2026, 20261102 SAP, 02-NOV-2026 Oracle, Excel serials) -> 'YYYY-MM-DD'."""
    s = series.astype("string").str.strip()
    s = s.str.replace(r"[ T]\d{1,2}:\d{2}(:\d{2})?(\.\d+)?$", "", regex=True)
    result = pd.Series(pd.NaT, index=s.index, dtype="datetime64[ns]")
    for fmt in DATE_FORMATS:
        todo = result.isna() & s.notna()
        if not todo.any():
            break
        result[todo] = pd.to_datetime(s[todo].str.title() if "%b" in fmt else s[todo], format=fmt, errors="coerce")
    todo = result.isna() & s.str.fullmatch(r"\d{5}(\.0+)?").fillna(False)
    if todo.any():  # Excel serial day numbers
        result[todo] = pd.to_datetime(pd.to_numeric(s[todo]), unit="D", origin="1899-12-30", errors="coerce")
    return result.dt.strftime("%Y-%m-%d")
