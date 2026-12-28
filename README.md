# BTC/USDT perpetual futures research and paper trading

Crypto Price Engine combines historical BTC/USDT research, a SQLite paper account, and a read-only FastAPI dashboard backend. The monitor uses public Binance USDⓈ-M futures mark prices to check equity and simulate stop-loss exits. **It never submits exchange orders.**

The research scripts run separately from the monitor. No strategy or model automatically opens positions. Initial experiments have yet to establish a reliable trading edge after estimated costs. This is an experimental project for supervised use.

## Setup

Run commands from the repository root. The tested environment is Linux with Python 3.11. The monitor and API use Unix file locking through `fcntl`.

```bash
python3.11 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m pip check
```

In each additional terminal, activate the same environment with `source .venv/bin/activate`.

## Run the offline checks

These commands use temporary accounts and simulated prices. They require no Binance connection, saved market data, or existing paper account.

```bash
python -m unittest -v test_monitor_locking test_monitor_status test_futures_backtests test_account_backtest test_strategy_experiment test_mean_reversion test_signal_study test_volatility_forecast
python test_overnight_health.py
python -m src.paper.monitor_liveness
python -m src.paper.persistent_market_monitor
```

The last command runs a self-test when `--db` is omitted. The overnight test carries a simulated position across a UTC day boundary, verifies that new entries remain blocked, and checks settlement and lock release.

## Paper account and monitor

### Initialize a new account once

Skip this step if `data/paper/paper_account.sqlite3` already exists. The initializer refuses to overwrite a database. The startup and rollover checks assume an initial balance of 1,000 simulated USDT.

```bash
python - <<'PY'
from pathlib import Path
from src.paper.paper_database import initialize_paper_database
from src.paper.sqlite_daily_risk import initialize_daily_risk_day

db = Path("data/paper/paper_account.sqlite3")
initialize_paper_database(db, "1000")
initialize_daily_risk_day(db)
PY
```

### Inspect the account and start monitoring

Check the ledger, position count, and saved UTC risk day without changing the account.

```bash
python -m src.paper.paper_startup --db data/paper/paper_account.sqlite3
```

The following command needs public Binance market data and **updates the paper account**. It runs in the foreground, waiting five seconds between checks. Use Ctrl+C to stop. For a short run, replace `--cycles 0` with `--cycles 3`.

```bash
python -m src.paper.persistent_market_monitor --db data/paper/paper_account.sqlite3 --cycles 0 --interval 5
```

- Only one monitor can hold the account lock. A second start leaves the active monitor’s heartbeat intact.
- The account supports one open position. The paper entry function checks exposure, estimated stop risk, daily loss limits, the monitor lock, and a recent equity heartbeat.
- A stop triggers at an observed mark price. Settlement applies simulated slippage and fees. Price moves between checks can change the simulated fill.
- Monitoring stops when the process exits. If a position remains open, the runner attempts to record a critical incident in `data/paper/paper_account.sqlite3.incidents.jsonl`. A hard crash can prevent logging. Check the lock and heartbeat through `/monitor-status`.

### Handle a UTC day change

An open position from a previous risk day enters exit-only monitoring. The monitor checks its stop and records a separate heartbeat. It blocks new entries and preserves the saved day after settlement.

When startup reports `ROLLOVER_REQUIRED`, review the ledger and confirm the account is flat. With the monitor stopped, explicitly roll the account forward, then repeat the startup check. This command updates the daily risk state and rejects an open position, a ledger mismatch, or a same-day reset.

```bash
python - <<'PY'
from src.paper.sqlite_daily_rollover import rollover_reconciled_day

print(rollover_reconciled_day("data/paper/paper_account.sqlite3"))
PY
```

## Local API

Run the API in a separate terminal. It reads `data/paper/paper_account.sqlite3` and runs independently of the monitor. The API has no authentication. Keep it on localhost.

```bash
python -m uvicorn src.api.app:app --host 127.0.0.1 --port 8000
```

