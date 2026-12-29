"""Governance of the close: agent allowlists, human approval queue (four-eyes above a threshold) and audit trail.

Agents can read data, run their check and propose a fix. They can never change source data, approve or close.
All state lives in the caller's object (the Streamlit session).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone

import pandas as pd

DEFAULT_THRESHOLD = 10000.0
PENDING, AWAITING_SECOND, APPROVED, REJECTED = "PENDING", "AWAITING_SECOND", "APPROVED", "REJECTED"

AGENTS: dict[str, frozenset] = {
    "mapping": frozenset({"read:vat", "run:mapping", "propose_fix"}),
    "vatid": frozenset({"read:vat", "run:vatid", "propose_fix"}),
    "cn8": frozenset({"read:intrastat", "run:cn8", "propose_fix"}),
    "sync": frozenset({"read:vat", "read:intrastat", "run:sync", "propose_fix"}),
    "esl": frozenset({"read:vat", "read:intrastat", "run:esl", "propose_fix"}),
    "gl": frozenset({"read:vat", "read:gl", "run:gl", "propose_fix"}),
}
FORBIDDEN = ("change_source_data", "approve", "explain_item", "close_period")


class GovernanceError(ValueError):
    """args[0] is a text key."""


def authorize(agent: str, action: str) -> None:
    if action not in AGENTS.get(agent, ()):
        raise GovernanceError("err_not_allowed")


@dataclass
class Proposal:
    id: str
    agent: str
    area: str                 # vat / esl / intrastat / gl
    company_code: str
    document: str
    rule: str
    severity: str             # ERROR blocks the close, WARNING is advisory
    amount: float
    field_kind: str
    field: str
    evidence: str
    issue: tuple              # (en, pl)
    fix: tuple                # (en, pl)
    status: str = PENDING
    approvals: list = field(default_factory=list)
    decided_by: str = ""
    comment: str = ""

    @property
    def blocking(self) -> bool:
        return self.severity == "ERROR" and self.status != APPROVED


def _who(name: str) -> str:
    return " ".join(str(name or "").split())


@dataclass
class Workflow:
    proposals: list = field(default_factory=list)
    threshold: float = DEFAULT_THRESHOLD
    audit: list = field(default_factory=list)
    edits: dict = field(default_factory=dict)       # item_id -> {explanation, owner, status}
    closed: dict = field(default_factory=dict)      # company_code -> person

    def log(self, actor, event, data="", rule="", decision="", approver="", company="", ref=""):
        self.audit.append({"seq": len(self.audit) + 1, "timestamp": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC"),
                           "actor": actor, "event": event, "company_code": company, "reference": ref, "data": data,
                           "rule": rule, "decision": decision, "approver": approver})

    def propose(self, p: Proposal) -> None:
        authorize(p.agent, "propose_fix")
        self.proposals.append(p)
        self.log(p.agent, "PROPOSED", p.evidence, p.rule, PENDING, "", p.company_code, p.id)

    def get(self, pid: str) -> Proposal:
        for p in self.proposals:
            if p.id == pid:
                return p
        raise GovernanceError("err_unknown")

    def required(self, p: Proposal) -> int:
        return 2 if abs(p.amount) > self.threshold else 1

    def _guard(self, company: str, who: str) -> str:
        who = _who(who)
        if not who:
            raise GovernanceError("err_name")
        if who.lower() in AGENTS:
            raise GovernanceError("err_not_allowed")
        if company in self.closed:
            raise GovernanceError("err_closed")
        return who

    def approve(self, pid: str, who: str, comment: str = "") -> str:
        p = self.get(pid)
        who = self._guard(p.company_code, who)
        if p.status not in (PENDING, AWAITING_SECOND):
            raise GovernanceError("err_decided")
        if who.casefold() in {a.casefold() for a in p.approvals}:
            self.log(who, "DENIED", p.evidence, "FOUR_EYES", "DENIED", who, p.company_code, p.id)
            raise GovernanceError("err_same")
        p.approvals.append(who)
        p.comment = comment or p.comment
        p.status = APPROVED if len(p.approvals) >= self.required(p) else AWAITING_SECOND
        p.decided_by = ", ".join(p.approvals)
        self.log(who, "APPROVAL", p.evidence + (f" | {comment}" if comment else ""), p.rule, p.status, who, p.company_code, p.id)
        return p.status

    def reject(self, pid: str, who: str, comment: str = "") -> str:
        p = self.get(pid)
        who = self._guard(p.company_code, who)
        if p.status not in (PENDING, AWAITING_SECOND):
            raise GovernanceError("err_decided")
        p.status, p.decided_by, p.comment = REJECTED, who, comment
        self.log(who, "REJECTION", p.evidence + (f" | {comment}" if comment else ""), p.rule, REJECTED, who, p.company_code, p.id)
        return p.status

    def reopen(self, pid: str, who: str) -> None:
        p = self.get(pid)
        who = self._guard(p.company_code, who)
        p.status, p.approvals, p.decided_by, p.comment = PENDING, [], "", ""
        self.log(who, "REOPENED", p.evidence, p.rule, PENDING, who, p.company_code, p.id)

    def set_threshold(self, value: float, who: str) -> None:
        value = max(0.0, float(value))
        if value == self.threshold:
            return
        who = self._guard("", who)
        if self.closed:
            raise GovernanceError("err_closed")
        self.log(who, "THRESHOLD", f"{self.threshold:,.2f} -> {value:,.2f}", "FOUR_EYES", "CHANGED", who)
        self.threshold = value
        for p in self.proposals:  # a lower threshold re-opens single approvals; a higher one never auto-approves
            if p.status == APPROVED and len(p.approvals) < self.required(p):
                p.status = AWAITING_SECOND

    def edit_item(self, item_id: str, company: str, who: str, **changes) -> None:
        who = self._guard(company, who)
        cur = self.edits.setdefault(item_id, {})
        diff = {k: str(v or "").strip() for k, v in changes.items() if k in ("explanation", "owner", "status")}
        cur.update(diff)
        self.log(who, "ITEM_EDIT", "; ".join(f"{k}={v}" for k, v in diff.items()), "GL_OPEN_ITEM", "UPDATED", who, company, item_id)

    def close_period(self, company: str, who: str, blockers: int) -> None:
        who = self._guard(company, who)
        if blockers:
            self.log(who, "DENIED", f"blockers={blockers}", "CLOSE_GATE", "DENIED", who, company)
            raise GovernanceError("err_blocked")
        self.closed[company] = who
        self.log(who, "CLOSED", "blockers=0", "CLOSE_GATE", "CLOSED", who, company)

    def audit_frame(self) -> pd.DataFrame:
        return pd.DataFrame(self.audit, columns=["seq", "timestamp", "actor", "event", "company_code", "reference", "data", "rule", "decision", "approver"])
