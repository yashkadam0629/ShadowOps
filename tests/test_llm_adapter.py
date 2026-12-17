"""The LLM agent's tool-use loop, run against scripted fake Anthropic / OpenAI servers."""
import json

import httpx
import pytest

from shadowops.agent.decision import Case
from shadowops.agent.llm import LLMAgent
from shadowops.verify.grounding import check


def _case(world, action):
    t = next(t for t in world.truths.values() if t.action == action)
    return Case(case_id=t.case_id, case_type=t.case_type, day=t.day, subject=t.subject)


def _submit(case, lie=False):
    hours_value = 24 if not lie else 12
    return {"action": "request_missing_data" if lie else "accept", "params": {}, "cause": "x",
            "summary": "Report is complete.",
            "claims": [{"statement": "hours", "key": "hours", "value": hours_value, "call_id": "call_1",
                        "path": "today.publisher_hours_reported"}]}


def anthropic_server(case, lie=False, seen=None):
    turn = {"n": 0}

    def handler(req: httpx.Request):
        body = json.loads(req.content)
        if seen is not None:
            seen.append(body)
        turn["n"] += 1
        if turn["n"] == 1:
            content = [{"type": "text", "text": "Checking the reports."},
                       {"type": "tool_use", "id": "tu1", "name": "billing_reports",
                        "input": {"publisher_id": case.subject, "day": case.day}}]
        else:
            content = [{"type": "tool_use", "id": "tu2", "name": "submit_decision", "input": _submit(case, lie)}]
        return httpx.Response(200, json={"content": content, "usage": {"input_tokens": 100, "output_tokens": 20}})
    return httpx.Client(transport=httpx.MockTransport(handler))


def openai_server(case):
    turn = {"n": 0}

    def handler(req):
        turn["n"] += 1
        name, args = (("billing_reports", {"publisher_id": case.subject, "day": case.day}) if turn["n"] == 1
                      else ("submit_decision", _submit(case)))
        msg = {"role": "assistant", "content": None,
               "tool_calls": [{"id": f"c{turn['n']}", "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}]}
        return httpx.Response(200, json={"choices": [{"message": msg}], "usage": {"total_tokens": 50}})
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_anthropic_loop_sends_skill_tools_and_tool_results(world, skills, reg):
    case = _case(world, "accept")
    seen = []
    agent = LLMAgent("anthropic", "test-model", http=anthropic_server(case, seen=seen))
    sess = reg.session()
    d = agent.decide(case, skills[case.case_type], sess)
    assert d.action == "accept" and d.tokens == 240 and len(sess.calls) == 1
    assert {t["name"] for t in seen[0]["tools"]} == {"billing_reports", "query_sql", "submit_decision"}
    assert "Billing check" in seen[0]["system"]
    tool_result = seen[1]["messages"][-1]["content"][0]
    assert tool_result["type"] == "tool_result" and "call_1" in tool_result["content"]


def test_openai_compatible_loop(world, skills, reg):
    case = _case(world, "accept")
    sess = reg.session()
    d = LLMAgent("openai", "local-model", http=openai_server(case)).decide(case, skills[case.case_type], sess)
    assert d.action == "accept" and len(sess.calls) == 1


def test_llm_lie_is_blocked_by_guard(world, skills, reg):
    case = _case(world, "accept")
    sess = reg.session()
    d = LLMAgent("anthropic", "m", http=anthropic_server(case, lie=True)).decide(case, skills[case.case_type], sess)
    v = check(d, skills[case.case_type], sess)
    assert not v.ok and "value_mismatch" in v.codes()


def test_turn_limit_escalates(world, skills, reg):
    case = _case(world, "accept")
    chatty = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(
        200, json={"content": [{"type": "text", "text": "thinking"}], "usage": {}})))
    d = LLMAgent("anthropic", "m", max_turns=3, http=chatty).decide(case, skills[case.case_type], reg.session())
    assert d.action == "escalate_to_human"
