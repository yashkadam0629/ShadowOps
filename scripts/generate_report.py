"""Turns results/benchmark.json into results/report.md, results/sme_agenda.md and figures."""
from __future__ import annotations

import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
R = json.loads((ROOT / "results" / "benchmark.json").read_text())
FIG = ROOT / "results" / "figures"
FIG.mkdir(parents=True, exist_ok=True)
C = {"rules": "#9c9c9c", "agent": "#257de0", "faulty_raw": "#f47230", "faulty_guarded": "#00b894"}
LABEL = {"rules": "Rules engine", "agent": "Agent (skills)", "faulty_raw": "Faulty agent, no guard", "faulty_guarded": "Faulty agent + guard"}
TYPES = list(R["by_type"]["rules"])
NICE = {"billing_check": "Billing check", "campaign_review": "Campaign review", "placement_health": "Placement health"}


def style(ax):
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    ax.spines["left"].set_color("#cccccc")
    ax.spines["bottom"].set_color("#cccccc")
    ax.tick_params(colors="#444444", labelsize=9)
    ax.yaxis.grid(True, color="#eeeeee")
    ax.set_axisbelow(True)


def grouped(metric, whos, fname, title, ylabel):
    fig, ax = plt.subplots(figsize=(7.5, 3.6), dpi=150)
    w = 0.8 / len(whos)
    for i, who in enumerate(whos):
        vals = [R["by_type"][who][t][metric] or 0 for t in TYPES]
        xs = [k + (i - (len(whos) - 1) / 2) * w for k in range(len(TYPES))]
        bars = ax.bar(xs, vals, w * 0.92, color=C[who], label=LABEL[who])
        for x, v in zip(xs, vals):
            ax.text(x, v + 0.01, f"{v:.2f}", ha="center", va="bottom", fontsize=7, color="#444444")
    ax.set_xticks(range(len(TYPES)), [NICE[t] for t in TYPES])
    ax.set_ylim(0, 1.12)
    ax.set_ylabel(ylabel, fontsize=9, color="#444444")
    ax.set_title(title, fontsize=10, loc="left", color="#191919")
    style(ax)
    ax.legend(frameon=False, fontsize=8, ncol=len(whos), loc="upper left", bbox_to_anchor=(0, -0.1))
    fig.tight_layout()
    fig.savefig(FIG / fname)
    plt.close(fig)


grouped("accuracy", ["rules", "agent"], "accuracy_rules_vs_agent.png", "Right action, shadow mode (20 simulated exchanges)", "accuracy")
grouped("detection_recall", ["rules", "agent"], "detection_rules_vs_agent.png", "Real problems flagged", "detection recall")
grouped("false_action_rate", ["faulty_raw", "faulty_guarded"], "guard_false_actions.png",
        "Unreliable agent: wrong actions on healthy cases, before and after the guard", "false action rate")

g = R["guard"]["by_kind"]
fig, ax = plt.subplots(figsize=(7.5, 3.6), dpi=150)
kinds = list(g)
ys = range(len(kinds))
h = 0.38
l1 = [g[k]["grounding_only_rate"] for k in kinds]
l2 = [g[k]["rate"] for k in kinds]
ax.barh([y + h / 2 for y in ys], l1, h * 0.92, color="#9c9c9c", label="Layer 1: grounding only")
ax.barh([y - h / 2 for y in ys], l2, h * 0.92, color="#00b894", label="Layer 1 + 2: grounding + evidence contracts")
for y, k, v in zip(ys, kinds, l2):
    ax.text(v + 0.01, y - h / 2, f"{v:.0%}", va="center", fontsize=7, color="#444444")
for y, v in zip(ys, l1):
    ax.text(v + 0.01, y + h / 2, f"{v:.0%}", va="center", fontsize=7, color="#888888")
ax.set_yticks(list(ys), [f"{k.replace('_', ' ')} (n={g[k]['n']})" for k in kinds])
ax.set_xlim(0, 1.15)
ax.set_title("Guard: share of injected agent failures blocked, by layer", fontsize=10, loc="left")
style(ax)
ax.xaxis.grid(True, color="#eeeeee")
ax.yaxis.grid(False)
ax.legend(frameon=False, fontsize=8, ncol=2, loc="upper left", bbox_to_anchor=(0, -0.1))
fig.tight_layout()
fig.savefig(FIG / "guard_catch_by_kind.png")
plt.close(fig)


