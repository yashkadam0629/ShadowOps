from shadowops.agent.decision import Case, Claim, Decision
from shadowops.agent.faulty import FaultyAgent
from shadowops.agent.offline import OfflineAgent
from shadowops.shadow.runner import cases_for, run_world
from shadowops.verify.grounding import check


def _first(world, action):
    t = next(t for t in world.truths.values() if t.action == action)
    return Case(case_id=t.case_id, case_type=t.case_type, day=t.day, subject=t.subject), t


def test_skills_load(skills):
    assert set(skills) == {"campaign_review", "placement_health", "billing_check"}
    for s in skills.values():
        assert s.body and s.tools and s.thresholds
        assert "escalate_to_human" in s.actions or "escalate_dispute" in s.actions


def test_offline_agent_is_grounded_everywhere(world, skills):
    recs = run_world(world, skills, OfflineAgent())
    assert all(r.guard_ok for r in recs), [r.guard_codes for r in recs if not r.guard_ok][:3]


def test_offline_agent_beats_rules(world, skills):
    recs = run_world(world, skills, OfflineAgent())
    agent = sum(r.agent_action == r.truth_action for r in recs)
    rules = sum(r.rule_action == r.truth_action for r in recs)
    assert agent > rules


def test_ivt_block_names_the_right_publisher(world, skills, reg):
    case, truth = _first(world, "block_publisher")
    d = OfflineAgent().decide(case, skills[case.case_type], reg.session())
    assert d.action == "block_publisher" and d.params["publisher_id"] == truth.params["publisher_id"]


def test_timezone_uses_sql_evidence(world, skills, reg):
    case, _ = _first(world, "restate_timezone")
    s = reg.session()
    d = OfflineAgent().decide(case, skills[case.case_type], s)
    assert d.action == "restate_timezone"
    assert any(c.tool == "query_sql" for c in s.calls)


def _grounded(world, skills, reg, action):
    case, _ = _first(world, action)
    s = reg.session()
    d = OfflineAgent().decide(case, skills[case.case_type], s)
    assert check(d, skills[case.case_type], s).ok
    return case, d, s


def test_guard_catches_misquote(world, skills, reg):
    case, d, s = _grounded(world, skills, reg, "convert_currency")
    i = next(i for i, c in enumerate(d.claims) if not c.op and isinstance(c.value, float))
    d.claims[i].value *= 1.5
    assert "value_mismatch" in check(d, skills[case.case_type], s).codes()


def test_guard_catches_fake_call_and_bad_path(world, skills, reg):
    case, d, s = _grounded(world, skills, reg, "convert_currency")
    d.claims.append(Claim(statement="x", value=1, call_id="call_77", path="a"))
    d.claims.append(Claim(statement="y", value=1, call_id="call_1", path="today.nonexistent"))
    assert {"unknown_call", "bad_path"} <= set(check(d, skills[case.case_type], s).codes())


def test_guard_catches_unsupported_number_but_ignores_ids(world, skills, reg):
    case, d, s = _grounded(world, skills, reg, "block_publisher")
    assert check(d, skills[case.case_type], s).ok        # summary mentions PUBxx ids: not numbers
    d.summary += " This costs 4120 USD a day."
    assert "unsupported_number" in check(d, skills[case.case_type], s).codes()


def test_guard_catches_bad_derivation_and_param(world, skills, reg):
    case, d, s = _grounded(world, skills, reg, "block_publisher")
    j = next(i for i, c in enumerate(d.claims) if c.op)
    d.claims[j].value = 99.0
    d.params["publisher_id"] = "PUB77"
    assert {"bad_derivation", "ungrounded_param"} <= set(check(d, skills[case.case_type], s).codes())


def test_guard_blocks_off_skill_action_and_no_evidence(world, skills, reg):
    case, _ = _first(world, "pause_and_notify")
    s = reg.session()
    d = Decision(case_id=case.case_id, skill="placement-health", action="terminate_publisher")
    assert {"action_not_allowed", "no_evidence"} <= set(check(d, skills[case.case_type], s).codes())


def test_guard_blocks_tool_outside_skill(world, skills, reg):
    case, _ = _first(world, "pause_and_notify")
    s = reg.session()
    s.call("billing_reports", publisher_id="PUB00", day=3)
    d = Decision(case_id=case.case_id, skill="placement-health", action="no_action")
    assert "tool_not_allowed" in check(d, skills[case.case_type], s).codes()


def test_faulty_agent_mostly_blocked_and_clean_never(world, skills):
    recs = run_world(world, skills, FaultyAgent(OfflineAgent(), 0.5, seed=1))
    bad = [r for r in recs if r.corruption and r.corruption != "wrong_conclusion"]
    clean = [r for r in recs if not r.corruption]
    assert sum(not r.guard_ok for r in bad) / len(bad) > 0.97
    assert all(r.guard_ok for r in clean)
    assert all(r.executed_action == "escalate_to_human" for r in recs if not r.guard_ok)


def test_cases_sampling(world):
    assert len(cases_for(world, every=5)) < len(cases_for(world))


def test_contract_blocks_wrong_conclusion_on_real_evidence(world, skills, reg):
    case, d, s = _grounded(world, skills, reg, "convert_currency")
    d.action = "accept"                       # claims are all real, conclusion is wrong
    v = check(d, skills[case.case_type], s)
    assert not v.ok and v.codes() == ["contract_failed"]
    assert check(d, skills[case.case_type], s, contracts=False).ok     # grounding alone can't see it


def test_contract_blocks_throttle_on_healthy_campaign(world, skills, reg):
    t = next(t for t in world.truths.values() if t.case_type == "campaign_review" and t.cause == "healthy")
    case = Case(case_id=t.case_id, case_type=t.case_type, day=t.day, subject=t.subject)
    s = reg.session()
    d = OfflineAgent().decide(case, skills[case.case_type], s)
    assert d.action == "no_action" and check(d, skills[case.case_type], s).ok
    d.action = "throttle"
    assert "contract_failed" in check(d, skills[case.case_type], s).codes()


def test_contract_param_must_match_suspect(world, skills, reg):
    case, d, s = _grounded(world, skills, reg, "block_publisher")
    other = next(p for p in ("PUB00", "PUB01", "PUB02") if p != d.params["publisher_id"])
    d.params["publisher_id"] = other          # a real publisher id, but not the one the evidence points at
    assert "contract_failed" in check(d, skills[case.case_type], s).codes()


def test_every_skill_action_has_a_contract_or_is_escalation(skills):
    for s in skills.values():
        for a in s.actions:
            assert a in s.evidence or a.startswith("escalate"), (s.name, a)
