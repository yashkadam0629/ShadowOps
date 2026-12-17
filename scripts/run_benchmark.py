"""Full benchmark: N simulated two-week exchanges; rules vs offline agent vs faulty agent (+guard).

    python scripts/run_benchmark.py --seeds 20
Writes results/benchmark.json, results/report.md, results/figures/*.png, and stores runs in results/shadowops.db.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from shadowops.agent.faulty import FaultyAgent          # noqa: E402
from shadowops.agent.offline import OfflineAgent        # noqa: E402
from shadowops.governance.promotion import evaluate     # noqa: E402
from shadowops.shadow.metrics import by_type, disagreements, guard_stats, score  # noqa: E402
from shadowops.shadow.runner import run_world           # noqa: E402
from shadowops.sim.exchange import build_world          # noqa: E402
from shadowops.skills.loader import load_skills         # noqa: E402
from shadowops.store import Store                       # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seeds", type=int, default=20)
    ap.add_argument("--fault-rate", type=float, default=0.3)
    ap.add_argument("--no-store", action="store_true")
    a = ap.parse_args()
    skills = load_skills()
    store = None if a.no_store else Store()
    clean, faulty = [], []
    t0 = time.time()
    for s in range(a.seeds):
        w = build_world(s)
        rc = run_world(w, skills, OfflineAgent(), keep_trace=(s == 0))
        rf = run_world(w, skills, FaultyAgent(OfflineAgent(), a.fault_rate, seed=1000 + s), keep_trace=(s == 0))
        clean += rc
        faulty += rf
        if store and s == 0:
            store.save_run(s, "offline", rc, score(rc, "agent"))
            store.save_run(s, f"faulty({a.fault_rate})", rf, score(rf, "executed"))
        print(f"seed {s}: {len(rc)} cases", flush=True)
    res = {
        "config": {"seeds": a.seeds, "fault_rate": a.fault_rate, "cases": len(clean), "seconds": round(time.time() - t0, 1)},
        "overall": {"rules": score(clean, "rules"), "agent": score(clean, "agent"),
                    "faulty_raw": score(faulty, "agent"), "faulty_guarded": score(faulty, "executed")},
        "by_type": {"rules": by_type(clean, "rules"), "agent": by_type(clean, "agent"),
                    "faulty_raw": by_type(faulty, "agent"), "faulty_guarded": by_type(faulty, "executed")},
        "guard": guard_stats(faulty),
        "guard_clean": guard_stats(clean),
        "disagreements": disagreements(clean)[:25],
        "promotion": {ct: evaluate([r for r in clean if r.case_type == ct], sk) for ct, sk in skills.items()},
        "promotion_faulty": {ct: evaluate([r for r in faulty if r.case_type == ct], sk) for ct, sk in skills.items()},
        "cost": {"agent_tool_calls_per_case": round(sum(r.agent_tool_calls for r in clean) / len(clean), 2),
                 "agent_ms_per_case": round(sum(r.agent_ms for r in clean) / len(clean), 2)},
    }
    out = ROOT / "results"
    out.mkdir(exist_ok=True)
    (out / "benchmark.json").write_text(json.dumps(res, indent=2, default=str))
    print(json.dumps(res["overall"], indent=1))
    print("guard:", {k: v for k, v in res["guard"].items() if k != "codes"})


if __name__ == "__main__":
    main()
