"""Read-only dashboard data. Never run a collector or paper equity check here."""

import csv
import json
import math
import sqlite3
import threading
import time
from collections import deque
from contextlib import closing
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from urllib.request import urlopen

import pandas as pd

from src.data.build_futures_features import calculate_adx
from src.data.detect_futures_regime import ADX_RANGING, ADX_TRENDING
from src.data.regime_direction import regimes
from src.data.breakout_forward import FIRST
from src.data.volatility_forecast import validate_opens
from src.paper.sqlite_daily_risk import daily_equity_floor

REPORTS = Path(__file__).resolve().parents[2] / "reports"
ALERTS_FILE = REPORTS.parent / "data" / "alerts" / "status.json"
MARKET_URL = "https://fapi.binance.com/fapi/v1/klines?symbol=BTCUSDT&interval=1h&limit=1000"
_market_lock = threading.Lock()
_cache = None
_expiry = 0


def desktop_status(now):
    """Report watcher freshness independently of the paper monitor."""
    state = json.loads(ALERTS_FILE.read_text())
    checked = datetime.fromisoformat(state["checked_at"])
    age = (now - checked).total_seconds()
    status = "OFFLINE" if not 0 <= age <= 45 else "DELIVERY_FAILED" if state["failed"] else "ACTIVE"
    return {
        "status": status,
        "checked_at": checked,
        "history": [
            {"at": datetime.fromisoformat(item["at"]), "title": str(item["title"]), "body": str(item["body"])}
            for item in state["history"][:12]
        ],
    }


def number(value):
    n = float(value)
    if not math.isfinite(n):
        raise ValueError("Expected a finite value")
    return n


def candles(now):
    with urlopen(MARKET_URL, timeout=4) as response:
        data = json.loads(response.read(2_000_000))
    table = pd.DataFrame(data)
    frame = table.iloc[:, 1:5].astype(float)
    frame.columns = ["open", "high", "low", "close"]
    frame["volume"] = table.iloc[:, 5].astype(float)
    frame.index = pd.to_datetime(table.iloc[:, 0], unit="ms", utc=True)
    if frame.index[-1] != now.replace(minute=0, second=0, microsecond=0):
        raise ValueError("Market feed is behind")
    return frame


def cached_candles():
    with (REPORTS / "breakout_forward/history.csv").open() as source:
        header = next(source)
        recent = deque(source, maxlen=1000)
    records = csv.DictReader([header, *recent])
    frame = pd.DataFrame(records).set_index("timestamp")
    frame.index = pd.to_datetime(frame.index, utc=True)
    frame = frame[["open", "high", "low", "close"]].astype(float)
    # The forward OHLC cache omits volume. Use only verified overlapping raw bars.
    archive = REPORTS.parent / "data/futures/strategy_01/forward_klines.json"
    if archive.is_file():
        try:
            raw = pd.DataFrame(json.loads(archive.read_text()))
            raw.index = pd.to_datetime(raw[0], unit="ms", utc=True)
            raw = raw.reindex(frame.index)
            agrees = (raw.iloc[:, 1:5].astype(float).to_numpy() == frame.to_numpy()).all(axis=1)
            frame["volume"] = raw[5].astype(float).where(agrees)
        except (OSError, KeyError, ValueError, TypeError):
            pass
    return frame


def market_payload(frame, now, live):
    volume = frame.get("volume", pd.Series(index=frame.index, dtype=float))
    frame = frame[["open", "high", "low", "close"]]
    validate_opens(frame.open)
    latest_allowed = now if live else now - timedelta(hours=1)
    if (len(frame) < 193 or frame.index[-1] > latest_allowed or frame.isna().any().any()
            or (frame <= 0).any().any() or (frame == math.inf).any().any()
            or (frame.high < frame.max(axis=1)).any() or (frame.low > frame.min(axis=1)).any()):
        raise ValueError("Invalid hourly market history")
    closed = frame.iloc[:-1] if live else frame
    # Keep the in-progress bar out of both indicator calculations.
    adx = number(calculate_adx(closed).iloc[-1])
    up, groups = regimes(closed)
    trend = "Trending" if adx >= ADX_TRENDING else "Ranging" if adx < ADX_RANGING else "Transitioning"
    volatility = next((name.split("_")[-1] for name, mask in groups.items()
                       if name != "all" and mask.iloc[-1]), None)
    return {
        "source": "live" if live else "cache",
        "as_of": now if live else frame.index[-1] + timedelta(hours=1),
        "regime_at": closed.index[-1] + timedelta(hours=1),
        "trend": trend, "adx": adx, "volatility": volatility,
        "direction": "Bullish" if up.iloc[-1] else "Bearish",
        "volume": [v if math.isfinite(v) and v >= 0 else None for v in volume.tail(721)],
        "bars": [[int(stamp.timestamp()), *values] for stamp, *values in
                 frame.tail(721).itertuples(name=None)],
    }


