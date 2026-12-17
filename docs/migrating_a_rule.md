# Migrating one more rule to a skill

1. Add the rule to `rules/engine.py` as it exists today (don't fix it).
2. Add any tools the decision needs to `tools/registry.py` (read-only, JSON schema).
3. Write `skills/<name>/SKILL.md`: front matter (tools, actions, risk, thresholds) + procedure.
4. Run shadow mode (`scripts/run_benchmark.py` or the dashboard). Read the SME agenda.
5. Hold the logic-mapping session; record it in `docs/sme_notes/<name>.md`; update thresholds.
6. When the gates pass on enough cases, a named approver promotes the skill to *suggest*,
   then to *act*. The watchdog demotes it automatically if live behaviour regresses.
