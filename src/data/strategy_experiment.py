"""Frozen pullback comparisons for docs/strategy-protocol.md. Offline only."""

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

from .account_backtest import prepare_bars, run_account
from . import backtest_futures_pullback as pullback
from .build_futures_features import calculate_adx, calculate_atr
from .fetch_strategy_holdout import MONTHS, ROOT, archive
from .futures_inputs import FUNDING_FILE
from .run_account_backtest import write_rows

# All windows are half-open in UTC, with indicators initialized before the start.
WINDOWS = {
    "development": ("2025-06-06 21:00", "2026-11-03 20:00", None),
    "2022": ("2022-01-01", "2023-01-01", 30),
    "2023": ("2023-01-01", "2024-01-01", 30),
    "forward": ("2026-11-05", "2026-12-28", 10),
}
PRICES = ["open", "high", "low", "close"]
VARIANTS = {
    "baseline": (False, False),
    "entry_only": (True, False),
    "exit_only": (False, True),
    "candidate": (True, True),
}


def klines(rows, *, volume=False):
    """Normalize the opening timestamp, prices and optional BTC volume."""
    columns = PRICES + (["volume"] if volume else [])
    data = rows.iloc[:, :1 + len(columns)].copy()
    data.columns = ["timestamp", *columns]
    if data.iloc[0, 0] == "open_time":
        data = data.iloc[1:].copy()
    data["timestamp"] = pd.to_datetime(pd.to_numeric(data.timestamp), unit="ms", utc=True)
    data[columns] = data[columns].astype(float)
    return data


def monthly_inputs(months, root, *, volume=False):
    frames = [klines(pd.read_csv(archive("klines", m, root)[1], header=None), volume=volume)
              for m in months]
    events = pd.concat([pd.read_csv(archive("fundingRate", m, root)[1]) for m in months],
                       ignore_index=True)
    if not events.funding_interval_hours.eq(8).all():
        raise ValueError("Unexpected funding interval")
    events = events.rename(columns={"calc_time": "timestamp", "last_funding_rate": "funding_rate"})
    events["timestamp"] = pd.to_datetime(events.timestamp, unit="ms", utc=True)
    return frames, events


def continuous_history(frames, first, end):
    candles = pd.concat(frames, ignore_index=True)
    end = pd.Timestamp(end, tz="UTC")
    candles = candles.loc[candles.timestamp < end].copy()
    expected = pd.date_range(pd.Timestamp(first, tz="UTC"), end, freq="h", inclusive="left")
    if not pd.DatetimeIndex(candles.timestamp).as_unit("ns").equals(expected.as_unit("ns")):
        raise ValueError(f"{first} to {end}: incomplete, duplicated or unordered price history")
    return candles


def inputs(period):
    if period in ("2022", "2023"):
        months = [m for m in MONTHS if m[:4] <= period]
        frames, events = monthly_inputs(months, ROOT)
        first = "2021-12-01"
    else:
        frames = [pd.read_csv(pullback.CANDLE_FILE, usecols=["timestamp", *PRICES],
                              parse_dates=["timestamp"])]
        first = "2024-01-01"
        if period == "forward":
            # Keep a later refresh of the local CSV from overlapping the cached holdout.
            cutoff = pd.Timestamp("2026-11-04 20:00", tz="UTC")
            frames[0] = frames[0].loc[frames[0].timestamp < cutoff]
            frames.append(klines(pd.DataFrame(json.loads((ROOT / "forward_klines.json").read_text()))))
            events = pd.DataFrame(json.loads((ROOT / "forward_funding.json").read_text()))
            if not events.symbol.eq("BTCUSDT").all():
                raise ValueError("Unexpected funding symbol")
            events["timestamp"] = pd.to_datetime(events.fundingTime, unit="ms", utc=True)
            events["funding_rate"] = pd.to_numeric(events.fundingRate)
        else:
            events = pd.read_csv(FUNDING_FILE)

    return continuous_history(frames, first, WINDOWS[period][1]), events