def local_market():
    return market_payload(cached_candles(), datetime.now(timezone.utc), False)


def market():
    global _cache, _expiry
    with _market_lock:
        if _cache is not None and time.monotonic() < _expiry:
            return _cache
        now = datetime.now(timezone.utc)
        try:
            result = market_payload(candles(now), now, True)
        except (OSError, ValueError, KeyError, IndexError, TypeError, OverflowError):
            result = market_payload(cached_candles(), now, False)
        _cache = result
        _expiry = time.monotonic() + 12
        return result


def paper(db):
    """Read balance, ledger peak and positions in the same SQLite snapshot."""
    with closing(sqlite3.connect(db.resolve().as_uri() + "?mode=ro", uri=True, timeout=2)) as conn:
        conn.execute("BEGIN")
        cash, = conn.execute("SELECT balance FROM account WHERE id=1").fetchone()
        changes = [Decimal(amount) for amount, in conn.execute("SELECT amount FROM transactions ORDER BY rowid")]
        positions = [{"side": side, "entry": number(price), "quantity": number(qty), "stop": number(stop)}
                     for side, price, qty, stop in conn.execute(
                         "SELECT direction,entry_price,quantity_btc,stop_price FROM positions WHERE status='open'")]
        day, locked, start = conn.execute(
            "SELECT utc_day,locked,starting_equity FROM daily_risk WHERE id=1"
        ).fetchone()
    balance = peak = Decimal(cash) - sum(changes)
    for amount in changes:
        balance += amount
        peak = max(peak, balance)
    return {"cash": number(cash), "cash_peak": number(peak), "positions": positions,
            "risk_day": day, "risk_floor": number(daily_equity_floor(Decimal(start))),
            "locked": bool(locked), "transactions": len(changes)}


def breakout(now):
    root = REPORTS / "breakout_forward"
    if not (root / "history.csv").is_file():
        raise ValueError("No breakout history")
    path = root / "scores.csv"
    rows = []
    if path.exists():
        with path.open() as file:
            for row in csv.DictReader(file):
                start = datetime.fromisoformat(row["entry"])
                issued = datetime.fromisoformat(row["issued"])
                if (start < FIRST or (start - FIRST) % timedelta(days=1)
                        or not start - timedelta(hours=1) <= issued < start or issued > now
                        or (rows and start <= rows[-1]["start"])
                        or row["decision"] not in {"NO_BREAKOUT", "RESERVED", "LONG", "SHORT", "UNCONFIRMED"}
                        or row["state"] not in {"PENDING", "NO_ENTRY", "COMPLETE"}):
                    raise ValueError("Invalid breakout record")
                rows.append({"start": start, "decision": row["decision"], "state": row["state"],
                             "net": number(row["stopped_bp"]) if row["state"] == "COMPLETE" else None})
    due = max(0, (now - FIRST) // timedelta(days=1) + 1)
    missing = due - sum(row["start"] <= now for row in rows)
    last_due = FIRST + timedelta(days=due - 1)
    state = "Scheduled" if not due and not rows else "Current"
    if due and (not rows or rows[-1]["start"] < last_due):
        state = "Stale"
    pending = [row["start"] + timedelta(days=7) for row in rows if row["state"] == "PENDING"]
    next_start = FIRST + timedelta(days=due)
    if rows and rows[-1]["start"] == next_start:
        next_start += timedelta(days=1)
    return {"status": state, "missed": missing, "total": len(rows), "pending": len(pending),
            "next_outcome": min(pending, default=None), "next_start": next_start,
            "completed": sum(row["state"] == "COMPLETE" for row in rows), "recent": rows[-10:][::-1]}


def performance():
    fields = ["return_pct", "max_drawdown_pct", "trades", "wins", "final_cash", "stops", "blocked"]
    with (REPORTS / "breakout_risk/summary.csv").open() as file:
        return [{"window": row["window"], "policy": row["policy"], "last": row["last_bar"],
                 **{key: number(row[key]) for key in fields}} for row in csv.DictReader(file)]


def available(reader, *args):
    try:
        return reader(*args)
    except (OSError, ValueError, TypeError, KeyError, IndexError, OverflowError, StopIteration,
            sqlite3.Error, InvalidOperation, csv.Error):
        return None
