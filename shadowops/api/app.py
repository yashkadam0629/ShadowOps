"""FastAPI service: run shadow evaluations, browse traces, replay cases, and promote skills.

    uvicorn shadowops.api.app:app --reload     ->  http://localhost:8000
"""
from __future__ import annotations

import json
import os
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from ..agent.faulty import FaultyAgent
from ..agent.offline import OfflineAgent
from ..governance.promotion import PromotionBoard, evaluate
from ..rules.engine import RULES
from ..shadow.metrics import by_type, disagreements, guard_stats, score
from ..shadow.runner import Record, run_world
from ..sim.exchange import build_world
from ..skills.loader import load_skills
from ..store import Store
from ..tools.registry import ToolRegistry

ROOT = Path(__file__).resolve().parents[2]
WEB = ROOT / "web"
RESULTS = ROOT / "results"

app = FastAPI(title="ShadowOps", version="1.0")
SKILLS = load_skills()
STORE = Store(os.getenv("SHADOWOPS_DB", str(RESULTS / "shadowops.db")))
BOARD = PromotionBoard(RESULTS / "promotion_state.json")


class RunIn(BaseModel):
    seed: int = 0
    worlds: int = 3                 # consecutive seeds; gates need ~300 cases per skill
    agent: str = "offline"          # offline | faulty | llm
    fault_rate: float = 0.3


class PromoteIn(BaseModel):
    run_id: int
    approver: str
    note: str = ""


def _records(run_id: int) -> list[Record]:
    rows = STORE.db.execute("SELECT record FROM records WHERE run_id=?", (run_id,)).fetchall()
    if not rows:
        raise HTTPException(404, "run not found")
    return [Record(**{"grounding_ok": True, **json.loads(r[0])}) for r in rows]


def _agent(a: RunIn):
    if a.agent == "offline":
        return OfflineAgent()
    if a.agent == "faulty":
        return FaultyAgent(OfflineAgent(), a.fault_rate, seed=a.seed + 1000)
    if a.agent == "llm":
        if not (os.getenv("ANTHROPIC_API_KEY") or os.getenv("OPENAI_API_KEY")):
            raise HTTPException(400, "set ANTHROPIC_API_KEY or OPENAI_API_KEY to use the LLM agent")
        from ..agent.llm import LLMAgent
        return LLMAgent()
    raise HTTPException(400, "unknown agent")


@app.get("/api/skills")
def skills():
    return [{"name": s.name, "case_type": s.case_type, "description": s.description, "tools": s.tools, "actions": s.actions,
             "risk": s.risk, "thresholds": s.thresholds, "body": s.body, "stage": BOARD.state(s.name).stage,
             "legacy_rules": RULES[s.case_type]} for s in SKILLS.values()]


@app.get("/api/tools")
def tools():
    import sqlite3
    return ToolRegistry(sqlite3.connect(":memory:")).schemas()


@app.post("/api/runs")
def new_run(a: RunIn):
    agent = _agent(a)
    types = None if a.agent != "llm" else ("billing_check",)    # keep LLM runs small and cheap
    worlds = 1 if a.agent == "llm" else max(1, min(a.worlds, 10))
    recs = []
    for s in range(a.seed, a.seed + worlds):
        rs = run_world(build_world(s), SKILLS, agent, types=types, keep_trace=True)
        for r in rs:
            r.case_id = f"s{s}.{r.case_id}"
        recs += rs
    summary = {"agent": score(recs, "agent"), "executed": score(recs, "executed"), "rules": score(recs, "rules"),
               "guard": {k: v for k, v in guard_stats(recs).items() if k != "codes"}}
    rid = STORE.save_run(a.seed, agent.name, recs, summary)
    return {"run_id": rid, **summary}


@app.get("/api/runs")
def runs():
    return STORE.runs()


@app.get("/api/runs/{run_id}")
def run_detail(run_id: int):
    recs = _records(run_id)
    return {"run_id": run_id, "by_type": {w: by_type(recs, w) for w in ("rules", "agent", "executed")},
            "guard": guard_stats(recs), "faults_in_world": sum(r.truth_action not in ("no_action", "accept") for r in recs)}


@app.get("/api/runs/{run_id}/records")
def run_records(run_id: int, filter: str = "all", limit: int = 300):
    try:
        return STORE.list_records(run_id, filter, limit)
    except KeyError:
        raise HTTPException(400, "bad filter")


@app.get("/api/runs/{run_id}/cases/{case_id}")
def case_trace(run_id: int, case_id: str):
    r = STORE.record(run_id, case_id)
    if not r:
        raise HTTPException(404, "case not found")
    return r


@app.get("/api/runs/{run_id}/disagreements")
def run_disagreements(run_id: int):
    return disagreements(_records(run_id))


@app.get("/api/runs/{run_id}/promotion")
def run_promotion(run_id: int):
    recs = _records(run_id)
    return {ct: {**evaluate([r for r in recs if r.case_type == ct], sk), "stage": BOARD.state(sk.name).stage,
                 "history": BOARD.state(sk.name).history} for ct, sk in SKILLS.items()}


@app.post("/api/promotion/{skill}/promote")
def promote(skill: str, p: PromoteIn):
    sk = next((s for s in SKILLS.values() if s.name == skill), None)
    if not sk:
        raise HTTPException(404, "unknown skill")
    recs = [r for r in _records(p.run_id) if r.case_type == sk.case_type]
    try:
        st = BOARD.promote(skill, evaluate(recs, sk), p.approver, p.note)
    except (PermissionError, ValueError) as e:
        raise HTTPException(409, str(e))
    return {"skill": skill, "stage": st.stage, "history": st.history}


@app.post("/api/promotion/{skill}/demote")
def demote(skill: str, reason: str = "manual", by: str = "operator"):
    st = BOARD.demote(skill, reason, by)
    return {"skill": skill, "stage": st.stage, "history": st.history}


@app.get("/api/benchmark")
def benchmark():
    f = RESULTS / "benchmark.json"
    if not f.exists():
        raise HTTPException(404, "run scripts/run_benchmark.py first")
    return json.loads(f.read_text())


app.mount("/figures", StaticFiles(directory=str(RESULTS / "figures"), check_dir=False), name="figures")
app.mount("/static", StaticFiles(directory=str(WEB)), name="static")


@app.get("/")
def index():
    return FileResponse(WEB / "index.html")
