"""Paired offline exit comparison for the existing next-day breakout entries."""

import argparse
from pathlib import Path

import numpy as np
import pandas as pd

from .build_futures_features import calculate_atr
from .order_flow_inputs import load_history
from .selective_breakout import DAY, score
from .signal_study import SPLIT
from ..paper.entry_costs import FEE_RATE, SLIPPAGE_RATE

POLICIES = ("time", "fixed", "bracket", "trailing")


def simulate(window, side, risk, policy):
    """Use 24 hourly candles and only the open and funding at expiration."""
    if (policy not in POLICIES or side not in (-1, 1) or len(window) != 25
            or not np.isfinite(risk) or risk <= 0):
        raise ValueError("Invalid exit inputs")
    entry = window.open.iloc[0]
    stop = entry - side * risk
    target = entry + side * 2 * risk
    payments = 0.
    ambiguous = False
    for hour, bar in enumerate(window.itertuples()):
        if hour and pd.notna(bar.funding):
            payments += bar.open * bar.funding
        if hour == 24:
            price, reason = bar.open, "time"
            break
        if policy == "time":
            continue
        adverse, favorable = (bar.low, bar.high) if side == 1 else (bar.high, bar.low)
        if side * (bar.open - stop) <= 0:
            price, reason = bar.open, "stop"
            break
        if policy == "bracket" and side * (bar.open - target) >= 0:
            price, reason = target, "target"
            break
        hit_target = policy == "bracket" and side * (favorable - target) >= 0
        if side * (adverse - stop) <= 0:
            ambiguous = hit_target
            price, reason = stop, "stop"
            break
        if hit_target:
            price, reason = target, "target"
            break
        if policy == "trailing":
            stop = side * max(side * stop, side * favorable - risk)

    slip, fee = float(SLIPPAGE_RATE), float(FEE_RATE)
    buy_in = entry * (1 + side * slip)
    close_out = price * (1 - side * slip)
    gross = side * (price - entry)
    funding = -side * payments
    costs = slip * (entry + price) + fee * (buy_in + close_out)
    bp = 10000 / entry
    return dict(exit_bar=bar.Index, reason=reason, ambiguous=ambiguous, exit_price=price,
                gross_bp=gross * bp, funding_bp=funding * bp, cost_bp=costs * bp,
                net_bp=(gross + funding - costs) * bp)


def replay(bars, events):
    days = bars.resample("D").agg({"high": "max", "low": "min", "close": "last"})
    atr = calculate_atr(days)
    rows = []
    for t, event in events.loc[events.confirmed].iterrows():
        risk = atr.at[t.normalize() - DAY] / 2
        window = bars.loc[t:t + DAY]
        for policy in POLICIES:
            result = simulate(window, event.side, risk, policy)
            if policy == "time" and not np.isclose(result["net_bp"], event.net_bp, atol=1e-7, rtol=0):
                raise ArithmeticError("Original time exit did not reconcile")
            rows.append(dict(entry=t, side=event.side, policy=policy, risk=risk,
                             entry_price=window.open.iloc[0], **result))
    if not rows:
        raise ValueError("No selected trades")
    return pd.DataFrame(rows).set_index("entry")


def intervals(trades, index):
    net = trades.pivot(columns="policy", values="net_bp").loc[:, list(POLICIES)]
    if not np.isfinite(net).all().all():
        raise ValueError("Incomplete policy pairs")
    diff = net.iloc[:, 1:].sub(net.time, axis=0)
    months = pd.date_range(index[0].replace(day=1).normalize(), index[-1], freq="MS")
    totals = diff.assign(count=1).resample("MS").sum().reindex(months, fill_value=0)
    draws = np.random.default_rng(20261229).integers(len(months), size=(10000, len(months)))
    sums = totals.to_numpy()[draws].sum(axis=1)
    tail = .025 / len(diff.columns)
    bounds = (np.quantile(sums[:, :-1] / sums[:, -1:], [tail, 1-tail], axis=0)
              if (sums[:, -1] > 0).all() else np.full((2, len(diff.columns)), np.nan))
    return pd.DataFrame(bounds.T, columns=["low_bp", "high_bp"], index=diff.columns)


def summarize(trades, events, index):
    rows = []
    samples = {"all": events, "early": events.loc[events.index < SPLIT],
               "late": events.loc[events.index >= SPLIT],
               "long": events.loc[events.side == 1], "short": events.loc[events.side == -1]}
    for sample, group in samples.items():
        subset = trades.loc[trades.index.isin(group.index)]
        for policy in POLICIES:
            part = subset.loc[subset.policy == policy]
            net = part.net_bp
            rows.append(dict(
                sample=sample, policy=policy, opportunities=len(group), trades=len(net),
                win_pct=100 * (net > 0).mean(), mean_win_bp=net[net > 0].mean(),
                mean_loss_bp=net[net < 0].mean(), worst_bp=net.min(), net_bp=net.mean(),
                per_opportunity_bp=net.sum() / len(group) if len(group) else np.nan,
                change_bp=(net - group.net_bp.loc[net.index]).mean(),
                trimmed_bp=net.sort_values().iloc[:-3].mean(),
                stops=int((part.reason == "stop").sum()), targets=int((part.reason == "target").sum()),
                expiries=int((part.reason == "time").sum()), ambiguous=int(part.ambiguous.sum()),
            ))
    summary = pd.DataFrame(rows)
    review = intervals(trades, index)
    overall = summary.loc[summary["sample"] == "all"].set_index("policy")
    periods = summary.loc[summary["sample"].isin(["early", "late"])]
    for policy in review.index:
        both = periods.loc[periods.policy == policy, ["net_bp", "change_bp"]]
        review.loc[policy, "improved"] = bool(
            review.at[policy, "low_bp"] > 0 and (both > 0).all().all()
            and overall.at[policy, "trimmed_bp"] > 0
            and overall.at[policy, "worst_bp"] >= overall.at["time", "worst_bp"])
    return summary, review


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True, help="New report directory")
    args = parser.parse_args()
    if args.output.exists():
        parser.error("Choose an unused output directory")
    bars, _ = load_history()
    bars = bars.loc[:"2026-12-27"]
    events = score(bars)
    trades = replay(bars, events)
    summary, review = summarize(trades, events, bars.index)
    args.output.mkdir(parents=True)
    trades.to_csv(args.output / "trades.csv")
    summary.to_csv(args.output / "summary.csv", index=False)
    review.to_csv(args.output / "review.csv", index_label="policy")
    print(summary.head(12).round(2).to_string(index=False))
    print(review.round(2))


if __name__ == "__main__":
    main()
