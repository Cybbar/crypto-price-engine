"""Replay confirmed daily breakouts with fixed protective stops and entry sizing."""

import argparse
import gzip
from decimal import Decimal
from itertools import groupby
from pathlib import Path

import pandas as pd

from .account_backtest import prepare_bars, run_account
from .adaptive_risk import estimates_for, policies, risk_metrics
from .build_futures_features import calculate_atr
from .daily_breakout import HOLD, schedule, signals
from .order_flow_inputs import load_history
from .order_flow_study import outcomes
from .run_account_backtest import write_rows
from .volatility_forecast import HOUR, START, forecast

EARLY = pd.Timestamp("2020-03-01", tz="UTC")
STOP_ATR = 2


def account_inputs(history, start):
    """Build an hourly feed using only the last completed day's ATR and signal."""
    selected = schedule(signals(history), history.index[-1])
    entries = selected.loc[selected.confirmed & (selected.index >= start + HOUR), "side"]
    if entries.empty:
        raise ValueError("No confirmed opportunities in the replay window")
    daily = history.resample("D").agg({"high": "max", "low": "min", "close": "last"})
    atr = calculate_atr(daily).shift()
    frame = history.loc[start:, ["open", "high", "low", "close"]].copy()
    frame["atr_14"] = atr.reindex(frame.index, method="ffill")
    # The 00:00 row supplies the pending signal to the 01:00 open.
    pending = entries.shift(freq=-HOUR).reindex(frame.index)
    frame["long_signal"] = pending == 1
    frame["short_signal"] = pending == -1
    funding = history.funding.dropna().rename("funding_rate").rename_axis("timestamp")
    bars = prepare_bars(frame.rename_axis("timestamp").reset_index(), funding.reset_index())
    return entries, bars


def annual(replay):
    """Carry balance across years. Reset only the local drawdown reference."""
    initial = replay.summary["initial_cash"]
    for year, rows in groupby(replay.equity, key=lambda row: row["bar"].year):
        peak = initial
        drawdown = Decimal(0)
        for row in rows:
            value = row["equity"]
            peak = max(peak, value)
            drawdown = min(drawdown, 100 * (value / peak - 1))
        yield {"year": year, "start_equity": initial, "end_equity": value,
               "return_pct": 100 * (value / initial - 1), "max_drawdown_pct": drawdown}
        initial = value


def audit(replay, entries, estimates, reference):
    """Compare normalized trade outcomes on exactly the original confirmed starts."""
    actions = {r["bar"]: r for r in replay.equity if r["entry_action"] is not None}
    trades = {t["entry_bar"]: t for t in replay.trades}
    if (list(actions) != list(entries.index) or len(trades) != len(replay.trades)
            or set(trades) != {t for t, r in actions.items() if r["entry_action"] == "opened"}):
        raise ArithmeticError("Replay did not preserve the scheduled entries")
    rows = []
    for start, side in entries.items():
        decision = actions[start]
        trade = trades.get(start)
        if trade:
            if (trade["direction"] != ("long" if side > 0 else "short")
                    or trade["exit_reason"] not in ("stop_loss", "time_exit")
                    or trade["exit_bar"] > start + HOLD * HOUR
                    or (trade["exit_reason"] == "time_exit" and trade["exit_bar"] != start + HOLD * HOUR)):
                raise ArithmeticError("Invalid breakout trade or exit")
            stopped = float(10000 * trade["net_pnl"] / (trade["entry_price"] * trade["quantity_btc"]))
        else:
            stopped = 0.
        rows.append({
            "entry": start, "side": side, "action": decision["entry_action"],
            "scale": decision["entry_scale"], "trade_id": trade["id"] if trade else None,
            "exit_reason": trade["exit_reason"] if trade else None,
            "model_bp": estimates.at[start, "model_bp"],
            "benchmark_bp": estimates.at[start, "benchmark_bp"],
            "seven_day_bp": reference.at[start, "long_bp" if side > 0 else "short_bp"],
            "stopped_bp": stopped,
        })
    return pd.DataFrame(rows)


def experiment(history, output):
    forecasts, _ = forecast(history.open, start=EARLY)
    reference = outcomes(history, HOLD)
    output.mkdir(parents=True)
    summaries = []
    with (output / "trades.csv").open("x", newline="") as trades, gzip.open(
        output / "equity.csv.gz", "xt", newline="", compresslevel=2
    ) as equity, (output / "annual.csv").open("x", newline="") as years, (
        output / "decisions.csv"
    ).open("x", newline="") as decisions:
        for window, start in (("full", EARLY), ("since_2022", START)):
            entries, bars = account_inputs(history, start)
            estimates = estimates_for(bars, history.open, forecasts)
            for name, scale in policies(estimates.loc[entries.index]).items():
                account = f"{window}_{name}"
                replay = run_account(bars, STOP_ATR, horizon=HOLD,
                                     entry_scale=scale, exit_at_open=True)
                checks = audit(replay, entries, estimates, reference)
                best = sorted((t["net_pnl"] for t in replay.trades), reverse=True)[:3]
                summaries.append({
                    "account": account, "window": window, "policy": name,
                    **replay.summary, **risk_metrics(replay),
                    "confirmed": len(entries), "blocked": len(entries) - len(replay.trades),
                    "stops": int((checks.exit_reason == "stop_loss").sum()),
                    "time_exits": int((checks.exit_reason == "time_exit").sum()),
                    "seven_day_bp": checks.seven_day_bp.mean(), "stopped_bp": checks.stopped_bp.mean(),
                    "best_three_usdt": sum(best),
                    "net_without_best_three_usdt": replay.summary["final_cash"]
                    - replay.summary["initial_cash"] - sum(best),
                })
                write_rows(trades, account, replay.trades)
                write_rows(equity, account, replay.equity)
                write_rows(years, account, list(annual(replay)))
                write_rows(decisions, account, checks.to_dict("records"))
    summary = pd.DataFrame(summaries)
    summary.to_csv(output / "summary.csv", index=False)
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True, help="New offline report directory")
    args = parser.parse_args()
    if args.output.exists():
        parser.error("Choose a new report directory")
    history, _ = load_history()
    summary = experiment(history, args.output)
    metrics = ["final_cash", "return_pct", "max_drawdown_pct", "worst_day_pct",
               "trades", "stops", "blocked", "seven_day_bp", "stopped_bp"]
    print(summary.set_index("account")[metrics].astype(float).round(2).to_string())


if __name__ == "__main__":
    main()
