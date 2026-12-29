# BTCUSDT direction by market regime · December 28, 2026

**No regime passed the [historical screen](regime-direction-protocol.md).** The only positive full-period result came from following the hourly EMA20 versus EMA50 signal in high-volatility ranging markets. Its net mean changed from +50.65 bp in 2020–23 to −45.36 bp in 2024–26. Only 11 of the 24 daily entry schedules had a positive net mean for this rule.

Each row shows the mean net result in basis points for a 24-hour hold, weighting long and short observations equally. Follow buys when EMA20 exceeds EMA50 and sells when it falls below. Reverse switches sides. The last two columns split the follow rule by signal date. Costs include 30 bp per round trip and signed funding.

| ADX regime | Volatility | Starts | Follow | Reverse | Follow 2020–23 | Follow 2024–26 |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| All | All | 61,031 | −26.13 | −33.87 | −27.46 | −24.58 |
| Ranging | Normal | 17,258 | −30.53 | −29.47 | −32.52 | −28.50 |
| Ranging | High | 815 | +2.38 | −62.38 | +50.65 | −45.36 |
| Transitioning | Normal | 10,474 | −30.83 | −29.17 | −31.43 | −30.29 |
| Transitioning | High | 1,019 | −7.97 | −52.03 | +15.03 | −35.17 |
| Trending | Normal | 24,345 | −27.38 | −32.62 | −34.22 | −18.26 |
| Trending | High | 7,120 | −11.20 | −48.80 | −5.65 | −21.99 |

All groups met the minimum sample counts. All seven two-sided gross effect tests had Holm-adjusted p-values of 1.00. The full hourly samples overlap heavily. For example, most of the 815 high-volatility ranging starts share some of their holding period with other observations. The results describe previously inspected data, and the averages cannot be compounded into account returns.

## Reproduction

Use the cached hourly candles and funding inputs from the [signal study](signal-study.md#reproduction). This study needs no open interest or liquidation samples. Choose an unused output path.

```bash
python -m unittest -v test_regime_direction
python -m src.data.regime_direction --output reports/regime_direction_replay
```

In `summary.csv`, A denotes EMA20 above EMA50 and B denotes EMA20 below EMA50. The file includes gross effects, net means, support counts and screen decisions. In `schedules.csv`, each row contains one regime and UTC entry hour. Each schedule holds for exactly a day between consecutive eligible opens or skips days that do not meet the rule.