Open [interactive API docs](http://127.0.0.1:8000/docs) or [monitor status](http://127.0.0.1:8000/monitor-status). All routes below use GET. Only `/health` works without a paper database. Other routes return HTTP 503 if the database is missing.

| Route | Reports |
| --- | --- |
| `/health` | API availability and paper mode |
| `/account` | Cash balance, open position count, UTC risk date, and daily lock |
| `/positions` | Open paper positions |
| `/transactions` | Latest 50 ledger entries |
| `/incidents` | Up to 20 sanitized monitor incident summaries |
| `/monitor-status` | Monitor lock, heartbeat ages, risk day, and attention flag |

### Interpret monitor status

| `monitor_state` | Meaning |
| --- | --- |
| `HEARTBEAT_RECENT` | The monitor holds the lock and has a recent current-day equity check. |
| `HEARTBEAT_STALE_OR_MISSING` | The monitor holds the lock but lacks a valid current-day heartbeat. |
| `EXIT_ONLY_VERIFIED` | The monitor holds the lock and a recent exit check matches the overnight position. |
| `EXIT_ONLY_UNVERIFIED` | An open position has a noncurrent or missing risk day and exit monitoring cannot be verified. |
| `OFFLINE` | No monitor holds the account lock. |

Both heartbeat types have a 15-second freshness window. During verified overnight monitoring, `exit_only_heartbeat_recent` is true and `heartbeat_recent` is false. An exit-only check never permits an entry. If `requires_attention` is true, an open position lacks verified monitoring. A flat account can be offline with this flag false.

## Historical research

The fetch scripts download public Binance data and, for the signal study, public liquidation samples from Tardis. Skip downloads when the corresponding files are already available. Running the pipelines again can replace generated files.

### Perpetual futures

Build hourly EMA, ATR, ADX, and volatility features from candles and funding data, classify market regimes, and evaluate trading rules on chronological folds.

```bash
python src/data/fetch_futures_data.py
python src/data/build_futures_features.py
python src/data/detect_futures_regime.py
python src/data/walk_forward_futures_backtest.py
```

Inputs live under `data/futures/raw/`. The backtest writes `futures_walk_forward_trades.csv` and `futures_walk_forward_summary.csv` under `data/futures/processed/`.

See the [futures backtest audit](docs/futures-backtest-audit.md) for the trend, pullback, and breakout comparisons, including cost sensitivity and differences from the paper account. With all three sets of outputs present, run `python -m src.data.audit_futures_backtests` to verify them without changing the CSVs.

### Account-level backtest

After building the futures regimes, run a continuous replay on the second half of the hourly data. It needs the raw candles, funding events and regime CSV. Each configuration has a separate simulated balance. Both directions share a single position slot. The replay never connects to the paper database or the exchange.

```bash
python -m src.data.run_account_backtest
python -m src.data.run_account_backtest --strategy trend --exit-policy bracket --output reports/trend_replay
```

Omit `--output` for a console summary. Supply a new directory to save `summary.csv`, `trades.csv`, and hourly `equity.csv.gz`. Existing directories are rejected. Use `--help` to inspect starting cash, BTC quantity step, strategy, and exit options.

Read the [account replay report](docs/account-replay.md) for sizing, UTC rollover, funding assumptions, and the effect of closing positions at the end of the data.

### Pullback experiment

The [fixed protocol](docs/strategy-protocol.md) compares the original pullback with volatility and four-hour trend filters, a re-entry cooldown, and a trailing stop. The [results and reproduction instructions](docs/strategy-01.md) cover two earlier calendar years and a separate forward window. The candidate failed its profitability screen and remains offline.

### Mean-reversion experiment

The [second protocol](docs/strategy-02-protocol.md) tests hourly RSI and Bollinger Band extremes with filters for trend strength, adverse funding, and execution costs. The [results and reproduction instructions](docs/strategy-02.md) compare all five rules. The candidate lost money in both new historical windows and remains offline.

### Predictive signal study

The [fixed study design](docs/signal-study-protocol.md) separates price direction from the size of the next move over 1, 4, 12 and 24 hours. All 16 directional comparisons had negative average effects after costs and funding. Volatility was associated with larger moves at all four horizons. See the [full results and reproduction instructions](docs/signal-study.md) for the seven move-size findings and the limits of the monthly samples.

### Futures volatility forecasts

The [absolute-move forecast](docs/volatility-forecast.md) uses hourly BTCUSDT perpetual opening prices. It estimates move size at four horizons and compares each estimate with a rolling average. Run the historical replay in a new directory. The second command updates a separate log of forecasts issued before their start times.

```bash
python -m src.data.volatility_forecast --output reports/volatility_forecast_rerun
python -m src.data.volatility_forward --directory reports/volatility_forward
```

The recorder runs once and uses public Binance data. Add `--offline` to rescore existing forecasts from cached prices. The [hourly collection guide](docs/volatility-forecast.md#hourly-collection) covers the user cron job, logs and missed hours. Check the scheduler entry with `.venv/bin/python -B -m src.data.volatility_schedule status`. Neither the recorder nor the scheduler changes the paper account or authorizes entries.

### Spot return prediction

This separate experiment trains a scikit-learn Random Forest on BTC/USDT spot features and compares one-hour return predictions with simple baselines on held-out data.

```bash
python src/fetch_data.py
python src/build_features.py
python src/evaluate.py
```

The evaluator reads `data/processed/btc_features.csv`. It prints prediction metrics and feature importance. It does not estimate trading profitability.

## Local files

Git ignores `data/`, `reports/`, and `.venv/`. Keep credentials, account databases, and raw incident logs out of version control. The documented workflows require no exchange API keys.

Author [Cybbar](https://github.com/Cybbar)
