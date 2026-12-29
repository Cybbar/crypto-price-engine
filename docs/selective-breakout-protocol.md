# Selective daily breakouts · design fixed before scoring

Test one combined filter on previously inspected BTCUSDT history from 2020
through December 27, 2026 UTC. Use the reconciled hourly inputs from the
[order flow study](order-flow-study.md). Keep the prospective seven-day
breakout log, volatility forecasts and account separate.

Use the [daily breakout](daily-breakout-protocol.md) definition and 50-day
warmup. A UTC close above the preceding 20 days' highs signals long, below
their lows signals short. Ignore ties. No EMA confirmation. Enter at 01:00
UTC after the signal and exit exactly 24 hours later, matching the
[daily direction test](daily-direction-protocol.md). This tests next-day
continuation. It does not measure a change to the seven-day strategy. Exclude
unfinished holds and those crossing January 1, 2024. Reserve identical windows
for both rules. Adjacent signals incur a fresh round trip.

The baseline takes every breakout. The candidate requires all three checks
using only the completed UTC signal day and earlier data.

- BTC volume must be positive and at least the median of the preceding 30
  days. This measures activity. The archive cannot establish available depth
  or bid-ask spreads.
- Root sum of squared hourly log close/open returns must be at or below the
  preceding 30 days' 90th percentile. This skips unusually volatile days.
- The signal day's three settled funding rates, summed and multiplied by
  direction (+1 long, −1 short), must cost at most 3 bp. This budget equals
  one tenth of the project's nominal 30 bp round trip. Actual subsequent
  funding enters the outcome separately.

Use the existing adverse fill, fee and signed funding calculations. Report
net basis points of entry notional per trade and per opportunity. Count a
skip as zero. Report rejection counts with overlaps, the skipped trades'
baseline mean, both directions and both periods. Do not select individual
filters or tune thresholds after seeing outcomes.

Reuse the [paired review](daily-breakout-protocol.md) with its 10,000 month
resamples, adjusted intervals, outlier check and minimum of 100 trades over
24 months. Require positive lower bounds on net per opportunity and improvement,
positive values for both in each period, and positive net without the top three.
A pass only motivates further research. No compounding, protective exits,
account sizing or orders.
