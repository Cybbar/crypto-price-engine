"""Bounded, in-memory simulations. The live paper ledger and issued records are never modified."""
from decimal import Decimal
from functools import lru_cache
from threading import Lock

import numpy as np
import pandas as pd

from src.api import dashboard
from src.data.account_backtest import BTC_STEP, run_account
from src.data.adaptive_risk import policies
from src.data.breakout_risk import EARLY, START, HOLD, account_inputs
from src.paper.entry_costs import MAX_LEVERAGE, MAX_RISK_FRACTION, entry_prices

END = pd.Timestamp("2026-12-27 23:00", tz="UTC")
lock = Lock()


@lru_cache(maxsize=2)
def inputs(history, decisions, window, versions):
    """Match recomputed signals against the historical, pre-entry forecast archive."""
    frame = pd.read_csv(history, parse_dates=["timestamp"], index_col="timestamp").loc[:END]
    if frame.index[-1] != END or frame.index[0] != pd.Timestamp("2020-01-01", tz="UTC"):
        raise ValueError("Incomplete replay history")
    entries, bars = account_inputs(frame, EARLY if window == "full" else START)
    rows = pd.read_csv(decisions, parse_dates=["entry"])
    records = rows.loc[rows.account.eq(window + "_original")].set_index("entry")
    if not records.index.equals(entries.index) or not (records.side == entries).all():
        raise ValueError("Archived entries do not match the replay")
    estimates = records[["model_bp", "benchmark_bp"]]
    if not np.isfinite(estimates.to_numpy()).all():
        raise ValueError("Invalid sizing forecasts")
    return bars, policies(estimates)


def describe(replay):
    equity = pd.Series([float(row["equity"]) for row in replay.equity],
                       index=pd.DatetimeIndex([row["bar"] for row in replay.equity]))
    daily = equity.resample("D").last()
    initial = float(replay.summary["initial_cash"])
    changes = daily.diff()
    changes.iloc[0] = daily.iloc[0] - initial
    returns = changes / daily.shift().fillna(initial)
    std = returns.std()
    monthly = changes.resample("MS").sum()
    pnl = np.array([float(t["net_pnl"]) for t in replay.trades])
    losses = -pnl[pnl < 0].sum()
    peak = daily.cummax().clip(lower=initial)
    return {
        "return_pct": float(replay.summary["return_pct"]),
        "max_drawdown_pct": float(replay.summary["max_drawdown_pct"]),
        "final_cash": float(replay.summary["final_cash"]),
        "sharpe": float(np.sqrt(365) * returns.mean() / std) if std > 0 else None,
        "profit_factor": float(pnl[pnl > 0].sum() / losses) if losses else None,
        "fees": float(replay.summary["fees"]),
        "funding": float(replay.summary["funding"]),
        "wins": replay.summary["wins"],
        "curve": [[int(day.timestamp()), value, 100 * (value / peak.at[day] - 1), changes.at[day]]
                  for day, value in daily.items()],
        "monthly": [[t.strftime("%Y-%m"), v] for t, v in monthly.items()],
        "trades": [{
            "entry": int(t["entry_bar"].timestamp()), "exit": int(t["exit_bar"].timestamp()),
            "side": t["direction"], "quantity": float(t["quantity_btc"]),
            "fill": float(t["entry_fill"]), "stop": float(t["stop_price"]),
            "close": float(t["exit_fill"]), "reason": t["exit_reason"], "pnl": float(t["net_pnl"]),
        } for t in replay.trades],
    }


@lru_cache(maxsize=8)
def simulate(history, decisions, window, versions, policy, atr, cash):
    bars, scales = inputs(history, decisions, window, versions)
    replay = run_account(bars, atr, initial_cash=cash, horizon=HOLD,
                         entry_scale=scales[policy], exit_at_open=True)
    if replay.summary["terminal_exits"]:
        raise ValueError("Unexpected terminal settlement")
    return describe(replay)


def run(window, policy, atr, cash):
    history = dashboard.REPORTS / "breakout_forward/history.csv"
    decisions = dashboard.REPORTS / "breakout_risk/decisions.csv"
    with lock:
        versions = (history.stat().st_mtime_ns, decisions.stat().st_mtime_ns)
        return simulate(history, decisions, window, versions, policy, atr, cash)


def quote(side, price, stop, balance, risk):
    """Use the same fee, adverse fill and lot rounding logic as the account replay."""
    budget = Decimal(str(balance))
    fraction = Decimal(str(risk)) / 100
    if not 0 < fraction <= MAX_RISK_FRACTION:
        raise ValueError("Invalid risk fraction")
    sized = entry_prices(side, price, stop).size(budget * fraction / MAX_RISK_FRACTION, BTC_STEP)
    if sized is None:
        raise ValueError("Below lot size")
    return {"quantity": float(sized.quantity), "fill": float(sized.fill), "fee": float(sized.fee),
            "notional": float(sized.notional), "loss": float(sized.stop_loss),
            "limit": float(budget * fraction), "leverage_cap": float(MAX_LEVERAGE * fraction / MAX_RISK_FRACTION)}
