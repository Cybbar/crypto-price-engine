"""Offline hourly retest and failure exits on the original daily breakout schedule."""

import argparse
from pathlib import Path

import numpy as np
import pandas as pd

from .daily_breakout import review, score
from .order_flow_inputs import load_history
from .signal_study import SPLIT
from .volatility_forecast import HOUR
from ..paper.entry_costs import FEE_RATE, SLIPPAGE_RATE


def timing(bars, start, expiry, side, level):
    # A candle timestamp is its opening time. Allow an extra hour after close.
    search = bars.loc[start - HOUR:start + 22 * HOUR]
    touched = search.low <= level if side == 1 else search.high >= level
    hits = search.index[touched & (side * (search.close - level) > 0)]
    if hits.empty:
        return pd.NaT, pd.NaT
    entry = hits[0] + 2 * HOUR
    return entry, failure_exit(bars, entry, expiry, side, level)


def failure_exit(bars, entry, expiry, side, level):
    """A failure on the candle opening at T can first exit at T + 2 hours."""
    closes = bars.close.loc[entry:expiry - 3 * HOUR]
    failures = closes.index[side * (closes - level) < 0]
    return failures[0] + 2 * HOUR if len(failures) else expiry


def net_bp(bars, entry, exit_time, side):
    window = bars.loc[entry:exit_time]
    price = window.open.iloc[0]
    slip, fee = float(SLIPPAGE_RATE), float(FEE_RATE)
    first = price * (1 + side * slip)
    last = window.open.iloc[-1] * (1 - side * slip)
    paid = (window.open * window.funding).iloc[1:].sum()
    return 10000 * (side * (last - first - paid) - fee * (first + last)) / price


def replay(bars):
    if (not np.array_equal(bars.funding.notna(), bars.index.hour % 8 == 0)
            or not np.isfinite(bars.funding.dropna()).all()):
        raise ValueError("Incomplete funding history")
    rows = []
    for start, event in score(bars).iterrows():
        level = event.upper if event.side == 1 else event.lower
        entry = exit_time = pd.NaT
        held = full = 0.
        base = event.candidate_bp
        if event.confirmed:
            if not np.isclose(net_bp(bars, start, event.exit, event.side), base, atol=1e-7, rtol=0):
                raise ArithmeticError("Baseline mismatch")
            entry, exit_time = timing(bars, start, event.exit, event.side, level)
            if pd.notna(entry):
                held = net_bp(bars, entry, event.exit, event.side)
                full = net_bp(bars, entry, exit_time, event.side)
        rows.append(dict(start=start, side=event.side, level=level, trend=event.confirmed,
                         expiry=event.exit, entry=entry, exit=exit_time,
                         baseline_bp=base, held_bp=held, full_bp=full,
                         skip_bp=-base if pd.isna(entry) else 0.,
                         delay_bp=held - base if pd.notna(entry) else 0.,
                         early_exit_bp=full - held, difference_bp=full - base))
    return pd.DataFrame(rows).set_index("start")


def summarize(events, index):
    rows = []
    groups = {"all": events, "early": events.loc[events.index < SPLIT],
              "late": events.loc[events.index >= SPLIT],
              "long": events.loc[events.side == 1], "short": events.loc[events.side == -1]}
    for sample, group in groups.items():
        for policy in ("baseline", "held", "full"):
            taken = group.trend if policy == "baseline" else group.entry.notna()
            values = group[policy + "_bp"]
            trades = values[taken]
            rows.append(dict(sample=sample, policy=policy, opportunities=len(group),
                             trades=len(trades), months=trades.index.strftime("%Y-%m").nunique(),
                             wins=int((trades > 0).sum()), worst_bp=trades.min(),
                             per_trade_bp=trades.mean(), per_opportunity_bp=values.mean(),
                             difference_bp=(values - group.baseline_bp).mean(),
                             trimmed_bp=values.drop(trades.nlargest(3).index).mean()))
    summary = pd.DataFrame(rows)
    # Adapt only the column names required by the original paired review.
    paired = events.assign(confirmed=events.entry.notna(), net_bp=events.full_bp,
                           candidate_bp=events.full_bp)
    candidate = summary.loc[summary.policy == "full"].assign(policy="confirmed")
    result = review(paired, candidate, index)
    result.update(events[["skip_bp", "delay_bp", "early_exit_bp"]].mean().to_dict())
    result["early_exits"] = int((events.exit < events.expiry).sum())
    return summary, pd.DataFrame([result])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True, help="New report directory")
    args = parser.parse_args()
    if args.output.exists():
        parser.error("Choose an unused output directory")
    bars, _ = load_history()
    bars = bars.loc[:"2026-12-27"]
    events = replay(bars)
    summary, decision = summarize(events, bars.index)
    args.output.mkdir(parents=True)
    events.to_csv(args.output / "events.csv")
    summary.to_csv(args.output / "summary.csv", index=False)
    decision.to_csv(args.output / "review.csv", index=False)
    print(summary.round(2).to_string(index=False))
    print(decision.round(2).to_string(index=False))


if __name__ == "__main__":
    main()
