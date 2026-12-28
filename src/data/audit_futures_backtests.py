"""Reconcile the three saved hourly futures backtests and compare cost scenarios.

Run from the repository root with python -m src.data.audit_futures_backtests.
All scenarios reuse the same trades. None simulates a risk-sized paper account.
"""

import argparse
from pathlib import Path

import numpy as np
import pandas as pd

from .futures_inputs import FUNDING_FILE, STRATEGIES, funding_rates
from ..paper import atomic_trade_open, trade_close

KEYS = ["fold", "direction", "stop_atr", "target_atr"]


def funding_per_btc(candles, events):
    """Approximate a long's funding cash flow per BTC at each hourly open."""
    rates = funding_rates(candles, events).fillna(0)
    return -rates.to_numpy() * candles.open.to_numpy()


def fill_return_pct(entry, exit_price, side):
    """Paper fee and slippage arithmetic per unit of raw entry notional.

    Excludes the ledger's quantity-dependent eight-decimal rounding.
    """
    opened = entry * (1 + side * float(atomic_trade_open.SLIPPAGE_RATE))
    closed = exit_price * (1 - side * float(trade_close.SLIPPAGE_RATE))
    fees = opened * float(atomic_trade_open.FEE_RATE) + closed * float(trade_close.FEE_RATE)
    return 100 * (side * (closed - opened) - fees) / entry


def check_path(bars, entry, stop_distance, target_distance, side):
    """Find the first crossing in signed price space, independently of the simulators."""
    moves = side * (bars - entry)
    adverse = moves[:, 1:3].min(axis=1) <= -stop_distance
    favorable = moves[:, 1:3].max(axis=1) >= target_distance
    touched = np.flatnonzero(adverse | favorable)
    if not len(touched):
        return len(bars) - 1, bars[-1, 3], "time_exit", False
    i = touched[0]
    if moves[i, 0] <= -stop_distance:
        return i, bars[i, 0], "stop_loss", False
    if moves[i, 0] >= target_distance:
        return i, bars[i, 0], "take_profit", False
    if adverse[i]:
        return i, entry - side * stop_distance, "stop_loss", bool(favorable[i])
    return i, entry + side * target_distance, "take_profit", False


def compound(returns):
    return 100 * (np.prod(1 + np.asarray(returns) / 100) - 1)


def verify_trades(group, key, strategy, eligible, times, prices, atr, funding):
    _, direction, stop, target = key
    side = 1 if direction == "long" else -1
    # The exit bar may signal at its close. Entry is always one bar later.
    next_signal = 0
    ambiguous = []
    payments = []
    cost = 200 * (strategy.FEE_RATE + strategy.SLIPPAGE_RATE)
    for trade in group.itertuples():
        if next_signal >= len(eligible):
            raise ValueError(f"{strategy.__name__} {key}: extra or overlapping trade")
        signal = eligible[next_signal]
        entry = signal + 1
        price = prices[entry, 0]
        offset, fill, reason, both = check_path(
            prices[entry:entry + strategy.HORIZON], price,
            stop * atr[signal], target * atr[signal], side,
        )
        exit_bar = entry + offset
        if (trade.signal_timestamp != times[signal]
                or trade.entry_timestamp != times[entry]
                or trade.exit_timestamp != times[exit_bar]
                or trade.exit_reason != reason):
            raise ValueError(f"{strategy.__name__} {key}: trade timing or exit mismatch at {times[signal]}")
        gross = 100 * side * (fill / price - 1)
        np.testing.assert_allclose(
            [trade.entry_price, trade.atr, trade.exit_price,
             trade.gross_return_pct, trade.net_return_pct],
            [price, atr[signal], fill, gross, gross - cost],
            rtol=1e-11, atol=1e-10, err_msg=f"{strategy.__name__} {key} at {times[signal]}",
        )
        # Payment precedes orders at the hour boundary, including gap exits.
        payments.append(100 * side * (funding[exit_bar] - funding[entry]) / price)
        ambiguous.append(both)
        next_signal = eligible.searchsorted(exit_bar)
    if next_signal < len(eligible):
        raise ValueError(f"{strategy.__name__} {key}: missing eligible trades")
    return np.array(payments), np.array(ambiguous)


