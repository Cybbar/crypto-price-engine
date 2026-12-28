"""Exploratory comparisons specified in docs/signal-study-protocol.md."""

import argparse
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import t

from .signal_inputs import load_panel
from ..paper.entry_costs import FEE_RATE, SLIPPAGE_RATE

SPLIT = pd.Timestamp("2024-01-01", tz="UTC")
HORIZONS = (1, 4, 12, 24)
COST_BP = float(20_000 * (FEE_RATE + SLIPPAGE_RATE))


def contrasts(df):
    """Each pair contains the positive and negative group indicators for one test."""
    rates = df.funding.dropna()
    history = rates.shift().rolling(90)
    # A rolling variance can retain small rounding errors after the last
    # different rate leaves a constant window. Such a z-score is undefined.
    spread = history.std(ddof=0).where(history.max() > history.min())
    z = ((rates - history.mean()) / spread.replace(0, np.nan)).reindex(df.index)
    low = df.close < df.low.shift().rolling(24).min()
    high = df.close > df.high.shift().rolling(24).max()
    quiet = df.volume < df.volume.shift().rolling(24).mean()
    volatility = np.log(df.close / df.close.shift()).rolling(24).std()
    ratio = volatility / volatility.shift().rolling(168).median().replace(0, np.nan)
    oi = df.oi_change
    return {
        ("direction", "funding"): (z <= -2, z >= 2),
        ("direction", "price_volume"): (low & quiet, high & quiet),
        ("direction", "open_interest"): (oi >= .01, oi <= -.01),
        ("direction", "liquidations"): (df.liq_net >= 250000, df.liq_net <= -250000),
        ("magnitude", "funding"): (z.abs() >= 2, z.abs() <= 1),
        ("magnitude", "price_volume"): ((low | high) & quiet, (low | high) & ~quiet),
        ("magnitude", "volatility"): (ratio >= 1.5, ratio <= .7),
        ("magnitude", "open_interest"): (oi.abs() >= .01, oi.abs() <= .0025),
        ("magnitude", "liquidations"): (df.liq_total >= 500000, df.liq_total <= 100000),
    }


def outcomes(df, hours):
    """Measure next-open returns. Funding precedes orders at both boundaries."""
    entry = df.open.shift(-1)
    exit_price = df.open.shift(-1 - hours)
    paid = (df.open * df.funding.fillna(0)).cumsum()
    payments = paid.shift(-1 - hours) - paid.shift(-1)
    crosses = (df.index < SPLIT) & (df.index + pd.Timedelta(hours=hours + 1) >= SPLIT)
    returns = 10000 * (exit_price / entry - 1)
    returns.loc[crosses] = np.nan
    return returns, returns - 10000 * payments / entry


def estimate(y, funded, positive, negative, months, directional):
    """Two-group mean contrast with month-clustered residual sums."""
    if (positive & negative).any():
        raise ValueError("Overlapping comparison groups")
    a = positive & np.isfinite(y)
    b = negative & np.isfinite(y)
    na, nb = int(a.sum()), int(b.sum())
    ma, mb = len(np.unique(months[a])), len(np.unique(months[b]))
    result = {"n_a": na, "n_b": nb, "months_a": ma, "months_b": mb,
              "mean_a_bp": np.nan, "mean_b_bp": np.nan, "effect_bp": np.nan,
              "net_bp": np.nan, "se_bp": np.nan, "p": np.nan}
    if not na or not nb:
        return result
    scale = .5 if directional else 1.
    outcome = y if directional else np.abs(y)
    left, right = outcome[a], outcome[b]
    effect = scale * (left.mean() - right.mean())
    result.update(mean_a_bp=left.mean(), mean_b_bp=right.mean(), effect_bp=effect)
    if directional:
        result["net_bp"] = .5 * (funded[a].mean() - funded[b].mean()) - COST_BP
    # Sum influence contributions within the same calendar month across both
    # groups, retaining covariance from overlapping outcome intervals.
    labels = np.concatenate([months[a], months[b]])
    _, ids = np.unique(labels, return_inverse=True)
    scores = np.concatenate([(left - left.mean()) / na, -(right - right.mean()) / nb])
    sums = np.bincount(ids, weights=scores)
    g = len(sums)
    if g >= 2 and na + nb > 2:
        correction = g / (g - 1) * (na + nb - 1) / (na + nb - 2)
        se = scale * np.sqrt(correction * np.dot(sums, sums))
        result["se_bp"] = se
        if se > 0:
            result["p"] = 2 * t.sf(abs(effect / se), g - 1)
    return result


def holm(values):
    """Keep untestable contrasts in the family, assigning them p=1."""
    raw = np.nan_to_num(np.array(values, dtype=float), nan=1.)
    order = np.argsort(raw)
    adjusted = np.empty_like(raw)
    adjusted[order] = np.minimum(1, np.maximum.accumulate(
        raw[order] * np.arange(len(raw), 0, -1)
    ))
    return adjusted


def study(df):
    if not (df.index.to_series().diff().iloc[1:] == pd.Timedelta(hours=1)).all():
        raise ValueError("Expected contiguous, ordered hourly prices")
    groups = contrasts(df)
    months = (df.index.year * 12 + df.index.month).to_numpy()
    early = df.index < SPLIT
    rows = []
    for h in HORIZONS:
        returns, funded = outcomes(df, h)
        for (kind, feature), (a, b) in groups.items():
            row = {"kind": kind, "feature": feature, "hours": h}
            for prefix, mask in [("", np.ones(len(df), dtype=bool)),
                                 ("early_", early), ("late_", ~early)]:
                stats = estimate(returns.to_numpy(), funded.to_numpy(), a.to_numpy() & mask,
                                 b.to_numpy() & mask, months, kind == "direction")
                row.update({prefix + key: val for key, val in stats.items()})
            rows.append(row)
    result = pd.DataFrame(rows)
    result["supported"] = (
        (result[["n_a", "n_b"]].min(axis=1) >= 30)
        & (result[["months_a", "months_b"]].min(axis=1) >= 24)
        & (result[["early_n_a", "early_n_b", "late_n_a", "late_n_b"]].min(axis=1) >= 10)
    )
    result["holm_p"] = holm(result.p.where(result.supported))
    result["stable"] = (result.early_effect_bp * result.late_effect_bp > 0)
    result["passes"] = (
        result.supported & result.stable & (result.holm_p < .05)
        & ((result.kind == "magnitude") | ((result.early_net_bp > 0) & (result.late_net_bp > 0)))
    )
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path, help="New report directory")
    args = parser.parse_args()
    if args.output.exists():
        parser.error("Choose a new report directory")
    panel, coverage = load_panel()
    results = study(panel)
    args.output.mkdir(parents=True)
    results.to_csv(args.output / "contrasts.csv", index=False)
    coverage.to_csv(args.output / "coverage.csv", index=False)
    print(f"{len(panel):,} bars. {coverage.oi_file.sum()} interest days, "
          f"{coverage.liquidation_file.sum()} liquidation days out of {len(coverage)}.")
    summary = results[["kind", "feature", "hours", "n_a", "n_b", "effect_bp",
                       "net_bp", "holm_p", "supported", "passes"]]
    print(summary.round({"effect_bp": 4, "net_bp": 4}).to_string(
        index=False, formatters={"holm_p": "{:.4g}".format}
    ))
    print("Directional effects use equal side weights. Magnitude tests have no trading direction.")


if __name__ == "__main__":
    main()
