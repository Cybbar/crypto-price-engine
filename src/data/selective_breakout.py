"""Offline next-day breakout study. See docs/selective-breakout-protocol.md."""

import argparse
from pathlib import Path

import numpy as np
import pandas as pd

from .daily_breakout import compare, review, signals
from .order_flow_inputs import load_history
from .order_flow_study import outcomes
from .signal_study import SPLIT
from .volatility_forecast import HOUR

DAY = 24 * HOUR
CHECKS = ["volume_ok", "volatility_ok", "funding_ok"]


def decisions(bars):
    """Index by next-day entry. Thresholds exclude the signal day."""
    events = signals(bars)[["side", "close", "upper", "lower"]].copy()
    if (not np.array_equal(bars.funding.notna(), bars.index.hour % 8 == 0)
            or not np.isfinite(bars.funding.dropna()).all()):
        raise ValueError("Incomplete funding history")
    if (not np.isfinite(bars[["volume", "high", "low", "close"]]).all().all()
            or (bars.volume < 0).any() or (bars.low <= 0).any()
            or (bars.low > bars[["open", "close"]].min(axis=1)).any()
            or (bars.high < bars[["open", "close"]].max(axis=1)).any()):
        raise ValueError("Invalid candle or volume")
    daily = pd.DataFrame({
        "volume": bars.volume.resample("D").sum(),
        "volatility": np.sqrt(np.log(bars.close / bars.open).pow(2).resample("D").sum()),
        "funding_rate": bars.funding.resample("D").sum(),
    })
    daily["volume_median"] = daily.volume.shift().rolling(30).median()
    daily["volatility_p90"] = daily.volatility.shift().rolling(30).quantile(.9)
    daily.index += 25 * HOUR
    events = events.join(daily)
    events["funding_cost_bp"] = (10000 * events.side * events.funding_rate).round(10)
    events["volume_ok"] = (events.volume > 0) & (events.volume >= events.volume_median)
    events["volatility_ok"] = events.volatility <= events.volatility_p90
    events["funding_ok"] = events.funding_cost_bp <= 3
    events["confirmed"] = events[CHECKS].all(axis=1)
    return events


def score(bars):
    events = decisions(bars)
    end = events.index + DAY
    eligible = (end <= bars.index[-1]) & ~((events.index < SPLIT) & (end >= SPLIT))
    events = events.loc[eligible].copy()
    if events.empty:
        raise ValueError("No complete breakout opportunities")
    events["exit"] = events.index + DAY
    returns = outcomes(bars, 24).loc[events.index]
    ratio = bars.open.loc[events.exit].to_numpy() / bars.open.loc[events.index]
    events["gross_bp"] = 10000 * events.side * (ratio - 1)
    funded = events.side * returns.target_bp
    events["funding_bp"] = funded - events.gross_bp
    events["net_bp"] = returns.long_bp.where(events.side == 1, returns.short_bp)
    events["cost_bp"] = funded - events.net_bp
    events["candidate_bp"] = events.net_bp.where(events.confirmed, 0.)
    events["difference_bp"] = events.candidate_bp - events.net_bp
    return events


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True, help="New report directory")
    args = parser.parse_args()
    if args.output.exists():
        parser.error("Choose an unused output directory")
    bars, _ = load_history()
    bars = bars.loc[:"2026-12-27"]
    events = score(bars)
    summary = compare(events)
    result = review(events, summary, bars.index)
    skipped = events.loc[~events.confirmed]
    result["skips"] = len(skipped)
    result["skipped_net_bp"] = skipped.net_bp.mean()
    for check in CHECKS:
        result[check.removesuffix("_ok") + "_rejections"] = int((~events[check]).sum())
    decision = pd.DataFrame([result])
    summary["policy"] = summary.policy.replace({"confirmed": "selective"})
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
