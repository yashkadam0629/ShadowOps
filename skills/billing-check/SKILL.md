---
name: billing-check
case_type: billing_check
description: Reconcile one publisher's daily numbers (ad server vs publisher report vs third-party verification) and say what caused any gap.
tools: [billing_reports, query_sql]
actions:
  accept: numbers agree within tolerance
  request_missing_data: the publisher's report covers fewer than 24 hours
  convert_currency: the publisher reported in local currency; converted, it matches
  restate_timezone: the publisher closes its day in local time; shifting hours explains the gap
  apply_ivt_credit: verification filtered invalid traffic the publisher still bills for
  escalate_dispute: a real gap with no explanation found
risk:
  apply_ivt_credit: high     # money moves
  escalate_dispute: medium
thresholds:
  tolerance: 0.03
  fx_match: 0.03
  tz_match: 0.02
  ivt_rate: 0.05
  verification_gap: 0.08
evidence:
  accept:
    - [hours, gte, 24]
    - [currency, eq, USD]
    - [imp_gap, abs_lte, tolerance]
    - [verification_gap, gte, -verification_gap]
    - [ivt_rate, lte, ivt_rate]
  request_missing_data:
    - [hours, lt, 24]
  convert_currency:
    - [currency, ne, USD]
    - [fx_gap, abs_lte, fx_match]
  apply_ivt_credit:
    - any: [[verification_gap, lt, -verification_gap], [ivt_rate, gt, ivt_rate]]
  restate_timezone:
    - [imp_gap, abs_gt, tolerance]
    - [tz_gap, abs_lte, tz_match]
  escalate_dispute:
    - [imp_gap, abs_gt, tolerance]
---

# Billing check

Billing gaps in programmatic game ads almost always have one of four causes. Check them in
this order and stop at the first one the data proves:

1. **Missing hours** — `publisher_hours_reported` < 24 → `request_missing_data`.
2. **Currency** — `publisher_currency` is not USD. Divide revenue by `fx_per_usd`
   (cite it). Within `fx_match` of ad-server revenue → `convert_currency`.
3. **Invalid traffic** — verification impressions more than `verification_gap` below the
   ad server, or `verification_ivt_rate` above `ivt_rate` → `apply_ivt_credit`.
4. **Time zone** — impression gap above `tolerance`: run `query_sql` for this publisher's
   hourly impressions on day-1 and day, and its `tz_offset`. If the publisher's day
   (ad-server hours shifted by tz_offset) matches its reported impressions within `tz_match`
   → `restate_timezone`.
5. Gap within `tolerance` → `accept`. A gap above tolerance with none of the causes proven
   → `escalate_dispute`.

Never invent an exchange rate, an hour count or an IVT rate: each must be a cited value.
