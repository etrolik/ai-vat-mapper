"""Build the bundled Combined Nomenclature data (data/cn/) from the official source files.

Sources (download them into one folder and pass it as --src):
  * Eurostat / EU Publications Office - CN 2026 as SKOS (EU Vocabularies, EN + PL labels, supplementary units):
      https://data.europa.eu/data/datasets/combined-nomenclature-2026
      file: ESTAT-CN2026.rdf (SKOS_CORE distribution)
  * Finnish Customs (Tulli) - official CN texts and tables republished from the EU Official Journal:
      https://tilastot.tulli.fi/en/nomenclatures-and-classifications/combined-nomenclature-cn
      files: "CN 2027 official texts.xlsx", "Correlation table between the CN versions of 2025 and 2026.xlsx",
             "Correlation table between the CN versions of 2026 and 2027.xlsx", "CN 2026 official texts.xlsx"
             (used to cross-check the Eurostat code list)

Usage:  python tools/build_cn_data.py --src /path/to/downloads
Writes: data/cn/cn2026.csv.gz, data/cn/cn2027.csv.gz, data/cn/correlation_2025_2026.csv,
        data/cn/correlation_2026_2027.csv (the supplementary-unit legend data/cn/supplementary_units.csv is maintained by hand).
"""

from __future__ import annotations

import argparse
import csv
import gzip
import io
import re
import xml.etree.ElementTree as ET
from pathlib import Path

import openpyxl

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "cn"
RDF = "{http://www.w3.org/1999/02/22-rdf-syntax-ns#}"
SK = "{http://www.w3.org/2004/02/skos/core#}"
LANG = "{http://www.w3.org/XML/1998/namespace}lang"
CN8 = re.compile(r"^\d{4} \d{2} \d{2}$")
SEG_MAX = 160


def _clean(label: str | None) -> str:
    text = re.sub(r"^[\d ]*", "", str(label or "")).strip()
    text = re.sub(r"^-+\s*", "", text).strip()
    text = re.sub(r"\s+", " ", text)
    return text if len(text) <= SEG_MAX else text[: SEG_MAX - 1].rstrip() + "…"


def parse_rdf(path: Path) -> dict[str, dict]:
    concepts: dict[str, dict] = {}
    for _, el in ET.iterparse(path, events=("end",)):
        if el.tag != RDF + "Description":
            continue
        m = re.match(r"http://data.europa.eu/xsp/cn\d{4}/(\d{12})$", el.get(RDF + "about") or "")
        if m:
            d: dict = {"id": m.group(1)}
            for ch in el:
                lang = ch.get(LANG)
                if ch.tag == SK + "prefLabel" and lang in ("en", "pl"):
                    d["pref_" + lang] = ch.text
                elif ch.tag == SK + "notation":
                    d["notation"] = ch.text
                elif ch.tag == SK + "broader":
                    d["broader"] = ch.get(RDF + "resource").rsplit("/", 1)[1]
                elif ch.tag.endswith("statUnitMeasure"):
                    d["su"] = ch.get(RDF + "resource").rsplit("/", 1)[1]
            concepts[d["id"]] = d
        el.clear()
    return concepts


def path_label(concepts: dict[str, dict], cid: str, lang: str) -> str:
    """Heading > ... > subheading: the official labels along the hierarchy."""
    parts, cur = [], concepts.get(cid)
    while cur is not None:
        parts.append(_clean(cur.get("pref_" + lang)))
        parent = concepts.get(cur.get("broader", ""))
        pnot = ((parent or {}).get("notation") or "").replace(" ", "")
        if parent is None or (pnot and (not pnot.isdigit() or len(pnot) <= 2)):  # stop below the chapter / section
            break
        cur = parent
    return " › ".join(p for p in reversed(parts) if p)


def finnish_codes(path: Path) -> dict[str, dict]:
    """CN official texts xlsx (CNKEY, CN, DASHES, DM, SU) -> {cn8: {su, desc_en}} with the dash hierarchy as path."""
    ws = openpyxl.load_workbook(path, read_only=True).worksheets[0]
    rows = list(ws.iter_rows(values_only=True))[1:]
    out: dict[str, dict] = {}
    stack: list[tuple[int, str]] = []
    heading = ""
    for _key, cn, dashes, text, su in rows:
        code = str(cn or "").replace(" ", "")
        if len(code) == 4 and code.isdigit():
            heading, stack = _clean(text), []
            continue
        level = len(str(dashes or "").strip())
        if level == 0:
            if len(code) == 8 and code.isdigit():  # heading that is itself a subheading (e.g. 0501 00 00)
                heading, stack = _clean(text), []
                out[code] = {"su": str(su or "-").strip(), "desc_en": heading}
            continue
        stack = [s for s in stack if s[0] < level] + [(level, _clean(text))]
        if len(code) == 8 and code.isdigit():
            out[code] = {"su": str(su or "-").strip(), "desc_en": " › ".join([heading] + [s[1] for s in stack])}
    return out


