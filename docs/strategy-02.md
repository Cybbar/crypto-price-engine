# BTCUSDT mean reversion · experiment 02

**Reject the rule for automation.** Both new historical checks met the minimum trade count but failed the profitability, relative return and drawdown requirements. The simulated price changes alone produced losses in both checks. Cheaper execution would have reduced those losses without eliminating them on the same trades.

## Independent retrospective checks

Each account started with 1,000 simulated USDT. All 136 candidate trades closed under the strategy rules. No position needed a forced cutoff exit.

| UTC period | Completed trades | Wins | Candidate return | Prior pullback return | Candidate max drawdown | Pullback max drawdown |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Feb–Dec 2020 | 74 | 32 | −10.76% | −3.51% | −10.76% | −6.00% |
| Jan–Nov 2021 | 62 | 22 | −9.45% | −3.82% | −10.03% | −6.21% |

The [protocol](strategy-02-protocol.md) was fixed before scoring. January 2020 provided indicator and funding history. December 2021 was excluded because it had been used in experiment 01. Both checks are earlier historical periods. No new prospective data was available.

## Loss breakdown

Amounts are simulated USDT. Price P&L is the signed raw price change times the quantity actually traded. Removing costs from those trades leaves sizing and entry decisions unchanged. Slippage and fees are shown as positive deductions. Totals use unrounded figures.

| Sample | Price P&L | Slippage | Fees | Signed funding | Net P&L |
| --- | ---: | ---: | ---: | ---: | ---: |
| Feb–Dec 2020 | −48.97 | 19.77 | 39.54 | +0.70 | −107.57 |
| Jan–Nov 2021 | −61.13 | 11.73 | 23.45 | +1.77 | −94.54 |

## What each filter changed

All columns show net account returns. The benchmark is the combined pullback candidate from [experiment 01](strategy-01.md). The other columns add filters in sequence, so each comparison measures the effect of adding a filter to the preceding rules. Account balances and subsequent sizes can change between runs.

| Period | Pullback | RSI and bands | Add ADX filter | Add funding filter | Add cost filter |
| --- | ---: | ---: | ---: | ---: | ---: |
| Feb–Dec 2020 | −3.51% | −35.20% | −11.11% | −11.20% | −10.76% |
| Jan–Nov 2021 | −3.82% | −28.20% | −11.00% | −9.45% | −9.45% |
| 2022, previously used | −5.95% | −29.42% | −6.73% | −4.54% | −2.11% |
| 2023, previously used | −1.09% | −36.81% | −13.04% | −11.21% | −7.92% |
| Development | −0.25% | −48.90% | −17.76% | −17.99% | −14.01% |
| Nov 5 – Dec 27, 2026, previously used | −1.00% | −6.44% | −2.50% | −2.50% | −2.50% |

The ADX filter had the largest effect on turnover, cutting 336 trades to 82 in the first check and 323 to 71 in the second. The funding veto helped in 2021 but slightly hurt in 2020. The cost filter removed three trades in 2020 and changed no trades in 2021. No variant produced a positive net return in any window.

The [account replay assumptions](account-replay.md#replay-rules) apply, including the hourly price proxy for funding, adverse slippage and the stop-first convention. The reversal exits use a 2 ATR stop, a 1.5 ATR target and a 12-hour limit. The data cannot establish the exact intrabar path. Every sample listed here has now been inspected.

## Reproduction

Use the project's original futures CSVs and the [Binance public archives](https://github.com/binance/binance-public-data). From the project root with the virtual environment active, the first two commands fetch missing files only. They require curl. The experiment itself runs offline.

```bash
python -m src.data.fetch_strategy_holdout --experiment 01
python -m src.data.fetch_strategy_holdout --experiment 02
python -m unittest -v test_mean_reversion
python -m src.data.mean_reversion_experiment --output reports/strategy_02_rerun
```

The runner requires a new output directory and writes `summary.csv` and `trades.csv`. The original run in `reports/strategy_02/` also includes `inputs.sha256` with fingerprints of the raw inputs. Run `sha256sum -c reports/strategy_02/inputs.sha256` from the project root to check the local snapshot. Data and reports are excluded from Git.

The rerun reproduced both CSVs byte for byte. Independent calculations checked reversal signals and reconciled the cash changes for 3,492 trades across 30 simulations. The four reused pullback benchmarks matched their original trades exactly.
