# ShadowOps benchmark

20 simulated two-week game-ad exchanges, 12,319 review cases, fault rate of the unreliable agent 0.3. Runtime 12.2 s.

## Overall

| System | Accuracy | Detection recall | Correct fix | False action rate | Escalated |
|---|---|---|---|---|---|
| Rules engine | 0.831 | 0.574 | 0.119 | 0.011 | 0.000 |
| Agent (skills) | 0.997 | 0.987 | 0.986 | 0.001 | 0.000 |
| Faulty agent, no guard | 0.863 | 0.975 | 0.858 | 0.121 | 0.013 |
| Faulty agent + guard | 0.704 | 0.988 | 0.701 | 0.001 | 0.294 |

### Billing check

| System | Accuracy | Detection recall | Correct fix | False action rate | Escalated |
|---|---|---|---|---|---|
| Rules engine | 0.619 | 0.546 | 0.000 | 0.000 | 0.000 |
| Agent (skills) | 1.000 | 1.000 | 1.000 | 0.000 | 0.000 |
| Faulty agent, no guard | 0.884 | 0.990 | 0.891 | 0.120 | 0.000 |
| Faulty agent + guard | 0.709 | 1.000 | 0.713 | 0.000 | 0.291 |

### Campaign review

| System | Accuracy | Detection recall | Correct fix | False action rate | Escalated |
|---|---|---|---|---|---|
| Rules engine | 0.721 | 0.601 | 0.224 | 0.029 | 0.000 |
| Agent (skills) | 0.988 | 0.971 | 0.971 | 0.004 | 0.000 |
| Faulty agent, no guard | 0.824 | 0.959 | 0.821 | 0.169 | 0.007 |
| Faulty agent + guard | 0.701 | 0.973 | 0.689 | 0.003 | 0.288 |

### Placement health

| System | Accuracy | Detection recall | Correct fix | False action rate | Escalated |
|---|---|---|---|---|---|
| Rules engine | 0.987 | 0.667 | 0.667 | 0.009 | 0.000 |
| Agent (skills) | 1.000 | 1.000 | 0.967 | 0.000 | 0.000 |
| Faulty agent, no guard | 0.871 | 0.933 | 0.850 | 0.106 | 0.023 |
| Faulty agent + guard | 0.702 | 1.000 | 0.650 | 0.000 | 0.298 |

## Grounding guard

Injected failures: 3,631; blocked 3,619 (99.7%). Grounding alone: 85.2%. Clean decisions wrongly blocked: 0.00% (faulty run), 0.00% (clean run).

| Failure kind | n | Grounding only | + evidence contracts |
|---|---|---|---|
| fake_citation | 526 | 100.0% | 100.0% |
| invented_number | 507 | 98.6% | 98.6% |
| invented_param | 518 | 100.0% | 100.0% |
| misquote | 531 | 100.0% | 100.0% |
| no_investigation | 499 | 100.0% | 100.0% |
| off_skill_action | 518 | 100.0% | 100.0% |
| wrong_conclusion | 532 | 0.0% | 99.1% |

`wrong_conclusion` (real evidence, wrong but allowed action) is invisible to grounding by design; the evidence contracts in each SKILL.md catch it. What still slips through is a real problem relabelled as `no_action` where no single claim proves the problem is absent (e.g. one fraudulent publisher). The promotion gates are the last line for that.

## Promotion gates

| Skill | Agent (clean) eligible | Failed gates | Faulty agent eligible | Failed gates |
|---|---|---|---|---|
| Billing check | yes | - | no | accuracy, false_actions, wrong_actions, grounding, high_risk |
| Campaign review | yes | - | no | accuracy, false_actions, wrong_actions, grounding, high_risk |
| Placement health | yes | - | no | accuracy, beats_rules, false_actions, wrong_actions, grounding |

Cost: 1.57 tool calls and 0.1 ms per case (offline agent; an LLM adds model latency and tokens).

![accuracy](figures/accuracy_rules_vs_agent.png)

![detection](figures/detection_rules_vs_agent.png)

![guard](figures/guard_catch_by_kind.png)

![false actions](figures/guard_false_actions.png)
