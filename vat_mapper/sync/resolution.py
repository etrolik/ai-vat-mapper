"""Resolution log for the VAT <-> Intrastat differences (v3.8.0).

Every open item gets a row with the proposed diagnosis prefilled. The user accepts or changes the decision, adds a
comment and sets the status (Open / Resolved / Carried forward). The log is exported / imported as CSV so it can be kept
between months: items that were not resolved in the previous log reappear in the next one ("carried forward").
"""

from __future__ import annotations

import io
from datetime import date

import pandas as pd

from vat_mapper.sync.diagnose import DECISIONS, MANUAL, deadline_text
from vat_mapper.sync.texts import CHECK, UNEXPLAINED

OPEN, RESOLVED, CARRIED = "OPEN", "RESOLVED", "CARRIED_FORWARD"
STATUSES = [OPEN, RESOLVED, CARRIED]
STATUS_TEXT = {"en": {OPEN: "Open", RESOLVED: "Resolved", CARRIED: "Carried forward"},
               "pl": {OPEN: "Otwarte", RESOLVED: "Rozwiązane", CARRIED: "Przeniesione"}}
STATUS_COLOUR = {OPEN: "FFC7CE", RESOLVED: "C6EFCE", CARRIED: "FFEB9C"}
LOG_COLS = ["item_key", "month", "company_code", "country", "flow", "document", "category", "class", "amount", "abs_amount", "diagnosis",
            "confidence", "proposed_decision", "decision", "owner", "deadline", "comment", "status", "first_seen", "updated", "carried"]


def build(diag: pd.DataFrame, previous: pd.DataFrame | None = None, lang: str = "en", today: str | None = None) -> pd.DataFrame:
    """Log for the current diagnosis. previous = an imported log (CSV): its decisions, comments and statuses are kept for the
    same items; its unresolved items that are not in the current data reappear as carried forward."""
    today = today or date.today().isoformat()
    lg = "pl" if lang == "pl" else "en"
    rows = []
    prev = {} if previous is None or previous.empty else {r["item_key"]: r for r in previous.to_dict("records")}
    for r in (diag.to_dict("records") if diag is not None else []):
        p = prev.get(r["item_key"])
        row = dict(item_key=r["item_key"], month=r["month"], company_code=r["company_code"], country=r["country"], flow=r["flow"],
                   document=r["document"], category=r["category"], **{"class": r["class"]}, amount=r["amount"], abs_amount=r["abs_amount"],
                   diagnosis=r["diagnosis"], confidence=r["confidence"], proposed_decision=r["decision"], decision=r["decision"], owner=r["owner"],
                   deadline=r.get(f"deadline_{lg}", ""), comment="", status=OPEN, first_seen=r["month"].split(", ")[0], updated=today, carried=False)
        if p is not None:
            row.update(decision=p.get("decision") or row["decision"], comment=p.get("comment") or "", first_seen=p.get("first_seen") or row["first_seen"],
                       owner=p.get("owner") or row["owner"], status=p.get("status") if p.get("status") in STATUSES else OPEN,
                       updated=p.get("updated") or today)
            if row["status"] == CARRIED:  # the item is still in the data -> it is open again in this period
                row["status"], row["carried"] = OPEN, True
        rows.append(row)
    keys = {r["item_key"] for r in rows}
    for k, p in prev.items():
        if k in keys or p.get("status") == RESOLVED:
            continue
        row = {c: p.get(c, "") for c in LOG_COLS}
        row.update(status=CARRIED, carried=True)
        rows.append(row)
    out = pd.DataFrame(rows, columns=LOG_COLS)
    return localize(normalise(out), lg)


