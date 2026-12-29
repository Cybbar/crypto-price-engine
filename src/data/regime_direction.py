"""Historical BTCUSDT direction screen by trend strength and volatility."""

import argparse
from pathlib import Path

import numpy as np
import pandas as pd

from .build_futures_features import EMA_FAST, EMA_SLOW, calculate_adx
from .detect_futures_regime import ADX_RANGING, ADX_TRENDING, HIGH_VOLATILITY_THRESHOLD
from .signal_inputs import hourly_history
from .signal_study import COST_BP, SPLIT, estimate, holm, outcomes
from .volatility_forecast import validate_opens


def regimes(frame):
    """Classify completed candles without the target columns of the regime CSV."""
    adx = calculate_adx(frame)
    fast = frame.close.ewm(span=EMA_FAST, adjust=False).mean()
    slow = frame.close.ewm(span=EMA_SLOW, adjust=False).mean()
    vol = np.log(frame.close / frame.close.shift()).rolling(24).std()
    baseline = vol.rolling(168).median()
    ratio = vol / baseline.where(baseline > 0)
    valid = np.isfinite(adx) & np.isfinite(ratio) & (fast != slow)
    high = ratio >= HIGH_VOLATILITY_THRESHOLD
    groups = {"all": valid}
    for name, mask in (
        ("ranging", adx < ADX_RANGING),
        ("transitioning", (adx >= ADX_RANGING) & (adx < ADX_TRENDING)),
        ("trending", adx >= ADX_TRENDING),
    ):
        groups[name + "_normal"] = valid & mask & ~high
        groups[name + "_high"] = valid & mask & high
    return fast > slow, groups


def schedule_means(funded, above, below, entry_hours):
    """Give equal weight to each side within a fixed daily entry schedule."""
    up = funded.where(above).groupby(entry_hours).mean()
    down = funded.where(below).groupby(entry_hours).mean()
    spread = ((up - down) / 2).reindex(range(24))
    return pd.DataFrame({"follow_bp": spread - COST_BP, "reverse_bp": -spread - COST_BP})


def study(frame):
    validate_opens(frame.open)
    up, groups = regimes(frame)
    gross, funded = outcomes(frame, 24)
    months = (frame.index.year * 12 + frame.index.month).to_numpy()
    early = frame.index < SPLIT
    entry_hours = (frame.index.hour + 1) % 24
    rows, schedules = [], []
    for name, valid in groups.items():
        above, below = valid & up, valid & ~up
        row = {"regime": name}
        for prefix, period in (("", valid), ("early_", early), ("late_", ~early)):
            stats = estimate(gross.to_numpy(), funded.to_numpy(), (above & period).to_numpy(),
                             (below & period).to_numpy(), months, directional=True)
            net = stats.pop("net_bp")
            stats.update(follow_bp=net, reverse_bp=-net - 2 * COST_BP)
            row.update({prefix + key: value for key, value in stats.items()})
        offsets = schedule_means(funded, above, below, entry_hours)
        schedules.append(offsets.assign(regime=name).rename_axis("entry_hour").reset_index())
        for side in ("follow", "reverse"):
            row[side + "_positive_hours"] = int((offsets[side + "_bp"] > 0).sum())
        rows.append(row)

    result = pd.DataFrame(rows)
    result["supported"] = (
        (result[["n_a", "n_b"]].min(axis=1) >= 30)
        & (result[["months_a", "months_b"]].min(axis=1) >= 24)
        & (result[["early_n_a", "early_n_b", "late_n_a", "late_n_b"]].min(axis=1) >= 10)
    )
    result["holm_p"] = holm(result.p.where(result.supported))
    stable = result.early_effect_bp * result.late_effect_bp > 0
    for side in ("follow", "reverse"):
        net = [prefix + side + "_bp" for prefix in ("", "early_", "late_")]
        result[side + "_passes"] = (
            result.supported & stable & (result.holm_p < .05)
            & (result[net] > 0).all(axis=1) & (result[side + "_positive_hours"] >= 18)
        )
    return result, pd.concat(schedules, ignore_index=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path, help="New report directory")
    args = parser.parse_args()
    if args.output.exists():
        parser.error("Choose a new report directory")
    summary, schedules = study(hourly_history())
    args.output.mkdir(parents=True)
    summary.to_csv(args.output / "summary.csv", index=False)
    schedules.to_csv(args.output / "schedules.csv", index=False)
    columns = ["regime", "n_a", "n_b", "follow_bp", "reverse_bp", "holm_p",
               "follow_passes", "reverse_passes"]
    print(summary[columns].round(4).to_string(index=False))


if __name__ == "__main__":
    main()