def four_hour_spread(df):
    # Timestamps denote opens. The 03:00 bar closes the 00:00–04:00 block.
    completed = df.close[df.timestamp.dt.hour % 4 == 3]
    fast = completed.ewm(span=20, adjust=False, min_periods=20).mean()
    slow = completed.ewm(span=50, adjust=False, min_periods=50).mean()
    return (fast - slow).reindex(df.index).ffill()


def signals(candles):
    """Compute baseline and filtered signals using only completed candles."""
    df = candles.reset_index(drop=True).copy()
    prices = df[PRICES]
    if (not np.isfinite(prices.to_numpy()).all() or (prices <= 0).any().any()
            or (df.high < prices.max(axis=1)).any() or (df.low > prices.min(axis=1)).any()):
        raise ValueError("Invalid warm-up or evaluation prices")
    df["atr_14"] = calculate_atr(df)
    df["adx_14"] = calculate_adx(df)
    df["ema_20"] = df.close.ewm(span=20, adjust=False).mean()
    df["ema_50"] = df.close.ewm(span=50, adjust=False).mean()
    df["market_regime"] = np.where(df.adx_14 >= 25, "trending", "other")
    baseline = pullback.generate_signals(df)

    volatility = np.log(df.close / df.close.shift()).rolling(24).std()
    normal = volatility / volatility.rolling(168).median() < 1.5
    spread = four_hour_spread(df)
    filtered = baseline.copy()
    filtered["long_signal"] &= normal & (spread > 0)
    filtered["short_signal"] &= normal & (spread < 0)
    return baseline, filtered


def compare(period, candles, events):
    start, end, _ = WINDOWS[period]
    prepared = []
    for frame in signals(candles):
        window = frame.loc[(frame.timestamp >= pd.Timestamp(start, tz="UTC"))
                           & (frame.timestamp < pd.Timestamp(end, tz="UTC"))]
        prepared.append(prepare_bars(window, events))
    for name, (filtered, trailing) in VARIANTS.items():
        result = run_account(
            prepared[int(filtered)], 2, None if trailing else 3,
            cooldown=24 if filtered else 0,
            trail_atr=2 if trailing else None, horizon=72 if trailing else 24,
        )
        row = result.summary
        row["completed"] = row["trades"] - row["terminal_exits"]
        row["net_without_cutoff"] = row["final_cash"] - row["initial_cash"] - row["terminal_trade_net_pnl"]
        yield name, result


def failures(candidate, baseline, minimum):
    reasons = []
    if candidate["completed"] < minimum:
        reasons.append("insufficient trades")
    if candidate["return_pct"] <= 0 or candidate["net_without_cutoff"] <= 0:
        reasons.append("nonpositive net")
    if candidate["return_pct"] <= baseline["return_pct"]:
        reasons.append("did not beat baseline")
    if candidate["max_drawdown_pct"] < baseline["max_drawdown_pct"]:
        reasons.append("worse drawdown")
    return reasons


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True, help="New report directory")
    parser.add_argument("--period", choices=["all", *WINDOWS], default="all")
    args = parser.parse_args()
    try:
        args.output.mkdir(parents=True, exist_ok=False)
    except FileExistsError:
        parser.error("Choose a new output directory")
    periods = WINDOWS if args.period == "all" else [args.period]
    passed = []
    with ((args.output / "summary.csv").open("x", newline="") as summary,
          (args.output / "trades.csv").open("x", newline="") as trades):
        for period in periods:
            results = {}
            for name, replay in compare(period, *inputs(period)):
                account = f"{period}_{name}"
                row = {"period": period, "variant": name, **replay.summary}
                results[name] = row
                write_rows(summary, account, [row])
                write_rows(trades, account, replay.trades)
                print(f"{account:<25} {row['completed']:4d} completed  "
                      f"{row['return_pct']:+7.2f}%  DD {row['max_drawdown_pct']:7.2f}%  "
                      f"fees {row['fees']:.2f}")
            minimum = WINDOWS[period][2]
            if minimum is not None:
                reasons = failures(results["candidate"], results["baseline"], minimum)
                passed.append(not reasons)
                print(period, reasons or "passed")
    if args.period != "all":
        print("Single window only. No overall decision.")
    elif all(passed):
        print("Screen passed for further research only.")
    else:
        print("No advancement. At least one outside period failed the screen.")


if __name__ == "__main__":
    main()
