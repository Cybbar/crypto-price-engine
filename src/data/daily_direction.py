"""Offline, expanding-window daily direction study. See docs/daily-direction-protocol.md."""

import argparse
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from .order_flow_study import outcomes
from .signal_inputs import hourly_history
from .volatility_forecast import HOUR, START, validate_opens

DAY = 24 * HOUR


def daily_sample(bars):
    validate_opens(bars.open)
    if (not np.array_equal(bars.funding.notna(), bars.index.hour % 8 == 0)
            or not np.isfinite(bars.funding.dropna()).all()):
        raise ValueError("Incomplete funding history")
    known = np.log(bars.open.shift(1))
    features = pd.DataFrame({f"move_{w}h": known.diff(w) for w in (1, 6, 24, 168)})
    times = bars.index[(bars.index.hour == 1) & (bars.index >= bars.index[0] + 169 * HOUR)
                       & (bars.index + DAY <= bars.index[-1])]
    results = outcomes(bars, 24).loc[times].copy()
    results["up"] = (bars.open.shift(-24).loc[times] > bars.open.loc[times]).astype(int)
    return features.loc[times], results


def replay(bars, start=START):
    x, y = daily_sample(bars)
    sample = x.loc[start:]
    if sample.empty or sample.index[0] != start + HOUR:
        raise ValueError("Missing first evaluation day")
    blocks = []
    for month, block in sample.groupby(pd.Grouper(freq="MS")):
        train = x.loc[x.index + DAY < month]
        up = y.loc[train.index, "up"]
        if up.nunique() != 2:
            raise ValueError("Training requires both directions")
        model = make_pipeline(StandardScaler(), LogisticRegression(C=1.0))
        model.fit(train, up)
        rows = y.loc[block.index].copy()
        rows["last_training_end"] = train.index[-1] + DAY
        rows["prior"] = up.mean()
        rows["probability"] = model.predict_proba(block)[:, 1]
        blocks.append(rows)
    result = pd.concat(blocks)
    long = result.probability > .5
    result["prior_loss"] = (result.prior - result.up) ** 2
    result["model_loss"] = (result.probability - result.up) ** 2
    result["funded_bp"] = np.where(long, result.target_bp, -result.target_bp)
    result["net_bp"] = np.where(long, result.long_bp, result.short_bp)
    return result.rename_axis("start")


def improvement_interval(rows):
    loss_difference = rows.prior_loss - rows.model_loss
    months = loss_difference.resample("MS").agg(["sum", "count"])
    if len(months) < 24:
        return np.nan, np.nan
    draws = np.random.default_rng(20261229).integers(len(months), size=(10000, len(months)))
    gains = months["sum"].to_numpy()[draws].sum(axis=1) / months["count"].to_numpy()[draws].sum(axis=1)
    return np.quantile(gains, [.025, .975])


def metrics(rows):
    return {
        "days": len(rows), "up_pct": 100 * rows.up.mean(),
        "prior_accuracy_pct": 100 * ((rows.prior > .5) == rows.up).mean(),
        "accuracy_pct": 100 * ((rows.probability > .5) == rows.up).mean(),
        "coin_brier": .25, "prior_brier": rows.prior_loss.mean(),
        "model_brier": rows.model_loss.mean(),
        "improvement": (rows.prior_loss - rows.model_loss).mean(),
        "funded_bp": rows.funded_bp.mean(), "net_bp": rows.net_bp.mean(),
    }


def summarize(rows):
    annual = pd.DataFrame([dict(year=year, **metrics(group))
                           for year, group in rows.groupby(rows.index.year)])
    overall = metrics(rows)
    low, high = improvement_interval(rows)
    years = int((annual.improvement > 0).sum())
    passed = (overall["model_brier"] < min(.25, overall["prior_brier"])
              and low > 0 and years >= 3 and overall["net_bp"] > 0)
    return pd.DataFrame([dict(**overall, low=low, high=high, years_improved=years,
                              passed=bool(passed))]), annual


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True, help="New report directory")
    args = parser.parse_args()
    if args.output.exists():
        parser.error("Choose an unused output directory")
    rows = replay(hourly_history().loc[:"2026-12-27"])
    summary, annual = summarize(rows)
    args.output.mkdir(parents=True)
    rows.to_csv(args.output / "predictions.csv")
    for name, frame in (("summary", summary), ("annual", annual)):
        frame.to_csv(args.output / f"{name}.csv", index=False)
        print(frame.round(6).to_string(index=False))


if __name__ == "__main__":
    main()
