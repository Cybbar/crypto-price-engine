# BTCUSDT absolute-move forecasts · 28 December 2026

**Continue prospective testing. Keep automated entries disabled.** In the historical replay, the model reduced one-hour root mean squared error (RMSE) by 3.07% compared with a rolling average. Larger forecasts tended to overstate the actual moves. The first forecasts recorded in advance are still pending as of this report.

## What the model predicts

For each UTC start hour, estimate the average size of the BTCUSDT perpetual price change from that open to the open 1, 4, 12 or 24 hours later. A rise of 1% and a fall of 1% both count as 100 basis points (bp). This measures an absolute change between two prices. It gives no information about direction or how far price may travel within the interval.

The [fixed design](volatility-protocol.md) uses the last known hourly open, one hour before the forecast start. Each model combines average absolute hourly moves over 1, 6, 24, 168 and 720 hours with a constant. Monthly fits use nonnegative least squares and include only outcomes that ended before the forecast month. The benchmark uses the average of the last 168 completed moves of the forecast's own duration.

## Historical results

The replay used 61,272 hourly opening prices from January 2020 through December 27, 2026 UTC. The first two years provided initial training history. The evaluation covered 60 calendar months from January 2022 through December 2026, including a partial final month. Previous research had already examined these market periods.

| Horizon | Scored forecasts | Benchmark RMSE (bp) | Model RMSE (bp) | RMSE reduction | Adjusted interval |
| --- | ---: | ---: | ---: | ---: | ---: |
| 1 hour | 43,727 | 41.02 | 39.76 | 3.07% | 2.07% to 4.08% |
| 4 hours | 43,724 | 80.53 | 78.47 | 2.56% | 1.66% to 3.53% |
| 12 hours | 43,716 | 136.34 | 133.06 | 2.41% | 1.55% to 3.32% |
| 24 hours | 43,704 | 195.23 | 187.05 | 4.19% | 2.78% to 5.53% |

All four horizons met the historical criteria. Each had lower RMSE in all five evaluation years. The intervals use 10,000 paired resamples of whole months with a Bonferroni adjustment across horizons. Forecast windows overlap, and neighboring months may still be correlated. The intervals are approximate.

## Where errors remain

Mean absolute error (MAE) gives equal weight to each basis point of error. The 12-hour MAE improvement was only 0.066 bp. Model bias is the mean forecast minus the mean realized move. The final two columns compare the model's highest 10% of forecasts with outcomes at those same times.

| Horizon | Benchmark MAE (bp) | Model MAE (bp) | Model bias (bp) | Top tenth forecast (bp) | Top tenth actual (bp) |
| --- | ---: | ---: | ---: | ---: | ---: |
| 1 hour | 25.28 | 24.55 | +0.87 | 68.19 | 65.46 |
| 4 hours | 52.47 | 51.68 | +2.03 | 130.44 | 127.10 |
| 12 hours | 93.64 | 93.57 | +6.27 | 214.91 | 208.34 |
| 24 hours | 137.35 | 135.68 | +13.83 | 305.41 | 294.74 |

The 24-hour forecast had the largest RMSE reduction and the greatest average overestimate. Its mean prediction was 1.96% against a realized 1.82%. The benchmark was within 0.1 bp of the overall mean at every horizon. Track both error and bias on fresh data before considering a change to risk estimation.

## Additional retrospective check

The next 15 hourly opening prices, from 00:00 through 14:00 UTC on December 28, preceded the first recorded forecast start. Replaying only these data after the historical cutoff gave mixed results. One-hour RMSE was 2.68% higher than the benchmark on 14 observations. Four-hour and 12-hour RMSE were 5.51% and 0.95% lower on 11 and three observations respectively. No 24-hour outcome was available. These overlapping observations cover part of one day. They are saved separately in `reports/volatility_retrospective_20261228/` and excluded from prospective scoring.

## Prospective log

At 14:20 UTC on December 28, 2026 the recorder saved both estimates for starts at 15:00 UTC. The first one-hour outcome becomes observable at 16:00 UTC. No prospective outcome was available at the time of this report.

Each invocation fetches missing public opening prices from Binance, records estimates for the next hour and scores saved forecasts whose ending prices are known. To run one update manually from the project root, use the following command.

```bash
python -m src.data.volatility_forward --directory reports/volatility_forward
```

The recorder checks hourly continuity and verifies the overlapping price at each download boundary. It uses only the open of the current candle. Rerunning within the same hour preserves the original forecast. Missed hours contribute price history only. Each target start has a separate file under `issued/`. The files `opens.csv`, `scores.csv` and `summary.csv` hold the extended history, saved forecasts with any known outcomes, and counts and errors by horizon. Use `--offline` to rescore using cached prices without recording new forecasts.

## Hourly collection

The local user crontab runs the recorder at five minutes past each hour. For example, the 15:05 UTC run uses prices through 15:00 UTC to predict moves starting at 16:00 UTC. The 16:05 UTC run can score the one-hour forecast that started at 15:00 UTC. The job uses the project's virtual environment and public market data. It runs after logout while the machine is awake, cron is active and the project is accessible. Internet access is needed for fresh prices.

The following commands check the installed entry, recent executions and the latest scores. A successful run ends with a completion timestamp. Compare `prices_through` with the current UTC hour to detect a stale collector. The field `missed_starts` counts gaps **between** the first and latest recorded starts. The fields `n` and `pending` count completed and outstanding forecasts at each horizon. A positive `gain_pct` indicates lower RMSE than the rolling benchmark.

```bash
.venv/bin/python -B -m src.data.volatility_schedule status
.venv/bin/python -B -m src.data.volatility_status
tail -n 20 reports/volatility-collector.log
cat reports/volatility_forward/summary.csv
```

Each completed run also publishes `validation.json`. The [first prospective review](forward-validation.md) uses a fixed 30-day window, while the CSV summary includes all saved starts. The status command calculates freshness at read time. A rescore of old prices cannot clear a stale status.

On Ubuntu, use `.venv/bin/python -B -m src.data.volatility_schedule install` to set up the same job in a new checkout. The installer validates the crontab with `crontab -n` and checks existing entries before and after updating. Repeating the command preserves the existing job. To stop collection, use `.venv/bin/python -B -m src.data.volatility_schedule remove` from the original checkout. This leaves saved forecasts in place. Remove the job before moving the checkout because the entry uses its absolute path.

The recorder serializes runs with a file lock. For temporary network failures it retries after 15 seconds and then 60 seconds. Cron limits a run to ten minutes. After an outage, the next successful run fills price gaps and scores outstanding forecasts. It never generates predictions for missed start times. Neither the job nor the scores change paper risk limits or entry authorization.

## Reproduce the historical evaluation

Activate the project environment and use the original raw futures CSVs in `data/futures/raw/`. The shared history loader also validates funding and candle data, although the forecast uses only opening prices. The first two commands fetch missing archives. The replay runs offline and requires a new report directory.

```bash
python -m src.data.fetch_strategy_holdout --experiment 01
python -m src.data.fetch_strategy_holdout --experiment 02
python -m unittest -v test_volatility_forecast
python -m src.data.volatility_forecast --output reports/volatility_forecast_rerun
```

The original run in `reports/volatility_forecast/` includes `summary.csv`, `annual.csv`, `fits.csv` and `predictions.csv.gz`. Check the 100 source files with `sha256sum -c reports/volatility_forecast/inputs.sha256`. A second replay matched all four outputs byte for byte. An independent calculation checked the features, targets, benchmark, 240 fitted coefficient sets and errors across 174,871 forecasts. Git ignores the local data and reports.
