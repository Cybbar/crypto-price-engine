"""Inputs shared by the historical account replay and backtest audit."""

import numpy as np
import pandas as pd

from . import backtest_futures_breakout as breakout
from . import backtest_futures_pullback as pullback
from . import walk_forward_futures_backtest as trend

STRATEGIES = {"trend": trend, "pullback": pullback, "breakout": breakout}
FUNDING_FILE = trend.CANDLE_FILE.with_name("btcusdt_funding.csv")


def funding_rates(candles, events):
    """Align raw rates to hourly opens. Non-payment hours have missing rates.

    This dataset uses eight-hour events with small publication offsets. Refuse
    other schedules or gaps instead of silently imputing missing payments.
    """
    times = pd.DatetimeIndex(pd.to_datetime(events.timestamp, utc=True, format="ISO8601"))
    hours = times.floor("h")
    if times.hasnans or hours.has_duplicates or (times - hours > pd.Timedelta(seconds=1)).any():
        raise ValueError("Unexpected funding event timestamps")
    index = pd.DatetimeIndex(candles.timestamp)
    rates = pd.Series(events.funding_rate.to_numpy(dtype=float), index=hours)
    expected = pd.date_range(index[0].ceil("8h"), index[-1], freq="8h")
    covered = rates.loc[(hours >= index[0]) & (hours <= index[-1])]
    if not covered.index.equals(expected) or not np.isfinite(covered).all():
        raise ValueError("Incomplete or invalid eight-hour funding history")
    return rates.reindex(index)
