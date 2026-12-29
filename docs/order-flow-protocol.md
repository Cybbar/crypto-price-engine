# BTCUSDT taker volume and direction · fixed historical test

Can buyer- and seller-initiated volume improve directional forecasts enough to clear the paper engine's costs? The [earlier study](signal-study.md) used total volume. This comparison adds the taker-buy field from the [Binance USD-M candle archives](https://github.com/binance/binance-public-data). The periods have been examined before. No fresh validation records, positions or account balances enter the experiment.

## Forecasts

- Use 2020–21 for initial training. Score January 2022 through the last available open on December 27, 2026 UTC. Compare 1, 4, 12 and 24 hours using hourly starts. No parameter search.
- For a start at T, allow prices through the opening of T − 1 hour. Volume and settled funding use bars opened at T − 2 hours or earlier. This leaves an hour to produce a forecast before T.
- The control features are 1-, 4- and 24-hour simple returns, the mean absolute hourly return over 24 hours, relative BTC volume and the latest settled funding rate. Relative volume is `log((1 + latest completed hourly volume) / (1 + prior 24-hour mean volume))`. For the second model add signed volume imbalance as twice the taker-buy share minus one over 1, 4 and 24 completed hours. Divide summed quantities within each window. A window with no trades has zero imbalance.
- Predict the signed simple return of a long position in basis points, including realized funding and before execution costs. Payments after entry through the exit open use the hourly open as a price proxy. Refit both linear ridge regressions monthly on expanding history. Use only labels ending strictly before the month starts. Standardize with training means and population standard deviations, clip at ±5, and penalize squared slopes by 0.1 times training count in the sum-of-squares objective. Leave the intercept unpenalized.

## Scoring

Compare RMSE against the control and a constant zero forecast. Also run one fixed cost diagnostic per model and horizon. Record the earliest forecast whose absolute value strictly exceeds 30 bp, take its sign, and skip starts until its ending open. At that open a new observation is allowed. Apply adverse 5 bp slippage per fill, 10 bp fees on both slipped amounts and signed funding. Report average net basis points on entry notional. Each observation has unit exposure, without compounding, stops, sizing or daily risk limits.

Resample UTC start months in pairs with replacement 10,000 times using seed 20261228. Report percentile intervals for relative RMSE reduction over the control and the added model's mean net effect, dividing the two-sided 5% error budget among eight comparisons. Resampling months retains dependence within months but misses some dependence between months.

For a research lead require both lower bounds above zero, lower RMSE than zero overall, at least 100 non-overlapping observations in 24 or more months, and positive net effects in a majority of evaluation years. A lead would still require independent validation. No entry authorization or integration with live collection is part of this study.
