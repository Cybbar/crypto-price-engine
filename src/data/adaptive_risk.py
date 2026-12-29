"""Compare offline entry sizing policies on the historical bracket accounts."""

import argparse
import gzip
from decimal import Decimal
from pathlib import Path

import numpy as np
import pandas as pd

from .account_backtest import prepare_bars, run_account
from .futures_inputs import FUNDING_FILE, STRATEGIES
from .run_account_backtest import write_rows
from .signal_inputs import hourly_history
from .volatility_forecast import forecast


def drawdown_scale(cash, peak):
    """Use flat cash and the prior high-water mark, both in simulated USDT."""
    if cash <= peak * Decimal("0.90"):
        return Decimal("0.25")
    if cash <= peak * Decimal("0.95"):
        return Decimal("0.5")
    return Decimal(1)


def volatility_scale(estimate_bp):
    """Only reduce exposure. Zero blocks a new entry until the next eligible signal."""
    bp = Decimal(str(estimate_bp))
    if not bp.is_finite() or bp < 0:
        raise ValueError("Expected a finite nonnegative move forecast")
    if bp >= 100:
        return Decimal(0)
    return Decimal(25) / max(bp, Decimal(25))


def estimates_for(bars, opens, forecasts):
    """Match only the advance estimates at each entry open. Never use outcome columns."""
    index = pd.DatetimeIndex([bar.timestamp for bar in bars], name="start")
    if not np.array_equal(opens.reindex(index).to_numpy(), [float(bar.open) for bar in bars]):
        raise ValueError("Forecast and account prices disagree")
    estimates = forecasts.loc[forecasts.hours == 1, ["start", "benchmark_bp", "model_bp"]]
    if estimates.start.duplicated().any():
        raise ValueError("Duplicate one-hour estimates")
    estimates = estimates.set_index("start").reindex(index)
    if not np.isfinite(estimates.to_numpy()).all() or (estimates < 0).any().any():
        raise ValueError("Missing or invalid one-hour estimates")
    return estimates


def policies(estimates):
    def combined(series):
        factors = {time: volatility_scale(bp) for time, bp in series.items()}
        return lambda start, cash, peak: factors[start] * drawdown_scale(cash, peak)

    return {
        "original": lambda start, cash, peak: Decimal(1),
        "half": lambda start, cash, peak: Decimal("0.5"),
        "drawdown": lambda start, cash, peak: drawdown_scale(cash, peak),
        "rolling": combined(estimates.benchmark_bp),
        "adaptive": combined(estimates.model_bp),
    }


def risk_metrics(result):
    closing = {}
    for row in result.equity:
        closing[row["bar"].date()] = row["equity"]
    previous = result.summary["initial_cash"]
    daily = []
    for value in closing.values():
        daily.append(100 * (value / previous - 1))
        previous = value
    daily.sort()
    tail = daily[:(len(daily) + 19) // 20]
    risk = sum(trade["estimated_stop_loss"] for trade in result.trades)
    net = result.summary["final_cash"] - result.summary["initial_cash"]
    return {
        "worst_day_pct": daily[0],
        "worst_5pct_mean_pct": sum(tail) / len(tail),
        "risk_blocks": sum(row["entry_action"] == "risk_block" for row in result.equity),
        "estimated_risk_usdt": risk,
        "net_per_risk": net / risk if risk else None,
    }


def experiment(output):
    opens = hourly_history().open
    forecasts, _ = forecast(opens)
    events = pd.read_csv(FUNDING_FILE)
    output.mkdir(parents=True)
    rows = []
    with (output / "trades.csv").open("x", newline="") as trades, gzip.open(
        output / "equity.csv.gz", "xt", newline="", compresslevel=2
    ) as equity:
        for name, strategy in STRATEGIES.items():
            frame = strategy.generate_signals(strategy.load_data())
            start = int(len(frame) * strategy.INITIAL_TRAIN_FRACTION)
            bars = prepare_bars(frame.iloc[start:], events)
            estimates = estimates_for(bars, opens, forecasts)
            estimates.to_csv(output / f"{name}_estimates.csv", index_label="start")
            for policy, scale in policies(estimates).items():
                for stop, target in strategy.EXIT_COMBINATIONS:
                    account = f"{name}_{stop:g}x{target:g}_{policy}"
                    result = run_account(bars, stop, target, horizon=strategy.HORIZON,
                                         entry_scale=scale)
                    rows.append({"account": account, "strategy": name, "policy": policy,
                                 **result.summary, **risk_metrics(result)})
                    write_rows(trades, account, result.trades)
                    write_rows(equity, account, result.equity)
    summary = pd.DataFrame(rows)
    summary.to_csv(output / "summary.csv", index=False)
    return summary


def print_results(summary):
    metrics = ["return_pct", "max_drawdown_pct", "worst_day_pct", "worst_5pct_mean_pct",
               "net_per_risk", "trades", "risk_blocks"]
    print("Medians across overlapping historical accounts. Research only.")
    print(summary[metrics].astype(float).groupby(summary.policy, sort=False).median()
          .round(4).to_string())
    paired = summary.pivot(index=["strategy", "stop_atr", "target_atr"],
                           columns="policy", values="max_drawdown_pct").astype(float)
    # The replay reports drawdowns as negative returns, so a positive difference is better.
    differences = paired.drop(columns="adaptive").rsub(paired["adaptive"], axis=0)
    print(f"Adaptive drawdown compared with each policy over {len(paired)} matched accounts.")
    print(pd.DataFrame({
        "smaller": (differences > 0).sum(),
        "equal": (differences == 0).sum(),
        "larger": (differences < 0).sum(),
        "median_reduction_pp": differences.median().round(4),
    }).to_string())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path, help="New offline report directory")
    args = parser.parse_args()
    if args.output.exists():
        parser.error("Choose a new report directory")
    print_results(experiment(args.output))


if __name__ == "__main__":
    main()