def correlation(path: Path) -> list[dict]:
    ws = openpyxl.load_workbook(path, read_only=True).worksheets[0]
    out = []
    for a, b, c in ws.iter_rows(values_only=True):
        old, new = str(a or "").replace(" ", ""), str(c or "").replace(" ", "")
        if re.fullmatch(r"\d{8}", old) and re.fullmatch(r"\d{8}", new):
            out.append({"old": old, "new": new, "partial": "Y" if str(b or "").strip() == "ex" else ""})
    return out


def write_gz(path: Path, rows: list[dict], fields: list[str], header: str) -> None:
    buf = io.StringIO()
    buf.write(header)
    w = csv.DictWriter(buf, fieldnames=fields, lineterminator="\n")
    w.writeheader()
    w.writerows(rows)
    path.write_bytes(gzip.compress(buf.getvalue().encode("utf-8"), mtime=0))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", required=True)
    src = Path(ap.parse_args().src)
    OUT.mkdir(parents=True, exist_ok=True)
    su_map = {r["eurostat_code"]: r["cn_abbrev"] for r in csv.DictReader(open(OUT / "supplementary_units.csv", encoding="utf-8"))}

    concepts = parse_rdf(src / "ESTAT-CN2026.rdf")
    rows26 = []
    for cid, d in concepts.items():
        if CN8.match(d.get("notation") or ""):
            su = d.get("su", "NO_SU")
            rows26.append({"cn8": d["notation"].replace(" ", ""), "su": "" if su == "NO_SU" else su_map[su],
                           "desc_en": path_label(concepts, cid, "en"), "desc_pl": path_label(concepts, cid, "pl")})
    rows26.sort(key=lambda r: r["cn8"])
    fin26 = finnish_codes(src / "CN 2026 official texts.xlsx")
    diff = set(fin26) ^ {r["cn8"] for r in rows26}
    assert not diff, f"Eurostat and Finnish Customs CN 2026 code lists differ: {sorted(diff)[:20]}"
    for r in rows26:
        fsu = fin26[r["cn8"]]["su"]
        assert (fsu if fsu != "-" else "") == r["su"], (r["cn8"], fsu, r["su"])
    write_gz(OUT / "cn2026.csv.gz", rows26, ["cn8", "su", "desc_en", "desc_pl"],
             "# CN 2026 (Annex I to Council Regulation (EEC) No 2658/87, version applicable from 1 January 2026) - source: Eurostat SKOS ESTAT-CN2026.rdf, data.europa.eu; cross-checked with Finnish Customs CN 2026 official texts\n")

    by26 = {r["cn8"]: r for r in rows26}
    heading_pl = {d["notation"].replace(" ", ""): _clean(d.get("pref_pl")) for d in concepts.values()
                  if re.fullmatch(r"\d{4}", (d.get("notation") or "").replace(" ", ""))}
    fin27 = finnish_codes(src / "CN 2027 official texts.xlsx")
    rows27 = []
    for code, d in sorted(fin27.items()):
        su = "" if d["su"] == "-" else d["su"]
        if code in by26:
            pl, pl_src = by26[code]["desc_pl"], "CN2026"
        else:
            pl, pl_src = heading_pl.get(code[:4], ""), "HEADING"
        rows27.append({"cn8": code, "su": su, "desc_en": d["desc_en"], "desc_pl": pl, "pl_source": pl_src})
    write_gz(OUT / "cn2027.csv.gz", rows27, ["cn8", "su", "desc_en", "desc_pl", "pl_source"],
             "# CN 2027 (Official Journal L 2026/2163) - source: Finnish Customs CN 2027 official texts (EN); Polish text taken from CN 2026 for unchanged codes, heading text for new codes\n")

    for name, fname in (("2025_2026", "Correlation table between the CN versions of 2025 and 2026.xlsx"),
                        ("2026_2027", "Correlation table between the CN versions of 2026 and 2027.xlsx")):
        rows = correlation(src / fname)
        with open(OUT / f"correlation_{name}.csv", "w", encoding="utf-8", newline="") as fh:
            fh.write(f"# CN {name.replace('_', ' -> ')} correlation (indicative, no legal value) - source: Finnish Customs, {fname}\n")
            w = csv.DictWriter(fh, fieldnames=["old", "new", "partial"], lineterminator="\n")
            w.writeheader()
            w.writerows(rows)
    print(f"CN2026 {len(rows26)} codes, CN2027 {len(rows27)} codes")


if __name__ == "__main__":
    main()
