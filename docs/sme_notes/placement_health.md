# Logic-mapping notes: placement health

| Current rule | Failure seen in shadow mode | How a person decides | Skill change |
|---|---|---|---|
| R4 avails < 70% of yesterday → pause and notify | Pages people the day after a holiday (yesterday was 2× normal) | Compare to a normal day, not to yesterday | ratio vs 7-day median |
| R4 | Goes silent on day two of an outage (today ≈ yesterday ≈ 0) | Same | ratio vs 7-day median catches every day of the outage |
| (none) | Can't tell a broken placement from a publisher-wide outage | Look at the other placements in the same game | sibling check; both down → escalate instead of pausing |
