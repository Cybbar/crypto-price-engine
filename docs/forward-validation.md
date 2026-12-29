# BTCUSDT prospective validation

This review was defined on December 28, 2026 before the first recorded forecast reached its ending open. It measures accuracy on new data. It cannot authorize trading or change an account.

## First review window

Use the first 30 days of hourly forecast starts, anchored at the first start saved in advance. This gives an early comparison over 720 scheduled starts, covering four full weeks and two additional days. For this log the first start is December 28, 2026 at 15:00 UTC and the last is January 27, 2027 at 14:00 UTC. The last 24-hour outcome is due January 28 at 14:00 UTC. Keep later forecasts in the ongoing scores and exclude them from this first review.

Compare the model and the rolling benchmark on exactly the same completed moves. One-hour RMSE is the primary measure. Report MAE, signed bias and relative RMSE reduction as in the [original protocol](volatility-protocol.md). A positive reduction favors the model. Leave the reduction undefined if the benchmark has zero error. Pending outcomes contribute no errors.

Longer horizons reuse some of the same price changes. Also measure errors for starts separated by the forecast horizon, anchored at the first scheduled start. For example, the four-hour check uses the first start and then every fourth hour. Skip missing starts without shifting this schedule. The four horizons have at most 720, 180, 60 and 30 non-overlapping observations respectively.

Report coverage alongside accuracy. Missing starts can coincide with unusual market conditions. A completed window can still contain gaps. The first review is descriptive and does not establish statistical significance or future performance.

## Read the current status

Run `.venv/bin/python -B -m src.data.volatility_status` from the project root or use `GET /forecast-status` on the local API. Both read the same snapshot, `reports/volatility_forward/validation.json`. Each successful recorder run replaces it atomically. For an existing forecast log, `.venv/bin/python -B -m src.data.volatility_forward --directory reports/volatility_forward --offline` creates the snapshot from cached prices.

| Collector state | Interpretation |
| --- | --- |
| `CURRENT` | The current hourly opening price and forecasts for the next start are recorded. |
| `AWAITING_UPDATE` | The previous hour is available. The five-past-the-hour job has until minute 15 to finish. |
| `STALE` | A required update is overdue. Inspect `reports/volatility-collector.log` and the installed job. |

The CLI exits with code 1 for stale data and code 2 for missing or invalid data. The API returns the last readable snapshot with its current freshness state, or HTTP 503 when the snapshot is unavailable or invalid.

The fields `completed` and `pending` count all issued forecasts at each horizon. The fields `review` and `non_overlapping` within each horizon cover only the initial review. A null comparison means no qualifying outcome has matured. `next_outcome` gives the earliest pending ending open in UTC. The next successful update at or after that time can score it. `missed_starts` counts gaps between recorded starts. `trailing_missing_starts` counts elapsed starts after the latest forecast absent from the snapshot. The review count stops at its last scheduled start. Add the two counts within the same section for total missing starts. If the snapshot is stale, verify the issued files before concluding that collection failed.

The recorder compares previously saved forecast values and issue times with the issued files before publishing a new report. If they disagree, it stops and leaves the previous snapshot in place. Inspect the log and restore the original records before retrying. The status reader does not access the paper database, fit a model or place orders.
