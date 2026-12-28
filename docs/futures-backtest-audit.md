# Futures backtest audit · 28 December 2026

**Decision — keep automated entries disconnected.** Trading costs erase the modest gross gains in this sample. The drawdown bug affected reported risk but left every simulated trade and return unchanged. The backtests also use different sizing and exit rules from the paper account.

## Results across the five test periods

Each strategy has 12 configurations (two directions × six ATR stop/target pairs). Each configuration is evaluated in five chronological periods. The table counts configurations whose compounded return across all five periods was positive. A configuration can lose overall despite profitable periods. These simulations reuse the same candles and many of the same signals.

| Round-trip assumptions | Trend | Pullback | Breakout | Total positive |
| --- | ---: | ---: | ---: | ---: |
| No costs | 6 | 4 | 8 | 18/36 |
| Hypothetical 0.10% total cost | 1 | 0 | 0 | 1/36 |
| Configured fees alone, 0.20% | 0 | 0 | 0 | 0/36 |
| Configured fees and slippage, 0.30% | 0 | 0 | 0 | 0/36 |
| 0.30% with favorable ordering of ambiguous exits | 0 | 0 | 0 | 0/36 |
| Paper fill arithmetic on the historical exits | 0 | 0 | 0 | 0/36 |
| Same fills with estimated funding | 0 | 0 | 0 | 0/36 |

At the hypothetical 0.10% cost, only the short trend rule with a 2 ATR stop and 4 ATR target finished positive (+2.17%). That configuration was selected after viewing these results and had fewer than three profitable periods. It needs fresh data for independent validation.

| Strategy | Simulated trades | Mean gross per trade | Mean net at 0.30% | Positive period results at 0.30% | Both levels touched |
| --- | ---: | ---: | ---: | ---: | ---: |
| Trend | 5,803 | +0.0087% | −0.2913% | 1/60 | 27 |
| Pullback | 972 | −0.0999% | −0.3999% | 11/60 | 8 |
| Breakout | 3,657 | +0.0250% | −0.2750% | 1/60 | 13 |

Means weight each simulated trade equally across parameter choices. Combining these overlapping simulations into one portfolio would double-count exposure. Pullback had the most positive period results after costs but a negative average trade even before costs.

## Checks and fixes

- **Drawdown.** Trend and pullback started the running peak at the first post-trade equity value. Both now include the starting balance. This corrected 16 trend and 17 pullback results. The largest correction was pullback, period 5, short, 2 ATR stop and 4 ATR target, from −7.1493% to −8.5602%. Breakout already included starting capital. These figures measure drawdown at trade closes within each period, excluding intratrade declines.
- **Price integrity.** Trend and pullback now reject inconsistent OHLC ranges and missing hours in the merged input. Previously the 24-hour continuity check began at entry, allowing a gap between signal and entry. The saved dataset passed the new checks.
- **Look-ahead.** No future-price input was found in the three signal paths. Rebuilding from 12,550, 17,500 and 22,500 raw candles with funding cut off at each endpoint reproduced all retained rows of the corresponding full-history prefixes. The feature file contains future return labels, but the backtest loaders exclude them. Requiring complete labels removes the last 24 hours from the regime file. The folds reserve another 24 bars for each potential trade. The first half provides history and no model is fitted.
- **Execution.** An independent replay reused each strategy's signals and checked all 10,432 records against hourly candles. It matched the next open, signal-bar ATR, first crossing, gap fills, exit reason, gross and net returns. No trade crossed a fold or overlapped the previous trade within a configuration. The 24th bar's close is the time exit. Exit timestamps identify the bar start, so exact intrabar times remain unknown. For 48 ambiguous bars, the simulator assumed stop first. Reversing that ordering did not make any configuration profitable overall.
- **Reproducibility.** All three scripts were rerun on temporary copies, starting from the raw CSVs. All trade rows and all 180 summaries apart from the corrected drawdowns matched the saved outputs exactly. The original CSVs were preserved. The dated audit CSV includes both `saved_drawdown_pct` and `drawdown_pct`.

## Gaps between the backtests and paper execution

1. **Sizing and daily risk.** Compounding the full underlying return assumes exposure equal to the current balance. At that size 10,400 of 10,432 simulated entries (99.7%) would exceed the paper engine's 0.5% estimated stop-loss budget including costs. This is a sizing diagnostic. Smaller quantities could fit the budget. The backtests omit the 1.5% daily loss guard, the one-position constraint across directions, UTC rollover restrictions, and liquidation.
2. **Fills and exits.** The configured 0.10% fee and 0.05% adverse slippage per side are experimental. The audit checked long and short fill arithmetic against actual temporary SQLite settlements. The paper comparison uses the same historical exit prices, charges each fee on its slipped fill, and omits quantity-dependent rounding. The monitor checks sampled mark prices and implements stop exits only. It cannot reproduce hourly trade-price candles, take-profit exits or time exits as implemented today.
3. **Funding.** The three backtests and SQLite settlement path omit funding cash flows. For sensitivity only, the audit uses the 3,117 recorded eight-hour events. It aligns publication offsets of up to 26 milliseconds to the hour, uses that candle's open as a proxy for the missing settlement mark, and applies each rate once. The assumed event order excludes entry-hour funding and includes exit-hour funding for positions carried into that hour. A positive rate debits longs and credits shorts. The largest absolute change to a single period result versus paper fills was about 0.50 percentage points. Actual settlement prices, event ordering, account fees, spreads and latency remain unverified.
4. **Validation.** Repeated comparisons on these five periods make them research data. Reserve a later untouched period before choosing new parameters. The strategy definitions, fees and paper account controls were left unchanged.

For the **next engineering milestone**, replay one paper account chronologically with stop-based quantities, shared entry and exit rules, daily risk checks and funding events. Reconcile each simulated fill and balance with the SQLite ledger on deterministic fixtures before evaluating new rules.

## Reproduce locally

Run from the repository root in the project environment. The tests use synthetic inputs. The audit reads the existing raw, regime, trade and summary files and writes only when supplied with a new CSV path.

```bash
python -m unittest -v test_futures_backtests
python -m src.data.audit_futures_backtests
python -m src.data.audit_futures_backtests --csv reports/futures_audit_rerun.csv
```

If no saved outputs exist, first [build the futures data and run the trend backtest](../README.md#perpetual-futures), then run `python src/data/backtest_futures_pullback.py` and `python src/data/backtest_futures_breakout.py`. Regenerating outputs replaces the corresponding local CSVs. After regeneration the drawdown discrepancy count should be zero.

The snapshot contained 24,932 hourly candles from 2024-01-01 00:00 through 2026-11-04 19:00 UTC. The merged series had 24,717 rows. Test periods spanned 2025-06-06 21:00 through 2026-11-03 19:00 UTC. The local files are excluded from Git.

| Raw input | SHA-256 |
| --- | --- |
| `btcusdt_perpetual_1h.csv` | `95121eebc64ef6f47a69b3a75549b695c6f5f9c6b818694ac1e1b20ed553bcfa` |
| `btcusdt_funding.csv` | `4f1ce22400ac0337136c9b9ebca1eb035e903e182a41df7eb25fdbbaac64f634` |
