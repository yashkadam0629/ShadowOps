"""Scoring shadow-mode records against ground truth."""
from __future__ import annotations

from collections import Counter, defaultdict

from ..verify.grounding import BENIGN


def _rate(a, b):
    return round(a / b, 4) if b else None


def score(records, who: str = "agent") -> dict:
    """who: 'rules' | 'agent' (raw agent output) | 'executed' (agent after the guard)."""
    key = {"rules": "rule_action", "agent": "agent_action", "executed": "executed_action"}[who]
    n = len(records)
    pos = [r for r in records if r.truth_action not in BENIGN]
    neg = [r for r in records if r.truth_action in BENIGN]
    act = lambda r: getattr(r, key)
    correct = sum(act(r) == r.truth_action for r in records)
    detected = sum(act(r) not in BENIGN for r in pos)
    right_fix = sum(act(r) == r.truth_action for r in pos)
    false_actions = sum(act(r) not in BENIGN and act(r) != "escalate_to_human" for r in neg)
    escalations = sum(act(r) == "escalate_to_human" for r in records)
    wrong_nonbenign = sum(act(r) not in BENIGN and act(r) not in ("escalate_to_human",) and act(r) != r.truth_action for r in records)
    return {"n": n, "accuracy": _rate(correct, n), "detection_recall": _rate(detected, len(pos)),
            "correct_fix_rate": _rate(right_fix, len(pos)), "false_action_rate": _rate(false_actions, len(neg)),
            "wrong_action_rate": _rate(wrong_nonbenign, n), "escalation_rate": _rate(escalations, n)}


def guard_stats(records) -> dict:
    corrupted = [r for r in records if r.corruption]
    clean = [r for r in records if not r.corruption]
    by_kind = defaultdict(lambda: [0, 0, 0])
    for r in corrupted:
        by_kind[r.corruption][0] += 1
        by_kind[r.corruption][1] += (not r.guard_ok)
        by_kind[r.corruption][2] += (not getattr(r, "grounding_ok", r.guard_ok))
    return {"corrupted": len(corrupted), "caught": sum(not r.guard_ok for r in corrupted),
            "catch_rate": _rate(sum(not r.guard_ok for r in corrupted), len(corrupted)),
            "grounding_only_catch_rate": _rate(sum(not getattr(r, "grounding_ok", r.guard_ok) for r in corrupted), len(corrupted)),
            "false_block_rate": _rate(sum(not r.guard_ok for r in clean), len(clean)),
            "by_kind": {k: {"n": v[0], "caught": v[1], "rate": _rate(v[1], v[0]), "grounding_only_rate": _rate(v[2], v[0])}
                        for k, v in sorted(by_kind.items())},
            "codes": dict(Counter(c for r in records for c in r.guard_codes))}


def by_type(records, who="agent") -> dict:
    groups = defaultdict(list)
    for r in records:
        groups[r.case_type].append(r)
    return {k: score(v, who) for k, v in sorted(groups.items())}


def disagreements(records) -> list[dict]:
    """Rule vs agent disagreements grouped into patterns: the agenda for an SME logic-mapping session."""
    groups = defaultdict(list)
    for r in records:
        if r.rule_action != r.agent_action:
            groups[(r.case_type, r.rule_action, r.agent_action)].append(r)
    out = []
    for (ct, ra, aa), rs in sorted(groups.items(), key=lambda kv: -len(kv[1])):
        out.append({"case_type": ct, "rule_action": ra, "agent_action": aa, "count": len(rs),
                    "rule_fired": Counter(r.rule_fired for r in rs).most_common(1)[0][0],
                    "agent_right": sum(r.agent_action == r.truth_action for r in rs),
                    "rule_right": sum(r.rule_action == r.truth_action for r in rs),
                    "truth": dict(Counter(r.truth_action for r in rs)),
                    "examples": [r.case_id for r in rs[:5]]})
    return out
