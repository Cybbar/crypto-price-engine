# Adaptive entry risk experiment · December 28, 2026

This offline study asks whether a one-hour move forecast improves entry sizing beyond simpler reductions in risk. The [account replay](account-replay.md) has already shown losses in all 18 bracket configurations. Use all of them as stress cases. These overlapping histories cannot establish profitability or provide independent trials.

## Fixed design

Repeat the original midpoint replay for trend, pullback and breakout, each with all six bracket settings. Start each account with 1,000 simulated USDT. Keep signals, exits, costs, funding, daily locks and quantity rounding unchanged. Compare five policies on each configuration.

| Policy | Fraction of the usual sizing balance |
| --- | --- |
| original | 1 |
| half | 0.5 |
| drawdown | D |
| rolling | D × V using the trailing 168 completed one-hour absolute moves |
| adaptive | D × V using the one-hour model forecast |

Use the mean for the rolling estimate. Both estimates use the [existing walk-forward procedure](volatility-protocol.md) with information through the hour before entry. Require a finite nonnegative estimate for every entry hour and exact alignment to the replay prices. Never use a realized future move in sizing.

- D is 1 below 5% drawdown, 0.5 from 5% and 0.25 from 10%. At a flat entry decision, compare cash with the highest prior hourly closing equity including starting cash. Reevaluate at each eligible entry. Smaller sizes still allow recovery.
- V is 1 through 25 basis points of predicted absolute movement, then 25 divided by the estimate in basis points. At or above 100 bp, block the entry. The extreme threshold applies to the predicted open-to-open move. It cannot detect every intrahour shock.
- Apply the product to both the 0.5% estimated stop loss budget and the 3× maximum entry notional. No increase above the original limits is allowed. Use actual cash for the ledger and daily floor. No open position is resized or forcibly closed by these rules.

The thresholds are round research assumptions chosen before running this comparison. No tuning on the results. This experiment uses historical forecasts only and leaves the prospective log and paper account alone.

## Evaluation

Compare maximum hourly closing drawdown first. Report final return, worst UTC day, mean of the worst 5% of daily returns (round the day count up), trade count, blocked entries, and net P&L per unit of summed estimated stop loss. Daily returns include partial first and last days using starting cash and each day's last marked equity. Compare within each bracket configuration. Give particular weight to the rolling comparison for evidence that forecast timing helps. Lower drawdowns alone could come from reducing exposure to losing trades. No outcome authorizes deployment.
