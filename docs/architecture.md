# Architecture

```
                 ┌──────────────── simulated game-ad exchange (sim/exchange.py) ───────────────┐
                 │ SQLite warehouse: publishers, placements, campaigns, hourly delivery,       │
                 │ avails, publisher reports, verification, fx, calendar                       │
                 │ ground truth + injected faults: kept outside the warehouse                  │
                 └───────────────┬──────────────────────────────────────────┬──────────────────┘
                                 │ tools (MCP-style, JSON schema, logged)   │
      ┌──────────────────────────┴───────┐                    ┌─────────────┴──────────────┐
      │ rules engine (rules/engine.py)   │                    │ agent: offline | LLM | faulty│
      │ today's threshold automation     │                    │ driven by skills/*/SKILL.md  │
      └──────────────┬───────────────────┘                    └─────────────┬──────────────┘
                     │ decision                                             │ decision + cited claims
                     │                                       ┌──────────────┴──────────────┐
                     │                                       │ grounding guard (verify/)   │
                     │                                       │ G1–G9; fail → escalate      │
                     │                                       └──────────────┬──────────────┘
                     └───────────────► shadow runner (shadow/) ◄────────────┘
                                         records + full traces → SQLite (store.py)
                                         │
              ┌──────────────────────────┼────────────────────────────┐
              ▼                          ▼                            ▼
   metrics vs ground truth     disagreement patterns         promotion board (governance/)
   (shadow/metrics.py)         → SME agenda                  gates + named approver
                                                             shadow → suggest → act, watchdog demotes
```

## Design choices

- **One file per skill drives everything.** The YAML front matter (tools, actions, risk,
  thresholds) is read by the offline agent and the guard; the prose body is the LLM's
  system prompt. Changing a threshold after an SME session is a one-line diff.
- **Claims, not prose.** Agents return structured claims that point into tool results
  (`call_3 → publishers[1].view_rate`) or derive from earlier claims (`ratio[5, 6]`). The
  guard re-resolves every one, so "the model said so" is never evidence.
- **The guard cannot judge correctness.** It proves the agent looked at real data; it
  cannot prove the conclusion is right (see `wrong_conclusion` in the benchmark). That is
  what shadow-mode accuracy and the promotion gates are for.
- **Same tools for rules, agents and humans.** The rules engine also goes through the tool
  registry, so all three are compared on identical data.
- **Ground truth never reaches the agent.** It lives on the `World` object, not in SQLite.
