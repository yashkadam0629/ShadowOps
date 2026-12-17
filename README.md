# ShadowOps

**Moving ad operations from rules to agents, without trusting the agent on day one.**

Most ad-tech teams run on threshold rules: "spend > 1.35× plan → throttle", "revenue gap
> 10% → dispute". Rules are predictable but shallow. Agents can investigate like an
analyst, but nobody should let one pause a publisher or issue a credit on its word.

ShadowOps is the migration path between the two:

1. **Write the expert's procedure as a skill** (`skills/*/SKILL.md`): which tools to use,
   which actions are allowed, which are high risk, and the thresholds an ops person uses.
2. **Run the agent in shadow mode** next to the existing rules, on the same data, and log
   everything.
3. **Check every claim.** The agent must cite the tool call and field behind each number
   it uses. A grounding guard re-checks every citation, and any decision with an
   unsupported claim is blocked and escalated to a human.
4. **Turn disagreements into an agenda.** Wherever the rules and the agent differ, the
   cases are grouped into patterns. That list is the agenda for logic-mapping sessions
   with subject-matter experts.
5. **Promote through gates.** A skill moves from shadow to suggest to act only when its
   shadow record clears every gate **and** a named person signs off. A watchdog demotes
   it automatically if live behaviour regresses.

The domain is a simulated **in-game advertising exchange**: game publishers, ad placements
inside games, brand campaigns, hourly delivery, publisher billing reports and third-party
verification. Faults are injected and the ground truth is kept away from the agent.

## Results

20 simulated two-week exchanges, 12,319 review cases (`results/report.md`):

| System | Accuracy | Real problems flagged | Right fix applied | Wrong actions on healthy cases |
|---|---|---|---|---|
| Existing rules engine | 0.831 | 0.574 | 0.119 | 0.011 |
| Agent following the skills | 0.997 | 0.987 | 0.986 | 0.001 |
| Unreliable agent, no guard | 0.864 | 0.976 | 0.866 | 0.121 |
| Unreliable agent + grounding guard | 0.703 | 0.977 | 0.704 | 0.044 |

![accuracy](results/figures/accuracy_rules_vs_agent.png)

**The rules engine notices problems but rarely knows the fix.** It flags 57% of real
problems but applies the right fix in only 12% of cases. For example:

- it raises bids on campaigns whose targeting has no inventory;
- it disputes invoices that only needed a currency conversion;
- it never sees verification-vendor invalid-traffic (IVT) filtering;
- on day two of an outage it goes silent, because today and yesterday are both zero.

**The grounding guard** blocked 85% of the failures injected into the unreliable agent,
and it blocked 0% of correct decisions:

| Injected failure | Blocked |
|---|---|
| Cites a tool call that never happened | 100% |
| Misquotes a number | 100% |
| Takes an action outside the skill | 100% |
| Names a publisher it never looked at | 100% |
| Decides without investigating | 100% |
| Adds an invented number to the summary | 98.6% |
| **Uses real evidence but draws the wrong conclusion** | **0%** |

The last row is the important one. The guard can only check that the agent looked at real
data, not that it reasoned correctly. That is why the promotion gates exist: the
unreliable agent fails accuracy, false-action and high-risk gates on every skill, so it
never gets promoted. The clean agent passes all of them.

**Honest caveats** (more in [`docs/limitations.md`](docs/limitations.md)):

- The offline agent was written from the same expert notes the simulator encodes, so its
  99.7% is an upper bound, not a claim about LLMs.
- No LLM results are reported. The LLM adapter is implemented but hasn't been benchmarked
  here.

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
pytest -q                                      # 29 tests
```

To try a real model, set `SHADOWOPS_LLM=anthropic` with `ANTHROPIC_API_KEY`, or
`SHADOWOPS_LLM=openai` with `OPENAI_API_KEY`. `OPENAI_BASE_URL` works with any
OpenAI-compatible server, such as Ollama or vLLM. Then pick "LLM agent" in the dashboard.
Its decisions go through the same guard and the same gates.

## Dashboard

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
  verify/grounding.py    checks G1–G9
  shadow/                runner (shadow / suggest / act) and metrics
  governance/promotion.py gates, sign-off, watchdog, audit history
  api/app.py             FastAPI
  store.py               SQLite traces for replay
skills/                  the three SKILL.md files
web/                     dashboard (vanilla JS)
docs/                    architecture, SME notes, limitations, how to migrate a rule
```

MIT licence.
