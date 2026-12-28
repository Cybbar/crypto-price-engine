"""Walk-forward absolute BTCUSDT move forecasts. See docs/volatility-protocol.md."""

import argparse
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.optimize import nnls

from .signal_inputs import hourly_history

HOUR = pd.Timedelta(hours=1)
HORIZONS = (1, 4, 12, 24)
WINDOWS = (1, 6, 24, 168, 720)
START = pd.Timestamp("2022-01-01", tz="UTC")


def validate_opens(opens):
    times = opens.index
    if (opens.empty or not isinstance(times, pd.DatetimeIndex)
            or str(times.tz) != "UTC" or times.hasnans
            or not times.equals(times.floor("h"))
            or not (times[1:] - times[:-1] == HOUR).all()):
        raise ValueError("Expected consecutive hourly UTC opening prices")
    if not np.isfinite(opens.to_numpy()).all() or (opens <= 0).any():
        raise ValueError("Invalid opening price")


def moves(opens, hours):
    """Absolute move in basis points, indexed by the ending open."""
    return 10_000 * (opens / opens.shift(hours) - 1).abs()


def forecast(opens, start=START):
    """Predict at every start through the next hour, including pending outcomes."""
    validate_opens(opens)
    # Reserve a row for the start that can still be forecast in advance.
    prices = opens.reindex(opens.index.append(pd.DatetimeIndex([opens.index[-1] + HOUR])))
    past = moves(prices, 1).shift(1)
    features = pd.DataFrame({f"mean_{w}h": past.rolling(w).mean() for w in WINDOWS})
    features.insert(0, "constant", 1.0)
    features = features.dropna()
    origins = features.loc[start:]
    if origins.empty or origins.index[0] != start:
        raise ValueError("Forecast start unavailable or insufficient price history")

    predictions, fits = [], []
    for hours in HORIZONS:
        realized = moves(prices, hours)
        baseline = realized.shift(1).rolling(168).mean()
        actual = realized.shift(-hours)
        for month, block in origins.groupby(pd.Grouper(freq="MS")):
            # Training targets end strictly before the first start of this month.
            end = features.index.searchsorted(month - hours * HOUR)
            if end < len(features.columns):
                raise ValueError("Insufficient training history before the forecast month")
            train = features.iloc[:end]
            weights, _ = nnls(train.to_numpy(), actual.loc[train.index].to_numpy())
            fits.append({
                "month": month, "hours": hours, "train_count": end,
                "last_label_end": train.index[-1] + hours * HOUR,
                **dict(zip(features.columns, weights, strict=True)),
            })
            predictions.append(pd.DataFrame({
                "start": block.index, "hours": hours,
                "benchmark_bp": baseline.loc[block.index].to_numpy(),
                "model_bp": block.to_numpy() @ weights,
                "actual_bp": actual.loc[block.index].to_numpy(),
            }))
    return pd.concat(predictions, ignore_index=True), pd.DataFrame(fits)


def errors(rows):
    """Compare both models on exactly the same completed outcomes."""
    if rows.empty or not np.isfinite(rows[["benchmark_bp", "model_bp", "actual_bp"]]).all().all():
        raise ValueError("Scoring requires complete finite observations")
    result = {"n": len(rows), "actual_mean_bp": rows.actual_bp.mean()}
    for name in ("benchmark", "model"):
        estimate = rows[f"{name}_bp"]
        residual = estimate - rows.actual_bp
        result[f"{name}_rmse_bp"] = np.sqrt((residual ** 2).mean())
        result[f"{name}_mae_bp"] = residual.abs().mean()
        result[f"{name}_bias_bp"] = residual.mean()
        top = estimate >= estimate.quantile(.90)
        result[f"{name}_top_n"] = int(top.sum())
        result[f"{name}_top_forecast_bp"] = estimate[top].mean()
        result[f"{name}_top_actual_bp"] = rows.actual_bp[top].mean()
    base = result["benchmark_rmse_bp"]
    result["gain_pct"] = 100 * (1 - result["model_rmse_bp"] / base) if base else np.nan
    return result


def gain_interval(rows):
    """Paired month bootstrap. The count cancels in the ratio of two RMSEs."""
    losses = pd.DataFrame({
        name: (rows[f"{name}_bp"] - rows.actual_bp) ** 2 for name in ("benchmark", "model")
    })
    monthly = losses.groupby([rows.start.dt.year, rows.start.dt.month]).sum()
    if len(monthly) < 24 or not monthly.benchmark.sum():
        return len(monthly), np.nan, np.nan
    rng = np.random.default_rng(20261228)
    draw = rng.integers(len(monthly), size=(10_000, len(monthly)))
    benchmark, model = monthly.to_numpy()[draw].sum(axis=1).T
    if (benchmark == 0).any():
        return len(monthly), np.nan, np.nan
    tail = .05 / (2 * len(HORIZONS))
    bounds = np.quantile(100 * (1 - np.sqrt(model / benchmark)), [tail, 1 - tail])
    return len(monthly), *bounds


def evaluate(completed):
    summary, annual = [], []
    for hours, sample in completed.groupby("hours"):
        by_year = [{"hours": hours, "year": year, **errors(group)}
                   for year, group in sample.groupby(sample.start.dt.year)]
        annual.extend(by_year)
        wins = sum(row["model_rmse_bp"] < row["benchmark_rmse_bp"] for row in by_year)
        metrics = errors(sample)
        months, lower, upper = gain_interval(sample)
        summary.append({
            "hours": hours, **metrics, "months": months,
            "lower_pct": lower, "upper_pct": upper, "years_won": wins, "years": len(by_year),
            "passes": (months >= 24 and lower > 0 and wins > len(by_year) / 2
                       and metrics["model_mae_bp"] < metrics["benchmark_mae_bp"]),
        })
    return pd.DataFrame(summary), pd.DataFrame(annual)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path, help="New report directory")
    args = parser.parse_args()
    if args.output.exists():
        parser.error("Choose a new report directory")
    predictions, fits = forecast(hourly_history().open)
    completed = predictions.dropna(subset=["actual_bp"])
    summary, annual = evaluate(completed)
    args.output.mkdir(parents=True)
    completed.to_csv(args.output / "predictions.csv.gz", index=False,
                     compression={"method": "gzip", "mtime": 0})
    fits.to_csv(args.output / "fits.csv", index=False)
    annual.to_csv(args.output / "annual.csv", index=False)
    summary.to_csv(args.output / "summary.csv", index=False)
    print("Historical replay. Positive gain means a lower model RMSE.")
    print(summary[["hours", "n", "benchmark_rmse_bp", "model_rmse_bp", "gain_pct",
                   "lower_pct", "upper_pct", "years_won", "passes"]].round(3).to_string(index=False))


if __name__ == "__main__":
    main()
