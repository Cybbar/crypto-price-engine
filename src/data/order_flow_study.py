"""Offline comparison of directional forecasts with and without taker volume."""

import argparse
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.linear_model import Ridge

from .order_flow_inputs import load_history
from .signal_study import COST_BP, HORIZONS
from .volatility_forecast import HOUR, START, validate_opens
from ..paper.entry_costs import FEE_RATE, SLIPPAGE_RATE

WINDOWS = (1, 4, 24)
FLOW = [f"imbalance_{w}h" for w in WINDOWS]


def features(bars):
    """At start T use opens through T-1 and completed candles through T-2."""
    prices = bars.open.shift(1)
    volume = bars.volume.shift(2)
    buys = bars.buy.shift(2)
    x = pd.DataFrame({
        f"return_{w}h": prices / prices.shift(w) - 1 for w in WINDOWS
    })
    x["volatility"] = x.return_1h.abs().rolling(24).mean()
    x["volume"] = np.log1p(volume) - np.log1p(volume.shift(1).rolling(24).mean())
    x["funding"] = bars.funding.ffill().shift(2)
    for w, column in zip(WINDOWS, FLOW, strict=True):
        total = volume.rolling(w).sum()
        share = buys.rolling(w).sum() / total.where(total > 0)
        x[column] = (2 * share - 1).mask(total == 0, 0.)
    # Relative volume needs 24 previous hours before the last completed bar.
    return x.iloc[24 + 2:]


def outcomes(bars, hours):
    """Unit exposure in bp of the unslipped opening price, with funding in (T, T+h]."""
    payments = (bars.open * bars.funding.fillna(0)).cumsum()
    ratio = bars.open.shift(-hours) / bars.open
    funding = (payments.shift(-hours) - payments) / bars.open
    output = pd.DataFrame({"target_bp": 10_000 * (ratio - 1 - funding)})
    slip, fee = float(SLIPPAGE_RATE), float(FEE_RATE)
    for sign, side in ((1, "long"), (-1, "short")):
        entry = 1 + sign * slip
        exit_fill = ratio * (1 - sign * slip)
        output[f"{side}_bp"] = 10_000 * (
            sign * (exit_fill - entry - funding) - fee * (entry + exit_fill)
        )
    return output


@dataclass
class MonthlyFit:
    """Keep scaling and both regressions together when replaying a past fit."""

    center: pd.Series
    scale: pd.Series
    control: Ridge
    flow: Ridge

    def transform(self, x):
        return ((x - self.center) / self.scale).clip(-5, 5)

    @classmethod
    def train(cls, x, target):
        fit = cls(x.mean(), x.std(ddof=0).replace(0, 1.),
                  Ridge(alpha=.1 * len(x), solver="cholesky"),
                  Ridge(alpha=.1 * len(x), solver="cholesky"))
        z = fit.transform(x)
        fit.control.fit(z.drop(columns=FLOW), target)
        fit.flow.fit(z, target)
        return fit


def monthly_forecasts(bars, hours, start=START):
    """Yield each test block with its causal fit and standardized features."""
    validate_opens(bars.open)
    x = features(bars)
    y = outcomes(bars, hours).loc[x.index]
    if not np.isfinite(x.to_numpy()).all() or not np.isfinite(y.iloc[:-hours].to_numpy()).all():
        raise ValueError("Incomplete model inputs")
    sample = x.iloc[:-hours].loc[start:]
    if sample.empty or sample.index[0] != start:
        raise ValueError("Insufficient price history for evaluation")
    for month, block in sample.groupby(pd.Grouper(freq="MS")):
        end = x.index.searchsorted(month - hours * HOUR)
        if end < len(x.columns) + 1:
            raise ValueError("Insufficient training history")
        fit = MonthlyFit.train(x.iloc[:end], y.target_bp.iloc[:end])
        test_z = fit.transform(block)
        result = y.loc[block.index].copy()
        result["hours"] = hours
        result["last_label_end"] = x.index[end - 1] + hours * HOUR
        result["control_bp"] = fit.control.predict(test_z.drop(columns=FLOW))
        result["flow_bp"] = fit.flow.predict(test_z)
        yield result, fit, test_z