def row(who, t=None):
    s = R["overall"][who] if t is None else R["by_type"][who][t]
    f = lambda x: "-" if x is None else f"{x:.3f}"
    return f"| {LABEL[who]} | {f(s['accuracy'])} | {f(s['detection_recall'])} | {f(s['correct_fix_rate'])} | {f(s['false_action_rate'])} | {f(s['escalation_rate'])} |"


H = "| System | Accuracy | Detection recall | Correct fix | False action rate | Escalated |\n|---|---|---|---|---|---|"
md = [f"# ShadowOps benchmark\n\n{R['config']['seeds']} simulated two-week game-ad exchanges, {R['config']['cases']:,} review cases, "
      f"fault rate of the unreliable agent {R['config']['fault_rate']}. Runtime {R['config']['seconds']} s.\n",
      "## Overall\n", H] + [row(w) for w in ["rules", "agent", "faulty_raw", "faulty_guarded"]]
for t in TYPES:
    md += [f"\n### {NICE[t]}\n", H] + [row(w, t) for w in ["rules", "agent", "faulty_raw", "faulty_guarded"]]
gd = R["guard"]
md += ["\n## Grounding guard\n", f"Injected failures: {gd['corrupted']:,}; blocked {gd['caught']:,} ({gd['catch_rate']:.1%}). "
       f"Grounding alone: {gd['grounding_only_catch_rate']:.1%}. "
       f"Clean decisions wrongly blocked: {gd['false_block_rate']:.2%} (faulty run), {R['guard_clean']['false_block_rate']:.2%} (clean run).\n",
       "| Failure kind | n | Grounding only | + evidence contracts |", "|---|---|---|---|"]
md += [f"| {k} | {v['n']} | {v['grounding_only_rate']:.1%} | {v['rate']:.1%} |" for k, v in gd["by_kind"].items()]
md += ["\n`wrong_conclusion` (real evidence, wrong but allowed action) is invisible to grounding by design; the evidence "
       "contracts in each SKILL.md catch it. What still slips through is a real problem relabelled as `no_action` where no "
       "single claim proves the problem is absent (e.g. one fraudulent publisher). The promotion gates are the last line for that.\n",
       "## Promotion gates\n", "| Skill | Agent (clean) eligible | Failed gates | Faulty agent eligible | Failed gates |", "|---|---|---|---|---|"]
for t in TYPES:
    a, f = R["promotion"][t], R["promotion_faulty"][t]
    fa = ", ".join(c["gate"] for c in a["checks"] if not c["pass"]) or "-"
    ff = ", ".join(c["gate"] for c in f["checks"] if not c["pass"]) or "-"
    md.append(f"| {NICE[t]} | {'yes' if a['eligible'] else 'no'} | {fa} | {'yes' if f['eligible'] else 'no'} | {ff} |")
md += [f"\nCost: {R['cost']['agent_tool_calls_per_case']} tool calls and {R['cost']['agent_ms_per_case']} ms per case (offline agent; an LLM adds model latency and tokens).\n",
       "![accuracy](figures/accuracy_rules_vs_agent.png)\n", "![detection](figures/detection_rules_vs_agent.png)\n",
       "![guard](figures/guard_catch_by_kind.png)\n", "![false actions](figures/guard_false_actions.png)\n"]
(ROOT / "results" / "report.md").write_text("\n".join(md))

ag = ["# SME logic-mapping agenda (generated from shadow-mode disagreements)\n",
      "Each row is a pattern where the current rules and the agent disagreed. Bring the example case ids to the session, "
      "open them in the dashboard's trace view, and confirm with the subject-matter expert which behaviour is right. "
      "Confirmed patterns become rule fixes or skill updates.\n",
      "| # | Area | Rules did | Agent did | Cases | Agent right | Rules right | Rule that fired | Examples |", "|---|---|---|---|---|---|---|---|---|"]
for i, d in enumerate(R["disagreements"], 1):
    ag.append(f"| {i} | {NICE[d['case_type']]} | {d['rule_action']} | {d['agent_action']} | {d['count']} | {d['agent_right']} | {d['rule_right']} | "
              f"{d['rule_fired'] or '-'} | {', '.join(d['examples'][:3])} |")
(ROOT / "results" / "sme_agenda.md").write_text("\n".join(ag) + "\n")
print("wrote report.md, sme_agenda.md, figures/")
