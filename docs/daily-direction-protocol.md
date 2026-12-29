# Daily BTCUSDT direction test · December 29, 2026

This offline test asks whether recent signed price moves help predict the probability
that the next day's open is higher. The prior [order flow study](order-flow-study.md)
tested signed return size. The [volatility forecast](volatility-protocol.md) predicts
absolute size. Keep both existing models and their logs unchanged.

## Design fixed before scoring

- Use the cached hourly history through December 27, 2026 UTC. Take one start per
  day at 01:00 UTC, the same hour as the daily breakout log. Use only prices through
  00:00. Compare the open at the start with the open 24 hours later. Label a rise
  as one and a flat or falling price as zero. Exclude unfinished days.
- Fit logistic regression with an intercept, L2 penalty and C = 1. Use the signed
  log returns over 1, 6, 24 and 168 hours ending at 00:00. Standardize using
  training data alone. No tuning, feature selection or alternative entry hours.
- Refit monthly on expanding history from 2020. Training outcomes must end
  strictly before the month's first midnight. Evaluate January 2022 onward.
  Compare with the training fraction of up days and a constant 50% probability.
- Primary measure is mean squared probability error (Brier score, lower is better).
  Report the prior score minus the model score and its approximate 95% interval
  from 10,000 paired draws of whole months with replacement, seed 20261229.
  Also report year-by-year scores and accuracy at a strict 50% cutoff.
- For a separate cost diagnostic, take one unit long above 50%, short otherwise.
  Close and reopen each day, even on the same side. Use the order flow study's
  funding, slippage and fee calculation. Report mean basis points per day before
  and after execution costs. No leverage, compounding or account writes.
- Require lower overall error than both references, a positive lower interval
  bound against the prior, improvement over the prior in at least three of five
  years and positive mean net results before considering further evaluation.
  Previous studies examined these dates. Adjacent months may be correlated.
  Even a pass would require new data.
