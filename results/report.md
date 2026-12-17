# ShadowOps benchmark

20 simulated two-week game-ad exchanges, 12,319 review cases, fault rate of the unreliable agent 0.3. Runtime 11.5 s.

## Overall

| System | Accuracy | Detection recall | Correct fix | False action rate | Escalated |
|---|---|---|---|---|---|
| Rules engine | 0.831 | 0.574 | 0.119 | 0.011 | 0.000 |
| Agent (skills) | 0.997 | 0.987 | 0.986 | 0.001 | 0.000 |
| Faulty agent, no guard | 0.864 | 0.976 | 0.866 | 0.121 | 0.013 |
| Faulty agent + guard | 0.703 | 0.977 | 0.704 | 0.044 | 0.252 |

### Billing check

| System | Accuracy | Detection recall | Correct fix | False action rate | Escalated |
|---|---|---|---|---|---|
| Rules engine | 0.619 | 0.546 | 0.000 | 0.000 | 0.000 |
| Agent (skills) | 1.000 | 1.000 | 1.000 | 0.000 | 0.000 |
| Faulty agent, no guard | 0.884 | 0.991 | 0.893 | 0.121 | 0.000 |
| Faulty agent + guard | 0.707 | 0.991 | 0.715 | 0.040 | 0.255 |

### Campaign review

| System | Accuracy | Detection recall | Correct fix | False action rate | Escalated |
|---|---|---|---|---|---|
| Rules engine | 0.721 | 0.601 | 0.224 | 0.029 | 0.000 |
| Agent (skills) | 0.988 | 0.971 | 0.971 | 0.004 | 0.000 |
| Faulty agent, no guard | 0.830 | 0.960 | 0.836 | 0.165 | 0.007 |
| Faulty agent + guard | 0.703 | 0.962 | 0.692 | 0.047 | 0.243 |

### Placement health

| System | Accuracy | Detection recall | Correct fix | False action rate | Escalated |
|---|---|---|---|---|---|
| Rules engine | 0.987 | 0.667 | 0.667 | 0.009 | 0.000 |
| Agent (skills) | 1.000 | 1.000 | 0.967 | 0.000 | 0.000 |
| Faulty agent, no guard | 0.871 | 0.950 | 0.867 | 0.107 | 0.022 |
| Faulty agent + guard | 0.701 | 0.950 | 0.683 | 0.044 | 0.254 |

## Grounding guard

Injected failures: 3,639; blocked 3,100 (85.2%). Clean decisions wrongly blocked: 0.00% (faulty run), 0.00% (clean run).

| Failure kind | n | Blocked |
|---|---|---|
| fake_citation | 529 | 100.0% |
| invented_number | 510 | 98.6% |
| invented_param | 523 | 100.0% |
| misquote | 532 | 100.0% |
| no_investigation | 502 | 100.0% |
| off_skill_action | 511 | 100.0% |
| wrong_conclusion | 532 | 0.0% |

`wrong_conclusion` (real evidence, wrong but allowed action) is invisible to grounding by design. It is caught one level up: the promotion gates below measure accuracy in shadow mode, and the faulty agent never gets promoted.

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
