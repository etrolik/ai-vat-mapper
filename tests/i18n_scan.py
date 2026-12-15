"""Collect every user-facing string an AppTest run rendered and find Polish text (v3.8.1 i18n audit)."""

from __future__ import annotations

import io
import json
import re

PL_CHARS = re.compile(r"[ąćęłńśźżĄĆĘŁŃŚŹŻ]|ó(?=[a-zż])")
PL_WORDS = re.compile(
    r"\b(nie|jest|oraz|albo|lub|dla|się|brak|stawk[aęi]|faktur[aęy]|wymaga|sprawd[zź]|proponuj[eę]|przyjmuj[eę]|"
    r"towar[uy]?|usług[aiy]?|zakup[u]?|sprzeda[zż]|pozycj[aei]|okres[u]?|warto[sś][cć]|kierunek|weryfikacj[ia]|"
    r"kraj[u]?|reguł[ya]?|opis|kod[u]?|według|przyczyn[aey]|działani[ae]|korekt[aey]|rozwiązane|otwarte|"
    r"przeniesione|poprawne|zakład|uwagi|pewno[sś][cć]|ilo[sś][cć]|kurs[u]?|deklaracj[ia]|wywóz|przywóz)\b",
    re.IGNORECASE,
)


def polish_hits(text: str) -> list[str]:
    """Return the Polish characters / words found in one string."""
    if not isinstance(text, str) or not text:
        return []
    hits = PL_CHARS.findall(text)
    hits += [m.group(0) for m in PL_WORDS.finditer(text)]
    return hits


def _strings(obj, out: list[str]) -> None:
    if isinstance(obj, str):
        out.append(obj)
        s = obj.strip()
        if s[:1] in "{[" and len(s) > 2:
            try:
                _strings(json.loads(s), out)
            except Exception:
                pass
    elif isinstance(obj, dict):
        for k, v in obj.items():
            if k in ("data", "arrowData", "id", "formId", "key", "url", "src", "spec_json") and isinstance(v, str) and k != "spec_json":
                continue
            _strings(v, out)
    elif isinstance(obj, (list, tuple)):
        for v in obj:
            _strings(v, out)


def _arrow_strings(data: bytes, out: list[str]) -> None:
    try:
        import pyarrow as pa
        table = pa.ipc.open_stream(io.BytesIO(data)).read_all()
    except Exception:
        return
    out.extend(str(c) for c in table.column_names)
    for col in table.columns:
        if pa.types.is_string(col.type) or pa.types.is_large_string(col.type):
            out.extend(v for v in col.to_pylist() if isinstance(v, str))


def collect(at) -> list[str]:
    """All strings in the rendered element tree: labels, help texts, markdown, options, tables, charts."""
    from google.protobuf.json_format import MessageToDict

    out: list[str] = []

    def walk(node):
        proto = getattr(node, "proto", None)
        if proto is not None:
            try:
                d = MessageToDict(proto)
            except Exception:
                d = {}
            _strings(d, out)
            for fname in ("data", "arrow_data"):
                pass
            # dataframes: arrow bytes
            for attr in ("data",):
                raw = getattr(proto, attr, None)
                if isinstance(raw, (bytes, bytearray)) and raw:
                    _arrow_strings(bytes(raw), out)
            sub = getattr(proto, "data", None)
            if hasattr(sub, "data") and isinstance(getattr(sub, "data"), (bytes, bytearray)):
                _arrow_strings(bytes(sub.data), out)
        children = getattr(node, "children", None)
        if isinstance(children, dict):
            for c in children.values():
                walk(c)
        elif isinstance(children, list):
            for c in children:
                walk(c)

    walk(at._tree)
    import pandas as pd
    for kind in ("dataframe", "table"):
        try:
            elems = at.get(kind)
        except Exception:
            elems = []
        for el in elems:
            try:
                df = el.value
            except Exception:
                continue
            if isinstance(df, pd.DataFrame):
                out.extend(str(c) for c in df.columns)
                for col in df.columns:
                    if df[col].dtype == object or pd.api.types.is_string_dtype(df[col]):
                        out.extend(v for v in df[col].tolist() if isinstance(v, str))
    return out


def leaks(texts, allow=()) -> list[tuple[str, list[str]]]:
    """Strings with Polish text that are not in the allow list (input data, proper names)."""
    found = []
    seen = set()
    for t in texts:
        if t in seen:
            continue
        seen.add(t)
        if any(a in t for a in allow):
            continue
        h = polish_hits(t)
        if h:
            found.append((t, h))
    return found
