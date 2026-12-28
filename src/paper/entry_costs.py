"""Decimal entry calculations shared by the SQLite account and historical replay."""

from dataclasses import dataclass
from decimal import Decimal, ROUND_DOWN, ROUND_HALF_UP

from .trade_close import FEE_RATE, PRECISION, SLIPPAGE_RATE, positive_decimal

MAX_LEVERAGE = Decimal("3")
MAX_RISK_FRACTION = Decimal("0.005")


@dataclass(frozen=True)
class EntryQuote:
    quantity: Decimal
    fill: Decimal
    notional: Decimal
    fee: Decimal
    stop_loss: Decimal


@dataclass(frozen=True)
class EntryPrices:
    fill: Decimal
    stop_fill: Decimal

    def quote(self, quantity):
        quantity = positive_decimal(quantity, "quantity")
        notional = self.fill * quantity
        fee = (notional * FEE_RATE).quantize(PRECISION, rounding=ROUND_HALF_UP)
        stop_fee = (self.stop_fill * quantity * FEE_RATE).quantize(
            PRECISION, rounding=ROUND_HALF_UP
        )
        loss = abs(self.fill - self.stop_fill) * quantity + fee + stop_fee
        return EntryQuote(quantity, self.fill, notional, fee, loss)

    def size(self, balance, step):
        """Round down to whole simulation lots. Return None if even one is too large."""
        balance = positive_decimal(balance, "balance")
        step = positive_decimal(step, "quantity step")
        unit_loss = abs(self.fill - self.stop_fill) + (self.fill + self.stop_fill) * FEE_RATE
        budget = balance * MAX_RISK_FRACTION
        exposure = balance * MAX_LEVERAGE
        quantity = min(budget / unit_loss, exposure / self.fill)
        lots = (quantity / step).to_integral_value(rounding=ROUND_DOWN)
        if not lots:
            return None
        quote = self.quote(lots * step)
        # Two separately rounded fees can push a boundary case over budget.
        if quote.stop_loss > budget or quote.notional > exposure:
            lots = min(lots - 1, ((budget - PRECISION) / (unit_loss * step))
                       .to_integral_value(rounding=ROUND_DOWN))
            if lots <= 0:
                return None
            quote = self.quote(lots * step)
        if quote.stop_loss > budget or quote.notional > exposure or quote.fee >= balance:
            raise ArithmeticError("Calculated size exceeds paper limits")
        return quote


def entry_prices(direction, market_entry, stop):
    market_entry = positive_decimal(market_entry, "entry price")
    stop = positive_decimal(stop, "stop price")
    if direction == "long":
        if stop >= market_entry:
            raise ValueError("Long stop must be below the entry price.")
        return EntryPrices(market_entry * (1 + SLIPPAGE_RATE), stop * (1 - SLIPPAGE_RATE))
    if direction == "short":
        if stop <= market_entry:
            raise ValueError("Short stop must be above the entry price.")
        return EntryPrices(market_entry * (1 - SLIPPAGE_RATE), stop * (1 + SLIPPAGE_RATE))
    raise ValueError("Direction must be long or short.")
