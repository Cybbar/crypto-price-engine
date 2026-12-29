# Private paper deployment

Keep a single authoritative account and one set of collectors. The process locks
only coordinate programs on the same machine. Two independent copies can diverge.
No exchange credentials are needed.

## Prepare the host

Use a dedicated Linux user with a persistent home directory, Python 3.11,
venv, curl, cron and systemd. Check the UTC clock and confirm public Binance
futures data is available from the host before interrupting local collection.
Keep the API on loopback. The dashboard has no built-in authentication.

Place the reviewed source at `~/crypto-price-engine`. Include the systemd units,
tests, requirements and bundled `src/api/static` assets. Check for uncommitted
files before relying on a Git checkout. Exclude personal configuration, secrets,
virtual environments and desktop alert state. Follow the README setup steps to
create a fresh virtual environment on the server. Test before moving any state.

```bash
cd ~/crypto-price-engine
.venv/bin/python -m pip check
.venv/bin/python -B -m unittest discover -q
systemctl is-active cron
curl -fsS --max-time 10 'https://fapi.binance.com/fapi/v1/premiumIndex?symbol=BTCUSDT'
```

## Move the account and history

1. Choose a quiet period after an hourly forecast and outside the 00:00–01:00 UTC
   breakout window. Run the README startup check. Defer migration if a position
   is open or the ledger fails reconciliation.
2. On the source, pause both jobs with the commands below. Wait for any running
   collectors to finish. Prevent new paper entries and confirm zero open positions
   again before stopping the monitor.

   ```bash
   .venv/bin/python -B -m src.data.volatility_schedule remove
   .venv/bin/python -B -m src.data.volatility_schedule remove --breakout
   systemctl --user stop crypto-price-monitor.service
   .venv/bin/python -B -m src.paper.paper_startup --db data/paper/paper_account.sqlite3
   ```

3. Use SQLite's backup API to snapshot the closed account. Preserve the original
   and keep a separate protected backup. Over SSH transfer the snapshot as
   `data/paper/paper_account.sqlite3` to an empty destination, along with any
   incident log, `data/futures/` and the research `reports/` directory. Include
   both forward logs and their complete issued archives. Do not copy lock files.
4. Compare checksums of the transferred files. Run the same startup check on the
   destination and compare balance, positions, risk day and lock state. Resolve
   stale days using the README's supervised rollover. Never initialize over a
   migrated account. Confirm the source monitor and collectors remain stopped.

## Start and verify

Install the dashboard and monitor units using the README. For unattended user
services, have the host administrator enable lingering for the service user.
Check `loginctl show-user "$USER" -p Linger` and verify the services after logout.
The monitor remains manually started after reboot or a flat-account UTC day change.

```bash
systemctl --user start crypto-price-monitor.service
.venv/bin/python -B -m src.data.volatility_schedule install
.venv/bin/python -B -m src.data.volatility_schedule install --breakout
curl -fsS http://127.0.0.1:8000/health
curl -fsS http://127.0.0.1:8000/monitor-status
.venv/bin/python -B -m src.data.volatility_status
```

Verify a recent heartbeat, current risk day, zero open positions and disabled real
trading. Check the forecast status again after the next hourly run and confirm
the next daily decision was recorded on time. Preserve gaps in forecast history.
Desktop alerts need a graphical session. Arrange separate remote alerts and test
delivery before relying on unattended monitoring.

From your laptop, replace `user@host` with the server's SSH login and run
`ssh -N -L 127.0.0.1:18000:127.0.0.1:8000 user@host`. Open
[the tunneled dashboard](http://127.0.0.1:18000/) while SSH is connected.

If cutover fails, stop destination writers first. Reconcile any new account or
forecast records before resuming the original host. Restore the two schedules
using the install commands above and verify the original monitor heartbeat.