def localize(log: pd.DataFrame, lang: str = "en") -> pd.DataFrame:
    """The only free text the log derives (the deadline hint) in the selected language, from the codes of each row (v3.8.1).
    Rows read from a CSV written in another language, and rows whose decision was changed, get the right hint."""
    f = log.copy()
    if len(f):
        f["deadline"] = [deadline_text(d, dec, p, lang) or old for d, dec, p, old in
                         zip(f["diagnosis"], f["decision"], f["proposed_decision"], f["deadline"])]
    return f


def normalise(log: pd.DataFrame) -> pd.DataFrame:
    f = log.copy()
    for c in LOG_COLS:
        if c not in f:
            f[c] = "" if c not in ("amount", "abs_amount", "carried") else (False if c == "carried" else 0.0)
    for c in ("amount", "abs_amount"):
        f[c] = pd.to_numeric(f[c], errors="coerce").fillna(0.0).round(2)
    f["carried"] = f["carried"].astype(str).str.lower().isin({"true", "1", "yes"})
    txt = [c for c in LOG_COLS if c not in ("amount", "abs_amount", "carried")]
    f[txt] = f[txt].fillna("").astype(str)
    f.loc[~f["status"].isin(STATUSES), "status"] = OPEN
    f.loc[~f["decision"].isin(DECISIONS), "decision"] = f.loc[~f["decision"].isin(DECISIONS), "proposed_decision"].where(
        f.loc[~f["decision"].isin(DECISIONS), "proposed_decision"].isin(DECISIONS), MANUAL)
    return f[LOG_COLS].reset_index(drop=True)


def to_csv(log: pd.DataFrame, lang: str = "en") -> bytes:
    """Technical column names and codes (language-neutral); the deadline hint in the selected language."""
    return localize(normalise(log), "pl" if lang == "pl" else "en").to_csv(index=False).encode("utf-8-sig")


def from_csv(data: bytes | str) -> pd.DataFrame:
    text = data.decode("utf-8-sig", errors="replace") if isinstance(data, (bytes, bytearray)) else data
    sep = ";" if text.split("\n", 1)[0].count(";") > text.split("\n", 1)[0].count(",") else ","
    raw = pd.read_csv(io.StringIO(text), dtype=str, keep_default_na=False, sep=sep)
    if "item_key" not in raw.columns:
        raise ValueError("not a resolution log: column item_key missing")
    return normalise(raw)


def kpis(log: pd.DataFrame) -> dict:
    """Resolved vs open amount and the goal metric: unexplained without action (no diagnosis and no decision taken)."""
    if log is None or log.empty:
        return dict(items=0, open_items=0, resolved_items=0, carried_items=0, open_abs=0.0, resolved_abs=0.0, carried_abs=0.0,
                    unexplained_abs=0.0, unexplained_diagnosed=0.0, unexplained_no_diagnosis=0.0, without_action=0.0)
    u = log[log["class"] == UNEXPLAINED]
    res = log["status"] == RESOLVED
    no_action = (log["class"].isin([UNEXPLAINED, CHECK])) & (log["decision"] == MANUAL) & (log["diagnosis"] == "MANUAL") & ~res
    return dict(items=len(log), open_items=int((log["status"] == OPEN).sum()), resolved_items=int(res.sum()),
                carried_items=int((log["status"] == CARRIED).sum()),
                open_abs=round(float(log.loc[log["status"] == OPEN, "abs_amount"].sum()), 2),
                resolved_abs=round(float(log.loc[res, "abs_amount"].sum()), 2),
                carried_abs=round(float(log.loc[log["status"] == CARRIED, "abs_amount"].sum()), 2),
                unexplained_abs=round(float(u["abs_amount"].sum()), 2),
                unexplained_diagnosed=round(float(u.loc[u["diagnosis"] != "MANUAL", "abs_amount"].sum()), 2),
                unexplained_no_diagnosis=round(float(u.loc[u["diagnosis"] == "MANUAL", "abs_amount"].sum()), 2),
                without_action=round(float(log.loc[no_action & (log["class"] == UNEXPLAINED), "abs_amount"].sum()), 2))
