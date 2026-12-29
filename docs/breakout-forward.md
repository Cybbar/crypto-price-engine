# Prospective daily breakout log

Tracking begins with the December 29, 2026 01:00 UTC opportunity, after the historical studies. Start the schedule flat. Historical candles initialize the indicators only. The collector records research signals and normalized outcomes. It never reads a trading account, sizes positions or submits orders.

## Frozen decisions

Follow the [daily breakout protocol](daily-breakout-protocol.md). A completed UTC daily close strictly outside the preceding 20 days' high or low indicates a breakout. The first eligible breakout reserves the next 168 hours from 01:00 UTC, including when confirmation fails. The log includes one of the following decisions on each recorded day.

| Decision | Meaning |
| --- | --- |
| NO_BREAKOUT | The daily close stayed inside the channel or touched a boundary. |
| RESERVED | A breakout fell inside an existing seven-day window. |
| UNCONFIRMED | The baseline takes the breakout. The filtered rule stays flat because the daily and four-hour EMA20 versus EMA50 signs do not both agree. |
| LONG or SHORT | Both rules take the recorded direction. The separate stopped comparison uses a fixed stop twice the completed daily ATR(14) from the entry open. |

The recorder uses only closed hourly candles. It records decisions between 00:00 UTC inclusive and 01:00 UTC exclusive. If a day is missed, historical candles still determine the reservation calendar to prevent a replacement trade. The recorder never issues a late decision or scores a missed day. Data gaps or revisions at the download boundary stop the update.

## Reading the log

Files are local to `reports/breakout_forward/`. The recorder initializes `history.csv` from the [reconciled history](order-flow-study.md#reproduction) and extends it with public hourly candles and eight-hour funding observations. `issued/YYYYMMDD.json` stores each advance decision with its UTC recording time, indicator values and thresholds. Retries preserve the original. On updates the recorder checks earlier decisions against the saved prices and rules, and prior issue times against the score file.

The first successful decision creates `scores.csv`. A reserved day or a day without a breakout has state `NO_ENTRY`. An eligible breakout stays `PENDING` until the full holding interval is observable, even if its stop hit earlier. At the next successful daily refresh, `COMPLETE` rows report net basis points per unit of opening notional.

- `baseline_bp` follows every eligible breakout for seven days.
- `confirmed_bp` assigns zero to unconfirmed breakouts.
- `stopped_bp` applies the [fixed protective stop](breakout-risk-protocol.md) on confirmed starts. Opening gaps settle at the open and other touches at the stop. At expiry only the open counts.

Each outcome includes 5 bp adverse slippage and 10 bp fees per side plus signed funding after entry through exit. This series has no leverage, cash compounding, adaptive sizing, daily account limits or ledger rounding. Keep it separate from both the historical results and the hourly move forecasts.

## Operating the recorder

The user cron job checks UTC at minutes 15 and 45 of each hour. Only the midnight UTC checks run Python. The second run can recover a failed first attempt. Collection depends on the machine being awake, cron running, network access and the project remaining at its installed path.

```bash
.venv/bin/python -B -m src.data.volatility_schedule status --breakout
tail -n 20 reports/breakout-collector.log
.venv/bin/python -B -m unittest -v test_breakout_forward
```

The log appears on the first scheduled attempt and includes the number of issued decisions and elapsed missing starts. Running `.venv/bin/python -B -m src.data.breakout_forward` manually refreshes the cache and scores. It can issue the current decision only during the same UTC window. Use `install --breakout` or `remove --breakout` with the schedule module to manage this job independently of hourly volatility collection. Removal preserves the records.
