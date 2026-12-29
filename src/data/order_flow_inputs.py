"""Match Binance taker-buy quantities to the original hourly research data."""

import json

import numpy as np
import pandas as pd

from .fetch_order_flow import CHECK_DAYS, FLOW_ROOT, PERIODS, check_file
from .fetch_strategy_holdout import MONTHS, REVERSION_MONTHS, REVERSION_ROOT, ROOT, archive
from .signal_inputs import hourly_history
from .strategy_experiment import PRICES, klines


def flow_bars(rows):
    if rows.empty or rows.shape[1] != 12:
        raise ValueError("Expected 12 Binance kline fields")
    if rows.iat[0, 0] == "open_time" and rows.iat[0, 9] != "taker_buy_volume":
        raise ValueError("Unexpected taker volume column")
    bars = klines(rows, volume=True)
    bars["buy"] = rows.loc[bars.index, rows.columns[9]].astype(float)
    if (not np.isfinite(bars[["buy", "volume"]].to_numpy()).all() or (bars.buy < 0).any()
            or (bars.buy > bars.volume).any()):
        raise ValueError("Invalid taker-buy volume")
    prices = bars[PRICES]
    if (not np.isfinite(prices.to_numpy()).all() or (prices <= 0).any().any()
            or (bars.low > prices.min(axis=1)).any() or (bars.high < prices.max(axis=1)).any()):
        raise ValueError("Invalid candle price range")
    return bars.set_index("timestamp")


def agree(a, b):
    return np.isclose(a, b, atol=1e-8, rtol=0).all(axis=1)


def match_history(history, flow, checks):
    """Resolve discrepancies with a whole REST bar corroborated by one source."""
    if not flow.index.as_unit("ns").equals(history.index.as_unit("ns")):
        raise ValueError("Order flow dates do not match hourly prices")
    fields = [*PRICES, "volume"]
    disputed = history.index[~agree(history[fields], flow[fields])]
    if not disputed.isin(checks.index).all():
        raise ValueError("Unverified candle conflict")
    if not checks.index.is_unique or not checks.index.isin(flow.index).all():
        raise ValueError("Unexpected REST check dates")
    verified = checks.loc[disputed]
    local = history.loc[disputed, fields]
    archived = flow.loc[disputed]
    local_ok = agree(local, verified[fields])
    archive_ok = agree(archived, verified[archived.columns])
    if not (local_ok | archive_ok).all():
        raise ValueError("No corroborating source for a disputed candle")
    agreed = checks.index[~checks.index.isin(disputed)]
    if not agree(flow.loc[agreed], checks.loc[agreed, flow.columns]).all():
        raise ValueError("Unexpected disagreement in REST check")
    audit = pd.DataFrame({
        "local_volume": local.volume, "archive_volume": archived.volume,
        "rest_volume": verified.volume, "rest_buy": verified.buy,
        "corroboration": np.where(local_ok, "local", "archive"),
    })
    resolved = flow.copy()
    resolved.loc[disputed, :] = verified[resolved.columns].to_numpy()
    return resolved.assign(funding=history.funding.to_numpy()), audit


def load_history():
    chunks = []
    for root, periods in ((REVERSION_ROOT, REVERSION_MONTHS), (ROOT, MONTHS),
                          (FLOW_ROOT, PERIODS)):
        for period in periods:
            path = archive("klines", period, root)[1]
            chunks.append(flow_bars(pd.read_csv(path, header=None)))
    past = pd.concat(chunks)
    boundary = pd.Timestamp("2026-11-04 20:00", tz="UTC")
    recent = flow_bars(pd.DataFrame(json.loads((ROOT / "forward_klines.json").read_text())))
    combined = pd.concat([past.loc[past.index < boundary], recent])
    checks = []
    for day in CHECK_DAYS:
        rows = json.loads(check_file(day)[1].read_text())
        candles = flow_bars(pd.DataFrame(rows))
        expected = pd.date_range(day, periods=24, freq="h", tz="UTC")
        if not candles.index.as_unit("ns").equals(expected.as_unit("ns")):
            raise ValueError(f"Expected one full UTC day for {day}")
        checks.append(candles)
    return match_history(hourly_history(), combined, pd.concat(checks))
