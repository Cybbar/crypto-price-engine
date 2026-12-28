# BTC/USDT account replay · 28 December 2026

**No tested exit policy demonstrated repeatable net gains.** All 18 accounts using stops, targets and time exits finished below their initial 1,000 USDT. Four of the nine stop-only accounts finished above it. Every stop-only account had exactly one profitable trade, a short that the simulator closed because the data ended.

## Results

The replay used the same [hourly input snapshot as the audit](futures-backtest-audit.md#reproduce-locally), from 6 June 2025 at 21:00 through 3 November 2026 at 19:00 UTC in the test period. Each configuration traded both directions on a continuous balance across 12,359 bars. These are alternative simulations on overlapping data. Combining their P&L would count the same opportunities repeatedly.

| Strategy | Exit policy | Positive accounts | Range of final returns | Worst hourly drawdown |
| --- | --- | ---: | ---: | ---: |
| Trend | Bracket | 0/6 | −91.30% to −36.65% | −91.33% |
| Pullback | Bracket | 0/6 | −32.11% to −15.03% | −32.39% |
| Breakout | Bracket | 0/6 | −74.78% to −38.43% | −75.00% |
| Trend | Stop only | 1/3 | −4.00% to +4.95% | −17.98% |
| Pullback | Stop only | 2/3 | −0.53% to +2.35% | −15.43% |
| Breakout | Stop only | 1/3 | −4.71% to +1.88% | −21.51% |

The best final balance came from the trend rule with a 1.5 ATR stop. Cash had fallen to **920.57 USDT** after 15 closed trades. The last short, held for 8,884 hourly bars, added **128.95 USDT** net of costs and funding. The resulting balance was **1,049.51 USDT**. Each figure is rounded separately. There was no strategy signal to realize this final gain.

Across all nine stop-only runs, the last shorts lasted 8,777 to 9,340 bars. This makes the result especially sensitive to the chosen end date. Evaluate an explicit exit rule on fresh data before using these results to select a strategy.

## Replay rules

- **Signals and timing.** Compute indicators using history, then start flat at the midpoint. A completed test candle can trigger an entry at the next open using the signal candle's ATR. The two directions compete for one position. An occupied account skips the pending entry even if the position closes in that hour. The exit candle can supply the next signal.
- **Sizing.** Divide 0.5% of current flat cash by the per-BTC loss at the simulated stop including adverse fills and both fees. Cap exposure at 3× cash, round down to a BTC quantity step, and check the rounded costs against both limits. The default 0.00000001 BTC step is simulation precision. Exchange minimums and lot filters need separate calibration.
- **Costs.** The simulation uses the paper engine's 0.05% adverse slippage per side and 0.10% fee per slipped fill. These are experimental parameters. The ledger rounds each fee and realized P&L to eight decimals separately. A gap can exceed the estimated stop loss.
- **Daily risk.** An order is skipped if the estimated loss would reach or breach the 1.5% daily loss floor. Marked equity at the open and close can lock new entries for the rest of the risk day. The backtest assumes successful reconciliation at the first flat bar of a new UTC day. An overnight position preserves the previous risk day until closed. Actual paper rollover remains manual.
- **Funding.** Apply each observed eight-hour payment before orders at the hour boundary. A trade opened in that hour skips the payment. A carried position pays or receives funding even when it exits at that open. Use the hourly open as a proxy for the missing settlement mark. Round each signed cash flow to eight decimals. Reject missing or duplicate events. The existing SQLite monitor does not post funding.
- **Bracket exits.** Use each research strategy's six ATR stop and target pairs. A gap fills at the open, a simultaneous intrabar touch resolves to the stop, and a surviving position exits at the 24th close. Targets and time exits are research rules.
- **Stop-only exits.** Use the three distinct ATR stops without profit targets or time limits. Both policies settle any residual position at the last close with costs and label it `end_of_data`. The field `terminal_trade_net_pnl` includes the entire final trade, including accumulated funding.
- **Drawdown.** Compare cash plus unrealized P&L at each hourly close with the highest previous closing equity or starting cash. Intrahour drawdowns can be larger. The input is hourly traded OHLC. The monitor samples mark prices, so its actual stop observations can differ. This simulation omits liquidation, order-book depth, latency and partial fills.

## Reproduce and inspect

From the repository root with the virtual environment active and futures data prepared, choose a new output directory.

```bash
python -m unittest -v test_account_backtest
python -m src.data.run_account_backtest --output reports/account_replay_run
```

Use `--strategy trend`, `--strategy pullback` or `--strategy breakout` to limit the run. Use `--exit-policy bracket` or `--exit-policy stop_only` to isolate an exit rule. The default runs both policies for all three strategies.

| File | Contents |
| --- | --- |
| `summary.csv` | One row per account with returns, drawdown, realized P&L, fees, signed funding, skipped entries and terminal exits |
| `trades.csv` | Trade IDs, signal and fill bars, raw and slipped prices, sizes, estimated loss, cash movements and exit reasons |
| `equity.csv.gz` | One row per account per hour with active trade ID, entry decision, funding, closing cash and equity, risk state and drawdown |

All monetary amounts are simulated USDT. A timestamp identifies the start of its candle. Use account and trade ID together to join the files. For a flat account, final cash equals initial cash plus realized P&L and signed funding, less opening and closing fees.

The 27 accounts produced 10,257 trades. An independent check against raw candles and funding reconciled every cash balance, the 333,693 hourly equity records and each maximum drawdown. Temporary SQLite fixtures matched both long and short stop fills, fee entries, and settlement balances. The replay leaves the paper account and previous backtests untouched.
