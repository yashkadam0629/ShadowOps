"""The legacy rules engine: the kind of threshold automation ad-ops teams run today.

Each rule looks at one number, which is why it is cheap, predictable, and wrong in the
ways the disagreement report surfaces (a diluted campaign CTR hides one bad publisher;
"down vs yesterday" fires the day after a holiday and goes quiet on day two of an
outage; a billing gap is flagged but never explained).
"""
from __future__ import annotations

from ..agent.decision import Case, Decision
from ..tools.registry import ToolSession

RULES = {
    "campaign_review": [
        "R1 daily spend > 1.35x planned daily spend -> throttle",
        "R2 spent/elapsed < 0.75 -> raise_bid",
        "R3 campaign CTR today < 25% of yesterday -> replace_creative",
    ],
    "placement_health": ["R4 avails < 70% of yesterday -> pause_and_notify"],
    "billing_check": ["R5 |publisher revenue / ad-server revenue - 1| > 10% -> escalate_dispute"],
}


class RuleEngine:
    name = "rules"

    def decide(self, case: Case, tools: ToolSession) -> Decision:
        a, fired = getattr(self, "_" + case.case_type)(case, tools)
        return Decision(case_id=case.case_id, skill=case.case_type, action=a, cause=fired or "", agent="rules",
                        summary=fired or "no rule fired", tool_calls=len(tools.calls))

    def _campaign_review(self, case, T):
        _, c = T.call("get_campaign", campaign_id=case.subject, day=case.day)
        _, dl = T.call("campaign_delivery", campaign_id=case.subject, day=case.day, lookback=2)
        days = dl["days"]
        if len(days) == 2 and days[1]["day"] == case.day and days[0]["ctr"] and days[1]["ctr"] < 0.25 * days[0]["ctr"]:
            return "replace_creative", "R3"
        plan = c["budget_usd"] / (c["end_day"] - c["start_day"] + 1)
        if days and days[-1]["day"] == case.day and days[-1]["spend_usd"] > 1.35 * plan:
            return "throttle", "R1"
        if c["elapsed_fraction"] and c["spent_fraction"] / c["elapsed_fraction"] < 0.75:
            return "raise_bid", "R2"
        return "no_action", None

    def _placement_health(self, case, T):
        _, s = T.call("placement_supply", placement_id=case.subject, day=case.day)
        if s["ratio_vs_yesterday"] is not None and s["ratio_vs_yesterday"] < 0.7:
            return "pause_and_notify", "R4"
        return "no_action", None

    def _billing_check(self, case, T):
        _, b = T.call("billing_reports", publisher_id=case.subject, day=case.day)
        t = b["today"]
        if t["publisher_revenue"] is not None and t["adserver_revenue_usd"]:
            if abs(t["publisher_revenue"] / t["adserver_revenue_usd"] - 1) > 0.10:
                return "escalate_dispute", "R5"
        return "accept", None
