"""Offline comparison of hourly failure exits with seven-day expiry on identical entries."""

import argparse
from pathlib import Path

import numpy as np
import pandas as pd

from .daily_breakout import review, score
from .multitimeframe import failure_exit, net_bp
from .order_flow_inputs import load_history
from .signal_study import SPLIT
from .volatility_forecast import HOUR


def replay(bars):
    if (not np.array_equal(bars.funding.notna(), bars.index.hour % 8 == 0)
            or not np.isfinite(bars.funding.dropna()).all()):
        raise ValueError("Incomplete funding history")
    if not np.isfinite(bars[["high", "low", "close"]]).all().all():
        raise ValueError("Incomplete candles")
    rows = []
    for start, event in score(bars).iterrows():
        level = event.upper if event.side == 1 else event.lower
        exit_time = pd.NaT
        candidate = 0.
        baseline = event.candidate_bp
        if event.confirmed:
            check = net_bp(bars, start, event.exit, event.side)
            if not np.isclose(check, baseline, atol=1e-7, rtol=0):
                raise ArithmeticError("Original expiry failed reconciliation")
            exit_time = failure_exit(bars, start, event.exit, event.side, level)
            candidate = (baseline if exit_time == event.exit
                         else net_bp(bars, start, exit_time, event.side))
        early = event.confirmed and exit_time < event.exit
        rows.append(dict(start=start, confirmed=event.confirmed, side=event.side, level=level,
                         expiry=event.exit, exit=exit_time, early=early,
                         failure_close=exit_time - HOUR if early else pd.NaT,
                         baseline_bp=baseline, candidate_bp=candidate,
                         difference_bp=candidate - baseline))
    return pd.DataFrame(rows).set_index("start")


def summarize(events, index):
    groups = {"all": events, "early": events.loc[events.index < SPLIT],
              "late": events.loc[events.index >= SPLIT],
              "long": events.loc[events.side == 1], "short": events.loc[events.side == -1]}
    rows = []
    for label, group in groups.items():
        taken = group.loc[group.confirmed]
        for policy, column in (("expiry", "baseline_bp"), ("hourly", "candidate_bp")):
            net = taken[column]
            end = taken.expiry if policy == "expiry" else taken.exit
            rows.append(dict(sample=label, policy=policy, opportunities=len(group),
                             trades=len(taken), months=taken.index.strftime("%Y-%m").nunique(),
                             wins=int((net > 0).sum()), mean_hours=((end - taken.index) / HOUR).mean(),
                             per_trade_bp=net.mean(), per_opportunity_bp=group[column].mean(),
                             worst_bp=net.min(), worst_five_mean_bp=net.nsmallest(5).mean(),
                             trimmed_bp=group[column].drop(net.nlargest(3).index).mean(),
                             difference_bp=(group[column] - group.baseline_bp).mean()))
    summary = pd.DataFrame(rows)
    # The shared review uses net_bp to identify the candidate's three best trades.
    candidate = summary.loc[summary.policy == "hourly"].assign(policy="confirmed")
    result = review(events.assign(net_bp=events.candidate_bp), candidate, index)
    early = events.loc[events.early]
    result.update(early_exits=len(early), helped=int((early.difference_bp > 0).sum()),
                  hurt=int((early.difference_bp < 0).sum()),
                  win_to_loss=int(((early.baseline_bp > 0) & (early.candidate_bp < 0)).sum()),
                  loss_to_win=int(((early.baseline_bp < 0) & (early.candidate_bp > 0)).sum()))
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
