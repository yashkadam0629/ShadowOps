"""MCP-style tool registry over the ad warehouse.

Every tool has a name, a description and a JSON-schema for its arguments, so the
same definitions can be served to an LLM (function calling / MCP) or called by the
offline planner. Every call is logged with an id; agents must cite these ids as
evidence, and the grounding checker resolves claims against the logged results.
"""
from __future__ import annotations

import re
import sqlite3
import time
from dataclasses import dataclass, field
from typing import Any, Callable

READ_ONLY_TABLES = {"publishers", "placements", "campaigns", "delivery_hourly", "avails_hourly",
                    "publisher_reports_daily", "verification_daily", "fx_rates", "calendar"}


@dataclass
class Tool:
    name: str
    description: str
    schema: dict
    fn: Callable[..., dict]


@dataclass
class Call:
    call_id: str
    tool: str
    args: dict
    result: Any
    ms: float


@dataclass
class ToolSession:
    """One case = one session; holds the call log the agent may cite."""
    registry: "ToolRegistry"
    calls: list[Call] = field(default_factory=list)

    def call(self, name: str, **args) -> tuple[str, Any]:
        tool = self.registry.tools[name]
        for k in tool.schema.get("required", []):
            if k not in args:
                raise ValueError(f"{name}: missing argument {k}")
        unknown = set(args) - set(tool.schema["properties"])
        if unknown:
            raise ValueError(f"{name}: unknown arguments {unknown}")
        t0 = time.perf_counter()
        res = tool.fn(**args)
        cid = f"call_{len(self.calls) + 1}"
        self.calls.append(Call(cid, name, args, res, (time.perf_counter() - t0) * 1000))
        return cid, res

    def get(self, call_id: str) -> Call | None:
        return next((c for c in self.calls if c.call_id == call_id), None)


def _safe_sql(sql: str) -> str:
    s = sql.strip().rstrip(";")
    if not re.match(r"(?is)^\s*select\b", s) or re.search(r"(?i)\b(insert|update|delete|drop|alter|attach|pragma|create|replace)\b", s):
        raise PermissionError("query_sql is read-only: SELECT statements only")
    tables = {t.lower() for t in re.findall(r"(?i)\b(?:from|join)\s+([a-z_]+)", s)}
    if not tables <= READ_ONLY_TABLES:
        raise PermissionError(f"tables not allowed: {sorted(tables - READ_ONLY_TABLES)}")
    if not re.search(r"(?i)\blimit\s+\d+", s):
        s += " LIMIT 200"
    return s


