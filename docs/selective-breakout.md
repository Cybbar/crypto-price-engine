# BTCUSDT next-day breakout selection · December 29, 2026

**Keep the rule offline.** Filtering improved the full-period average, but the
three largest wins accounted for 120.66% of the net gain. In 2024–26 the rule
gave up 17.47 basis points per opportunity compared with taking every breakout.

## Setup

The [fixed design](selective-breakout-protocol.md) looks for a daily close
outside the previous 20 days' range. Both rules use a 24-hour hold starting
at 01:00 UTC. The candidate skips days with below-median BTC volume, unusually
high volatility or more than 3 bp of recent funding costs for its side.
Volume measures trading activity. The historical candles provide no order-book
depth. This test is separate from the seven-day forward log.

## Paired results

Each row uses the same starts for both policies. Skips earn zero. Figures are
mean basis points of entry notional per opportunity after simulated slippage,
fees and signed funding. One basis point equals 0.01%.

| Period or side | Opportunities | Taken | Every breakout | Selective | Change |
| --- | ---: | ---: | ---: | ---: | ---: |
| All | 239 | 72 | −7.49 | +8.40 | +15.89 |
| 2020–23 | 128 | 28 | −29.59 | +15.23 | +44.82 |
| 2024–26 | 111 | 44 | +18.00 | +0.53 | −17.47 |
| Long | 154 | 56 | +5.15 | −1.46 | −6.61 |
| Short | 85 | 16 | −30.39 | +26.27 | +56.65 |

Of the 72 selected trades, 33 won. The mean per trade was +59.21 bp gross,
−1.35 bp from funding and −29.98 bp in execution costs, leaving **+27.88 bp**
net. The median was −27.82 bp. The 167 skipped trades averaged −22.74 bp
under the baseline. Rejection counts overlap. Volume rejected 41 starts,
volatility 113 and funding 44.

## Why the rule failed

- Only 72 trades across 45 months qualified against a minimum of 100 trades.
  Just 16 were shorts, so the apparent strength on that side needs fresh data.
- The adjusted month-resampling intervals ran from −14.72 to +29.73 bp for
  selective net per opportunity and −34.39 to +67.95 bp for improvement.
  Both include zero. The late period also failed the improvement check.
- Removing the three largest wins left −1.76 bp per remaining opportunity.
  All three preceded 2024. They were May 9, 2022 (short), October 21, 2020
  (long) and March 9, 2023 (short).

These dates have been used in other research. This comparison cannot establish
future profitability or account returns. Keep the original thresholds for any
future independent check.

## Reproduction

Use the [cached reconciled data](order-flow-study.md#reproduction) and a new
output directory. The original run is in `reports/selective_breakout/`.
The events file records every decision and cost. The summary includes years
and sides. The review contains the intervals and selection checks.

```bash
.venv/bin/python -B -m unittest -v test_selective_breakout test_daily_breakout
.venv/bin/python -B -m src.data.selective_breakout --output reports/selective_breakout_replay
```

A separate calculation from hourly inputs verified all 239 entry times, sides,
filter decisions and net results, including funding and zeros for skips.
