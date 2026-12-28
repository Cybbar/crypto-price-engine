# BTCUSDT pullback experiment 01 · 28 December 2026

**Decision — reject the candidate for automation.** It reduced losses and drawdown versus the original pullback rule in all three outside periods. It lost money in every period and produced only six trades in the forward sample. No account required a forced end-of-data exit.

The [protocol](strategy-protocol.md) was fixed before scoring. Each of the 16 simulations started flat with 1,000 simulated USDT. Every run used the [account replay](account-replay.md) with one open position, adverse slippage, fees, daily limits and estimated funding. None sent orders or touched the SQLite account.

## What changed

- **Baseline** takes the original hourly trend pullback with a 2 ATR stop, 3 ATR target and 24-hour limit.
- **Entry only** also requires normal volatility and agreement with the last completed four-hour EMA trend. It waits 24 full hours after an exit before re-entry.
- **Exit only** replaces the target with a 2 ATR trailing stop and a 72-hour limit. The trail tightens only after a completed hourly close. A change cannot affect the same candle.
- **Candidate** combines the entry and exit changes. Only this variant was eligible to advance.

## Net returns

| Sample | Baseline | Entry only | Exit only | Candidate | Candidate trades | Candidate max drawdown |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Development | −15.03% | −6.57% | −8.97% | −0.25% | 76 | −11.07% |
| 2022 retrospective | −11.91% | −6.54% | −9.83% | −5.95% | 50 | −6.87% |
| 2023 retrospective | −9.76% | −5.83% | −5.55% | −1.09% | 45 | −6.19% |
| Nov 5 – Dec 27, 2026 forward | −1.64% | −0.57% | −1.75% | −1.00% | 6 | −1.33% |

Development covers June 6, 2025 at 21:00 through November 3, 2026 at 19:00 UTC. The 2022 and 2023 calendar years were separate earlier samples. The 53-day forward window follows the prior local history. It is a historical holdout, with no prospective trading results.

The entry restrictions roughly halved turnover. The trailing exit helped the candidate relative to entry changes alone in both earlier years, but hurt in the short forward window. No variant produced a positive return. The forward sample fell below the minimum of ten naturally completed trades. All four periods have now been inspected and should be treated as research data for future tuning.

## Where the candidate lost money

These are simulated USDT amounts at the quantities actually traded. The raw price column removes fees, slippage and funding from those same fills without resizing later positions. The net column uses unrounded totals.

| Sample | Raw price P&L | After slippage | Fees paid | Signed funding | Net P&L |
| --- | ---: | ---: | ---: | ---: | ---: |
| Development | +79.32 | +52.04 | 54.56 | −0.001 | −2.52 |
| 2022 | −20.97 | −33.76 | 25.57 | −0.21 | −59.54 |
| 2023 | +42.06 | +24.62 | 34.89 | −0.67 | −10.94 |
| Forward | −5.18 | −6.82 | 3.26 | +0.10 | −9.97 |

Trading costs consumed the gains in development and 2023. The candidate already lost money before costs in 2022 and the forward window. Lower fees alone would not resolve those losses.

## Inputs and reproduction

The downloader uses [Binance public futures archives](https://github.com/binance/binance-public-data) for December 2021 through December 2023 and public BTCUSDT [hourly klines](https://developers.binance.com/docs/derivatives/usds-margined-futures/market-data/rest-api/Kline-Candlestick-Data) and [funding history](https://developers.binance.com/docs/derivatives/usds-margined-futures/market-data/rest-api/Get-Funding-Rate-History) for the forward window. It stores separate files under `data/futures/strategy_01/`. The original January 2024 through November 4, 2026 hourly history supplies warm-up and development data. Funding uses the hourly open as a settlement price proxy throughout.

From the repository root with the original raw inputs available, use the following commands. Only the first uses the network for missing files. It needs curl. Choose a new output directory on each run.

```bash
python -m src.data.fetch_strategy_holdout
python -m unittest -v test_strategy_experiment test_account_backtest
python -m src.data.strategy_experiment --output reports/strategy_01_rerun
```

The original local run is under `reports/strategy_01/`. It includes `summary.csv`, `trades.csv` and an input fingerprint list in `inputs.sha256`. The script writes the two CSVs. A repeat run reproduced both byte for byte. All 151 baseline development trades matched the prior pullback account. A separate check of 1,090 trades reconciled higher-timeframe alignment, signal eligibility, cooldown, exits, funding and balances. The tests include synthetic gap fills, long and short trailing stops and future-data isolation.