class ToolRegistry:
    def __init__(self, db: sqlite3.Connection):
        self.db = db
        self.tools: dict[str, Tool] = {}
        self._register()

    def session(self) -> ToolSession:
        return ToolSession(self)

    def schemas(self, names: list[str] | None = None) -> list[dict]:
        """Tool definitions in the shape LLM function-calling / MCP clients expect."""
        return [{"name": t.name, "description": t.description, "input_schema": t.schema}
                for t in self.tools.values() if names is None or t.name in names]

    def _q(self, sql, *a):
        return self.db.execute(sql, a).fetchall()

    def _add(self, name, description, props, required, fn):
        self.tools[name] = Tool(name, description, {"type": "object", "properties": props, "required": required}, fn)

    # ------------------------------------------------------------------ tools
    def _register(self):
        S, I = {"type": "string"}, {"type": "integer"}
        self._add("get_campaign", "Campaign settings and flight progress as of the end of `day`.",
                  {"campaign_id": S, "day": I}, ["campaign_id", "day"], self.get_campaign)
        self._add("campaign_delivery", "Daily delivery totals for a campaign over the last `lookback` days up to `day`.",
                  {"campaign_id": S, "day": I, "lookback": I}, ["campaign_id", "day"], self.campaign_delivery)
        self._add("campaign_by_publisher", "Today's delivery for a campaign split by publisher (CTR, viewability).",
                  {"campaign_id": S, "day": I}, ["campaign_id", "day"], self.campaign_by_publisher)
        self._add("publisher_baseline", "A publisher's CTR and viewability over the previous 7 days across other campaigns.",
                  {"publisher_id": S, "day": I, "exclude_campaign": S}, ["publisher_id", "day"], self.publisher_baseline)
        self._add("eligible_inventory", "Avails matching a campaign's targeting today vs impressions needed per day to spend the remaining budget.",
                  {"campaign_id": S, "day": I}, ["campaign_id", "day"], self.eligible_inventory)
        self._add("market_traffic", "Total avails in a region today vs the average of the previous 7 days, plus calendar notes.",
                  {"region": S, "day": I}, ["region", "day"], self.market_traffic)
        self._add("placement_supply", "A placement's avails today vs yesterday and vs its median over the previous 7 days, plus sibling placements on the same publisher.",
                  {"placement_id": S, "day": I}, ["placement_id", "day"], self.placement_supply)
        self._add("billing_reports", "Ad-server, publisher and third-party verification numbers for a publisher on `day` and `day-1`.",
                  {"publisher_id": S, "day": I}, ["publisher_id", "day"], self.billing_reports)
        self._add("query_sql", "Read-only SQL (SELECT only, warehouse tables only, max 200 rows).",
                  {"sql": S}, ["sql"], self.query_sql)

    def get_campaign(self, campaign_id, day):
        r = self._q("SELECT advertiser, budget_usd, cpm_usd, start_day, end_day, target_regions, target_formats FROM campaigns WHERE campaign_id=?", campaign_id)
        if not r:
            return {"error": "unknown campaign"}
        adv, budget, cpm, s, e, regions, fmts = r[0]
        spent = self._q("SELECT COALESCE(SUM(spend_usd),0) FROM delivery_hourly WHERE campaign_id=? AND day<=?", campaign_id, day)[0][0]
        days_total = e - s + 1
        elapsed = max(0, min(days_total, day - s + 1))
        return {"campaign_id": campaign_id, "advertiser": adv, "budget_usd": round(budget, 2), "cpm_usd": cpm,
                "start_day": s, "end_day": e, "target_regions": regions.split(","), "target_formats": fmts.split(","),
                "spend_to_date_usd": round(spent, 2), "elapsed_fraction": round(elapsed / days_total, 4),
                "spent_fraction": round(spent / budget, 4) if budget else 0.0,
                "planned_daily_spend_usd": round(budget / days_total, 2), "days_remaining": max(0, e - day)}

    def campaign_delivery(self, campaign_id, day, lookback=3):
        rows = self._q("""SELECT day, SUM(impressions), SUM(clicks), SUM(viewable), SUM(spend_usd) FROM delivery_hourly
                          WHERE campaign_id=? AND day BETWEEN ? AND ? GROUP BY day ORDER BY day""", campaign_id, day - lookback + 1, day)
        days = [{"day": d, "impressions": i, "clicks": c, "ctr": round(c / i, 5) if i else 0.0,
                 "view_rate": round(v / i, 4) if i else 0.0, "spend_usd": round(s, 2)} for d, i, c, v, s in rows]
        return {"campaign_id": campaign_id, "days": days}

    def campaign_by_publisher(self, campaign_id, day):
        rows = self._q("""SELECT publisher_id, SUM(impressions), SUM(clicks), SUM(viewable) FROM delivery_hourly
                          WHERE campaign_id=? AND day=? GROUP BY publisher_id ORDER BY publisher_id""", campaign_id, day)
        return {"campaign_id": campaign_id, "day": day, "publishers": [
            {"publisher_id": p, "impressions": i, "clicks": c, "ctr": round(c / i, 5) if i else 0.0,
             "view_rate": round(v / i, 4) if i else 0.0} for p, i, c, v in rows]}

    def publisher_baseline(self, publisher_id, day, exclude_campaign=""):
        r = self._q("""SELECT SUM(impressions), SUM(clicks), SUM(viewable) FROM delivery_hourly
                       WHERE publisher_id=? AND day BETWEEN ? AND ? AND campaign_id<>?""", publisher_id, day - 7, day - 1, exclude_campaign)[0]
        i, c, v = (x or 0 for x in r)
        return {"publisher_id": publisher_id, "window": [day - 7, day - 1], "impressions": i,
                "ctr": round(c / i, 5) if i else 0.0, "view_rate": round(v / i, 4) if i else 0.0}

    def eligible_inventory(self, campaign_id, day):
        c = self.get_campaign(campaign_id, day)
        if "error" in c:
            return c
        regions, fmts = c["target_regions"], c["target_formats"]
        q = f"""SELECT COALESCE(SUM(a.avails),0) FROM avails_hourly a JOIN placements p ON a.placement_id=p.placement_id
                JOIN publishers u ON p.publisher_id=u.publisher_id WHERE a.day=? AND u.region IN ({','.join('?' * len(regions))})
                AND p.format IN ({','.join('?' * len(fmts))})"""
        avails = self._q(q, day, *regions, *fmts)[0][0]
        remaining = max(0.0, c["budget_usd"] - c["spend_to_date_usd"])
        need = remaining * 1000 / c["cpm_usd"] / max(1, c["days_remaining"]) if c["days_remaining"] else 0.0
        return {"campaign_id": campaign_id, "day": day, "eligible_avails_today": int(avails),
                "impressions_needed_per_day": int(need), "remaining_budget_usd": round(remaining, 2),
                "coverage_ratio": round(avails / need, 3) if need else None}

    def market_traffic(self, region, day):
        q = """SELECT a.day, SUM(a.avails) FROM avails_hourly a JOIN placements p ON a.placement_id=p.placement_id
               JOIN publishers u ON p.publisher_id=u.publisher_id WHERE u.region=? AND a.day BETWEEN ? AND ? GROUP BY a.day"""
        rows = dict(self._q(q, region, day - 7, day))
        prev = [rows[d] for d in range(day - 7, day) if d in rows]
        base = sum(prev) / len(prev) if prev else 0
        notes = [n for (n,) in self._q("SELECT note FROM calendar WHERE region=? AND day=?", region, day)]
        return {"region": region, "day": day, "avails_today": rows.get(day, 0), "avails_7d_avg": int(base),
                "uplift_ratio": round(rows.get(day, 0) / base, 3) if base else None, "calendar": notes}

    def placement_supply(self, placement_id, day):
        def av(pid, d):
            return self._q("SELECT COALESCE(SUM(avails),0) FROM avails_hourly WHERE placement_id=? AND day=?", pid, d)[0][0]
        pub = self._q("SELECT publisher_id FROM placements WHERE placement_id=?", placement_id)
        if not pub:
            return {"error": "unknown placement"}
        sib = [p for (p,) in self._q("SELECT placement_id FROM placements WHERE publisher_id=? AND placement_id<>?", pub[0][0], placement_id)]
        today, yday = av(placement_id, day), av(placement_id, day - 1)
        prior = sorted(av(placement_id, d) for d in range(max(0, day - 7), day))
        med = prior[len(prior) // 2] if prior else 0
        return {"placement_id": placement_id, "day": day, "avails_today": today, "avails_yesterday": yday,
                "avails_prior_median": med,
                "ratio_vs_yesterday": round(today / yday, 4) if yday else None,
                "ratio_vs_median": round(today / med, 4) if med else None,
                "siblings": [{"placement_id": s, "ratio_vs_yesterday": round(av(s, day) / max(1, av(s, day - 1)), 4)} for s in sib]}

    def billing_reports(self, publisher_id, day):
        out = {"publisher_id": publisher_id, "day": day}
        cur = self._q("SELECT report_currency FROM publishers WHERE publisher_id=?", publisher_id)
        out["publisher_home_currency"] = cur[0][0] if cur else None
        for dd, tag in ((day, "today"), (day - 1, "yesterday")):
            a = self._q("SELECT COALESCE(SUM(impressions),0), COALESCE(SUM(spend_usd),0) FROM delivery_hourly WHERE publisher_id=? AND day=?", publisher_id, dd)[0]
            p = self._q("SELECT impressions, revenue, currency, hours_reported FROM publisher_reports_daily WHERE publisher_id=? AND report_day=?", publisher_id, dd)
            v = self._q("SELECT impressions, ivt_rate FROM verification_daily WHERE publisher_id=? AND day=?", publisher_id, dd)
            out[tag] = {"adserver_impressions": a[0], "adserver_revenue_usd": round(a[1], 2),
                        "publisher_impressions": p[0][0] if p else None, "publisher_revenue": p[0][1] if p else None,
                        "publisher_currency": p[0][2] if p else None, "publisher_hours_reported": p[0][3] if p else None,
                        "verification_impressions": v[0][0] if v else None, "verification_ivt_rate": v[0][1] if v else None}
        c = out["today"]["publisher_currency"]
        out["fx_per_usd"] = self._q("SELECT per_usd FROM fx_rates WHERE currency=?", c)[0][0] if c else None
        return out

    def query_sql(self, sql):
        s = _safe_sql(sql)
        cur = self.db.execute(s)
        cols = [d[0] for d in cur.description]
        return {"columns": cols, "rows": [list(r) for r in cur.fetchall()]}
