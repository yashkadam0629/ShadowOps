import pytest

from shadowops.sim.exchange import build_world


def test_world_is_deterministic():
    a, b = build_world(3), build_world(3)
    assert a.faults == b.faults
    q = "SELECT SUM(impressions), ROUND(SUM(spend_usd), 2) FROM delivery_hourly"
    assert a.db.execute(q).fetchone() == b.db.execute(q).fetchone()


def test_ground_truth_not_in_warehouse(world):
    tables = {r[0] for r in world.db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert not any("truth" in t or "fault" in t for t in tables)


def test_every_fault_kind_present(world):
    kinds = {f["kind"] for f in world.faults}
    for k in ["narrow_targeting", "frontload", "broken_creative", "ivt_publisher", "placement_outage",
              "billing_timezone", "billing_currency", "billing_ivt_filtering", "billing_missing_data"]:
        assert k in kinds


def test_tool_session_logs_calls(reg):
    s = reg.session()
    cid, res = s.call("get_campaign", campaign_id="CMP00", day=5)
    assert cid == "call_1" and s.get("call_1").result is res


def test_tool_rejects_bad_args(reg):
    s = reg.session()
    with pytest.raises(ValueError):
        s.call("get_campaign", campaign_id="CMP00")
    with pytest.raises(ValueError):
        s.call("get_campaign", campaign_id="CMP00", day=1, drop="x")


@pytest.mark.parametrize("sql", ["DELETE FROM campaigns", "SELECT 1; DROP TABLE campaigns",
                                 "SELECT * FROM sqlite_master", "UPDATE campaigns SET budget_usd=0"])
def test_sql_is_read_only(reg, sql):
    with pytest.raises(PermissionError):
        reg.session().call("query_sql", sql=sql)


def test_sql_select_gets_limit(reg):
    _, r = reg.session().call("query_sql", sql="SELECT * FROM delivery_hourly")
    assert len(r["rows"]) == 200


def test_schemas_are_mcp_shaped(reg):
    for t in reg.schemas():
        assert {"name", "description", "input_schema"} <= set(t)
        assert t["input_schema"]["type"] == "object"
