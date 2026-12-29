# Hourly failure exit on the original breakout entries · December 29, 2026

**Keep the exit rule offline.** It reduced the average loss on the five worst
trades from 17.88% to 9.21% of trade notional. The mean gain across all 85
trades rose by just 0.02 percentage points. The hourly exit reduced the mean
in the more recent period.

## Same entries, different exits

The [fixed design](failure-exit-protocol.md) preserved all 85 original daily
and four-hour entries and 40 skips. It removed the [hourly retest requirement](multitimeframe.md).
After entry, a completed hourly close back through the broken 20-day boundary
triggers an exit one hour later. Otherwise the original seven-day expiry
stands. A shorter trade leaves the rest of its window unused.

These are simulated net returns on entry notional after slippage, fees
and signed funding. They do not measure compounded account growth or
intratrade drawdown.

| Metric | Seven-day expiry | Hourly failure exit |
| --- | ---: | ---: |
| Mean per trade | +1.433% | +1.453% |
| Median per trade | +0.102% | −1.263% |
| Winners | 45 of 85 (52.94%) | 28 of 85 (32.94%) |
| Worst trade | −22.18% | −13.74% |
| Mean of five worst trades | −17.88% | −9.21% |
| Mean time in position | 168 hours | 93.19 hours |

The hourly rule closed 49 trades early. It improved 20 outcomes and worsened
29. Seventeen trades that would have ended positive instead closed at a loss.
No losing trade became a winner. For example, the July 20, 2021 short went
from −22.18% at expiry to −2.26% with the early exit. The February 7, 2021
long went from +16.99% to −2.37%.

## Stability and uncertainty

The following means count every skipped window as zero. One basis point
equals 0.01%. The last column compares the two policies on identical windows.

| Sample | Opportunities | Trades | Expiry bp | Hourly bp | Change bp |
| --- | ---: | ---: | ---: | ---: | ---: |
| All | 125 | 85 | +97.45 | +98.81 | +1.36 |
| 2020–23 | 67 | 48 | +95.94 | +114.34 | +18.40 |
| 2024–26 | 58 | 37 | +99.20 | +80.88 | −18.32 |
| Long | 76 | 53 | +104.87 | +66.28 | −38.59 |
| Short | 49 | 32 | +85.93 | +149.26 | +63.33 |

The adjusted month-resampling interval for the change ranged from −102.57
to +107.84 bp per opportunity. The interval for hourly net ranged from
−35.92 to +258.03 bp. Both include zero. Removing each policy's three best
trades left +33.38 bp for expiry and +34.77 bp for hourly exits across the
remaining 122 windows. The hourly rule's three best trades contributed
65.65% of its total net result.

The observed improvement is too uncertain to justify changing the exit.
Only 85 trades qualified against the original minimum of 100, and these
dates have been examined before. The comparison provides no evidence that
future losses will be capped at the historical maximum.

## Reproduction

Use the [cached reconciled history](order-flow-study.md#reproduction) and an
unused output directory. The original run is under `reports/failure_exit/`.

```bash
.venv/bin/python -B -m unittest -v test_failure_exit test_multitimeframe
.venv/bin/python -B -m src.data.failure_exit --output reports/failure_exit_replay
```

The events file records the scheduled start, confirmation, frozen boundary,
failure close, exit and both outcomes. The summary includes both periods and
sides. The review contains uncertainty intervals and counts of changed outcomes.
All 125 windows reconciled with the saved daily study. A separate calculation
checked each active exit against hourly closes and recomputed fees, slippage,
funding and returns. No forward or paper records enter this analysis.
