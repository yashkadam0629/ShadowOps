# Logic-mapping notes: billing reconciliation

| Current rule | Failure seen in shadow mode | How a finance/BI person decides | Skill change |
|---|---|---|---|
| R5 revenue gap > 10% → escalate dispute | Every currency mismatch becomes a dispute, though dividing by the FX rate settles it | Check currency first | `convert_currency` with the FX rate cited |
| R5 | Partial-day reports become disputes (or pass silently when the gap is < 10%) | Count the hours in the report | `request_missing_data` |
| R5 | Never sees verification-vendor IVT filtering: publisher and ad server agree, the advertiser's numbers don't | Compare against third-party verification | verification gap > 8% or IVT rate > 5% → `apply_ivt_credit` |
| R5 | Time-zone day boundaries create gaps that look like under-reporting | Re-cut ad-server hours to the publisher's local day and compare | `query_sql` on hourly data with the publisher's offset |

Order matters: missing hours → currency → IVT → time zone. The first proven cause wins.
