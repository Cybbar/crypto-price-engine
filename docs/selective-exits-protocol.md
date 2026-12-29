# Exit comparison for next-day breakouts · fixed design

Use the same 72 selected [next-day breakouts](selective-breakout.md), their
original sides and all 239 opportunity times through December 27, 2026 UTC.
Do not replace early exits or skipped entries. Only the exit varies. These
outcomes have already been examined. No threshold search or forward log changes.

## Policies

Measure one risk unit R as half of daily ATR(14) through the completed signal
day. Use the existing smoothed true range calculation. Anchor levels to the
01:00 UTC raw entry open. Compare each alternative to the original 24-hour exit.

| Policy | Stop | Profit target |
| --- | --- | --- |
| Time | None | None |
| Fixed | 1R adverse | None |
| Bracket | 1R adverse | 2R favorable |
| Trailing | 1R behind the best price since entry | None |

All surviving trades expire at the open exactly 24 hours later. Check the
entry hour and next 23 hourly bars. Apply funding at opens after entry through
exit before orders. A gap through the stop fills at the worse open. A gap
through the target fills at the target without price improvement. Otherwise
use the touched level. If both levels are touched with the open between them,
assume stop first and count the ambiguity. Update the trailing stop only for
the next hour, using the completed high for longs and low for shorts. Apply
the same adverse slippage and fees on both fills as the entry study.

## Evaluation

Report mean net basis points of raw entry notional per trade and per original
opportunity (skips earn zero), win rate, worst trade, exit counts, average
win and loss, and the mean after dropping each policy's best three trades.
Compare 2020–23 and 2024–26 and both sides. Reconcile the time exit against
the original calculation before reporting.

Primary comparison is paired net improvement per selected trade. Resample
whole UTC entry months, including empty months, jointly 10,000 times with
seed 20261229. Use two-sided percentile intervals with a 5% error budget
divided across three comparisons. Months may remain dependent.

For evidence of an improvement require a positive lower bound, positive mean
net and improvement in both periods, positive net without the three best
trades and no worse worst trade. The entry rule already failed its 100-trade
minimum. These comparisons cannot authorize trading. Do not compound returns
or infer account drawdowns from these fixed-notional diagnostics.
