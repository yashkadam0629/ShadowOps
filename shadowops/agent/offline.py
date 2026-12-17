"""Deterministic offline agent.

It follows each SKILL.md procedure step by step, calls the same tools an LLM would get,
and records every number it uses as a cited claim. It needs no API key, so the benchmark
is reproducible; an LLM agent (agent/llm.py) can be swapped in with the same interface.
"""
from __future__ import annotations

import statistics

from ..skills.loader import Skill
from ..tools.registry import ToolSession
from .decision import Case, Claim, Decision
from .paths import resolve


class Evidence:
    def __init__(self):
        self.claims: list[Claim] = []

    def raw(self, statement: str, call_id: str, result, path: str, key: str | None = None):
        v = resolve(result, path)
        self.claims.append(Claim(statement=statement, value=v, call_id=call_id, path=path, key=key))
        return len(self.claims) - 1, v

    def derive(self, statement: str, op: str, inputs: list[int], key: str | None = None):
        from .paths import compute
        v = compute(op, [self.claims[i].value for i in inputs])
        self.claims.append(Claim(statement=statement, value=v, op=op, inputs=inputs, key=key))
        return len(self.claims) - 1, v


def _fmt(x) -> str:
    return f"{x:.4g}" if isinstance(x, float) else str(x)


class OfflineAgent:
    name = "offline"

    def decide(self, case: Case, skill: Skill, tools: ToolSession) -> Decision:
        fn = {"campaign_review": self._campaign, "placement_health": self._placement, "billing_check": self._billing}[case.case_type]
        ev = Evidence()
        action, params, cause, summary = fn(case, skill, tools, ev)
        return Decision(case_id=case.case_id, skill=skill.name, action=action, params=params, cause=cause,
                        claims=ev.claims, summary=summary, agent=self.name, tool_calls=len(tools.calls))

    # --------------------------------------------------------------- campaign
    def _campaign(self, case, sk: Skill, T: ToolSession, ev: Evidence):
        c, d = case.subject, case.day
        cid, camp = T.call("get_campaign", campaign_id=c, day=d)
        i_sp, spent = ev.raw("share of budget spent", cid, camp, "spent_fraction")
        i_el, elapsed = ev.raw("share of flight elapsed", cid, camp, "elapsed_fraction")
        i_pace, pace = ev.derive("pacing ratio (spent / elapsed)", "ratio", [i_sp, i_el], key="pace")

        did, dl = T.call("campaign_delivery", campaign_id=c, day=d, lookback=3)
        days = dl["days"]
        bid, bp = T.call("campaign_by_publisher", campaign_id=c, day=d)
        pubs = bp["publishers"]
        vr = None
        if pubs:
            order = sorted(range(len(pubs)), key=lambda k: pubs[k]["view_rate"])
            mid = order[len(order) // 2]
            _, vr = ev.raw("median publisher viewable rate today", bid, bp, f"publishers[{mid}].view_rate", key="median_view_rate")
            if vr < sk.t("creative_view_rate"):
                _, ct = ev.raw("that publisher's CTR today", bid, bp, f"publishers[{mid}].ctr")
                return ("replace_creative", {}, "creative_broken",
                        f"Viewable rate collapsed to {_fmt(vr)} across publishers (CTR {_fmt(ct)}): the creative is not rendering.")
        if len(pubs) >= 2:
            for k, p in enumerate(pubs):
                others = [q["ctr"] for j, q in enumerate(pubs) if j != k]
                med = statistics.median(others)
                if med and p["ctr"] >= sk.t("ivt_ctr_vs_campaign") * med and p["view_rate"] < sk.t("ivt_view_rate"):
                    pid = p["publisher_id"]
                    blid, bl = T.call("publisher_baseline", publisher_id=pid, day=d, exclude_campaign=c)
                    if bl["view_rate"] and p["view_rate"] <= sk.t("ivt_view_vs_own_baseline") * bl["view_rate"]:
                        ev.raw("suspect publisher", bid, bp, f"publishers[{k}].publisher_id", key="suspect_publisher")
                        i1, pc = ev.raw(f"{pid} CTR on this campaign today", bid, bp, f"publishers[{k}].ctr")
                        i2, pv = ev.raw(f"{pid} viewable rate on this campaign", bid, bp, f"publishers[{k}].view_rate")
                        i3, pb = ev.raw(f"{pid} viewable rate on other campaigns, previous 7 days", blid, bl, "view_rate")
                        _, x = ev.derive("viewable rate vs its own baseline", "ratio", [i2, i3], key="suspect_view_vs_baseline")
                        return ("block_publisher", {"publisher_id": pid}, "invalid_traffic",
                                f"{pid} shows CTR {_fmt(pc)} while its viewable rate is {_fmt(pv)}, only {_fmt(x)} of its own normal {_fmt(pb)}: invalid traffic.")

        if pace is not None and pace < sk.t("underpace_ratio"):
            eid, inv = T.call("eligible_inventory", campaign_id=c, day=d)
            _, cov = ev.raw("eligible avails / impressions needed per day", eid, inv, "coverage_ratio", key="coverage")
            if cov is not None and cov < sk.t("inventory_coverage"):
                return ("broaden_targeting", {}, "insufficient_inventory",
                        f"Pacing is {_fmt(pace)} and targeting only covers {_fmt(cov)} of the daily need: broaden targeting.")
            return ("raise_bid", {}, "losing_auctions", f"Pacing is {_fmt(pace)} although inventory coverage is {_fmt(cov)}.")

        if days and days[-1]["day"] == d:
            k = len(days) - 1
            i_plan, _ = ev.raw("planned daily spend", cid, camp, "planned_daily_spend_usd")
            i_today, spend_t = ev.raw("spend today", did, dl, f"days[{k}].spend_usd")
            _, hot = ev.derive("today's spend vs plan", "ratio", [i_today, i_plan], key="today_vs_plan")
            hot = hot or 0.0
            if pace is not None and pace > sk.t("overpace_ratio"):
                if hot > sk.t("hot_today_vs_plan"):
                    return ("throttle", {}, "overspend_pacing",
                            f"Pacing is {_fmt(pace)} and today's spend is {_fmt(hot)}x plan: throttle.")
                return ("no_action", {}, "pacing_recovering",
                        f"Pacing is {_fmt(pace)} but today's spend is already back to {_fmt(hot)}x plan.")
            if hot > sk.t("hot_today_vs_plan"):
                for r in camp["target_regions"]:
                    mid_, mt = T.call("market_traffic", region=r, day=d)
                    if mt["calendar"]:
                        ev.raw(f"calendar note for {r}", mid_, mt, "calendar[0]", key="calendar_note")
                        return ("no_action", {}, "traffic_event",
                                f"Today's spend is {_fmt(hot)}x plan because of a {r} traffic event; pacing is {_fmt(pace)}.")
        return ("no_action", {}, "healthy", f"Pacing is {_fmt(pace)}; delivery quality is normal.")

    # -------------------------------------------------------------- placement
    def _placement(self, case, sk: Skill, T: ToolSession, ev: Evidence):
        pid, sp = T.call("placement_supply", placement_id=case.subject, day=case.day)
        _, rm = ev.raw("avails today vs 7-day median", pid, sp, "ratio_vs_median", key="supply_vs_median")
        _, ry = ev.raw("avails today vs yesterday", pid, sp, "ratio_vs_yesterday")
        if rm is not None and rm < sk.t("outage_vs_median"):
            sib_ok = [k for k, s in enumerate(sp["siblings"]) if s["ratio_vs_yesterday"] >= sk.t("sibling_ok")]
            if sp["siblings"] and not sib_ok:
                ev.raw("sibling placement vs yesterday", pid, sp, "siblings[0].ratio_vs_yesterday", key="sibling_vs_yesterday")
                return ("escalate_to_human", {}, "publisher_wide_outage", f"Supply is at {_fmt(rm)} of normal and the sibling placements are down too.")
            if sib_ok:
                ev.raw("sibling placement vs yesterday", pid, sp, f"siblings[{sib_ok[0]}].ratio_vs_yesterday", key="sibling_vs_yesterday")
            return ("pause_and_notify", {}, "sdk_outage", f"Avails are at {_fmt(rm)} of the 7-day median while sibling placements are normal: SDK outage.")
        if ry is not None and ry < sk.t("soft_drop_vs_yesterday"):
            return ("no_action", {}, "yesterday_was_high", f"Down to {_fmt(ry)} of yesterday but {_fmt(rm)} of the 7-day median: yesterday was unusually high.")
        return ("no_action", {}, "healthy", f"Supply at {_fmt(rm)} of the 7-day median.")

    # ---------------------------------------------------------------- billing
    def _billing(self, case, sk: Skill, T: ToolSession, ev: Evidence):
        pub, d = case.subject, case.day
        bid, br = T.call("billing_reports", publisher_id=pub, day=d)
        t = br["today"]
        _, hours = ev.raw("hours in publisher report", bid, br, "today.publisher_hours_reported", key="hours")
        if hours is not None and hours < 24:
            return ("request_missing_data", {}, "missing_data", f"The publisher report covers only {hours} of 24 hours.")
        i_ar, ar = ev.raw("ad-server revenue (USD)", bid, br, "today.adserver_revenue_usd")
        i_pr, prv = ev.raw("publisher-reported revenue", bid, br, "today.publisher_revenue")
        _, cur = ev.raw("publisher report currency", bid, br, "today.publisher_currency", key="currency")
        if cur and cur != "USD":
            i_fx, fx = ev.raw(f"{cur} per USD", bid, br, "fx_per_usd")
            i_conv, conv = ev.derive("publisher revenue in USD", "ratio", [i_pr, i_fx])
            i_gap, gap = ev.derive("gap after conversion", "rel_gap", [i_conv, i_ar], key="fx_gap")
            if abs(gap) <= sk.t("fx_match"):
                return ("convert_currency", {}, "currency",
                        f"Revenue {_fmt(prv)} is in {cur}; at {_fmt(fx)} per USD it is {_fmt(conv)}, matching the ad server's {_fmt(ar)}.")
        i_ai, ai = ev.raw("ad-server impressions", bid, br, "today.adserver_impressions")
        i_vi, vi = ev.raw("verification impressions", bid, br, "today.verification_impressions")
        _, ivt = ev.raw("verification IVT rate", bid, br, "today.verification_ivt_rate", key="ivt_rate")
        i_vg, vg = ev.derive("verification gap", "rel_gap", [i_vi, i_ai], key="verification_gap")
        if (vg is not None and vg < -sk.t("verification_gap")) or (ivt or 0) > sk.t("ivt_rate"):
            return ("apply_ivt_credit", {}, "ivt_filtering",
                    f"Verification counted {_fmt(vi)} of {_fmt(ai)} impressions (IVT rate {_fmt(ivt)}): credit the filtered traffic.")
        i_pi, pi = ev.raw("publisher impressions", bid, br, "today.publisher_impressions")
        i_g, g = ev.derive("impression gap", "rel_gap", [i_pi, i_ai], key="imp_gap")
        if abs(g) <= sk.t("tolerance"):
            return ("accept", {}, "within_tolerance", f"Publisher and ad server agree within {_fmt(g)}.")
        # time-zone test with SQL evidence
        tzid, tzr = T.call("query_sql", sql=f"SELECT tz_offset FROM publishers WHERE publisher_id='{pub}'")
        _, tz = ev.raw("publisher time-zone offset (hours)", tzid, tzr, "rows[0][0]")
        if tz:
            sql = (f"SELECT SUM(CASE WHEN (day={d} AND hour<{24 - tz}) OR (day={d - 1} AND hour>={24 - tz}) "
                   f"THEN impressions ELSE 0 END) AS shifted FROM delivery_hourly WHERE publisher_id='{pub}' AND day IN ({d - 1},{d})")
            sid, sr = T.call("query_sql", sql=sql)
            i_sh, sh = ev.raw("ad-server impressions in the publisher's local day", sid, sr, "rows[0][0]")
            i_tg, tg = ev.derive("gap vs local-day impressions", "rel_gap", [i_pi, i_sh], key="tz_gap")
            if abs(tg) <= sk.t("tz_match"):
                return ("restate_timezone", {}, "timezone",
                        f"Gap {_fmt(g)} disappears ({_fmt(tg)}) when ad-server hours are shifted by the publisher's {tz}h offset.")
        return ("escalate_dispute", {}, "unexplained", f"Impression gap of {_fmt(g)} with no proven cause.")
