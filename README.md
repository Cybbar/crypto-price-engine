# BTC/USDT perpetual futures research and paper trading

Crypto Price Engine combines historical BTC/USDT research, a SQLite paper account, and a read-only FastAPI dashboard. The monitor uses public Binance USDⓈ-M futures mark prices to check equity and simulate stop-loss exits. **It never submits exchange orders.**

The research scripts run separately from the monitor. No strategy or model automatically opens positions. Initial experiments have yet to establish a reliable trading edge after estimated costs. This is an experimental project for supervised use.

The [guide bundle](docs/guides/crypto-price-engine-guides.zip) includes the owner, developer, troubleshooting, investor and research guides.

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
python -m unittest -v test_monitor_locking test_mark_price_session test_monitor_status test_futures_backtests test_account_backtest test_strategy_experiment test_mean_reversion test_signal_study test_volatility_forecast test_volatility_status test_order_flow test_four_hour_review test_adaptive_risk test_regime_direction test_daily_direction test_selective_breakout test_selective_exits test_daily_breakout test_multitimeframe test_failure_exit test_breakout_risk test_breakout_forward test_dashboard test_lab test_desktop_alerts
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

## Linux user services

For a private server, follow the [paper deployment and migration guide](docs/paper-deployment.md) before moving the account or scheduling collectors.

The units in `systemd/` assume the project is at `~/crypto-price-engine` with its Python environment in `.venv`. Adjust both paths in the units for a different checkout. Stop any foreground dashboard on port 8000 before switching. These commands install the units for the current user and enable only the dashboard at login.

```bash
mkdir -p ~/.config/systemd/user
install -m 0644 systemd/crypto-price-{dashboard,monitor}.service ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user enable --now crypto-price-dashboard.service
```

Start the paper monitor separately after checking the account as described above. Use one monitor per database. The service runs the same five-second loop as the foreground command.

```bash
systemctl --user start crypto-price-monitor.service
systemctl --user status crypto-price-{dashboard,monitor}.service
curl -fsS http://127.0.0.1:8000/monitor-status
journalctl --user -u crypto-price-monitor.service -n 20
```

Check for `HEARTBEAT_RECENT` on a current risk day. The dashboard retries on failure. The monitor starts manually. Each poll requests a fresh public mark price using a shared connection pool. After a connection failure or timeout, the runner clears the heartbeat and exits with status 75. Only that status triggers a retry after 30 seconds. Each new process repeats startup checks. The service allows seven starts per five minutes. If the limit is reached, check connectivity before starting the monitor again. Stale prices, rate limits, account errors and daily locks do not trigger retries. A flat account at UTC midnight requires the explicit daily rollover above before restarting the monitor. A previous-day open position retains exit-only handling. If the user session ends, monitoring can stop.

Use `systemctl --user stop crypto-price-monitor.service` to stop the monitor. First check for open positions that would lose stop monitoring. To stop the dashboard and disable its login startup, use `systemctl --user disable --now crypto-price-dashboard.service`.

## Desktop notifications

The optional Linux alert service uses `notify-send` and the current graphical session. It reads local paper and breakout records every ten seconds, independently of the browser and API server. It never initiates trades or changes account data. Install it from the project root after setting up the user units above.

```bash
install -m 0644 systemd/crypto-price-alerts.service ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user enable --now crypto-price-alerts.service
.venv/bin/python -B -m src.desktop_alerts --test
```

- Confirmed LONG or SHORT paper signals trigger one alert per start while pending and less than 24 hours old. The daily loss lock and a risk day requiring rollover also trigger alerts.
- The first check that finds an unmonitored open position sends a critical alert. For flat accounts the service waits 30 seconds before reporting a monitoring outage. It reports recovery once checks resume.
- The System page shows service freshness and up to 12 recent notifications accepted by the desktop. The test command sends a labeled message outside that history. Desktop settings such as Do Not Disturb may hide accepted messages. If an alert fails, the service retries while the condition persists. State is local to `data/alerts/status.json`.
- To pause alerts, run `systemctl --user stop crypto-price-alerts.service`. To disable them across logins, run `systemctl --user disable --now crypto-price-alerts.service`. These commands leave the dashboard and paper monitor running.

## Local dashboard and API

If you use the dashboard service, open the link below directly. Otherwise run the API in a separate terminal. It reads `data/paper/paper_account.sqlite3` and runs independently of the monitor. The API has no authentication. Keep it on localhost.

