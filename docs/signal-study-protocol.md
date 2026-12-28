# BTCUSDT predictive signal study · fixed design

Record the design before scoring. This is exploratory research on previously inspected market periods. No strategy search, account execution, or authorization of entries.

## Timing and coverage

- Use BTCUSDT hourly perpetual candles from January 2020 through December 27, 2026 UTC. Compare 2020–23 with 2024–26 as a stability check. Neither period is a fresh holdout.
- Observe features by the hourly close. Measure the simple return from the next open to the open 1, 4, 12 or 24 hours later. Drop outcomes that cross the split or the data cutoff.
- Sample open interest and liquidations only on the first UTC day of each month, September 2020 – December 2026. Use exact within-day 5-minute observations at minute 55 for open interest. Count liquidation snapshots by receipt hour. Omit unavailable samples without filling gaps or substituting inferred events.

## Fixed contrasts

Each directional contrast compares a bullish observation with a bearish one. Each magnitude contrast compares the absolute future return in two groups. Ignore observations between the thresholds.

| Feature | Directional groups, bullish then bearish | Magnitude groups, first then second |
| --- | --- | --- |
| Funding | Settled rate at least two prior standard deviations below or above its trailing 90-event mean, event hours only | Absolute z-score ≥2 versus ≤1 |
| Price and volume | Close below the prior 24-hour low or above the high, with volume below its prior 24-hour mean | Lower-volume breakouts versus other breakouts |
| Volatility | None | Trailing 24-hour standard deviation of log returns divided by its previous 168-hour median, ≥1.5 versus ≤0.7 |
| Open interest | Four-hour increase ≥1% versus decrease ≥1% in BTC open interest | Absolute change ≥1% versus ≤0.25% |
| Liquidations | Net forced sells versus buys of at least 250,000 USDT in the hour | Total observed liquidation value ≥500,000 versus ≤100,000 USDT, using only hours with BTC events |

## Evaluation

Express effects in basis points. Directional effect equals half the difference of average future returns, corresponding to equal weight on the two sides. Compare the effect with the project's 30 bp round-trip trading cost, then include realized funding on the holding interval. Magnitude effect equals the difference of mean absolute returns and has no directional interpretation.

Estimate standard errors clustered by signal month, use two-sided t approximations, and apply Holm correction over all 36 contrasts, treating untestable ones as nonsignificant. Require at least 30 observations and 24 distinct months per group overall, at least 10 observations per group in each era, an adjusted p-value below 0.05 and the same effect sign in both eras. Require positive directional net effects in both eras for a directional research lead. Overlapping outcomes are observations, not a sequence of executable trades. This screen cannot validate a trading strategy.
