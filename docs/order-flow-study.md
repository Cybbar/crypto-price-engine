# BTCUSDT taker volume and direction · 28 December 2026

**No horizon qualified for further trading tests.** Adding the share of BTC volume initiated by buyers slightly reduced forecast error relative to the control model. A constant forecast of zero return had lower error than either model at every horizon.

The [design](order-flow-protocol.md) was recorded before scoring. The comparison used the project's hourly history through December 27, 2026 UTC. It excluded the prospective volatility log. The test periods were already used in other research. Each monthly model was fitted only to outcomes that had ended before that month.

## Forecast accuracy

The models predict the signed return including funding, before execution costs. Each row compares predictions on the same hourly starts. Errors are root mean squared errors in basis points (bp). A positive reduction indicates lower error after adding taker volume.

| Horizon | Starts | Zero | Control | With taker volume | Reduction vs control | Adjusted interval |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 hour | 43,727 | 54.215 | 54.225 | 54.223 | 0.004% | −0.020% to 0.025% |
| 4 hours | 43,724 | 107.604 | 107.639 | 107.616 | 0.022% | −0.066% to 0.109% |
| 12 hours | 43,716 | 185.757 | 185.988 | 185.818 | 0.092% | −0.118% to 0.307% |
| 24 hours | 43,704 | 265.500 | 266.366 | 265.888 | 0.179% | −0.192% to 0.562% |

All four intervals include zero. The apparent improvements are small enough to be consistent with sampling variation. The monthly resampling procedure allows forecasts within the same month to overlap. Adjacent months may still be dependent.

## What happened after costs

For each model, the diagnostic selected forecasts above 30 bp in absolute value and skipped overlapping starts. Net effects include funding, fees and adverse slippage. Counts are independent selections by each model, so the two net columns can use different dates. These are average returns on unit exposure, with 100 bp equal to 1%. They cannot be compounded as account returns.

| Horizon | Control count | Control net (bp) | Flow count | Flow months | Flow net (bp) | Adjusted net interval (bp) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 hour | 0 | — | 0 | 0 | — | — |
| 4 hours | 20 | +67.64 | 38 | 8 | +72.03 | — |
| 12 hours | 242 | −7.50 | 487 | 57 | −14.04 | −41.49 to +19.41 |
| 24 hours | 611 | −26.54 | 1,050 | 60 | −14.93 | −40.30 to +10.25 |

The positive four-hour result depends on a small, concentrated sample. All 38 observations were long. Of these, 35 occurred in 2022, one in 2024 and two in 2026. This falls below the predefined minimum of 100 observations across at least 24 months. Some resampled histories contained no qualifying observations, so the net interval is undefined. The 12- and 24-hour averages were negative despite substantially larger samples.

## Data checks

The [Binance USD-M archives](https://github.com/binance/binance-public-data) contain both total BTC volume and taker-buy BTC volume. The study divides the signed difference between taker buys and sells by total volume. This captures executed trades. Resting orders and cancellations are unobserved.

The archive and the original CSV differed on nine hours across five UTC days. I checked all 120 candles for those dates against a separate request to the public Binance candle API. Eight disputed API candles matched local prices and volume. The remaining API candle matched the archive at November 4, 2026, 19:00 UTC. Its low, close and volume differed from the local CSV. The replay used complete API rows for all nine discrepancies and preserved the original inputs. The sources share one exchange, so agreement does not rule out exchange data errors.

All 61,272 opening prices and 7,659 funding rates were unchanged. Repeating the [36 previous signal comparisons](signal-study.md) with the resolved candles produced identical effect sizes and decisions. The volatility model uses only opening prices.

## Reproduction

Use the original two CSVs in `data/futures/raw/` and the project environment. The first three commands download missing public inputs using curl. Scoring runs offline and refuses to replace an existing directory.

```bash
python -m src.data.fetch_strategy_holdout --experiment 01
python -m src.data.fetch_strategy_holdout --experiment 02
python -m src.data.fetch_order_flow
python -m unittest -v test_order_flow
python -m src.data.order_flow_study --output reports/order_flow_rerun
```

The original report in `reports/order_flow/` contains `summary.csv`, `annual.csv`, `reconciliation.csv` and `forecasts.csv.gz`. The forecast file records the last training outcome, both predictions, the realized target, and the net outcomes selected by each model. Blank net fields mean the rule did not select the start. Verify the original 143 inputs with `sha256sum -c reports/order_flow/inputs.sha256`. Data and generated reports are excluded from Git.

A separate calculation using explicit price windows, summed funding payments and a direct ridge regression solution reproduced the predictions and the cost calculations at all 174,871 starts per model. A second run matched all four generated files byte for byte.
