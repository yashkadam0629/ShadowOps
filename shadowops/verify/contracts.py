"""Evidence contracts: each action in a SKILL.md declares what the agent must have proven.

Grounding (G1–G9) shows the agent's claims are real. Contracts (G10) show its *conclusion*
follows from those claims: e.g. `throttle` needs a grounded pacing ratio above the skill's
`overpace_ratio` and today's spend above `hot_today_vs_plan`. An agent that reads the right
data and then picks the wrong action is blocked here.

Condition forms (YAML):  [key, op, operand]   or   {any: [cond, cond, ...]}
  ops: lt lte gt gte eq ne abs_lte abs_gt present eq_param
  operand: a threshold name from the skill ("-name" negates it), or a literal
"""
from __future__ import annotations

OPS = {
    "lt": lambda v, x: v < x, "lte": lambda v, x: v <= x, "gt": lambda v, x: v > x, "gte": lambda v, x: v >= x,
    "eq": lambda v, x: v == x, "ne": lambda v, x: v != x,
    "abs_lte": lambda v, x: abs(v) <= x, "abs_gt": lambda v, x: abs(v) > x,
}


def _operand(skill, x):
    if isinstance(x, str):
        neg = x.startswith("-")
        name = x[1:] if neg else x
        if name in skill.thresholds:
            v = float(skill.thresholds[name])
            return -v if neg else v
    return x


def _holds(cond, claims_by_key, decision, skill) -> tuple[bool, str]:
    if isinstance(cond, dict) and "any" in cond:
        results = [_holds(c, claims_by_key, decision, skill) for c in cond["any"]]
        return any(ok for ok, _ in results), " OR ".join(m for _, m in results)
    key, op, *rest = cond
    if key not in claims_by_key:
        return False, f"missing evidence '{key}'"
    v = claims_by_key[key].value
    if op == "present":
        return v is not None, f"{key} present"
    if op == "eq_param":
        return v == decision.params.get(rest[0]), f"{key}={v} vs params.{rest[0]}={decision.params.get(rest[0])}"
    x = _operand(skill, rest[0])
    if v is None:
        return False, f"{key} is null"
    try:
        ok = OPS[op](v, x)
    except TypeError:
        return False, f"{key}={v!r} not comparable with {x!r}"
    return ok, f"{key}={v} {op} {rest[0]}({x})"


def check_contract(decision, skill) -> list[dict]:
    conds = (skill.evidence or {}).get(decision.action)
    if not conds:
        return []
    by_key = {c.key: c for c in decision.claims if c.key}
    issues = []
    for cond in conds:
        ok, msg = _holds(cond, by_key, decision, skill)
        if not ok:
            issues.append({"code": "contract_failed", "msg": f"{decision.action} requires {msg}"})
    return issues
