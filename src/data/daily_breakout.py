"""Offline comparison of daily breakouts with and without trend confirmation."""

import argparse
from pathlib import Path

import numpy as np
import pandas as pd

from .order_flow_inputs import load_history
from .order_flow_study import outcomes
from .signal_study import SPLIT
from .volatility_forecast import HOUR, validate_opens

HOLD = 168


def spread(closes):
    fast = closes.ewm(span=20, adjust=False, min_periods=20).mean()
    slow = closes.ewm(span=50, adjust=False, min_periods=50).mean()
    return fast - slow


def daily_features(bars):
    """At 01:00 use candles through the previous day's 23:00 opening hour."""
    validate_opens(bars.open)
    if bars.index[0].hour != 0:
        raise ValueError("Expected a midnight start for the first complete UTC day")
    days = bars.resample("D").agg({"high": "max", "low": "min", "close": "last"})
    days = days.iloc[:len(bars) // 24].copy()
    days["upper"] = days.high.shift().rolling(20).max()
    days["lower"] = days.low.shift().rolling(20).min()
    days["daily_spread"] = spread(days.close)
    four = spread(bars.close[bars.index.hour % 4 == 3])
    days["four_hour_spread"] = four.reindex(days.index + 23 * HOUR).to_numpy()
    days["side"] = np.select([days.close > days.upper, days.close < days.lower], [1, -1], 0)
    days["confirmed"] = ((days.daily_spread * days.side > 0)
                         & (days.four_hour_spread * days.side > 0))
    days.index = (days.index + 25 * HOUR).rename("entry")
    return days.dropna()


def signals(bars):
    days = daily_features(bars)
    return days.loc[days.side != 0]


def schedule(candidates, last):
    """Reserve each full interval even when the candidate would stay flat."""
    selected = []
    available = None
    for start in candidates.index:
        end = start + HOLD * HOUR
        if end > last or start < SPLIT <= end:
            continue
        if available is None or start >= available:
            selected.append(start)
            available = end
    return candidates.loc[selected].copy()


def score(bars):
    events = schedule(signals(bars), bars.index[-1])
    if events.empty:
        raise ValueError("No complete breakout opportunities")
    result = outcomes(bars, HOLD).loc[events.index]
    events["exit"] = events.index + HOLD * HOUR
    events["entry_open"] = bars.open.loc[events.index]
    events["exit_open"] = bars.open.loc[events.exit].to_numpy()
    events["gross_bp"] = 10000 * events.side * (events.exit_open / events.entry_open - 1)
    before_cost = events.side * result.target_bp
    events["funding_bp"] = before_cost - events.gross_bp
    events["net_bp"] = result.long_bp.where(events.side == 1, result.short_bp)
    events["cost_bp"] = before_cost - events.net_bp
    events["candidate_bp"] = events.net_bp.where(events.confirmed, 0.)
    events["difference_bp"] = events.candidate_bp - events.net_bp
    return events


def compare(events):
    rows = []
    groups = [("all", events), ("early", events[events.index < SPLIT]),
              ("late", events[events.index >= SPLIT]),
              ("long", events[events.side == 1]), ("short", events[events.side == -1])]
    groups.extend((str(year), part) for year, part in events.groupby(events.index.year))
    for label, group in groups:
        for policy in ("baseline", "confirmed"):
            taken = group if policy == "baseline" else group[group.confirmed]
            rows.append({
                "sample": label, "policy": policy, "opportunities": len(group),
                "trades": len(taken), "months": taken.index.strftime("%Y-%m").nunique(),
                "wins": int((taken.net_bp > 0).sum()), "median_net_bp": taken.net_bp.median(),
                "worst_bp": taken.net_bp.min(), "best_bp": taken.net_bp.max(),
                **{col: taken[col].mean() for col in ("gross_bp", "funding_bp", "cost_bp", "net_bp")},
                "per_opportunity_bp": taken.net_bp.sum() / len(group) if len(group) else np.nan,
                "difference_bp": group.difference_bp.mean() if policy == "confirmed" else 0.,
            })
    return pd.DataFrame(rows)


def review(events, summary, index):
    months = pd.date_range(index[0].normalize().replace(day=1), index[-1], freq="MS")
    monthly = events.resample("MS").agg(
        candidate=("candidate_bp", "sum"), difference=("difference_bp", "sum"),
        count=("net_bp", "size"),
    ).reindex(months, fill_value=0)
    rng = np.random.default_rng(20261228)
    draw = rng.integers(len(months), size=(10000, len(months)))
    net, delta, count = monthly.to_numpy()[draw].sum(axis=1).T
    bounds = {}
    for name, total in (("candidate", net), ("difference", delta)):
        lo, hi = (np.quantile(total / count, [.0125, .9875]) if (count > 0).all()
                  else (np.nan, np.nan))
        bounds[name + "_low_bp"] = lo
        bounds[name + "_high_bp"] = hi

    best = events[events.confirmed].net_bp.nlargest(3)
    trimmed = events.candidate_bp.drop(best.index).mean()
    candidate = summary[summary.policy == "confirmed"].set_index("sample")
    overall = candidate.loc["all"]
    periods = candidate.loc[["early", "late"], ["per_opportunity_bp", "difference_bp"]]
    passed = (overall.trades >= 100 and overall.months >= 24 and trimmed > 0
              and bounds["candidate_low_bp"] > 0 and bounds["difference_low_bp"] > 0
              and (periods > 0).all().all())
    total_net = events.candidate_bp.sum()
    return {**bounds, "without_best_three_bp": trimmed,
            "best_three_share_pct": 100 * best.sum() / total_net if total_net > 0 else np.nan,
            "passes": bool(passed)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True, help="New report directory")
    args = parser.parse_args()
    if args.output.exists():
        parser.error("Choose a new report directory")
    bars, _ = load_history()
    events = score(bars)
    summary = compare(events)
    decision = pd.DataFrame([review(events, summary, bars.index)])
    args.output.mkdir(parents=True)
    events.to_csv(args.output / "events.csv", index_label="entry")
    summary.to_csv(args.output / "summary.csv", index=False)
    decision.to_csv(args.output / "review.csv", index=False)
    columns = ["sample", "policy", "opportunities", "trades", "wins", "net_bp",
               "per_opportunity_bp", "difference_bp"]
    print(summary[columns].round(2).to_string(index=False))
    print(decision.round(2).to_string(index=False))


if __name__ == "__main__":
    main()
