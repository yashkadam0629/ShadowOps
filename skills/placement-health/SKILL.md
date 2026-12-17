---
name: placement-health
case_type: placement_health
description: Daily health check of one ad placement inside a game. Detect SDK or integration outages without paging people for normal traffic swings.
tools: [placement_supply, market_traffic]
actions:
  no_action: supply is normal or explained by traffic
  pause_and_notify: placement is broken (pause demand on it and notify the publisher)
  escalate_to_human: whole publisher or whole region is down, or evidence is mixed
risk:
  pause_and_notify: medium
thresholds:
  outage_vs_median: 0.2        # today's avails below 20% of the 7-day median
  sibling_ok: 0.6              # sibling placements on the same publisher still above 60% of yesterday
  soft_drop_vs_yesterday: 0.7
evidence:
  no_action:
    - [supply_vs_median, gte, outage_vs_median]
  pause_and_notify:
    - [supply_vs_median, lt, outage_vs_median]
    - [sibling_vs_yesterday, gte, sibling_ok]
  escalate_to_human:
    - [supply_vs_median, lt, outage_vs_median]
---

# Placement health

1. `placement_supply`. If `ratio_vs_median` is below `outage_vs_median`:
   - siblings still healthy (ratio_vs_yesterday ≥ `sibling_ok`) → the placement itself broke → `pause_and_notify`.
   - siblings also collapsed → the whole publisher is down → `escalate_to_human`.
   Compare with the **median of the last 7 days**, not just yesterday: on the second day of an
   outage, today and yesterday are both near zero and look "flat".
2. A drop versus yesterday that is not an outage versus the median is usually yesterday being
   unusually high. Check `market_traffic` for yesterday (holiday, weekend) and take `no_action`.
3. Cite every number.
