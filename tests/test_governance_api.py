import pytest
from fastapi.testclient import TestClient

from shadowops.agent.faulty import FaultyAgent
from shadowops.agent.offline import OfflineAgent
from shadowops.governance.promotion import Gates, PromotionBoard, evaluate
from shadowops.shadow.metrics import disagreements, score
from shadowops.shadow.runner import run_world


@pytest.fixture(scope="module")
def recs(world, skills):
    return run_world(world, skills, OfflineAgent())


def test_metrics_shapes(recs):
    s = score(recs, "rules")
    assert 0 <= s["accuracy"] <= 1 and s["n"] == len(recs)
    d = disagreements(recs)
    assert d and d[0]["count"] >= d[-1]["count"]


def test_promotion_needs_gates_and_human(recs, skills, tmp_path):
    sk = skills["placement_health"]
    ev = evaluate([r for r in recs if r.case_type == "placement_health"], sk, Gates(min_cases=100))
    assert ev["eligible"]
    board = PromotionBoard(tmp_path / "s.json")
    with pytest.raises(PermissionError):
        board.promote(sk.name, ev, approver="")
    assert board.promote(sk.name, ev, approver="Head of BI").stage == "suggest"
    assert board.promote(sk.name, ev, approver="Head of BI").stage == "act"
    with pytest.raises(ValueError):
        board.promote(sk.name, ev, approver="Head of BI")
    assert PromotionBoard(tmp_path / "s.json").state(sk.name).stage == "act"      # persisted


def test_faulty_agent_never_eligible(world, skills):
    recs = run_world(world, skills, FaultyAgent(OfflineAgent(), 0.3, seed=2))
    for ct, sk in skills.items():
        assert not evaluate([r for r in recs if r.case_type == ct], sk, Gates(min_cases=50))["eligible"]


def test_watchdog_demotes_on_regression(world, skills, tmp_path):
    sk = skills["billing_check"]
    board = PromotionBoard(tmp_path / "s.json")
    board.state(sk.name).stage = "act"
    live = [r for r in run_world(world, skills, FaultyAgent(OfflineAgent(), 0.6, seed=3)) if r.case_type == "billing_check"]
    for r in live:          # pretend the guard was switched off in production
        r.executed_action = r.agent_action
    assert board.watchdog(sk.name, live).stage == "shadow"


def test_api_end_to_end(tmp_path, monkeypatch):
    monkeypatch.setenv("SHADOWOPS_DB", str(tmp_path / "t.db"))
    import importlib

    import shadowops.api.app as appmod
    importlib.reload(appmod)
    appmod.BOARD = PromotionBoard(tmp_path / "p.json")
    c = TestClient(appmod.app)
    r = c.post("/api/runs", json={"seed": 1, "worlds": 1, "agent": "offline"}).json()
    rid = r["run_id"]
    rows = c.get(f"/api/runs/{rid}/records?filter=faults").json()
    assert rows
    t = c.get(f"/api/runs/{rid}/cases/{rows[0]['case_id']}").json()
    assert t["trace"]["calls"] and t["trace"]["decision"]["claims"]
    assert c.get(f"/api/runs/{rid}/disagreements").status_code == 200
    assert set(c.get(f"/api/runs/{rid}/promotion").json()) == {"billing_check", "campaign_review", "placement_health"}
    assert c.post("/api/promotion/billing-check/promote", json={"run_id": rid, "approver": ""}).status_code == 409
    assert c.post("/api/runs", json={"agent": "llm"}).status_code in (400, 200)
    assert c.get("/").status_code == 200
