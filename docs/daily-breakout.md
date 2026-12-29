# BTCUSDT daily breakouts · December 28, 2026

**Keep this rule offline.** Trend confirmation improved the historical average by 42.45 basis points per opportunity, but the approximate interval for the improvement ranged from −35.26 to +119.67 bp. Only 85 trades qualified against a minimum of 100.

## What was compared

The [fixed design](daily-breakout-protocol.md) tracks daily closes outside the preceding 20 days' high or low. The baseline follows the breakout. The candidate requires the EMA20 versus EMA50 direction on both four-hour and daily closes to agree. Both use the same non-overlapping seven-day windows starting one hour after the daily close. A skipped window earns zero for the candidate.

Figures are average net basis points of entry notional per scheduled opportunity after fees, slippage and signed funding. A basis point is 0.01%. No account balance, compounding, stop or leverage is modeled.

| Sample | Opportunities | Confirmed trades | Baseline | Confirmed including skips | Paired change |
| --- | ---: | ---: | ---: | ---: | ---: |
| Overall | 125 | 85 | +55.00 | +97.45 | +42.45 |
| 2020–23 | 67 | 48 | +62.37 | +95.94 | +33.57 |
| 2024–26 | 58 | 37 | +46.49 | +99.20 | +52.71 |
| Long | 76 | 53 | +117.87 | +104.87 | −12.99 |
| Short | 49 | 32 | −42.51 | +85.93 | +128.45 |

The improvement came from skipping short opportunities. Excluding some longs reduced the average on that side. The confirmed strategy's own interval was −65.62 to +279.83 bp per opportunity. Both intervals resample whole entry months and use the adjusted percentiles in the protocol.

## Concentration and year-to-year variation

Among the 85 trades taken across 61 months, 45 were positive. The average gross move was +202.92 bp. Funding contributed −29.48 bp and execution costs took another 30.13 bp, leaving +143.31 bp per trade. The median was +10.18 bp and the worst trade was −2,217.83 bp. Three trades accounted for 66.57% of summed net returns. Removing those trades left +33.38 bp per remaining opportunity.

The yearly breakdown and concentration share are descriptive checks added after scoring. The last year ends on December 27. Each observation belongs to its entry year.

| Entry year | Confirmed trades | Confirmed net bp per opportunity |
| --- | ---: | ---: |
| 2020 | 15 | +359.54 |
| 2021 | 13 | −60.36 |
| 2022 | 10 | +112.99 |
| 2023 | 10 | −67.02 |
| 2024 | 17 | +85.14 |
| 2025 | 13 | −15.16 |
| 2026 | 7 | +225.17 |

These periods have already been examined in other studies. Further testing would need fresh observations with the rule unchanged. The historical average gives no authorization to automate entries.

## Reproduce

Use the [order-flow study inputs](order-flow-study.md#reproduction) for reconciled candles and funding. From the project root with the environment active, choose an unused output directory.

```bash
python -m unittest -v test_daily_breakout
python -m src.data.daily_breakout --output reports/daily_breakout_replay
```

The local review in `reports/daily_breakout_review/` includes the scheduled opportunities in `events.csv`, the comparisons in `summary.csv` and the uncertainty estimates and decision in `review.csv`. An independent calculation using explicit 20-day windows, recursive EMA updates, individual funding payments and adverse fills matched the 125 entry and exit pairs, confirmation flags and net results. A second run reproduced the events file byte for byte.