def paired_forecasts(bars, hours, start=START):
    blocks = [result for result, _, _ in monthly_forecasts(bars, hours, start)]
    return pd.concat(blocks).rename_axis("start")


def net_observations(frame, name):
    """Apply the same fixed cost threshold and non-overlap rule to each model."""
    forecast = frame[name + "_bp"]
    selected = pd.Series(np.nan, index=frame.index)
    available = frame.index[0]
    for start, value in forecast[forecast.abs() > COST_BP].items():
        if start >= available:
            selected.at[start] = frame.at[start, "long_bp" if value > 0 else "short_bp"]
            available = start + int(frame.at[start, "hours"]) * HOUR
    return selected


def relative_gain(control, flow):
    return 100 * (1 - np.sqrt(flow / control))


def intervals(frame):
    """Use identical month draws for both models and the net return diagnostic."""
    net = frame.flow_net_bp
    monthly = pd.DataFrame({
        "control": (frame.target_bp - frame.control_bp) ** 2,
        "flow": (frame.target_bp - frame.flow_bp) ** 2,
        "net": net.fillna(0), "count": net.notna().astype(int),
    }).groupby(pd.Grouper(freq="MS")).sum()
    rng = np.random.default_rng(20261228)
    indices = rng.integers(len(monthly), size=(10_000, len(monthly)))
    control, flow, returns, counts = monthly.to_numpy()[indices].sum(axis=1).T
    tail = .05 / (2 * 2 * len(HORIZONS))
    bounds = [tail, 1 - tail]
    undefined = [np.nan, np.nan]
    gains = np.quantile(relative_gain(control, flow), bounds) if (control > 0).all() else undefined
    means = np.quantile(returns / counts, bounds) if (counts > 0).all() else undefined
    return {"gain_low_pct": gains[0], "gain_high_pct": gains[1],
            "net_low_bp": means[0], "net_high_bp": means[1]}


def metrics(frame):
    result = {"hours": frame.hours.iloc[0], "n": len(frame),
              "zero_rmse_bp": np.sqrt((frame.target_bp ** 2).mean())}
    for model in ("control", "flow"):
        forecast = frame[model + "_bp"]
        net = frame[model + "_net_bp"].dropna()
        result.update({
            model + "_rmse_bp": np.sqrt(((forecast - frame.target_bp) ** 2).mean()),
            model + "_count": len(net),
            model + "_months": net.index.strftime("%Y-%m").nunique(),
            model + "_net_bp": net.mean(),
        })
    control = result["control_rmse_bp"]
    result["gain_pct"] = 100 * (1 - result["flow_rmse_bp"] / control) if control else np.nan
    return result


def study(bars):
    summaries, annual, frames = [], [], []
    for hours in HORIZONS:
        frame = paired_forecasts(bars, hours)
        for model in ("control", "flow"):
            frame[model + "_net_bp"] = net_observations(frame, model)
        frames.append(frame)
        years = [{"year": year, **metrics(group)} for year, group in frame.groupby(frame.index.year)]
        annual.extend(years)
        row = {**metrics(frame), **intervals(frame)}
        row["positive_years"] = sum(year["flow_net_bp"] > 0 for year in years)
        row["passes"] = (
            row["gain_low_pct"] > 0 and row["net_low_bp"] > 0
            and row["flow_rmse_bp"] < row["zero_rmse_bp"]
            and row["flow_count"] >= 100 and row["flow_months"] >= 24
            and row["positive_years"] > len(years) / 2
        )
        summaries.append(row)
    return pd.DataFrame(summaries), pd.DataFrame(annual), pd.concat(frames)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True, help="New offline report directory")
    args = parser.parse_args()
    if args.output.exists():
        parser.error("Choose a new report directory")
    bars, audit = load_history()
    summary, annual, forecasts = study(bars)
    args.output.mkdir(parents=True)
    audit.to_csv(args.output / "reconciliation.csv", index_label="timestamp")
    summary.to_csv(args.output / "summary.csv", index=False)
    annual.to_csv(args.output / "annual.csv", index=False)
    forecasts.to_csv(args.output / "forecasts.csv.gz", compression={"method": "gzip", "mtime": 0})
    print(summary.round(4).to_string(index=False, na_rep="—"))
    print("Historical comparisons only. Net observations use unit exposure and no compounding.")


if __name__ == "__main__":
    main()
