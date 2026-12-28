"""Join historical BTCUSDT candles, funding events, and sparse public observations."""

import json

import numpy as np
import pandas as pd

from .fetch_signal_samples import DAYS, liquidation_file, metrics_file
from .fetch_strategy_holdout import MONTHS, ROOT, REVERSION_MONTHS, REVERSION_ROOT
from .futures_inputs import FUNDING_FILE, funding_rates, trend
from .strategy_experiment import PRICES, continuous_history, klines, monthly_inputs


def hourly_history():
    first, events_a = monthly_inputs(REVERSION_MONTHS, REVERSION_ROOT, volume=True)
    second, events_b = monthly_inputs(MONTHS, ROOT, volume=True)
    local = pd.read_csv(trend.CANDLE_FILE, parse_dates=["timestamp"])
    local = local[local.timestamp < pd.Timestamp("2026-11-04 20:00", tz="UTC")]
    latest = klines(pd.DataFrame(json.loads((ROOT / "forward_klines.json").read_text())),
                    volume=True)
    frame = continuous_history([*first, *second, local, latest], "2020-01-01", "2026-12-28")
    if (not np.isfinite(frame[PRICES + ["volume"]].to_numpy()).all()
            or (frame[PRICES] <= 0).any().any() or (frame.volume < 0).any()
            or (frame.high < frame[PRICES].max(axis=1)).any()
            or (frame.low > frame[PRICES].min(axis=1)).any()):
        raise ValueError("Invalid candle price or volume")

    past = pd.read_csv(FUNDING_FILE, parse_dates=["timestamp"])
    past = past[past.timestamp < pd.Timestamp("2026-11-05", tz="UTC")]
    recent = pd.DataFrame(json.loads((ROOT / "forward_funding.json").read_text()))
    if not recent.symbol.eq("BTCUSDT").all():
        raise ValueError("Unexpected funding symbol")
    recent["timestamp"] = pd.to_datetime(recent.fundingTime, unit="ms", utc=True)
    recent["funding_rate"] = pd.to_numeric(recent.fundingRate)
    events = pd.concat([df[["timestamp", "funding_rate"]]
                        for df in (events_a, events_b, past, recent)], ignore_index=True)
    rates = funding_rates(frame, events)
    frame = frame.set_index("timestamp")
    frame["funding"] = rates
    return frame


def interest_change(rows, day):
    """Use only exact xx:55 observations within one day; never span a missing day."""
    if not rows.symbol.eq("BTCUSDT").all():
        raise ValueError("Unexpected interest symbol")
    series = pd.Series(rows.sum_open_interest.to_numpy(dtype=float),
                       index=pd.to_datetime(rows.create_time, utc=True))
    if (series.groupby(level=0).nunique() > 1).any():
        raise ValueError("Conflicting interest measurements")
    series = series.dropna()
    series = series[~series.index.duplicated()]
    hours = pd.date_range(day, periods=24, freq="h", tz="UTC")
    levels = series.reindex(hours + pd.Timedelta(minutes=55)).set_axis(hours)
    levels = levels.where((levels > 0) & np.isfinite(levels))
    return levels / levels.shift(4) - 1


def liquidation_flow(rows, day):
    """Aggregate reported BTCUSDT snapshots by receipt hour, with sells positive."""
    data = rows.loc[rows.symbol == "BTCUSDT"]
    if (not data.exchange.eq("binance-futures").all()
            or not data.side.isin(["buy", "sell"]).all()):
        raise ValueError("Invalid liquidation snapshot")
    received = pd.to_datetime(data.local_timestamp, unit="us", utc=True)
    if received.isna().any() or not (received.dt.date == day).all():
        raise ValueError("Unexpected liquidation receipt timestamp")
    # A missing or zero fill price makes the whole hour's notional uncertain.
    hours = received.dt.floor("h")
    numbers = data[["price", "amount"]]
    invalid = (~np.isfinite(numbers) | (numbers <= 0)).any(axis=1)
    value = data.amount * data.price
    net = value.where(data.side == "sell", -value)
    hourly = pd.DataFrame({"liq_net": net, "liq_total": value}).groupby(hours).sum()
    return hourly.drop(index=hours[invalid].unique())


def load_panel():
    frame = hourly_history()
    coverage = []
    changes, flows = [], []
    for day in DAYS:
        oi_path = metrics_file(day)[1]
        liq_path = liquidation_file(day)[1]
        record = {"day": day, "oi_file": oi_path.exists(), "liquidation_file": liq_path.exists(),
                  "oi_hours": 0, "liquidation_hours": 0, "excluded_hours": 0}
        if oi_path.exists():
            delta = interest_change(pd.read_csv(oi_path), day)
            changes.append(delta)
            record["oi_hours"] = delta.count()
        if liq_path.exists():
            rows = pd.read_csv(liq_path, usecols=[
                "exchange", "symbol", "local_timestamp", "side", "price", "amount",
            ])
            flow = liquidation_flow(rows, day)
            flows.append(flow)
            record["liquidation_hours"] = len(flow)
            receipts = rows.loc[rows.symbol == "BTCUSDT", "local_timestamp"]
            record["excluded_hours"] = (receipts // 3_600_000_000).nunique() - len(flow)
        coverage.append(record)
    frame["oi_change"] = pd.concat(changes) if changes else np.nan
    if flows:
        frame = frame.join(pd.concat(flows), validate="one_to_one")
    else:
        frame["liq_total"] = frame["liq_net"] = np.nan
    return frame, pd.DataFrame(coverage)
