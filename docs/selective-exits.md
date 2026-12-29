# Exit comparison for BTCUSDT next-day breakouts · December 29, 2026

**None of the three alternatives improved the average result on this sample.**
Trailing stops produced the smallest worst loss. All four policies lost money
on average after removing their own three biggest winners.

## What changed

The [fixed comparison](selective-exits-protocol.md) replayed the same 72 selected
entries from 239 [breakout opportunities](selective-breakout.md). Each stop
started half a completed daily ATR(14) from the entry open. The bracket added
a target twice that distance. The trailing stop tightened using the previous
hour's completed extreme. Surviving positions closed at the 24-hour open.

Net results include adverse fills, fees and signed funding. Each value below
is in basis points of entry notional, with 100 bp equal to 1%. The per-trade
mean covers 72 trades. The per-opportunity mean also includes 167 skips at zero.
The last column averages the remaining 69 trades after dropping the best three.

| Exit | Win rate | Mean per trade | Mean per opportunity | Worst trade | Without top three |
| --- | ---: | ---: | ---: | ---: | ---: |
| 24 hours | 45.83% | +27.88 | +8.40 | −937.57 | −6.01 |
| Fixed stop | 40.28% | +12.20 | +3.67 | −313.81 | −22.38 |
| Fixed stop and target | 43.06% | −3.40 | −1.02 | −313.81 | −24.06 |
| Trailing stop | 41.67% | +9.30 | +2.80 | −299.07 | −19.16 |

## Where the exits helped and hurt

The fixed stop fired 28 times. It improved seven outcomes and reduced 21.
Four stopped losses would have ended as gains by expiry. The bracket had
26 stops, 19 targets and 27 expiries. No hourly candle required a tie-break
between the stop and target. The trailing stop fired 62 times, improving
27 outcomes and reducing 35. Ten of those stops realized losses on positions
that would have finished the day in profit.

| Exit | 2020–23 mean (28 trades) | 2024–26 mean (44 trades) | Overall change vs 24 hours | Adjusted interval for change |
| --- | ---: | ---: | ---: | ---: |
| 24 hours | +69.61 | +1.33 | — | — |
| Fixed stop | +52.86 | −13.68 | −15.69 | −49.94 to +25.82 |
| Fixed stop and target | +0.25 | −5.72 | −31.28 | −80.87 to +22.65 |
| Trailing stop | +24.91 | −0.63 | −18.58 | −72.10 to +43.49 |

All three paired intervals include zero. The estimates come from 10,000
resamples of whole entry months with an adjustment for three comparisons.
Monthly dependence and the small, previously examined sample limit what can
be inferred. The entry rule already fell short of its 100-trade minimum.

The worst trade measures a realized exit on this historical path. It does
not measure intraday drawdown or cap future losses. The time-only comparison
is a research reference. Keep paper safeguards unchanged.

## Reproduction

Use the [cached hourly data](order-flow-study.md#reproduction) and an unused
output directory. The original run is under `reports/selective_exits/`.

```bash
.venv/bin/python -B -m unittest -v test_selective_exits
.venv/bin/python -B -m src.data.selective_exits --output reports/selective_exits_replay
```

All four policies used the same 72 dates and sides. The time-only results
matched the saved entry study within 0.0000001 bp. The trades file records
the exit candle, raw level and costs. The summary includes period and side
breakdowns. The review contains paired intervals and the decision for each
alternative. No prospective logs or paper account data enter the replay.
