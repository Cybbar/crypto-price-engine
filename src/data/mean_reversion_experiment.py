"""Offline mean-reversion screen. See docs/strategy-02-protocol.md for the fixed rules."""

import argparse
from pathlib import Path

import numpy as np
import pandas as pd

from . import strategy_experiment as pullback
from .account_backtest import prepare_bars, run_account
from .fetch_strategy_holdout import REVERSION_MONTHS, REVERSION_ROOT
from .futures_inputs import FUNDING_FILE, funding_rates
from .run_account_backtest import write_rows
from ..paper.entry_costs import FEE_RATE, SLIPPAGE_RATE

CHECKS = {
    "2020": ("2020-02-01", "2021-01-01"),
    "2021": ("2021-01-01", "2021-12-01"),
}
WINDOWS = {name: limits[:2] for name, limits in pullback.WINDOWS.items()}
WINDOWS.update(CHECKS)
TARGET_ATR = 1.5
MINIMUM_TRADES = 30


def inputs(period):
    if period in CHECKS:
        months = [m for m in REVERSION_MONTHS if m[:4] <= period]
        frames, events = pullback.monthly_inputs(months, REVERSION_ROOT)
        candles = pullback.continuous_history(frames, "2020-01-01", CHECKS[period][1])
    else:
        candles, events = pullback.inputs(period)
        if period == "forward":
            # This reused window needs earlier funding observations for the veto.
            previous = pd.read_csv(FUNDING_FILE, parse_dates=["timestamp"])
            previous = previous.loc[previous.timestamp < pd.Timestamp("2026-11-05", tz="UTC")]
            events = pd.concat([previous, events[["timestamp", "funding_rate"]]], ignore_index=True)
    return candles, events


def wilder_rsi(close, length=14):
    """Seed with arithmetic mean gain/loss, then use Wilder smoothing."""
    delta = close.diff()

    def average(changes):
        seed = changes.rolling(length).mean().iloc[length:length + 1]
        series = pd.concat([seed, changes.iloc[length + 1:]])
        return series.ewm(alpha=1 / length, adjust=False).mean().reindex(close.index)

    gain = average(delta.clip(lower=0))
    loss = average(-delta.clip(upper=0))
    total = gain + loss
    return (100 * gain / total).mask(total == 0, 50)


def funding_permissions(hourly_rates):
    """Event rates are indexed by their opening hour, including subsecond offsets.

    Each is known at that hour's close. Compare it with the preceding 30 actual
    events before carrying the decision forward across non-payment hours.
    """
    events = hourly_rates.dropna()
    prior = events.shift().rolling(30)
    mean, spread = prior.mean(), prior.std(ddof=0)
    ready = mean.notna()
    long_ok = ready & ~((events > 0) & (events > mean + spread))
    short_ok = ready & ~((events < 0) & (events < mean - spread))
    return pd.DataFrame({"long": long_ok, "short": short_ok}).reindex(
        hourly_rates.index, method="ffill", fill_value=False
    )


def reversal_signals(frame, rates):
    """Yield cumulative ablations without changing the pullback benchmark frame."""
    if not pd.DatetimeIndex(frame.timestamp).equals(rates.index):
        raise ValueError("Funding and candle timestamps differ")
    close = frame.close
    average = close.rolling(20).mean()
    width = 2 * close.rolling(20).std(ddof=0)
    rsi = wilder_rsi(close)
    long = (close < average - width) & (rsi <= 35)
    short = (close > average + width) & (rsi >= 65)
    yield "raw", frame.assign(long_signal=long, short_signal=short)

    ranging = frame.adx_14 < 20
    long, short = long & ranging, short & ranging
    yield "range", frame.assign(long_signal=long, short_signal=short)

    allowed = funding_permissions(rates)
    long = long & allowed.long.to_numpy()
    short = short & allowed.short.to_numpy()
    yield "funding", frame.assign(long_signal=long, short_signal=short)

    # Signal-time estimate only. The next open and future funding are unknown.
    hurdle = close * float(4 * (FEE_RATE + SLIPPAGE_RATE))
    enough_room = ((close - average).abs() >= hurdle) & (TARGET_ATR * frame.atr_14 >= hurdle)
    yield "candidate", frame.assign(long_signal=long & enough_room, short_signal=short & enough_room)


def compare(period):
    candles, events = inputs(period)
    rates = funding_rates(candles, events)
    base, benchmark = pullback.signals(candles)
    start = pd.Timestamp(WINDOWS[period][0], tz="UTC")
    scoring = candles.timestamp >= start

    def run(frame, **options):
        window = frame.loc[scoring]
        result = run_account(prepare_bars(window, events), 2, **options)
        row = result.summary
        row["signals"] = int(window[["long_signal", "short_signal"]].iloc[:-1].sum().sum())
        row["completed"] = row["trades"] - row["terminal_exits"]
        row["net_without_cutoff"] = row["final_cash"] - row["initial_cash"] - row["terminal_trade_net_pnl"]
        row["raw_price_pnl"] = sum(
            (t["exit_price"] - t["entry_price"]) * t["quantity_btc"]
            * (1 if t["direction"] == "long" else -1) for t in result.trades
        )
        return result

    yield "pullback", run(benchmark, trail_atr=2, horizon=72, cooldown=24)
    for name, frame in reversal_signals(base, rates):
        yield name, run(frame, target_atr=TARGET_ATR, horizon=12)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True, help="New report directory")
    parser.add_argument("--period", choices=["all", *WINDOWS], default="all")
    args = parser.parse_args()
    try:
        args.output.mkdir(parents=True, exist_ok=False)
    except FileExistsError:
        parser.error("Choose a new output directory")
    decisions = {}
    with ((args.output / "summary.csv").open("x", newline="") as summary,
          (args.output / "trades.csv").open("x", newline="") as trades):
        for period in WINDOWS if args.period == "all" else [args.period]:
            results = {}
            for variant, replay in compare(period):
                account = f"{period}_{variant}"
                row = {"period": period, "variant": variant, **replay.summary}
                results[variant] = row
                row["decision"] = "descriptive"
                if period in CHECKS and variant == "candidate":
                    reasons = pullback.failures(row, results["pullback"], MINIMUM_TRADES)
                    decisions[period] = not reasons
                    row["decision"] = ", ".join(reasons) or "passed"
                write_rows(summary, account, [row])
                write_rows(trades, account, replay.trades)
                print(f"{account:<25} {row['completed']:4d} completed  "
                      f"{row['return_pct']:+7.2f}%  DD {row['max_drawdown_pct']:7.2f}%  "
                      f"fees {row['fees']:.2f}  {row['decision']}")
    if decisions.keys() == CHECKS.keys() and all(decisions.values()):
        print("Retrospective screen passed. A fresh forward test is still required.")
    else:
        print("No advancement. Both independent checks must pass.")


if __name__ == "__main__":
    main()
