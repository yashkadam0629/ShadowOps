# Logic-mapping notes: campaign review

Format used for every skill: what the current rule does → where it goes wrong → how an
experienced ad-ops person actually decides → what that becomes in `SKILL.md`.
These notes are written against the simulator in this repo; in a real migration they are
filled in during sessions with the ad-ops team, using the generated agenda in
`results/sme_agenda.md` as the starting list.

| Current rule | Failure seen in shadow mode | How a person decides | Skill change |
|---|---|---|---|
| R2 under-pacing → raise bid | Campaigns targeting a tiny region get bid raises that can't help: there is no inventory to win | Check how much inventory the targeting can reach before touching price | `eligible_inventory` step; coverage < 1 → `broaden_targeting` |
| R1 daily spend > 1.35× plan → throttle | Fires on holiday spikes (market-wide traffic) and on day two of a front-loaded campaign that has already slowed | Look at cumulative pacing *and* whether today is still hot; check the calendar | throttle only if cumulative > 1.2 **and** today > 1.4× plan; `market_traffic` for one-day spikes |
| R3 CTR < 25% of yesterday → replace creative | Only fires on the first broken day; from day two "yesterday" is broken too | A dead creative shows as viewability collapsing on every publisher | median publisher viewable rate < 0.3 |
| (none) | Invalid traffic from one publisher is invisible in campaign-level CTR | Split by publisher; high CTR alone is not fraud (rewarded video converts well); fraud is high CTR **with** viewability far below that publisher's own normal | `campaign_by_publisher` + `publisher_baseline` (excluding this campaign) |

Risk notes: `block_publisher` cuts a partner's revenue, so it is tagged high-risk and the
promotion gate allows zero wrong blocks in the shadow window.
