"""LLM agent: same interface as OfflineAgent, driven by any tool-calling model.

The SKILL.md body is the system prompt; the skill's tools (from the registry's JSON
schemas) plus a `submit_decision` tool are offered; the loop runs until the model submits.
The model's decision then goes through exactly the same grounding guard as every other agent.

Providers (set SHADOWOPS_LLM):
  anthropic  -> ANTHROPIC_API_KEY, model SHADOWOPS_MODEL
  openai     -> OPENAI_API_KEY (or any OpenAI-compatible server via OPENAI_BASE_URL, e.g. a local vLLM/Ollama)
"""
from __future__ import annotations

import json
import os

import httpx

from .decision import Case, Claim, Decision

SUBMIT = {
    "name": "submit_decision",
    "description": "Submit the final decision. Every claim must cite a call_id you received and a path into that result.",
    "input_schema": {
        "type": "object",
        "properties": {
            "action": {"type": "string"},
            "params": {"type": "object"},
            "cause": {"type": "string"},
            "summary": {"type": "string", "description": "One or two sentences using only numbers present in claims."},
            "claims": {"type": "array", "items": {"type": "object", "properties": {
                "statement": {"type": "string"}, "key": {"type": "string"}, "value": {}, "call_id": {"type": "string"}, "path": {"type": "string"},
                "op": {"type": "string", "enum": ["ratio", "diff", "sum", "product", "rel_gap"]},
                "inputs": {"type": "array", "items": {"type": "integer"}}}, "required": ["statement", "value"]}},
        },
        "required": ["action", "claims", "summary"],
    },
}

RULES = """You are an ad-operations agent for a game-advertising network.
Follow the skill procedure below. Call tools to get data; each tool result comes back with a call_id.
When done, call submit_decision exactly once. Allowed actions: {actions}.
Every number in claims must be copied from a tool result (cite call_id and path like "today.publisher_revenue"
or "publishers[2].ctr"), or derived from earlier claims with op + inputs. Do not mention numbers you did not cite.
If the data does not support an action, choose escalate_to_human (or the skill's escalate action).

Evidence contracts: your action is only executed if your claims, tagged with these `key` names, meet its conditions
(thresholds as in the skill):
{contracts}

{body}"""


class LLMAgent:
    def __init__(self, provider: str | None = None, model: str | None = None, max_turns: int = 12,
                 http: httpx.Client | None = None):
        self.provider = provider or os.getenv("SHADOWOPS_LLM", "anthropic")
        self.model = model or os.getenv("SHADOWOPS_MODEL", "claude-sonnet-4-5" if self.provider == "anthropic" else "gpt-4o-mini")
        self.max_turns = max_turns
        self.name = f"llm:{self.model}"
        self.http = http or httpx.Client(timeout=120)

    # ---------------------------------------------------------------- loop
    def decide(self, case: Case, skill, tools) -> Decision:
        defs = tools.registry.schemas(skill.tools) + [SUBMIT]
        contracts = "\n".join(f"  {a}: {c}" for a, c in (skill.evidence or {}).items()) or "  (none)"
        system = RULES.format(actions=", ".join(skill.actions), body=skill.body, contracts=contracts)
        msgs = [{"role": "user", "content": case.brief()}]
        tokens = 0
        for _ in range(self.max_turns):
            calls, text, used = self._chat(system, msgs, defs)
            tokens += used
            if not calls:
                msgs.append({"role": "assistant", "content": text or "(no tool call)"})
                msgs.append({"role": "user", "content": "Call a tool or submit_decision."})
                continue
            results = []
            for call in calls:
                if call["name"] == "submit_decision":
                    return self._to_decision(case, skill, call["input"], tools, tokens)
                try:
                    cid, res = tools.call(call["name"], **call["input"])
                    out = {"call_id": cid, "result": res}
                except Exception as e:      # bad args, read-only violation, unknown tool
                    out = {"error": str(e)}
                results.append((call, out))
            self._append_results(msgs, calls, text, results)
        return Decision(case_id=case.case_id, skill=skill.name, action="escalate_to_human", cause="agent_ran_out_of_turns",
                        summary="no decision within the turn limit", agent=self.name, tool_calls=len(tools.calls), tokens=tokens)

    def _to_decision(self, case, skill, d, tools, tokens) -> Decision:
        claims = []
        for c in d.get("claims", []):
            try:
                claims.append(Claim(**c))
            except Exception:
                claims.append(Claim(statement=str(c)[:200], value=None, call_id="malformed"))
        return Decision(case_id=case.case_id, skill=skill.name, action=d.get("action", ""), params=d.get("params") or {},
                        cause=d.get("cause", ""), claims=claims, summary=d.get("summary", ""), agent=self.name,
                        tool_calls=len(tools.calls), tokens=tokens)

    # ----------------------------------------------------------- providers
    def _chat(self, system, msgs, defs):
        if self.provider == "anthropic":
            r = self.http.post("https://api.anthropic.com/v1/messages", headers={
                "x-api-key": os.getenv("ANTHROPIC_API_KEY", ""), "anthropic-version": "2023-06-01"},
                json={"model": self.model, "max_tokens": 2000, "system": system, "tools": defs, "messages": msgs})
            r.raise_for_status()
            j = r.json()
            self._last = j["content"]
            calls = [{"id": b["id"], "name": b["name"], "input": b["input"]} for b in j["content"] if b["type"] == "tool_use"]
            text = " ".join(b.get("text", "") for b in j["content"] if b["type"] == "text")
            u = j.get("usage", {})
            return calls, text, u.get("input_tokens", 0) + u.get("output_tokens", 0)
        base = os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1")
        tools = [{"type": "function", "function": {"name": t["name"], "description": t["description"], "parameters": t["input_schema"]}} for t in defs]
        r = self.http.post(f"{base}/chat/completions", headers={"Authorization": f"Bearer {os.getenv('OPENAI_API_KEY', '')}"},
                           json={"model": self.model, "messages": [{"role": "system", "content": system}] + msgs, "tools": tools})
        r.raise_for_status()
        j = r.json()
        m = j["choices"][0]["message"]
        self._last = m
        calls = [{"id": c["id"], "name": c["function"]["name"], "input": json.loads(c["function"]["arguments"] or "{}")}
                 for c in (m.get("tool_calls") or [])]
        u = j.get("usage", {})
        return calls, m.get("content") or "", u.get("total_tokens", 0)

    def _append_results(self, msgs, calls, text, results):
        if self.provider == "anthropic":
            msgs.append({"role": "assistant", "content": self._last})
            msgs.append({"role": "user", "content": [{"type": "tool_result", "tool_use_id": c["id"], "content": json.dumps(o, default=str)}
                                                     for c, o in results]})
        else:
            msgs.append(self._last)
            for c, o in results:
                msgs.append({"role": "tool", "tool_call_id": c["id"], "content": json.dumps(o, default=str)})
