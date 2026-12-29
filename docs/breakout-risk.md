# Daily breakout account replay · December 28, 2026

**The adaptive account gained 5.71% over the full simulation.** Its largest drawdown at hourly closes was 2.37%. The rolling-average account gained 6.92% with a 2.25% drawdown on the same history. The model provided no consistent advantage over that simpler sizing rule. Keep the strategy offline. The [original study](daily-breakout.md) still has only 85 confirmed signals and its uncertainty interval includes losses.

## What was tested

The [replay design](breakout-risk-protocol.md) preserves the original seven-day windows. Each account starts with 1,000 simulated USDT and can hold one position. A stop sits two completed daily ATRs from entry. Surviving positions exit at the open 168 hours after entry. On coincident exits and entries the simulator applies funding to the old position, settles it, reconciles the UTC day when flat and then sizes the new position.

The [five sizing rules](adaptive-risk-protocol.md) use the same 0.5% maximum estimated stop budget, 3× notional limit and 1.5% daily loss gate. Forecasts of the next one-hour absolute move affect entry size only. The drawdown adjustment starts at 5%, a level none of these accounts reached. The original and drawdown-only paths therefore coincide. All returns below are cumulative after simulated fills, fees and funding. Drawdown is the magnitude of the largest decline from peak hourly closing equity.

## Full simulation · March 1, 2020 through December 27, 2026

The first confirmed start was March 9, 2020. To include it, the replay extended the existing monthly refits back to March 2020. The early fits had much less training history. Each fit used only outcomes that ended before its month.

| Sizing | Final USDT | Return | Max drawdown | Worst UTC day | Trades | Stops | Time exits | Blocked |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Original | 1,058.66 | +5.87% | 3.07% | −0.62% | 85 | 26 | 59 | 0 |
| Half size | 1,029.28 | +2.93% | 1.54% | −0.31% | 85 | 26 | 59 | 0 |
| Drawdown only | 1,058.66 | +5.87% | 3.07% | −0.62% | 85 | 26 | 59 | 0 |
| Rolling average | 1,069.21 | +6.92% | 2.25% | −0.61% | 85 | 26 | 59 | 0 |
| Adaptive model | 1,057.06 | +5.71% | 2.37% | −0.42% | 82 | 26 | 56 | 3 |

Of the 82 adaptive trades, 39 won. Realized P&L after slippage was +71.02 USDT. Fees took 7.01 USDT and funding took 6.95 USDT. The three largest winners contributed 39.43 USDT of the 57.06 USDT net gain. Subtracting them leaves 17.63 USDT at the original quantities. This calculation keeps subsequent trade sizes unchanged.

### How much of the original result survived?

For this comparison only, divide each trade's net result by its raw entry notional, give all 85 opportunities equal weight and count blocked starts as zero. These averages measure the effect of exits and skips separately from account sizing.

- Holding through day seven averaged **+143.31 bp** per confirmed start. Adding the protective stop reduced this to **+72.79 bp**. Of 26 stopped trades, 12 benefited from exiting early and four would have recovered to a profit by the scheduled exit. The worst individual result improved from −22.18% to −15.12% of trade notional.
- The model also blocked three starts at the 100 bp forecast threshold. One would have lost money and two would have made money. Including those skips reduced the average to **+53.64 bp** per confirmed start. The daily loss gate blocked no starts.
- This comparison does not simulate an unprotected account. The hourly candles cannot measure every intrahour equity low. Opening gaps can exceed the estimated stop loss, and the simulation omits liquidation, latency, order-book depth and exchange minimum sizes.

## Fresh starting balance · January 1, 2022 through December 27, 2026

This window uses the usual forecast evaluation dates. It shares 57 signals with the full simulation and provides no independent validation.

| Sizing | Final USDT | Return | Max drawdown | Worst UTC day | Trades | Stops | Time exits | Blocked |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Original | 1,053.79 | +5.38% | 2.90% | −0.61% | 57 | 15 | 42 | 0 |
| Half size | 1,026.77 | +2.68% | 1.46% | −0.31% | 57 | 15 | 42 | 0 |
| Drawdown only | 1,053.79 | +5.38% | 2.90% | −0.61% | 57 | 15 | 42 | 0 |
| Rolling average | 1,053.11 | +5.31% | 2.01% | −0.61% | 57 | 15 | 42 | 0 |
| Adaptive model | 1,043.73 | +4.37% | 1.72% | −0.42% | 56 | 15 | 41 | 1 |

Here the stop alone raised the mean from +111.86 to +113.97 bp per confirmed start. Blocking one short reduced that mean to +96.09 bp. The model reduced drawdown relative to rolling sizing in this window and earned less in both windows.

## Reproduction and checks

Use the [reconciled historical inputs](order-flow-study.md#reproduction) and an unused report directory. The runner uses no exchange connection, prospective log or paper account.

```bash
python -m unittest -v test_breakout_risk
python -m src.data.breakout_risk --output reports/breakout_risk_replay
```

The original local run is under `reports/breakout_risk/`. Inspect `summary.csv` for both windows, `annual.csv` for calendar-year returns and drawdowns, `decisions.csv` for the forecasts and seven-day comparisons, `trades.csv` for fills and `equity.csv.gz` for hourly balances. Each annual drawdown starts from the previous year's ending equity. An expiry and a new entry can share a row, with the old ID in `expired_trade_id` and the new one in `trade_id`.

An independent calculation checked the original opportunity dates and returns, daily ATRs, hourly stop crossings, fill prices, sizing limits, signed funding, fee rounding, cash balances and drawdowns. All 710 account decisions and 706 executed trades reconciled. No account required a forced end-of-data settlement.
