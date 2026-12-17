"""Promotion gates: a skill moves shadow -> suggest -> act only when its shadow record
clears every gate AND a named human signs off. Demotion is automatic if live metrics
regress. Every change is appended to an audit log.
"""
from __future__ import annotations

import json
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path

from ..shadow.metrics import score

STAGES = ["shadow", "suggest", "act"]


@dataclass
class Gates:
    min_cases: int = 300
    min_accuracy: float = 0.95
    must_beat_rules: bool = True
    max_false_action_rate: float = 0.01
    max_wrong_action_rate: float = 0.01
    max_guard_block_rate: float = 0.02        # share of agent decisions the guard had to block
    max_high_risk_errors: int = 0             # wrong high-risk actions (e.g. block_publisher) in the window


@dataclass
class SkillState:
    skill: str
    stage: str = "shadow"
    history: list[dict] = field(default_factory=list)


def evaluate(records, skill, gates: Gates = Gates()) -> dict:
    a, r = score(records, "agent"), score(records, "rules")
    blocked = sum(not x.guard_ok for x in records)
    high = {k for k, v in skill.risk.items() if v == "high"}
    high_err = sum(1 for x in records if x.agent_action in high and x.agent_action != x.truth_action)
    checks = [
        ("cases", len(records) >= gates.min_cases, f"{len(records)} >= {gates.min_cases}"),
        ("accuracy", (a["accuracy"] or 0) >= gates.min_accuracy, f"{a['accuracy']} >= {gates.min_accuracy}"),
        ("beats_rules", (not gates.must_beat_rules) or (a["accuracy"] or 0) >= (r["accuracy"] or 0),
         f"agent {a['accuracy']} vs rules {r['accuracy']}"),
        ("false_actions", (a["false_action_rate"] or 0) <= gates.max_false_action_rate,
         f"{a['false_action_rate']} <= {gates.max_false_action_rate}"),
        ("wrong_actions", (a["wrong_action_rate"] or 0) <= gates.max_wrong_action_rate,
         f"{a['wrong_action_rate']} <= {gates.max_wrong_action_rate}"),
        ("grounding", blocked / max(1, len(records)) <= gates.max_guard_block_rate,
         f"{round(blocked / max(1, len(records)), 4)} <= {gates.max_guard_block_rate}"),
        ("high_risk", high_err <= gates.max_high_risk_errors, f"{high_err} wrong {sorted(high) or '-'} <= {gates.max_high_risk_errors}"),
    ]
    return {"skill": skill.name, "eligible": all(ok for _, ok, _ in checks),
            "checks": [{"gate": g, "pass": ok, "detail": d} for g, ok, d in checks], "agent": a, "rules": r}


class PromotionBoard:
    def __init__(self, path: Path | None = None):
        self.path = path
        self.states: dict[str, SkillState] = {}
        if path and path.exists():
            for k, v in json.loads(path.read_text()).items():
                self.states[k] = SkillState(**v)

    def state(self, skill: str) -> SkillState:
        return self.states.setdefault(skill, SkillState(skill))

    def _save(self):
        if self.path:
            self.path.write_text(json.dumps({k: asdict(v) for k, v in self.states.items()}, indent=2))

    def promote(self, skill: str, evaluation: dict, approver: str, note: str = "") -> SkillState:
        st = self.state(skill)
        if not approver.strip():
            raise PermissionError("promotion needs a named human approver")
        if not evaluation["eligible"]:
            failed = [c["gate"] for c in evaluation["checks"] if not c["pass"]]
            raise PermissionError(f"gates not met: {failed}")
        i = STAGES.index(st.stage)
        if i == len(STAGES) - 1:
            raise ValueError("already at act")
        st.history.append({"at": time.strftime("%Y-%m-%dT%H:%M:%S"), "from": st.stage, "to": STAGES[i + 1],
                           "by": approver, "note": note, "gates": evaluation["checks"]})
        st.stage = STAGES[i + 1]
        self._save()
        return st

    def demote(self, skill: str, reason: str, by: str = "auto") -> SkillState:
        st = self.state(skill)
        if st.stage != "shadow":
            st.history.append({"at": time.strftime("%Y-%m-%dT%H:%M:%S"), "from": st.stage, "to": "shadow", "by": by, "note": reason})
            st.stage = "shadow"
            self._save()
        return st

    def watchdog(self, skill: str, live_records, gates: Gates = Gates()) -> SkillState:
        """Auto-demote if live (act-stage) behaviour breaks the safety gates."""
        st = self.state(skill)
        if st.stage == "shadow" or not live_records:
            return st
        a = score(live_records, "executed")
        if (a["false_action_rate"] or 0) > gates.max_false_action_rate * 2 or (a["wrong_action_rate"] or 0) > gates.max_wrong_action_rate * 2:
            return self.demote(skill, f"live regression: false={a['false_action_rate']} wrong={a['wrong_action_rate']}")
        return st