def audit_strategy(name, strategy, events):
    df = strategy.generate_signals(strategy.load_data())
    times = pd.DatetimeIndex(df.timestamp)
    prices = df[["open", "high", "low", "close"]].to_numpy()
    atr = df.atr_14.to_numpy()
    funding = funding_per_btc(df, events).cumsum()
    trades = pd.read_csv(strategy.TRADES_FILE, parse_dates=[
        "signal_timestamp", "entry_timestamp", "exit_timestamp"
    ])
    summary = pd.read_csv(strategy.SUMMARY_FILE).set_index(KEYS)
    if not summary.index.is_unique or not np.isfinite(summary.to_numpy()).all():
        raise ValueError(f"{name}: duplicate or invalid summary")
    groups = {k: g for k, g in trades.groupby(KEYS, sort=False, dropna=False)}
    records = []
    start = int(len(df) * strategy.INITIAL_TRAIN_FRACTION)
    size = (len(df) - start) // strategy.N_SPLITS
    for fold in range(1, strategy.N_SPLITS + 1):
        end = start + size if fold < strategy.N_SPLITS else len(df)
        for direction, side in (("long", 1), ("short", -1)):
            signals = np.flatnonzero(df[f"{direction}_signal"].to_numpy()[start:end]) + start
            eligible = signals[signals + strategy.HORIZON < end]
            if not len(eligible):
                continue
            for stop, target in strategy.EXIT_COMBINATIONS:
                key = (fold, direction, stop, target)
                if key not in groups or key not in summary.index:
                    raise ValueError(f"{name} {key}: missing trade group or summary")
                group = groups.pop(key)
                payments, ambiguous = verify_trades(
                    group, key, strategy, eligible, times, prices, atr, funding
                )
                gross = group.gross_return_pct.to_numpy()
                net = group.net_return_pct.to_numpy()
                saved = summary.loc[key]
                np.testing.assert_allclose(
                    [saved.total_trades, saved.wins, saved.win_rate_pct, saved.average_return_pct,
                     saved.median_return_pct, saved.total_return_pct],
                    [len(net), (net > 0).sum(), 100 * (net > 0).mean(), net.mean(),
                     np.median(net), compound(net)], rtol=0, atol=0.000051,
                )
                equity = np.r_[1.0, np.cumprod(1 + net / 100)]
                drawdown = 100 * (equity / np.maximum.accumulate(equity) - 1).min()
                entry = group.entry_price.to_numpy()
                fills = fill_return_pct(entry, group.exit_price.to_numpy(), side)
                stop_price = entry - side * stop * group.atr.to_numpy()
                stop_risk = -fill_return_pct(entry, stop_price, side) / 100
                # Optimistic alternative only when the order of hits is unknowable.
                target_first = net.copy()
                target_first[ambiguous] += (
                    100 * (stop + target) * group.atr.to_numpy()[ambiguous] / entry[ambiguous]
                )
                records.append({
                    "strategy": name, **dict(zip(KEYS, key)), "trades": len(group),
                    "both_hit": int(ambiguous.sum()),
                    "over_risk_at_1x": int((stop_risk > float(atomic_trade_open.MAX_RISK_FRACTION)).sum()),
                    "mean_gross_pct": gross.mean(), "mean_net_pct": net.mean(),
                    "gross_pct": compound(gross),
                    "cost_10bp_pct": compound(gross - 0.10),
                    "target_first_pct": compound(target_first),
                    "fees_only_pct": compound(gross - 200 * strategy.FEE_RATE),
                    "net_pct": compound(net), "paper_fills_pct": compound(fills),
                    "with_funding_pct": compound(fills + payments),
                    "funding_sum_pct": sum(payments),
                    "saved_drawdown_pct": saved.maximum_drawdown_pct,
                    "drawdown_pct": drawdown,
                })
        start = end
    if groups or len(records) != len(summary) or not records:
        raise ValueError(f"{name}: unexpected or missing configurations")
    return pd.DataFrame(records)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--csv", type=Path, help="Save per-fold diagnostics in a new CSV")
    args = parser.parse_args()
    events = pd.read_csv(FUNDING_FILE)
    results = pd.concat(
        [audit_strategy(name, model, events) for name, model in STRATEGIES.items()],
        ignore_index=True,
    )
    for name, group in results.groupby("strategy", sort=False):
        print(f"{name}: {group.trades.sum()} trades across {len(group)} fold results")
        for scenario in (
            "gross_pct", "cost_10bp_pct", "fees_only_pct", "net_pct",
            "target_first_pct", "paper_fills_pct", "with_funding_pct",
        ):
            totals = group.groupby(KEYS[1:])[scenario].agg(compound)
            print(f"  {scenario}: {(group[scenario] > 0).sum()} positive folds, "
                  f"{(totals > 0).sum()}/{len(totals)} positive configurations")
        diff = (group.saved_drawdown_pct - group.drawdown_pct).abs()
        print(f"  Drawdown discrepancies beyond rounding: {(diff > 0.000051).sum()}")
        print(f"  Both levels touched: {group.both_hit.sum()}, "
              f"above paper stop budget at 1x: {group.over_risk_at_1x.sum()}")
    if args.csv:
        args.csv.parent.mkdir(parents=True, exist_ok=True)
        results.to_csv(args.csv, index=False, mode="x")


if __name__ == "__main__":
    main()
