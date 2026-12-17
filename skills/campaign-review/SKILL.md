---
name: campaign-review
case_type: campaign_review
description: End-of-day review of one game-ad campaign. Decide whether it needs a change and say why, citing the data.
tools: [get_campaign, campaign_delivery, campaign_by_publisher, publisher_baseline, eligible_inventory, market_traffic]
actions:
  no_action: nothing to change
  throttle: campaign is spending ahead of plan and is still running hot today
  broaden_targeting: under-delivering because the targeting has too little inventory
  raise_bid: under-delivering although inventory exists (losing auctions)
  replace_creative: the creative stopped working (clicks and viewability collapsed)
  block_publisher: one publisher is sending invalid traffic on this campaign (needs params.publisher_id)
  escalate_to_human: evidence is mixed or outside these rules
risk:
  block_publisher: high      # cuts a publisher's revenue
  throttle: medium
  replace_creative: medium
thresholds:
  creative_view_rate: 0.3
  ivt_ctr_vs_campaign: 3.0        # publisher CTR at least 3x the campaign's median publisher CTR
  ivt_view_vs_own_baseline: 0.5   # ...and its viewable rate is under half of its own normal
  ivt_view_rate: 0.4
  underpace_ratio: 0.75           # spent fraction / elapsed fraction
  overpace_ratio: 1.2
  hot_today_vs_plan: 1.4          # today's spend vs planned daily spend
  inventory_coverage: 1.0         # eligible avails / impressions needed per day
evidence:                         # what each action must prove, using keyed, grounded claims
  no_action:
    - [median_view_rate, gte, creative_view_rate]
    - [pace, gte, underpace_ratio]
    - any: [[pace, lte, overpace_ratio], [today_vs_plan, lte, hot_today_vs_plan]]
  replace_creative:
    - [median_view_rate, lt, creative_view_rate]
  block_publisher:
    - [suspect_publisher, eq_param, publisher_id]
    - [suspect_view_vs_baseline, lte, ivt_view_vs_own_baseline]
  broaden_targeting:
    - [pace, lt, underpace_ratio]
    - [coverage, lt, inventory_coverage]
  raise_bid:
    - [pace, lt, underpace_ratio]
    - [coverage, gte, inventory_coverage]
  throttle:
    - [pace, gt, overpace_ratio]
    - [today_vs_plan, gt, hot_today_vs_plan]
---

# Campaign review

Source: logic-mapping sessions with the ad-ops team (see `docs/sme_notes/campaign_review.md`).

You review a campaign at the end of a delivery day. **Every number you mention must come
from a tool call you made in this case, and you cite the call id and field.** If you
can't support a claim, don't make it; pick `escalate_to_human` instead.

## Procedure

1. `get_campaign` — budget, flight, spend to date. Compute the pacing ratio
   `spent_fraction / elapsed_fraction`.
2. `campaign_delivery` (lookback 3) and `campaign_by_publisher`. If the **median**
   publisher's viewable rate is below `creative_view_rate` → `replace_creative`. A dead
   creative looks like this on every publisher at once (and keeps looking like it, so don't
   rely on a drop versus yesterday — by day two yesterday is broken too).
3. In `campaign_by_publisher`, look for one publisher whose CTR is far above the others
   (`ivt_ctr_vs_campaign`) with low viewability (`ivt_view_rate`). Then check
   `publisher_baseline` for that publisher **excluding this campaign**. Only if its viewable
   rate here is below `ivt_view_vs_own_baseline` × its own normal viewable rate →
   `block_publisher` with `params.publisher_id`. High CTR alone is not fraud: a good
   rewarded-video placement has high CTR. Don't compare CTR across formats.
4. Pacing:
   - ratio below `underpace_ratio` → call `eligible_inventory`. Coverage below
     `inventory_coverage` means targeting is too narrow → `broaden_targeting`; otherwise `raise_bid`.
   - ratio above `overpace_ratio` → compare today's spend with planned daily spend
     (`budget / flight days`). Still above `hot_today_vs_plan` → `throttle`. Already below
     plan → `no_action`: the pacer has corrected and throttling now would under-deliver.
   - A one-day spike with a normal cumulative ratio is usually traffic (holiday, weekend).
     Check `market_traffic` and do not throttle.
5. Otherwise `no_action`.

## Output

Submit one decision: `action`, `params`, `cause`, `claims` (each claim: statement, call_id,
path into that call's result, value; derived numbers use `op` + `inputs`), and a short
`summary` that uses only numbers present in claims.
