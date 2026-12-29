"""Replay BTC perpetual signals on one simulated account, in UTC order."""

from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP

import numpy as np
import pandas as pd

from .futures_inputs import funding_rates
from ..paper.entry_costs import EntryQuote, entry_prices
from ..paper.paper_stop_loss import stop_triggered
from ..paper.sqlite_daily_risk import daily_equity_floor
from ..paper.trade_close import PRECISION, calculate_trade_close, positive_decimal

ZERO = Decimal("0")
BTC_STEP = Decimal("0.00000001")  # Simulation precision, not exchange lot metadata.


@dataclass(frozen=True, slots=True)
class Bar:
    timestamp: pd.Timestamp
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    atr: Decimal
    signal: str | None
    funding_rate: Decimal | None


def prepare_bars(frame, events):
    """Validate continuous UTC bars and join actual funding events, never forward-fill."""
    times = pd.DatetimeIndex(frame.timestamp)
    if (len(times) < 2 or times.tz is None or times.hasnans
            or not times.equals(times.floor("h"))
            or not ((times[1:] - times[:-1]) == pd.Timedelta(hours=1)).all()):
        raise ValueError("Expected continuous hourly timestamps with a timezone")
    times = times.tz_convert("UTC")
    prices = frame[["open", "high", "low", "close", "atr_14"]]
    if (not np.isfinite(prices.to_numpy()).all() or (prices <= 0).any().any()
            or (prices.high < prices[["open", "low", "close"]].max(axis=1)).any()
            or (prices.low > prices[["open", "high", "close"]].min(axis=1)).any()):
        raise ValueError("Invalid OHLC or ATR")
    signals = frame[["long_signal", "short_signal"]]
    if (not all(pd.api.types.is_bool_dtype(t) for t in signals.dtypes)
            or signals.isna().any().any() or signals.all(axis=1).any()):
        raise ValueError("Expected unambiguous boolean long and short signals")
    rates = funding_rates(frame.assign(timestamp=times), events)
    return [
        Bar(time, *(Decimal(str(p)) for p in values),
            "long" if long_signal else "short" if short_signal else None,
            None if pd.isna(rate) else Decimal(str(rate)))
        for time, values, (long_signal, short_signal), rate in zip(
            times, prices.itertuples(index=False, name=None),
            signals.itertuples(index=False, name=None), rates, strict=True
        )
    ]


@dataclass
class Position:
    id: int
    direction: str
    signal_time: pd.Timestamp
    entry: Bar
    quote: EntryQuote
    stop: Decimal
    target: Decimal | None
    cash_before: Decimal
    funding: Decimal = ZERO
    bars: int = 0
    trailing_stop: Decimal | None = None

    @property
    def side(self):
        return 1 if self.direction == "long" else -1

    def unrealized(self, price):
        return self.side * (price - self.quote.fill) * self.quote.quantity

    def charge_funding(self, bar):
        if bar.funding_rate is None:
            return ZERO
        amount = (-self.side * bar.open * self.quote.quantity * bar.funding_rate).quantize(
            PRECISION, rounding=ROUND_HALF_UP
        )
        self.funding += amount
        return amount

    def exit_at(self, bar, last, horizon, trail_atr=None):
        """Resolve gaps first. An ambiguous intrabar crossing hits the stop first."""
        self.bars += 1
        stop = self.trailing_stop if self.trailing_stop is not None else self.stop
        if stop_triggered(self.direction, stop, bar.open):
            return "stop_loss", bar.open
        if self.target is not None and self.side * (bar.open - self.target) >= 0:
            return "take_profit", bar.open
        adverse, favorable = (bar.low, bar.high) if self.side == 1 else (bar.high, bar.low)
        if stop_triggered(self.direction, stop, adverse):
            return "stop_loss", stop
        if self.target is not None:
            if self.side * (favorable - self.target) >= 0:
                return "take_profit", self.target
        if (self.target is not None or trail_atr is not None) and self.bars >= horizon:
            return "time_exit", bar.close
        if last:
            return "end_of_data", bar.close
        if trail_atr is not None:
            # The current close and ATR become available after this bar's crossings.
            candidate = bar.close - self.side * trail_atr * bar.atr
            if self.side * (candidate - stop) > 0:
                self.trailing_stop = candidate
        return None

    def settle(self, bar, reason, price, cash):
        result = calculate_trade_close({
            "id": self.id, "direction": self.direction,
            "entry_price": self.quote.fill, "quantity_btc": self.quote.quantity,
        }, price)
        # SQLite rounds the two ledger entries separately before updating cash.
        pnl = Decimal(result["realized_pnl_usdt"])
        fee = Decimal(result["closing_fee_usdt"])
        balance = cash + pnl - fee
        return {
            "id": self.id, "direction": self.direction,
            "signal_bar": self.signal_time, "entry_bar": self.entry.timestamp,
            "exit_bar": bar.timestamp, "bars": self.bars, "exit_reason": reason,
            "entry_price": self.entry.open, "entry_fill": self.quote.fill,
            "stop_price": self.stop, "target_price": self.target,
            "final_stop_price": self.trailing_stop if self.trailing_stop is not None else self.stop,
            "exit_price": price, "exit_fill": result["filled_exit_price"],
            "quantity_btc": self.quote.quantity, "estimated_stop_loss": self.quote.stop_loss,
            "cash_before": self.cash_before, "opening_fee": self.quote.fee,
            "closing_fee": fee, "funding": self.funding, "realized_pnl": pnl,
            "net_pnl": balance - self.cash_before, "cash_after": balance,
        }


