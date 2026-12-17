"""The structured decision every agent (offline, LLM, or rules) must return."""
from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


class Claim(BaseModel):
    statement: str
    key: str | None = None           # stable name the skill's evidence contracts refer to
    value: Any
    call_id: str | None = None       # raw claim: where the value came from
    path: str | None = None          # e.g. "today.publisher_revenue" or "publishers[3].ctr"
    op: Literal["ratio", "diff", "sum", "product", "rel_gap"] | None = None   # derived claim
    inputs: list[int] = Field(default_factory=list)   # indices of earlier claims


class Decision(BaseModel):
    case_id: str
    skill: str
    action: str
    params: dict[str, Any] = Field(default_factory=dict)
    cause: str = ""
    claims: list[Claim] = Field(default_factory=list)
    summary: str = ""
    agent: str = "offline"
    tool_calls: int = 0
    tokens: int = 0


class Case(BaseModel):
    case_id: str
    case_type: str
    day: int
    subject: str

    def brief(self) -> str:
        what = {"campaign_review": "campaign", "placement_health": "placement", "billing_check": "publisher"}[self.case_type]
        return f"Review {what} {self.subject} for day {self.day}. Case id {self.case_id}."
