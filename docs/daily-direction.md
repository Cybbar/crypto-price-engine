# Daily BTCUSDT direction and forward forecast review · December 29, 2026

**Keep this directional model offline.** It classified 928 of 1,821 days correctly
(50.96%). Predicting a rise every day would have been correct 50.08% of the time.
The model's probabilities had higher average squared error than either reference.
Using the model to choose a side every day lost an average 26.73 basis points
per day of unit exposure after simulated costs. One basis point is 0.01%.

## Historical direction test

The [fixed design](daily-direction-protocol.md) uses a logistic regression on
recent price changes. Each prediction covers 01:00 UTC to 01:00 UTC the next day.
Only prices through the preceding midnight are available to the model. Monthly
training uses completed earlier days. The final start was December 26, 2026.

The Brier score is the mean squared difference between the probability of a
rise and the observed outcome (one or zero). Lower is better. The prior uses
the fraction of up days in the training set. A constant 50% scores 0.25.

| Year | Days | Accuracy | Prior Brier | Model Brier | After funding, before execution (bp) | Net (bp) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 2022 | 365 | 49.04% | 0.252057 | 0.253941 | −10.65 | −40.62 |
| 2023 | 365 | 52.60% | 0.249981 | 0.249537 | +14.69 | −15.36 |
| 2024 | 366 | 51.09% | 0.249902 | 0.250065 | +9.72 | −20.32 |
| 2025 | 365 | 51.78% | 0.250118 | 0.250214 | +5.62 | −24.38 |
| 2026, partial | 360 | 50.28% | 0.250451 | 0.251797 | −3.10 | −33.08 |
| Overall | 1,821 | 50.96% | 0.250501 | 0.251108 | +3.28 | −26.73 |

Only 2023 improved on the prior. The overall Brier improvement was −0.000607,
with an approximate 95% interval of −0.002165 to +0.000879 from resampling
paired months. The interval includes zero. These dates have been examined
before, so the test is exploratory.

The cost diagnostic goes long above 50% and short otherwise. It closes and
reopens each day even when direction is unchanged. Fees and slippage averaged
30.01 bp, compared with a 3.28 bp average gain after funding. These are
per-position averages. No orders, leverage or compounded account returns
were simulated in the paper ledger.

## Separate forward check of absolute move size

Snapshot from the existing hourly collector with prices through December 29,
10:00 UTC. Forecasts for five starts had been recorded in advance. RMSE
measures the typical error with extra weight on large misses. Bias is the
average forecast minus the observed move. All errors below are in basis points.

| Horizon | Completed | Pending | Rolling RMSE | Model RMSE | Model bias |
| --- | ---: | ---: | ---: | ---: | ---: |
| 1 hour | 4 | 1 | 30.83 | 25.95 | +24.99 |
| 4 hours | 4 | 1 | 45.45 | 35.85 | +20.26 |
| 12 hours | 4 | 1 | 126.32 | 121.73 | +119.42 |
| 24 hours | 0 | 5 | — | — | — |

The one-hour model forecast an average 35.02 bp against a realized 10.04 bp
and overshot all four moves. It still beat the rolling average on RMSE.
The longer outcomes overlap. Four starts are too few to justify recalibration.
Keep the [30-day review](forward-validation.md) unchanged. Its final outcome
is due January 28, 2027 at 14:00 UTC.

## Missing forecast starts

The local system journal shows shutdowns at 15:00 and 21:39 UTC on December 28.
Cron restarted at 18:47 that day and 10:28 the next morning. Each job runs at
five past the hour for the following hour's start.

| Missed UTC starts, inclusive | Count | Scheduled jobs during downtime |
| --- | ---: | --- |
| December 28, 16:00–19:00 | 4 | December 28, 15:05–18:05 |
| December 28, 23:00 through December 29, 10:00 | 12 | December 28, 22:05 through December 29, 09:05 |

The 20:32–20:51 suspension fell between scheduled jobs. The second shutdown
also covered both daily breakout attempts at 00:15 and 00:45 UTC. The collector
log shows successful hourly jobs at 19:05, 20:05 and 21:05. The manual refresh
after reboot issued the next available forecast for 11:00 UTC. Preserve all
missed starts as gaps. Running locally requires the computer to be awake and
online at collection time. Check for time-of-day bias when reviewing coverage.

## Reproduce locally

Use the [cached research inputs](signal-study.md#reproduction) and an unused
output directory. The historical command writes predictions, annual metrics
and a summary. The last command reads the current forward snapshot, which
changes as new forecasts arrive.

```bash
.venv/bin/python -B -m unittest -v test_daily_direction
.venv/bin/python -B -m src.data.daily_direction --output reports/daily_direction_replay
.venv/bin/python -B -m src.data.volatility_status
```
