# BTCUSDT predictive signal study · 28 December 2026

**Keep automated entries disabled.** All 16 directional comparisons had negative average returns after the project's estimated costs and funding. Seven of the 20 comparisons of move size passed the [fixed screen](signal-study-protocol.md). Recent volatility was the most consistent indicator of move size across the four horizons.

## Price direction

The table shows estimated net returns in basis points (bp), where 100 bp equals 1%. Each comparison gives equal weight to buying in the first group and selling in the second. The observations overlap, so the figures cannot be added up as account returns.

| Buy group versus sell group | 1 hour | 4 hours | 12 hours | 24 hours |
| --- | ---: | ---: | ---: | ---: |
| Unusually low versus high settled funding | −27.82 | −29.31 | −17.05 | −8.15 |
| Low-volume break below versus above the prior 24-hour range | −29.25 | −21.46 | −3.75 | −15.16 |
| Rising versus falling open interest | −28.64 | −24.82 | −30.03 | −48.11 |
| Net forced sells versus buys | −30.88 | −24.98 | −44.85 | −39.45 |

The strongest gross result was the 12-hour reversal after a low-volume breakout. Its 25.54 bp gross effect fell to −3.75 bp after funding and the 30 bp round-trip cost. The net effect changed from +13.45 bp in 2020–23 to −8.44 bp in 2024–26. All directional tests had an adjusted p-value of 1.00 on the gross effect.

## Size of the next move

The table includes all seven comparisons that passed. A and B are average absolute returns in basis points. The three difference columns show A minus B for the full history and the two periods. The adjusted p-value is for the full history.

| Condition A versus B | Horizon | A | B | Difference | 2020–23 | 2024–26 | Adjusted p |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Elevated versus compressed volatility | 1 h | 54.91 | 27.53 | 27.38 | 28.89 | 24.12 | 4.54 × 10⁻¹⁶ |
| Elevated versus compressed volatility | 4 h | 105.87 | 59.42 | 46.45 | 48.21 | 41.48 | 9.89 × 10⁻¹² |
| Elevated versus compressed volatility | 12 h | 175.32 | 117.40 | 57.91 | 51.81 | 62.01 | 3.92 × 10⁻⁸ |
| Elevated versus compressed volatility | 24 h | 245.28 | 186.69 | 58.60 | 46.23 | 69.63 | 0.000206 |
| Large versus small open-interest change | 4 h | 88.08 | 59.41 | 28.67 | 31.51 | 25.78 | 0.00703 |
| High versus low reported liquidation value | 1 h | 47.70 | 28.61 | 19.09 | 28.85 | 16.38 | 0.000423 |
| High versus low reported liquidation value | 4 h | 84.38 | 57.31 | 27.08 | 52.81 | 12.41 | 0.0317 |

Volatility was measured over the last 24 hourly log returns, relative to the median of the preceding 168 volatility estimates. When this ratio was at least 1.5, the absolute one-hour move averaged 0.549% across 9,034 observations. When it was at most 0.7, the move averaged 0.275% across 11,735 observations.

The four-hour liquidation difference fell from 52.81 to 12.41 bp across periods. Open interest and liquidations may both reflect already elevated volatility. These comparisons cannot establish causation or show that either adds information beyond volatility. Funding extremes and low-volume breakouts passed no move-size tests.

## Coverage and limits

- The local BTCUSDT perpetual CSVs and [Binance historical market data](https://github.com/binance/binance-public-data) supplied 61,272 consecutive hourly candles and 7,659 funding events from January 1, 2020 through December 27, 2026 UTC. Both periods include previously inspected history. The split checks stability and provides no independent validation.
- The [Binance open-interest archives](https://data.binance.vision/?prefix=data/futures/um/daily/metrics/BTCUSDT/) and [Tardis liquidation samples](https://docs.tardis.dev/historical-data-details/binance-futures) cover the same 76 first days of the month from September 2020 through December 2026. This sampling matches the [public CSV availability](https://docs.tardis.dev/downloadable-csv-files/api). Results for these features may differ on other days.
- Open interest yielded 1,520 four-hour changes between exact minute-55 readings within the same day. Liquidation values use only BTCUSDT snapshots received during each hour. Of 1,824 possible hours, 1,778 had usable events, 43 had no reported BTCUSDT events and three contained invalid prices. The last two groups were excluded. Snapshot values do not measure all forced trades on the exchange.
- Features were observed by each hourly close. Returns start at the next open. Outcomes crossing January 1, 2024 or extending past the last available open were excluded. A funding event is observed during its settlement hour. Funding payments during a position use the hourly open as a price proxy, excluding entry and including exit. The cost model charges 10 bp in fees and 5 bp in slippage per side.
- All 36 comparisons met the minimum sample requirements. The screen uses two-sided t approximations with standard errors clustered by signal month, Holm correction across all 36 tests and agreement on the sign across periods. Adjacent months can still share overlapping returns. Sign agreement alone says little about consistency of effect size.

## Reproduction

Use the project environment and the existing raw candle and funding CSVs under `data/futures/raw/`. The first three commands use curl to fetch missing public samples. Scoring runs offline and requires a new output directory.

```bash
python -m src.data.fetch_strategy_holdout --experiment 01
python -m src.data.fetch_strategy_holdout --experiment 02
python -m src.data.fetch_signal_samples
python -m unittest -v test_signal_study
python -m src.data.signal_study --output reports/signal_study_rerun
```

The original local run is in `reports/signal_study/`. The file `contrasts.csv` includes all comparisons, group counts, means, uncertainty and both periods. The file `coverage.csv` lists the available hours for each sample date. Check the 252 original inputs with `sha256sum -c reports/signal_study/inputs.sha256` from the project root. Git ignores these local files.

A second run reproduced both CSVs byte for byte. A separate calculation using explicit holding intervals and two-group regressions matched the group counts, effects, funding-adjusted results and month-clustered standard errors for the full sample and both periods.

## Next research question

Can a forecast based on recent volatility improve estimates of the next absolute move on unseen data? Compare it against a simple rolling mean of absolute returns, score both forecasts prospectively, then evaluate whether other inputs add information. Keep this work separate from entry authorization.
