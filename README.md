# ShadowOps

[![ci](https://github.com/yashkadam0629/ShadowOps/actions/workflows/ci.yml/badge.svg)](https://github.com/yashkadam0629/ShadowOps/actions/workflows/ci.yml)

**Moving ad operations from rules to agents, without trusting the agent on day one.**

Most ad-tech teams run on threshold rules: "spend > 1.35× plan → throttle", "revenue gap
> 10% → dispute". Rules are predictable but shallow. Agents can investigate like an
analyst, but nobody should let one pause a publisher or issue a credit on its word.

ShadowOps is the migration path between the two:

1. **Write the expert's procedure as a skill** (`skills/*/SKILL.md`): which tools to use,
   which actions are allowed, which are high risk, and the thresholds an ops person uses.
2. **Run the agent in shadow mode** next to the existing rules, on the same data, and log
   everything.
3. **Check every claim, then check the conclusion.** The agent must cite the tool call
   and field behind every number it uses. The guard checks in two layers:
   - **Grounding:** it re-checks every citation.
   - **Evidence contracts:** each action in the SKILL.md declares what it must prove.
     For example, `throttle` needs a cited pacing ratio above 1.2 *and* today's spend above
     1.4× plan. The guard tests the agent's conclusion against its own verified claims.

   Anything that fails either layer is blocked and escalated to a human.
4. **Turn disagreements into an agenda.** Wherever the rules and the agent differ, the
   cases are grouped into patterns. That list is the agenda for logic-mapping sessions
   with subject-matter experts.
5. **Promote through gates.** A skill moves from shadow to suggest to act only when its
   shadow record clears every gate **and** a named person signs off. A watchdog demotes
   it automatically if live behaviour regresses.

![Case replay: a decision built on real data but with the wrong conclusion, blocked by its evidence contract](docs/img/replay_blocked.png)

The domain is a simulated **in-game advertising exchange**: game publishers, ad placements
inside games, brand campaigns, hourly delivery, publisher billing reports and third-party
verification. Faults are injected and the ground truth is kept away from the agent.

## Results

20 simulated two-week exchanges, 12,319 review cases (`results/report.md`):

| System | Accuracy | Real problems flagged | Right fix applied | Wrong actions on healthy cases |
|---|---|---|---|---|
| Existing rules engine | 0.831 | 0.574 | 0.119 | 0.011 |
| Agent following the skills | 0.997 | 0.987 | 0.986 | 0.001 |
| Unreliable agent, no guard | 0.863 | 0.975 | 0.858 | 0.121 |
| Unreliable agent + two-layer guard | 0.704 | 0.988 | 0.701 | **0.0005** |

![accuracy](results/figures/accuracy_rules_vs_agent.png)

**The rules engine notices problems but rarely knows the fix.** It flags 57% of real
problems but applies the right fix in only 12% of cases. For example:

- it raises bids on campaigns whose targeting has no inventory;
- it disputes invoices that only needed a currency conversion;
- it never sees verification-vendor invalid-traffic (IVT) filtering;
- on day two of an outage it goes silent, because today and yesterday are both zero.

**The guard** blocked **99.7%** of the failures injected into the unreliable agent. It
blocked 0% of correct decisions. Wrong actions on healthy cases fell from 12.1% to
0.05%, and the blocked decisions went to a human instead.

| Injected failure | Grounding only | + evidence contracts |
|---|---|---|
| Cites a tool call that never happened | 100% | 100% |
| Misquotes a number | 100% | 100% |
| Takes an action outside the skill | 100% | 100% |
| Names a publisher it never looked at | 100% | 100% |
| Decides without investigating | 100% | 100% |
| Adds an invented number to the summary | 98.6% | 98.6% |
| **Uses real evidence but draws the wrong conclusion** | **0%** | **99.1%** |

![guard](results/figures/guard_catch_by_kind.png)

Grounding alone proves the agent looked at real data, but not that it reasoned
correctly. The contracts close most of that gap.

What still gets through is a real problem relabelled as "no action" where no single claim
can prove the problem is absent, such as one fraudulent publisher among many. The
**promotion gates** are the last line of defence for that. They measure accuracy in
shadow mode, and the unreliable agent fails them on every skill.

**Honest caveats** (more in [`docs/limitations.md`](docs/limitations.md)):

- The offline agent was written from the same expert notes the simulator encodes, so its
  99.7% is an upper bound, not a claim about LLMs.
- No LLM results are reported. The LLM adapter is implemented and its tool-use loop is
  tested against scripted fake Anthropic and OpenAI servers, but it hasn't been
  benchmarked against a real model.

## Skills (rules → agent)

| Skill | Replaces | Tools | Risky actions |
|---|---|---|---|
| `campaign-review` | R1 throttle on daily spike, R2 raise bid on under-pacing, R3 creative check on CTR drop | campaign, delivery, per-publisher split, publisher baseline, eligible inventory, market traffic | `block_publisher` (high), `throttle` |
| `placement-health` | R4 pause if avails < 70% of yesterday | placement supply, market traffic | `pause_and_notify` |
| `billing-check` | R5 dispute if revenue gap > 10% | billing reports, read-only SQL | `apply_ivt_credit` (high) |

The expert notes behind each skill are in [`docs/sme_notes/`](docs/sme_notes). The
generated disagreement agenda is in [`results/sme_agenda.md`](results/sme_agenda.md).

## Quick start

```bash
pip install -r requirements.txt
python scripts/run_benchmark.py --seeds 20     # about 12 s; writes results/benchmark.json
python scripts/generate_report.py              # report.md, sme_agenda.md, figures
python scripts/run_demo.py                     # replay one invalid-traffic case in the terminal
python scripts/run_demo.py --action convert_currency --faulty
uvicorn shadowops.api.app:app --reload         # dashboard at http://localhost:8000
pytest -q                                      # 38 tests (incl. the LLM loop against fake APIs and an MCP session)
docker build -t shadowops . && docker run -p 8000:8000 shadowops
```

To try a real model, set `SHADOWOPS_LLM=anthropic` with `ANTHROPIC_API_KEY`, or
`SHADOWOPS_LLM=openai` with `OPENAI_API_KEY`. `OPENAI_BASE_URL` works with any
OpenAI-compatible server, such as Ollama or vLLM. Then pick "LLM agent" in the dashboard.
Its decisions go through the same guard and the same gates.

## MCP server

The warehouse tools are also served over the **Model Context Protocol**. Run
`python -m shadowops.mcp_server`, and any MCP client (Claude Desktop, Claude Code, an Agent
SDK app, the MCP Inspector) can then:

- list and call the same read-only tools the agents use;
- fetch each SKILL.md as a prompt.

It has been tested with the official `mcp` Python client. Claude Desktop config:

```json
{"mcpServers": {"shadowops": {"command": "python", "args": ["-m", "shadowops.mcp_server"], "cwd": "/path/to/ShadowOps"}}}
```

## Dashboard

![SME agenda](docs/img/sme_agenda.png)

- **Overview**: the benchmark.
- **Shadow run**: run N worlds with any agent and filter cases (rules ≠ agent, blocked,
  agent wrong).
- **Case replay**: every tool call and result, each claim with ✓/✗, and the guard's verdict.
- **SME agenda**: disagreement patterns, each with a replay button.
- **Promotion**: a gate checklist per skill, approval with a name, and history.
- **Skills**: the SKILL.md files and the rules each one replaces.

## Layout

```
shadowops/
  sim/exchange.py        simulated game-ad exchange, fault injection, ground truth
  tools/registry.py      MCP-style tools (JSON schema, call log, read-only SQL guard)
  skills/loader.py       SKILL.md → front matter + procedure
  agent/                 decision schema, offline agent, LLM agent, unreliable agent
  rules/engine.py        the legacy rules being replaced
  verify/grounding.py    layer 1: checks G1–G9
  verify/contracts.py    layer 2: evidence contracts from SKILL.md (G10)
  shadow/                runner (shadow / suggest / act) and metrics
  governance/promotion.py gates, sign-off, watchdog, audit history
  api/app.py             FastAPI
  store.py               SQLite traces for replay
  mcp_server.py          MCP server (stdio JSON-RPC): tools + skills as prompts
skills/                  the three SKILL.md files
web/                     dashboard (vanilla JS)
docs/                    architecture, SME notes, limitations, how to migrate a rule
```

MIT licence.
