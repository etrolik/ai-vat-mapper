"""Step-by-step checklist for finishing the month-end close of one company code (v3.14.0).

The checklist only reads the governance state. It never approves, reopens or closes anything itself.
"""

from __future__ import annotations

from vat_mapper.close import governance as G

STEPS = ("approve", "second", "explain", "close")


def company_checklist(run, company: str) -> dict:
    """Return {'closed', 'steps': [{key, state, count, ...}], 'next', 'limit'} for one company.

    state is 'done', 'next', 'todo' or 'closed'. Rejected blocking proposals belong to step 1: they must be
    returned to the queue and approved before the close.
    """
    wf = run.workflow
    props = [p for p in wf.proposals if p.company_code == company and p.severity == "ERROR"]
    pending = [p for p in props if p.status == G.PENDING]
    rejected = [p for p in props if p.status == G.REJECTED]
    second = [p for p in props if p.status == G.AWAITING_SECOND]
    blockers = run.blockers(company)
    items = [b for b in blockers if b["kind"] == "item"]
    limit = sum(1 for b in blockers if b["kind"] == "limit")
    closed = company in wf.closed
    upcoming_second = [p for p in pending + rejected if wf.required(p) == 2]
    counts = {
        "approve": len(pending) + len(rejected),
        "second": len(second),
        "explain": len(items),
        "close": 0 if (not blockers and not closed) else len(blockers),
    }
    steps = []
    for key in STEPS:
        if key == "close":
            done = closed
        else:
            done = counts[key] == 0 and not (key == "approve" and limit) and not (key == "second" and upcoming_second)
        steps.append({"key": key, "done": done, "count": counts[key]})
    nxt = None
    if not closed:
        nxt = next((s["key"] for s in steps if not s["done"]), "close")
    for s in steps:
        s["state"] = "closed" if closed else ("done" if s["done"] else ("next" if s["key"] == nxt else "todo"))
    first_approvers = sorted({a for p in second for a in p.approvals})
    return {
        "company": company, "closed": closed, "closed_by": wf.closed.get(company, ""), "steps": steps, "next": nxt,
        "pending": [p.id for p in pending], "rejected": [p.id for p in rejected], "second": [p.id for p in second],
        "items": [b["ref"] for b in items], "limit": limit, "blockers": len(blockers),
        "first_approvers": first_approvers, "ready": not blockers and not closed,
    }


def companies_to_show(run) -> list[str]:
    """Companies that are not closed yet (with blockers, or ready to close)."""
    return [c for c in run.companies if c not in run.workflow.closed]
