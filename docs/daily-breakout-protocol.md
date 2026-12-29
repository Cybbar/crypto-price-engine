# Daily breakout and trend confirmation · historical design

The hourly [regime study](regime-direction.md) found no stable direction signal over 24 hours. This follow-up tests a slower rule on previously inspected data. Fix one channel length, one holding period and one confirmation rule before scoring. No optimization, account execution or changes to prospective logging.

## Common opportunities

Use [reconciled BTCUSDT hourly candles and funding](order-flow-study.md) from January 2020 through December 27, 2026 UTC. Observe the final close of each complete UTC day. A close strictly above the highest high of the preceding 20 complete days indicates long. A close strictly below the lowest low indicates short. Ignore ties. Require 50 completed daily and four-hour closes for both policies.

At the day boundary, check whether EMA20 minus EMA50 has the breakout sign on both daily and four-hour closes. Use recursive EMAs with the latest fully completed bar on each clock. Enter at 01:00 UTC, an hour after the signal becomes available. Exit at the open 168 hours later. Exclude intervals without an ending price and intervals spanning January 1, 2024. Start flat in each period.

Keep the first eligible breakout and skip subsequent starts strictly before its exit. Apply this schedule before testing confirmation. The baseline takes every selected opportunity. The candidate takes only confirmed signals and earns zero on the others. No replacement trades. The first period is 2020–23, the second 2024–26. Indicators keep their prior history.

## Evaluation

Use the project's adverse fill and fee assumptions on both sides and signed funding at hourly opens after entry through exit. Measure basis points of entry notional with no compounding. Each opportunity gets equal weight. Report gross, funding, execution costs and net per trade. The primary comparison is the paired difference in net basis points per opportunity, including skipped trades. Report both periods, each direction and the candidate mean per opportunity after dropping its three best trades.

Calculate approximate intervals for candidate net and paired difference by resampling UTC entry months together 10,000 times, seed 20261228. Include months with no entries. Use the 1.25th and 98.75th percentiles for each interval to share a 5% two-sided error budget. Whole months can still be dependent.

Require at least 100 confirmed trades across 24 months, both interval lower bounds above zero, positive candidate net and paired improvement in both periods, and positive candidate net without its best three trades. A pass would justify further research only. No risk sizing, protective exits or account performance are inferred here.