def try_open(number, signal, bar, cash, floor, stop_atr, target_atr, step, scale=Decimal(1)):
    if not scale.is_finite() or not ZERO <= scale <= 1:
        raise ValueError("Entry scale must be finite and between zero and one")
    if scale == 0:
        return None, "risk_block"
    side = 1 if signal.signal == "long" else -1
    stop = bar.open - side * signal.atr * stop_atr
    target = bar.open + side * signal.atr * target_atr if target_atr is not None else None
    if stop <= 0 or (target is not None and target <= 0):
        return None, "invalid_levels"
    # Scale both sizing limits while preserving actual cash for the daily floor and ledger.
    quote = entry_prices(signal.signal, bar.open, stop).size(cash * scale, step)
    if quote is None:
        return None, "below_lot"
    if quote.stop_loss >= cash - floor:
        return None, "daily_budget"
    return Position(number, signal.signal, signal.timestamp, bar, quote, stop, target, cash), "opened"


@dataclass
class Replay:
    summary: dict
    trades: list
    equity: list


def run_account(bars, stop_atr, target_atr=None, *, initial_cash="1000",
                quantity_step=BTC_STEP, horizon=24, trail_atr=None, cooldown=0,
                entry_scale=None, exit_at_open=False):
    """Scale entries by entry_scale(start, cash, prior_peak) if supplied.

    With exit_at_open, a fixed stop expires at the open after horizon full bars.
    """
    initial = positive_decimal(initial_cash, "starting cash")
    step = positive_decimal(quantity_step, "quantity step")
    stop_atr = positive_decimal(stop_atr, "stop ATR")
    if target_atr is not None:
        target_atr = positive_decimal(target_atr, "target ATR")
    if trail_atr is not None:
        trail_atr = positive_decimal(trail_atr, "trailing ATR")
        if target_atr is not None:
            raise ValueError("Choose a target or a trailing stop")
    if not isinstance(cooldown, int) or cooldown < 0:
        raise ValueError("Cooldown must be a nonnegative number of hours")
    if exit_at_open and (target_atr is not None or trail_atr is not None):
        raise ValueError("Open expiry requires a fixed stop without a target")
    if len(bars) < 2 or not isinstance(horizon, int) or horizon < 1:
        raise ValueError("Expected at least two bars and a positive integer horizon")

    cash = peak = initial
    risk_day = bars[0].timestamp.date()
    floor = daily_equity_floor(initial)
    locked = False
    eligible_at = 0
    position = previous = None
    trades, equity = [], []
    for i, bar in enumerate(bars):
        payment = ZERO
        expired_id = None
        if position is not None:
            # Funding belongs to the carried position even when it expires now.
            payment = position.charge_funding(bar)
            cash += payment
            if exit_at_open and position.bars == horizon:
                expired_id = position.id
                crossed = stop_triggered(position.direction, position.stop, bar.open)
                trade = position.settle(bar, "stop_loss" if crossed else "time_exit", bar.open, cash)
                trades.append(trade)
                cash = trade["cash_after"]
                locked = locked or cash <= floor
                position = None
                # This hour has not elapsed yet, so zero cooldown allows a new entry.
                eligible_at = i + cooldown

        # Reconcile a stale day only when flat. Never reset during an overnight hold.
        if position is None and risk_day != bar.timestamp.date() and cash > 0:
            risk_day = bar.timestamp.date()
            floor = daily_equity_floor(cash)
            locked = False

        action = None
        scale = None
        if position is not None:
            if previous.signal:
                action = "occupied"
        elif previous and previous.signal:
            if locked or cash <= floor:
                action = "locked"
            elif i < eligible_at:
                action = "cooldown"
            else:
                scale = (Decimal(1) if entry_scale is None else
                         Decimal(str(entry_scale(bar.timestamp, cash, peak))))
                position, action = try_open(
                    len(trades) + 1, previous, bar, cash, floor, stop_atr, target_atr, step, scale
                )
                if position:
                    cash -= position.quote.fee

        active_id = position.id if position else None
        if position:
            if cash + position.unrealized(bar.open) <= floor:
                locked = True
            exit_order = position.exit_at(bar, i == len(bars) - 1, horizon, trail_atr)
            if exit_order:
                trade = position.settle(bar, *exit_order, cash)
                trades.append(trade)
                cash = trade["cash_after"]
                position = None
                eligible_at = i + 1 + cooldown

        marked = cash + (position.unrealized(bar.close) if position else ZERO)
        locked = locked or marked <= floor
        peak = max(peak, marked)
        equity.append({
            "bar": bar.timestamp, "trade_id": active_id, "entry_action": action,
            "funding": payment, "cash": cash, "equity": marked,
            "drawdown_pct": 100 * (marked / peak - 1),
            "risk_day": risk_day, "daily_floor": floor, "locked": locked,
            "open_at_close": position is not None,
        })
        if entry_scale is not None or exit_at_open:
            equity[-1]["entry_scale"] = scale
        if exit_at_open:
            equity[-1]["expired_trade_id"] = expired_id
        previous = bar

    fees = sum((t["opening_fee"] + t["closing_fee"] for t in trades), ZERO)
    funding = sum((t["funding"] for t in trades), ZERO)
    pnl = sum((t["realized_pnl"] for t in trades), ZERO)
    if position or cash != initial + pnl + funding - fees:
        raise ArithmeticError("Unreconciled account at end of replay")
    terminal_pnl = sum((t["net_pnl"] for t in trades if t["exit_reason"] == "end_of_data"), ZERO)
    policy = "bracket" if target_atr is not None else "stop_only"
    if trail_atr is not None:
        policy = "trailing"
    if exit_at_open:
        policy = "stop_and_open_expiry"
    summary = {
        "first_bar": bars[0].timestamp, "last_bar": bars[-1].timestamp,
        "exit_policy": policy,
        "stop_atr": stop_atr, "target_atr": target_atr,
        "horizon_hours": horizon if policy != "stop_only" else None,
        "trail_atr": trail_atr, "cooldown_hours": cooldown,
        "cooldown_blocks": sum(row["entry_action"] == "cooldown" for row in equity),
        "quantity_step": step, "initial_cash": initial, "final_cash": cash,
        "return_pct": 100 * (cash / initial - 1),
        "max_drawdown_pct": min(row["drawdown_pct"] for row in equity),
        "realized_pnl": pnl, "fees": fees, "funding": funding,
        "trades": len(trades), "wins": sum(t["net_pnl"] > 0 for t in trades),
        "terminal_exits": sum(t["exit_reason"] == "end_of_data" for t in trades),
        "terminal_trade_net_pnl": terminal_pnl,
        "locked_days": len({row["risk_day"] for row in equity if row["locked"]}),
        "daily_blocks": sum(row["entry_action"] in ("daily_budget", "locked") for row in equity),
        "occupied_signals": sum(row["entry_action"] == "occupied" for row in equity),
        "size_blocks": sum(row["entry_action"] in ("below_lot", "invalid_levels") for row in equity),
    }
    return Replay(summary, trades, equity)
