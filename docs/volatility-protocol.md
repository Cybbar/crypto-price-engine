# BTCUSDT absolute-move forecast · design fixed before evaluation

The [signal study](signal-study.md) motivates a forecast of the **mean absolute price move**. It has no direction, leverage, trading rule or authority over the paper account.

## Information available

- Forecasts start at UTC hour T. Use opening prices through T − 1 hour so that both forecasts can be recorded before T. Ignore the high, low, close and volume of the current hour.
- Predict 10,000 × |open(T + h) / open(T) − 1| for h equal to 1, 4, 12 and 24 hours. One hour is the primary horizon. The other three assess how long any improvement persists.
- The benchmark averages the last 168 observed absolute h-hour moves, ending hourly through T − 1. These windows can overlap.
- Fit a separate nonnegative least-squares regression at each horizon. Use a constant and the trailing means of absolute **one-hour** moves over 1, 6, 24, 168 and 720 hours, all in basis points. Use no other signals and no hyperparameter search.
- Refit at each UTC month boundary on expanding history from January 2020. Include only complete features and targets whose ending open is strictly earlier than the month being forecast. Keep coefficients fixed through that month.

## Evaluation

Replay hourly origins from January 2022 onward, using 2020–21 for initial fitting. End the historical replay at the last available opening price on December 27, 2026. The model fits exclude future observations, but the research has already examined these periods. Any subsequent backfilled hours are a separate retrospective check.

Compare errors on identical timestamps. The primary measure is root mean squared error (RMSE), which penalizes large misses. Report mean absolute error (MAE), mean forecast minus mean outcome, and calibration in the highest tenth of forecasts. This last group is a retrospective diagnostic.

Measure relative RMSE reduction as 100 × (1 − model RMSE / benchmark RMSE). Resample whole UTC start months in pairs with replacement 10,000 times using seed 20261228. Use percentile intervals with a two-sided 5% error budget divided across four horizons. This approximate calculation preserves overlap within months and assumes independence between months.

For a historical improvement, require at least 24 months, a positive lower interval bound, lower overall MAE and lower RMSE in a majority of the calendar years. Report all four horizons regardless of outcome. These checks do not establish future performance.

## Prospective check

Save both forecasts before the starting open. Score saved values only when the ending open is available. Exclude missed starts from prospective scores and separate them from any historical replay. Publish counts with scores, including pending forecasts. A single forecast or a short sample cannot validate the model. Keep all outputs separate from the monitor and paper account.
