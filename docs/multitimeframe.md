# Hourly breakout retests · December 29, 2026

**Keep the hourly rule offline.** Waiting for a retest skipped 60 of 85
trend-confirmed breakouts. Those 60 averaged +327.15 basis points after costs
under the original rule. The benefit of delayed entries and earlier exits on
the remaining 25 trades was too small to offset the missed gains.

## What changed

The [fixed comparison](multitimeframe-protocol.md) kept the same 125 scheduled
seven-day windows as the [daily and four-hour baseline](daily-breakout.md).
Each rule initially skipped 40 windows without trend agreement. The hourly
rule waited up to one day for a return to the broken 20-day channel boundary
and a close back on the breakout side. The full rule also exited after an
hourly close across that boundary against the position. Both decisions allowed
an hour between candle close and execution. No early exit created a new slot.

Results are basis points of entry notional after fees, adverse fills and
funding. One basis point equals 0.01%. Skipped opportunities earn zero.
The last column drops each policy's best three trades and averages the other
122 opportunities, including skips.

| Policy | Trades | Wins | Mean per trade | Worst trade | Mean per opportunity | Without top three |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Daily and four-hour confirmation | 85 | 45 | +143.31 | −2,217.83 | +97.45 | +33.38 |
| Hourly retest, original expiry | 25 | 9 | −218.54 | −2,287.30 | −43.71 | −83.16 |
| Hourly retest and failure exit | 25 | 5 | −39.05 | −554.12 | −7.81 | −33.24 |

## Why the result changed

The following effects use all 125 opportunities as the denominator.

| Decision | Observed effect | Net change (bp) |
| --- | --- | ---: |
| Skip trades without a retest | 36 of 60 skipped trades would have won | −157.03 |
| Delay entry on retained trades | Improved 16 of 25 outcomes at original expiry | +15.88 |
| Exit on a failed breakout | Improved 14 of 22 early exits against holding the same delayed entry | +35.90 |
| Combined, before rounding | Full rule minus original baseline | −105.26 |

The earlier exits were evaluated on the 25 retest trades only. Their benefit
cannot be assumed for all 85 baseline entries. A lower worst realized loss
also reflects a different set of trades and does not measure account drawdown.

| Sample | Opportunities | Retest trades | Baseline bp per opportunity | Full rule bp per opportunity |
| --- | ---: | ---: | ---: | ---: |
| 2020–23 | 67 | 15 | +95.94 | +4.26 |
| 2024–26 | 58 | 10 | +99.20 | −21.75 |
| Long | 76 | 20 | +104.87 | −12.99 |
| Short | 49 | 5 | +85.93 | +0.23 |

The adjusted month-resampling interval was −42.77 to +37.48 bp for the
full rule and −278.26 to +51.25 bp for its change from baseline. Both include
zero. The rule also missed the minimum of 100 trades across 24 months, with
25 trades across 22 scheduled months. These historical periods were used in
previous research. Neither strategy has demonstrated reliable profitability.

## Reproduction

Use the [reconciled inputs](order-flow-study.md#reproduction) and a new directory.

```bash
.venv/bin/python -B -m unittest -v test_multitimeframe test_daily_breakout
.venv/bin/python -B -m src.data.multitimeframe --output reports/multitimeframe_replay
```

The original run is in `reports/multitimeframe/`. The events file records
levels, actual entry and exit times, and the three contributions. The summary
includes both periods and sides. The review contains intervals and the
decision. All 125 dates, directions, trend decisions, expiries and baseline
results matched the saved daily study. The experiment reads no forward logs
or paper account data.
