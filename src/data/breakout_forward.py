"""Record daily breakout decisions in advance. Public candles only, no account access."""

import argparse
import fcntl
import json
from pathlib import Path

import numpy as np
import pandas as pd

from .breakout_risk import STOP_ATR
from .build_futures_features import calculate_atr
from .daily_breakout import HOLD, daily_features, schedule
from .futures_inputs import funding_rates
from .order_flow_inputs import flow_bars, load_history
from .strategy_experiment import PRICES
from .volatility_forecast import HOUR, validate_opens
from .volatility_forward import download, replace_csv, utc_now
from ..paper.entry_costs import FEE_RATE, SLIPPAGE_RATE

API = "https://fapi.binance.com/fapi/v1/"
FIRST = pd.Timestamp("2026-12-29 01:00", tz="UTC")
DAY = 24 * HOUR
DEFAULT = Path(__file__).resolve().parents[2] / "reports/breakout_forward"


def validate_history(frame):
    validate_opens(frame.open)
    prices = frame[PRICES]
    if (not np.isfinite(prices).all().all() or (prices <= 0).any().any()
            or (prices.low > prices.min(axis=1)).any() or (prices.high < prices.max(axis=1)).any()):
        raise ValueError("Invalid candle range")
    if (not np.array_equal(frame.funding.notna(), frame.index.hour % 8 == 0)
            or not np.isfinite(frame.funding.dropna()).all()):
        raise ValueError("Unexpected funding history")


def extend(frame, boundary):
    """Fetch closed bars strictly before boundary, checking an overlap on every page."""
    frame = frame[PRICES + ["funding"]]
    validate_history(frame)
    cursor = frame.index[-1]
    if cursor >= boundary:
        raise ValueError("Cached candle is still open or in the future")
    parts = [frame]
    while cursor + HOUR < boundary:
        end = min(cursor + 1500 * HOUR, boundary)
        query = (f"symbol=BTCUSDT&startTime={cursor.value // 1000000}"
                 f"&endTime={end.value // 1000000 - 1}")
        candles = json.loads(download(API + f"klines?interval=1h&{query}&limit=1500"))
        block = flow_bars(pd.DataFrame(candles))[PRICES].copy()
        validate_opens(block.open)
        if block.index[0] != cursor or block.index[-1] != end - HOUR:
            raise ValueError("Unexpected candle boundaries")
        events = pd.DataFrame(json.loads(download(API + f"fundingRate?{query}&limit=1000")))
        if events.empty:
            block["funding"] = np.nan
        else:
            if not events.symbol.eq("BTCUSDT").all():
                raise ValueError("Wrong funding symbol")
            events["timestamp"] = pd.to_datetime(events.fundingTime, unit="ms", utc=True)
            events["funding_rate"] = pd.to_numeric(events.fundingRate)
            block["funding"] = funding_rates(block.reset_index(), events)
        validate_history(block)
        if not np.array_equal(block.iloc[0].to_numpy(), parts[-1].iloc[-1].to_numpy(), equal_nan=True):
            raise ValueError("Revised candle or funding at cache boundary")
        parts.append(block.iloc[1:])
        cursor = block.index[-1]
    return pd.concat(parts)


def decisions(history):
    """Rebuild the fixed reservation calendar, including gaps, without issuing past signals."""
    daily = history.resample("D").agg({"high": "max", "low": "min", "close": "last"})
    days = daily_features(history).loc[FIRST:].copy()
    days["atr"] = calculate_atr(daily).reindex(days.index - 25 * HOUR).to_numpy()
    if days.empty:
        return days
    reserved = schedule(days[days.side != 0], days.index[-1] + HOLD * HOUR)
    days["decision"] = np.select(
        [days.side == 0, ~days.index.isin(reserved.index), ~days.confirmed, days.side == 1],
        ["NO_BREAKOUT", "RESERVED", "UNCONFIRMED", "LONG"], "SHORT",
    )
    return days


def snapshot(days, target, recorded):
    return {"issued": recorded.isoformat(), "entry": target.isoformat(),
            **days.loc[target].to_dict(), "stop_atr": STOP_ATR, "hold_hours": HOLD}


def issue(directory, days, target, now):
    """One immutable file per day, including no-signal decisions."""
    path = directory / "issued" / f"{target:%Y%m%d}.json"
    if path.exists():
        raise FileExistsError(path)
    recorded = now()
    if not target - HOUR <= recorded < target:
        raise ValueError("Outside the 00:00–01:00 UTC recording window")
    values = snapshot(days, target, recorded)
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(values, allow_nan=False, indent=2) + "\n")
    temp.replace(path)
    return values


