"""Shadow mode: for every case, the rules engine decides (and in production would act),
the agent decides in parallel on its own tool session, the guard checks the agent, and
everything is recorded with the full trace. Ground truth is attached only for scoring.

Deployment modes (per skill) decide what *would* be executed:
  shadow  -> rules act, agent only logged
  suggest -> agent's guarded decision goes to a human queue; rules act until approved
  act     -> agent's guarded decision executes; a blocked decision becomes escalate_to_human
"""
from __future__ import annotations

import time
from dataclasses import asdict, dataclass, field

from ..agent.decision import Case
from ..rules.engine import RuleEngine
from ..sim.exchange import World
from ..skills.loader import Skill
from ..tools.registry import ToolRegistry
from ..verify.grounding import BENIGN, check


@dataclass
class Record:
    case_id: str
    case_type: str
    day: int
    subject: str
    truth_action: str
    truth_cause: str
    truth_params: dict
    rule_action: str
    rule_fired: str
    agent: str
    agent_action: str
    agent_params: dict
    agent_cause: str
    corruption: str | None
    guard_ok: bool
    guard_codes: list[str]
    grounding_ok: bool            # layer 1 only (G1–G9), for the ablation
    executed_action: str          # what act-mode would do after the guard
    agent_tool_calls: int
    agent_ms: float
    trace: dict = field(default_factory=dict)

    def to_dict(self):
        return asdict(self)


def cases_for(world: World, types: tuple[str, ...] | None = None, every: int = 1) -> list[Case]:
    out = []
    for k, t in enumerate(sorted(world.truths.values(), key=lambda t: (t.day, t.case_id))):
        if types and t.case_type not in types:
            continue
        if t.case_type == "placement_health" and t.action == "no_action" and k % every:
            continue
        out.append(Case(case_id=t.case_id, case_type=t.case_type, day=t.day, subject=t.subject))
    return out


def run_case(case: Case, world: World, reg: ToolRegistry, skills: dict[str, Skill], agent, rules=RuleEngine(),
             keep_trace: bool = True) -> Record:
    truth = world.truths[case.case_id]
    rd = rules.decide(case, reg.session())
    skill = skills[case.case_type]
    sess = reg.session()
    t0 = time.perf_counter()
    dec = agent.decide(case, skill, sess)
    ms = (time.perf_counter() - t0) * 1000
    corruption = dec.params.pop("_corruption", None)
    v = check(dec, skill, sess)
    g_ok = check(dec, skill, sess, contracts=False).ok
    executed = dec.action if v.ok else "escalate_to_human"
    trace = {}
    if keep_trace:
        trace = {"brief": case.brief(), "calls": [{"id": c.call_id, "tool": c.tool, "args": c.args, "result": c.result, "ms": round(c.ms, 2)}
                                                  for c in sess.calls],
                 "decision": dec.model_dump(), "guard": v.issues}
    return Record(case.case_id, case.case_type, case.day, case.subject, truth.action, truth.cause, truth.params,
                  rd.action, rd.cause, dec.agent, dec.action, dec.params, dec.cause, corruption, v.ok, v.codes(), g_ok, executed,
                  len(sess.calls), round(ms, 2), trace)


def run_world(world: World, skills, agent, types=None, every: int = 1, keep_trace=False) -> list[Record]:
    reg = ToolRegistry(world.db)
    return [run_case(c, world, reg, skills, agent, keep_trace=keep_trace) for c in cases_for(world, types, every)]


def is_detection(action: str) -> bool:
    return action not in BENIGN
