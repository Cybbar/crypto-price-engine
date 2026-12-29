# Adaptive entry sizing · December 28, 2026

**Keep the sizing policies offline.** Every one of the 90 simulated accounts lost money. Reducing position sizes limited losses on these strategies. The additional benefit from using a forecast in place of a rolling average was small and depended on the measure.

## Results

The [fixed comparison](adaptive-risk-protocol.md) used the [account replay](account-replay.md) from June 6, 2025 at 21:00 through November 3, 2026 at 19:00 UTC. For each policy, the table gives medians over 18 configurations on the same 12,359 hours. Drawdowns are shown as positive loss magnitudes. The last column divides each account's total net P&L by the sum of its estimated entry stop losses.

| Entry sizing | Final return | Max drawdown | Worst UTC day | Mean of worst 5% of days | Net P&L per USDT of estimated risk |
| --- | ---: | ---: | ---: | ---: | ---: |
| Original | −39.15% | 40.62% | −1.55% | −1.11% | −0.248 |
| Fixed half size | −21.88% | 22.83% | −0.80% | −0.56% | −0.244 |
| Drawdown only | −16.89% | 17.99% | −1.08% | −0.55% | −0.228 |
| Drawdown and rolling average | −15.72% | 16.84% | −1.07% | −0.51% | −0.230 |
| Drawdown and forecast | −15.42% | 16.72% | −1.07% | −0.51% | −0.235 |

### How much did forecasting add?

Compare the model and rolling average within the same strategy, stop and target. The model reduced maximum drawdown in 16 of 18 pairs. The median paired reduction was **0.19 percentage points**. This differs from subtracting the two column medians because the accounts can change rank. Both exceptions were pullbacks with a 2 ATR stop.

The model also used less cumulative estimated risk in 16 pairs. It improved P&L per unit of that risk in only six. The worst adaptive drawdown still reached 47.72%. Fixed half sizing produced a smaller worst daily loss than the model in 14 pairs. The best choice depends on which loss measure matters.

The model reached the 100 bp entry cutoff in eight hours, leading to ten blocked entry decisions across the 18 simulations. The rolling average never reached the cutoff. Accounts share prices and signals, so those ten decisions can refer to the same market event. The sample offers little evidence about blocking extreme events.

### Limits and verification

- The full-size replay reproduced the 18 original account summaries on all shared fields and all 10,027 original trades. The 51,279 simulated entries across the five policies respected their scaled stop and notional budgets and the unscaled daily floor at entry.
- A smaller position can leave enough daily budget for a later entry. A blocked signal can also change which subsequent signals find the account flat. Comparisons therefore pair whole configurations, not individual trades.
- The stop estimate excludes future gaps and funding. Marking drawdown at hourly closes can miss intrahour losses. Drawdown thresholds only reduce subsequent sizing. They provide no bound on total loss.
- The same market history was used in earlier research. A useful follow-up would compare the policies at similar risk budgets on new data with the rules held fixed. The separate [prospective validation](forward-validation.md) measures move forecast accuracy only.

## Reproduce

Prepare the [futures regime data](../README.md#perpetual-futures) and the [historical forecast inputs](volatility-forecast.md). With the virtual environment active, choose a new directory.

```bash
python -m unittest -v test_adaptive_risk
python -m src.data.adaptive_risk --output reports/adaptive_risk_replay
```

The runner writes `summary.csv`, `trades.csv`, `equity.csv.gz` and one estimates CSV per strategy. In the equity file, `entry_scale` is blank when sizing was never reached. Zero means the policy blocked the entry. Match the equity bar to the estimate's UTC start and the trade's entry bar to inspect an individual decision. Drawdowns in the CSV are signed. The script uses local historical files and never opens the paper database or updates the live forecast log.