def net_bp(held, side, exit_price):
    slip, fee = float(SLIPPAGE_RATE), float(FEE_RATE)
    entry = held.open.iloc[0] * (1 + side * slip)
    exit_fill = exit_price * (1 - side * slip)
    funding = (held.open * held.funding).iloc[1:].sum()
    return 10000 * (side * (exit_fill - entry - funding) - fee * (entry + exit_fill)) / held.open.iloc[0]


def score(history, record):
    """Wait for the entire seven-day comparison, even if the fixed stop hit early."""
    start = pd.Timestamp(record["entry"])
    if record["decision"] in ("NO_BREAKOUT", "RESERVED"):
        return {"state": "NO_ENTRY"}
    end = start + record["hold_hours"] * HOUR
    if history.index[-1] < end:
        return {"state": "PENDING"}
    held = history.loc[start:end]
    side = record["side"]
    baseline = net_bp(held, side, held.open.iloc[-1])
    if record["decision"] == "UNCONFIRMED":
        return {"state": "COMPLETE", "baseline_bp": baseline, "confirmed_bp": 0., "stopped_bp": 0.}
    stop = held.open.iloc[0] - side * record["stop_atr"] * record["atr"]
    if stop <= 0:
        raise ValueError("Invalid protective stop")
    adverse = held.low if side > 0 else held.high
    hits = adverse.iloc[:-1][(adverse.iloc[:-1] - stop) * side <= 0]
    when = hits.index[0] if not hits.empty else end
    price = held.at[when, "open"]
    gap = side * (price - stop) <= 0
    if when < end and not gap:
        price = stop
    return {"state": "COMPLETE", "baseline_bp": baseline, "confirmed_bp": baseline,
            "stopped_bp": net_bp(held.loc[:when], side, price), "exit": when,
            "exit_reason": "stop_loss" if when < end or gap else "time_exit"}


def run(directory, now=utc_now):
    boundary = now().floor("h")
    path = directory / "history.csv"
    if path.exists():
        converters = {c: float for c in PRICES}
        converters["funding"] = lambda value: float(value) if value else np.nan
        history = pd.read_csv(path, index_col="timestamp", parse_dates=["timestamp"],
                              converters=converters)
    else:
        history, _ = load_history()
        history = history[PRICES + ["funding"]]
    updated = extend(history, boundary)
    if not path.exists() or len(updated) != len(history):
        replace_csv(updated.rename_axis("timestamp").reset_index(), path)
    history = updated
    archive = directory / "issued"
    archive.mkdir(exist_ok=True)
    days = decisions(history)
    target = boundary + HOUR
    records = []
    for file in sorted(archive.glob("*.json")):
        record = json.loads(file.read_text())
        start = pd.Timestamp(record["entry"])
        issued = pd.Timestamp(record["issued"])
        if (file.stem != start.strftime("%Y%m%d") or start not in days.index
                or not start - HOUR <= issued < start or issued > now()
                or record != snapshot(days, start, issued)):
            raise ValueError("Recorded breakout disagrees with history or frozen rules")
        records.append({**record, **score(history, record)})
    report = directory / "scores.csv"
    if report.exists():
        previous = pd.read_csv(report, usecols=["entry", "issued"])
        if list(zip(previous.entry, previous.issued)) != [
                (r["entry"], r["issued"]) for r in records[:len(previous)]]:
            raise ValueError("Previously recorded decisions were removed or changed")
    if boundary.hour == 0 and target >= FIRST and target.isoformat() not in {r["entry"] for r in records}:
        record = issue(directory, days, target, now)
        records.append({**record, **score(history, record)})
    if records:
        replace_csv(pd.DataFrame(records), report)
    due = max(0, (boundary - FIRST) // DAY + 1)
    missed = due - sum(pd.Timestamp(r["entry"]) <= boundary for r in records)
    print(f"Closed candles through {history.index[-1]}. Decisions {len(records)}, missed {missed}.")
    if records:
        print(f"Latest start {records[-1]['entry']}  {records[-1]['decision']}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", type=Path, default=DEFAULT)
    args = parser.parse_args()
    args.directory.mkdir(parents=True, exist_ok=True)
    with (args.directory / ".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        run(args.directory)


if __name__ == "__main__":
    main()
