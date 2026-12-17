# SME logic-mapping agenda (generated from shadow-mode disagreements)

Each row is a pattern where the current rules and the agent disagreed. Bring the example case ids to the session, open them in the dashboard's trace view, and confirm with the subject-matter expert which behaviour is right. Confirmed patterns become rule fixes or skill updates.

| # | Area | Rules did | Agent did | Cases | Agent right | Rules right | Rule that fired | Examples |
|---|---|---|---|---|---|---|---|---|
| 1 | Campaign review | raise_bid | broaden_targeting | 373 | 373 | 0 | R2 | CAMP-CMP10-d2, CAMP-CMP03-d3, CAMP-CMP10-d3 |
| 2 | Billing check | escalate_dispute | convert_currency | 355 | 355 | 0 | R5 | BILL-PUB05-d3, BILL-PUB05-d4, BILL-PUB04-d5 |
| 3 | Billing check | accept | apply_ivt_credit | 316 | 316 | 0 | - | BILL-PUB03-d5, BILL-PUB03-d6, BILL-PUB03-d7 |
| 4 | Billing check | escalate_dispute | request_missing_data | 239 | 239 | 0 | R5 | BILL-PUB01-d4, BILL-PUB01-d6, BILL-PUB08-d9 |
| 5 | Campaign review | no_action | block_publisher | 192 | 192 | 0 | - | CAMP-CMP01-d8, CAMP-CMP01-d9, CAMP-CMP02-d11 |
| 6 | Campaign review | no_action | replace_creative | 182 | 182 | 0 | - | CAMP-CMP04-d3, CAMP-CMP04-d4, CAMP-CMP04-d5 |
| 7 | Billing check | accept | request_missing_data | 112 | 112 | 0 | - | BILL-PUB01-d3, BILL-PUB01-d5, BILL-PUB01-d7 |
| 8 | Billing check | accept | restate_timezone | 103 | 103 | 0 | - | BILL-PUB10-d5, BILL-PUB00-d7, BILL-PUB10-d7 |
| 9 | Placement health | pause_and_notify | no_action | 59 | 59 | 0 | R4 | PLC-PUB03-BB-d8, PLC-PUB03-IS-d8, PLC-PUB08-IS-d8 |
| 10 | Campaign review | throttle | no_action | 49 | 49 | 0 | R1 | CAMP-CMP09-d7, CAMP-CMP12-d7, CAMP-CMP15-d7 |
| 11 | Billing check | escalate_dispute | restate_timezone | 44 | 44 | 0 | R5 | BILL-PUB00-d13, BILL-PUB10-d13, BILL-PUB03-d10 |
| 12 | Placement health | no_action | pause_and_notify | 20 | 20 | 0 | - | PLC-PUB05-BB-d5, PLC-PUB09-RV-d12, PLC-PUB03-RV-d11 |
| 13 | Campaign review | throttle | block_publisher | 4 | 4 | 0 | R1 | CAMP-CMP01-d7, CAMP-CMP00-d5, CAMP-CMP03-d8 |
| 14 | Campaign review | throttle | replace_creative | 3 | 3 | 0 | R1 | CAMP-CMP05-d7, CAMP-CMP04-d7, CAMP-CMP14-d10 |
| 15 | Placement health | pause_and_notify | escalate_to_human | 2 | 0 | 2 | R4 | PLC-PUB01-BB-d10, PLC-PUB06-BB-d6 |
