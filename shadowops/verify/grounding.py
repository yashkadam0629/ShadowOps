"""Grounding guard: a decision may only execute if everything it asserts is backed by
tool calls actually made in this case.

Checks
  G1 unknown_call      claim cites a call id that was never made
  G2 bad_path          cited path does not exist in that call's result
  G3 value_mismatch    claimed value differs from the value at that path
  G4 bad_derivation    derived claim does not recompute from its inputs
  G5 unsupported_number a number in the summary matches no claim value
  G6 action_not_allowed action is not in the skill's action list
  G7 ungrounded_param  an action parameter (e.g. publisher_id) never appeared in any result
  G8 no_evidence       non-trivial action with no claims at all
  G9 tool_not_allowed  the agent called a tool outside the skill's tool list
  G10 contract_failed  the action's evidence contract (SKILL.md `evidence:`) is not met by
                       the agent's own claims: real evidence, wrong conclusion
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field

from ..agent.decision import Decision
from ..agent.paths import PathError, compute, resolve, same
from ..skills.loader import Skill
from ..tools.registry import ToolSession
from .contracts import check_contract

BENIGN = {"no_action", "accept"}
CONSTANTS = {24.0, 7.0, 1.0, 0.0}
_NUM = re.compile(r"(?<![A-Za-z0-9_])-?\d+(?:\.\d+)?(?:e[+-]?\d+)?")


@dataclass
class Verdict:
    ok: bool
    issues: list[dict] = field(default_factory=list)

    def codes(self) -> list[str]:
        return sorted({i["code"] for i in self.issues})


def _strip_ids(text: str) -> str:
    # ids like PUB05, CMP12, PUB01-RV contain digits that are not claims
    return re.sub(r"\b[A-Z]{2,}\d+(?:-[A-Z]+)?\b", " ", text)


def check(decision: Decision, skill: Skill, tools: ToolSession, contracts: bool = True) -> Verdict:
    issues: list[dict] = []

    def bad(code, msg, **kw):
        issues.append({"code": code, "msg": msg, **kw})

    if decision.action not in skill.actions:
        bad("action_not_allowed", f"'{decision.action}' is not an action of skill {skill.name}")
    for c in tools.calls:
        if c.tool not in skill.tools:
            bad("tool_not_allowed", f"{c.call_id} used {c.tool}, not in skill tool list")

    for i, cl in enumerate(decision.claims):
        if cl.op:
            if any(j >= i or j < 0 for j in cl.inputs):
                bad("bad_derivation", "derived claim refers to a later or missing claim", claim=i)
                continue
            v = compute(cl.op, [decision.claims[j].value for j in cl.inputs])
            if not same(v, cl.value):
                bad("bad_derivation", f"{cl.op}{cl.inputs} = {v}, claimed {cl.value}", claim=i)
            continue
        call = tools.get(cl.call_id or "")
        if call is None:
            bad("unknown_call", f"claim cites {cl.call_id}, which was never called", claim=i)
            continue
        try:
            v = resolve(call.result, cl.path or "")
        except PathError:
            bad("bad_path", f"{cl.call_id} has no field {cl.path}", claim=i)
            continue
        if not same(v, cl.value):
            bad("value_mismatch", f"{cl.call_id}:{cl.path} is {v}, claimed {cl.value}", claim=i)

    nums = [c.value for c in decision.claims if isinstance(c.value, (int, float)) and not isinstance(c.value, bool)]
    for m in _NUM.findall(_strip_ids(decision.summary)):
        x = float(m)
        if x in CONSTANTS:
            continue
        if not any(same(x, float(n), rel=0.02) or same(round(float(n), 4), x, rel=0.02) for n in nums):
            bad("unsupported_number", f"summary mentions {m}, which no claim supports")

    seen = json.dumps([c.result for c in tools.calls], default=str)
    for k, v in decision.params.items():
        if isinstance(v, str) and f'"{v}"' not in seen:
            bad("ungrounded_param", f"param {k}={v} never appeared in any tool result")

    if decision.action not in BENIGN and not decision.claims:
        bad("no_evidence", "non-trivial action with no claims")
    if contracts and decision.action in skill.actions:
        issues.extend(check_contract(decision, skill))
    return Verdict(ok=not issues, issues=issues)
