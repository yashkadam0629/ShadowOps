"""Replay one case in the terminal: tool calls, claims, guard verdict.

    python scripts/run_demo.py                      # first IVT case in world 0
    python scripts/run_demo.py --action restate_timezone --seed 4
    python scripts/run_demo.py --faulty             # same case, through the unreliable agent
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from shadowops.agent.decision import Case          # noqa: E402
from shadowops.agent.faulty import FaultyAgent     # noqa: E402
from shadowops.agent.offline import OfflineAgent   # noqa: E402
from shadowops.rules.engine import RuleEngine      # noqa: E402
from shadowops.sim.exchange import build_world     # noqa: E402
from shadowops.skills.loader import load_skills    # noqa: E402
from shadowops.tools.registry import ToolRegistry  # noqa: E402
from shadowops.verify.grounding import check       # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("--seed", type=int, default=0)
ap.add_argument("--action", default="block_publisher", help="ground-truth action of the case to replay")
ap.add_argument("--faulty", action="store_true")
a = ap.parse_args()

w, skills = build_world(a.seed), load_skills()
t = next(t for t in sorted(w.truths.values(), key=lambda t: t.case_id) if t.action == a.action)
case = Case(case_id=t.case_id, case_type=t.case_type, day=t.day, subject=t.subject)
reg = ToolRegistry(w.db)
agent = FaultyAgent(OfflineAgent(), 1.0, seed=a.seed) if a.faulty else OfflineAgent()
s = reg.session()
d = agent.decide(case, skills[t.case_type], s)
kind = d.params.pop("_corruption", None)
v = check(d, skills[t.case_type], s)

print(f"\n{case.brief()}\nground truth: {t.action} ({t.cause})")
print(f"rules engine: {RuleEngine().decide(case, reg.session()).action}\n")
for c in s.calls:
    print(f"  {c.call_id} {c.tool}({json.dumps(c.args)})")
print(f"\nagent ({d.agent}{', injected ' + kind if kind else ''}): {d.action} {d.params or ''}\n  {d.summary}")
for i, c in enumerate(d.claims):
    src = f"{c.op}{c.inputs}" if c.op else f"{c.call_id} -> {c.path}"
    print(f"  [{i}] {c.statement} = {c.value}   ({src})")
print("\nguard:", "PASS" if v.ok else "BLOCKED -> escalate_to_human")
for i in v.issues:
    print(f"  {i['code']}: {i['msg']}")
