"""Retrospective checks on the four-hour order-flow result. No live inputs."""

import argparse
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.spatial.distance import cdist

from .order_flow_inputs import load_history
from .order_flow_study import COST_BP, HOUR, START, features, monthly_forecasts, net_observations

LATER = pd.Timestamp("2023-01-01", tz="UTC")


def episodes(index):
    """A chain of gaps shorter than one day is a single episode."""
    if not index.is_monotonic_increasing or index.has_duplicates:
        raise ValueError("Expected unique events in chronological order")
    return index.to_series().diff().ge(24 * HOUR).cumsum() + 1


def event_metrics(events):
    net = events.net_bp
    first = net[~events.episode.duplicated()]
    groups = net.groupby(events.episode).agg(["sum", "size"])
    remaining = len(net) - groups["size"]
    excluded = (net.sum() - groups["sum"]) / remaining.where(remaining > 0)
    return {
        "count": len(net), "months": net.index.strftime("%Y-%m").nunique(),
        "longs": int((events.side == 1).sum()), "positive": int((net > 0).sum()),
        "mean_bp": net.mean(), "median_bp": net.median(),
        "episodes": len(first), "first_mean_bp": first.mean(),
        "first_positive": int((first > 0).sum()),
        "omit_one_min_bp": excluded.min(), "omit_one_max_bp": excluded.max(),
        "without_best_three_bp": net.sort_values(ascending=False).iloc[3:].mean(),
    }


def select(frame):
    net = net_observations(frame, "flow").dropna()
    events = frame.loc[net.index, ["flow_bp", "control_bp"]].copy()
    events["side"] = np.sign(events.flow_bp).astype(int)
    events["control_agrees"] = events.side * events.control_bp > COST_BP
    events["net_bp"] = net
    events["episode"] = episodes(events.index)
    return events


def replay(bars):
    """Recover original predictions and their individual linear contributions."""
    blocks, contributions, fits = [], [], {}
    for block, fit, z in monthly_forecasts(bars, 4):
        parts = z.mul(fit.flow.coef_, axis="columns")
        parts["intercept"] = fit.flow.intercept_
        if not np.allclose(parts.sum(axis=1), block.flow_bp, rtol=0, atol=1e-8):
            raise ValueError("Forecast contributions do not reconcile")
        if block.index[0] < LATER:
            fits[block.index[0]] = fit
        contributions.append(parts)
        blocks.append(block)
    if len(fits) != 12 or START not in fits:
        raise ValueError("Expected all twelve 2022 fits")
    return pd.concat(blocks), pd.concat(contributions), fits


def frozen_review(fits, x, later):
    """Apply each 2022 fit to the entire later period with its original scale."""
    rows = [{"fit": "monthly updates", **event_metrics(select(later))}]
    for month, fit in fits.items():
        if month >= later.index[0]:
            raise ValueError("Only earlier model fits can be frozen")
        z = fit.transform(x.loc[later.index])
        frame = later.assign(flow_bp=fit.flow.predict(z),
                             control_bp=fit.control.predict(z[fit.control.feature_names_in_]))
        rows.append({"fit": month.strftime("%Y-%m"), **event_metrics(select(frame))})
    return pd.DataFrame(rows)


def find_matches(reference, standardized, later_index):
    """Select by feature distance only. Never inspect later outcomes here."""
    if reference.episode.nunique() < 2 or later_index.empty:
        raise ValueError("Need two reference episodes and a later period")
    if reference.index.max() >= later_index.min():
        raise ValueError("Reference must precede all matches")
    if not np.isfinite(standardized.to_numpy()).all():
        raise ValueError("Invalid standardized features")
    source = standardized.loc[reference.index].to_numpy()
    within = cdist(source, source)
    labels = reference.episode.to_numpy()
    within[labels[:, None] == labels[None, :]] = np.inf
    radius = np.median(within.min(axis=1))

    distances = cdist(standardized.loc[later_index].to_numpy(), source)
    nearest = distances.argmin(axis=1)
    matches = pd.DataFrame({
        "reference": reference.index.take(nearest),
        "side": reference.side.to_numpy()[nearest],
        "distance": distances.min(axis=1),
        "radius": radius,
    }, index=later_index)
    matches = matches.loc[matches.distance <= radius].copy()
    matches["episode"] = episodes(matches.index)
    matches["first"] = ~matches.episode.duplicated()
    return matches


def review(bars):
    forecasts, parts, fits = replay(bars)
    x = features(bars)
    events = select(forecasts)
    events = events.join(x).join(parts.add_prefix("contribution_bp_"))
    reference = events.loc[events.index < LATER]
    later = forecasts.loc[LATER:]
    frozen = frozen_review(fits, x, later)
    matches = find_matches(reference, fits[START].transform(x), later.index)
    outcomes = later.loc[matches.index]
    matches["net_bp"] = outcomes.long_bp.where(matches.side == 1, outcomes.short_bp)
    matches["flow_bp"] = outcomes.flow_bp
    matches["original_selection"] = matches.index.isin(events.index)
    groups = {
        "all": events, "2022": reference, "2023 onward": events.loc[LATER:],
        "control also above cost": events.loc[events.control_agrees],
        "control below or opposite": events.loc[~events.control_agrees],
        "later matches, first per episode": matches.loc[matches["first"]],
    }
    summary = pd.DataFrame([{"sample": label, **event_metrics(group)}
                            for label, group in groups.items()])
    profile = pd.DataFrame({
        "median_2022_all": x.loc[START:LATER - HOUR].median(),
        "median_2022_signals": reference[x.columns].median(),
        "median_later_signals": events.loc[LATER:, x.columns].median(),
        "mean_contribution_bp": parts.loc[events.index].mean(),
    })
    return summary, events, frozen, matches, profile


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path, help="New report directory")
    args = parser.parse_args()
    if args.output.exists():
        parser.error("Choose a new report directory")
    bars, _ = load_history()
    summary, events, frozen, matches, profile = review(bars)
    args.output.mkdir(parents=True)
    summary.to_csv(args.output / "summary.csv", index=False)
    events.to_csv(args.output / "events.csv", index_label="start")
    frozen.to_csv(args.output / "frozen.csv", index=False)
    matches.to_csv(args.output / "matched_hours.csv", index_label="start")
    profile.to_csv(args.output / "profile.csv", index_label="feature")
    print(summary.round(2).to_string(index=False, na_rep="—"))
    print("The matching and frozen-model checks use previously observed historical data.")


if __name__ == "__main__":
    main()