```bash
python -m uvicorn src.api.app:app --host 127.0.0.1 --port 8000
```

Open the [dashboard](http://127.0.0.1:8000/) or [interactive API docs](http://127.0.0.1:8000/docs). The dashboard uses the same server and requires no frontend build. Account, forecast and monitor snapshots refresh every 15 seconds while visible. Change the interval, pause updates, or refresh manually in the upper right.

For prices, the browser connects directly to the [Binance Futures public market stream](https://developers.binance.com/en/docs/catalog/core-trading-derivatives-trading-usd-s-m-futures/api/ws-streams/market#kline-candlestick-streams) for BTCUSDT hourly candles. No credentials or account data are sent. **Streaming** indicates a recent validated update. Each update replaces the active candle and its cumulative volume. FastAPI supplies the initial history and resynchronizes closed bars at the hour boundary. During connection loss or ten seconds of silence, the dashboard falls back to HTTP snapshots (**Polling**) while retrying the socket. **Last quote** and **Cached close** indicate older prices. Pausing or hiding the tab closes the stream. The paper monitor runs independently using its own mark prices.

- **Overview** shows BTCUSDT perpetual candles in 1H, 4H and daily intervals. Drag to pan, scroll to zoom, or focus the plot and use arrow keys to inspect bars. Toggle volume, EMA 20/50, RSI 14 and ATR 14 under Indicators. The chart uses up to 721 hourly bars, so longer indicators such as the daily EMA 50 may be unavailable. The latest bar can be partial. ADX and market regime use completed hours only. A timestamped local chart appears while Binance is loading or unavailable. Gaps in cached volume mean no matching raw candles were available.
- **Portfolio** shows the paper ledger, positions and drawdown against peak ledger cash. Open positions require a fresh contract quote for estimated equity. The separate stop monitor uses mark prices. The calculator estimates stop loss with fees, slippage and lot rounding. It cannot create positions.
- **Strategy lab** compares five sizing policies for the confirmed daily breakout. Choose either historical window, set starting cash and the ATR stop multiplier, and run an in-memory replay. Inspect daily equity, drawdown, trade markers, daily and monthly P&L and trade fills, or export trade CSV. The comparison holds up to eight runs while the tab is open. The daily curve uses UTC closes. Maximum drawdown uses hourly closes. Historical results are separate from the paper ledger and prospective validation.
- **Signals** shows the latest ten breakout decisions and prospective forecast accuracy. Forecasts estimate absolute move size. Accuracy compares model and rolling errors for completed outcomes in basis points. A dash indicates unavailable data.
- **System** shows collector coverage, pending outcomes, paper risk state and monitor health. Collector status reflects recorded data and deadlines. The bell lists local alerts for missing data, monitor state and breakout signals. The bell also links to desktop delivery status and recent alerts.

The React and TypeScript source is in `frontend/`, with Tailwind CSS and TradingView Lightweight Charts. FastAPI serves the bundled files in `src/api/static/`. To edit the frontend, use Node.js 22.16 or newer and run the following from the repository root.

```bash
cd frontend
npm ci
npm test
npm run build
```

For hot reload, keep FastAPI running on port 8000 and use `npm run dev` in `frontend/`. Open the URL printed by Vite.

All routes below use GET. The dashboard tolerates unavailable panels. Paper account endpoints require an initialized database and return HTTP 503 when it is missing.

| Route | Reports |
| --- | --- |
| `/` | Local read-only monitoring dashboard |
| `/market-data` | Public Binance hourly candles and closed-bar regime with a local fallback. Add `?cached=true` to read the local chart only |
| `/dashboard-data` | Paper account, prospective breakout and forecast snapshots, and historical sizing results |
| `/simulation` | Historical replay using `reports/breakout_forward/history.csv` and `reports/breakout_risk/decisions.csv` through December 27, 2026. Accepts `window`, `policy`, `atr` (0.5–5) and `cash` (100–1,000,000) |
| `/risk-quote` | Illustrative size and stop cost for `side`, `price`, `stop`, `balance` and `risk` (percent, up to 0.5) |
| `/health` | API availability and paper mode |
| `/forecast-status` | Forecast collection freshness, coverage, pending outcomes and the first 30 days of prospective validation |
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

### Adaptive entry sizing

The [offline sizing study](docs/adaptive-risk.md) compares five risk policies across 18 bracket configurations. Forecast-based sizing reduced drawdowns, but all accounts lost money. Run `python -m src.data.adaptive_risk --output reports/adaptive_risk_replay` with the historical forecast and account replay inputs. Choose a new output directory.

### Pullback experiment

The [fixed protocol](docs/strategy-protocol.md) compares the original pullback with volatility and four-hour trend filters, a re-entry cooldown, and a trailing stop. The [results and reproduction instructions](docs/strategy-01.md) cover two earlier calendar years and a separate forward window. The candidate failed its profitability screen and remains offline.

### Mean-reversion experiment

The [second protocol](docs/strategy-02-protocol.md) tests hourly RSI and Bollinger Band extremes with filters for trend strength, adverse funding, and execution costs. The [results and reproduction instructions](docs/strategy-02.md) compare all five rules. The candidate lost money in both new historical windows and remains offline.

### Predictive signal study

The [fixed study design](docs/signal-study-protocol.md) separates price direction from the size of the next move over 1, 4, 12 and 24 hours. All 16 directional comparisons had negative average effects after costs and funding. Volatility was associated with larger moves at all four horizons. See the [full results and reproduction instructions](docs/signal-study.md) for the seven move-size findings and the limits of the monthly samples.

The [taker volume study](docs/order-flow-study.md) tests whether the balance between buyer- and seller-initiated BTC volume helps predict signed returns. Both models had higher forecast error than a constant zero return at all four horizons. The report includes data reconciliation, simulated costs and reproduction commands.
The [four-hour recurrence review](docs/four-hour-review-protocol.md) found only two later episodes under monthly updates. Similar historical conditions also fell short of the study minimum.

The [direction by regime study](docs/regime-direction.md) evaluates following and reversing the EMA20 versus EMA50 signal over 24 hours. None of the six combinations of trend strength and volatility passed the historical screen.

The [daily direction and forecast review](docs/daily-direction.md) compares probabilities of a price rise with two simple baselines. The daily model missed both benchmarks and lost 26.73 bp per simulated trade after costs.

The [daily breakout study](docs/daily-breakout.md) compares seven-day holds with and without four-hour and daily trend confirmation. The historical mean improved, but the sample and uncertainty checks failed.

The [hourly retest study](docs/multitimeframe.md) added an hourly entry and failure exit to the daily and four-hour rule. It skipped 60 of 85 confirmed trades and reduced the historical average after costs.

The [hourly failure exit study](docs/failure-exit.md) kept all 85 original confirmed entries. Earlier exits reduced the largest losses, but the mean changed little and fell in 2024–26.

The [next-day breakout study](docs/selective-breakout.md) tested volume, volatility and funding filters on 239 starts. The filters improved the full-period average but underperformed in 2024–26. The seven-day forward log is unchanged.

The [next-day exit comparison](docs/selective-exits.md) replayed the same 72 trades with fixed stops, targets and trailing stops. Each alternative reduced the largest realized loss and lowered the historical mean.

The [breakout account replay](docs/breakout-risk.md) adds a fixed stop at twice the 14-day ATR and compares five sizing policies across the original confirmed signals. Run `python -m src.data.breakout_risk --output reports/breakout_risk_replay` with the reconciled inputs and a new output directory.

The [prospective breakout log](docs/breakout-forward.md) records daily decisions before 01:00 UTC and scores seven-day outcomes separately from the account replay. Check its schedule with `.venv/bin/python -B -m src.data.volatility_schedule status --breakout`.

### Futures volatility forecasts

The [absolute-move forecast](docs/volatility-forecast.md) uses hourly BTCUSDT perpetual opening prices. It estimates move size at four horizons and compares each estimate with a rolling average. Run the historical replay in a new directory. The second command updates a separate log of forecasts issued before their start times.

```bash
python -m src.data.volatility_forecast --output reports/volatility_forecast_rerun
python -m src.data.volatility_forward --directory reports/volatility_forward
```

The recorder runs once and uses public Binance data. Add `--offline` to rescore existing forecasts from cached prices. The [hourly collection guide](docs/volatility-forecast.md#hourly-collection) covers the user cron job, logs and missed hours. Check the scheduler entry with `.venv/bin/python -B -m src.data.volatility_schedule status`. Neither the recorder nor the scheduler changes the paper account or authorizes entries.

Run `python -m src.data.volatility_status` or open [forecast status](http://127.0.0.1:8000/forecast-status) to inspect the latest saved snapshot without fetching prices. The [prospective review](docs/forward-validation.md) compares each horizon with its benchmark and checks non-overlapping moves separately.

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
