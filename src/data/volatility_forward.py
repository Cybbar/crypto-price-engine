"""Record next-hour BTCUSDT forecasts and score only previously issued values."""

import argparse
import fcntl
import json
import subprocess
import time
from pathlib import Path

import numpy as np
import pandas as pd

from .signal_inputs import hourly_history
from .volatility_forecast import HORIZONS, HOUR, errors, forecast, validate_opens
from .volatility_status import REPORT, WINDOW, Comparison, Horizon, Snapshot


def download(url):
    """Retry temporary curl failures with a fresh response buffer each time."""
    for delay in (0, 15, 60):
        if delay:
            time.sleep(delay)
        try:
            return subprocess.check_output([
                "curl", "-qfsS", "--max-time", "45", "--max-filesize", "2000000", url,
            ])
        except subprocess.CalledProcessError as exc:
            if delay == 60 or exc.returncode not in {5, 6, 7, 18, 28, 35, 52, 55, 56, 92}:
                raise
            print(f"Temporary download failure (curl {exc.returncode}). Retrying.")


def fetch_opens(previous, through):
    """Fetch a contiguous extension, checking one overlapping opening price."""
    cursor = previous.index[-1]
    if cursor > through:
        raise ValueError("Cached prices extend beyond the current hour")
    chunks = [previous]
    while cursor < through:
        last = min(through, cursor + 1499 * HOUR)
        url = ("https://fapi.binance.com/fapi/v1/klines?symbol=BTCUSDT&interval=1h"
               f"&startTime={cursor.value // 1_000_000}"
               f"&endTime={(last + HOUR).value // 1_000_000 - 1}&limit=1500")
        rows = json.loads(download(url))
        if not isinstance(rows, list) or not rows:
            raise ValueError("Missing opening prices")
        # The current candle is incomplete. Only its opening price is known.
        times = pd.to_datetime([row[0] for row in rows], unit="ms", utc=True)
        prices = pd.Series([float(row[1]) for row in rows], index=times)
        validate_opens(prices)
        if times[0] != cursor or times[-1] != last or prices.iloc[0] != chunks[-1].iloc[-1]:
            raise ValueError("Unexpected price history boundary or revised opening price")
        chunks.append(prices.iloc[1:])
        cursor = last
    return pd.concat(chunks).rename("open").rename_axis("timestamp")


def issue(opens, now):
    start = opens.index[-1] + HOUR
    values, _ = forecast(opens, start)
    recorded = now()
    if recorded.floor("h") != opens.index[-1]:
        raise ValueError("The forecast window changed during the run. Refresh prices and retry.")
    result = values.drop(columns="actual_bp")
    result.insert(0, "issued", recorded)
    return result


def score(records, opens):
    """Actuals depend on the two boundary prices, never on a refitted model."""
    if (records.empty or records.duplicated(["start", "hours"]).any()
            or not records.groupby("start").size().eq(len(HORIZONS)).all()
            or not records.groupby("start").issued.nunique().eq(1).all()
            or not records.hours.isin(HORIZONS).all()
            or not (records.issued.dt.floor("h") + HOUR == records.start).all()
            or not records.start.sub(HOUR).isin(opens.index).all()
            or not np.isfinite(records[["benchmark_bp", "model_bp"]]).all().all()
            or (records[["benchmark_bp", "model_bp"]] < 0).any().any()):
        raise ValueError("Invalid or duplicate forecast record")
    end = records.start + pd.to_timedelta(records.hours, unit="h")
    actual = 10_000 * (end.map(opens) / records.start.map(opens) - 1).abs()
    if not actual.notna().equals(end <= opens.index[-1]):
        raise ValueError("Missing opening price for a completed forecast")
    return records.assign(end=end, actual_bp=actual)


def summarize(scored, prices_through):
    summary = []
    first, last = scored.start.min(), scored.start.max()
    missed = int((last - first) // HOUR) + 1 - scored.start.nunique()
    for hours, rows in scored.groupby("hours"):
        complete = rows.dropna(subset=["actual_bp"])
        row = {"hours": hours, "pending": len(rows) - len(complete), "n": len(complete),
               "first_start": first, "last_start": last, "prices_through": prices_through,
               "missed_starts": missed}
        if not complete.empty:
            row.update(errors(complete))
        summary.append(row)
    return pd.DataFrame(summary)


def compare(rows):
    if rows.empty:
        return None
    metrics = errors(rows)
    if np.isnan(metrics["gain_pct"]):
        metrics["gain_pct"] = None
    return Comparison(**{key: metrics[key] for key in Comparison.model_fields})


def validation_snapshot(scored, prices_through):
    """Keep the first 30 days fixed even as cumulative scores keep growing."""
    first, latest = scored.start.min(), scored.start.max()
    review_end = first + WINDOW
    pending = scored.actual_bp.isna()
    horizons = []
    for hours, group in scored.groupby("hours"):
        last = group.loc[group.start == latest].iloc[0]
        complete = group.dropna(subset=["actual_bp"])
        review = complete.loc[complete.start < review_end]
        # Anchor to time, not row position. Gaps must not shift later samples.
        aligned = (review.start - first) % (hours * HOUR) == pd.Timedelta(0)
        horizons.append(Horizon(
            hours=hours, latest_model_bp=last.model_bp, latest_benchmark_bp=last.benchmark_bp,
            completed=len(complete), pending=len(group) - len(complete),
            review=compare(review), non_overlapping=compare(review.loc[aligned]),
        ))
    return Snapshot(
        first_start=first, latest_start=latest, prices_through=prices_through,
        latest_issued=scored.loc[scored.start == latest, "issued"].max(),
        next_outcome=scored.loc[pending, "end"].min() if pending.any() else None,
        starts=scored.start.nunique(),
        review_starts=scored.loc[scored.start < review_end, "start"].nunique(),
        horizons=horizons,
    )


def replace_csv(frame, path):
    temp = path.with_suffix(".tmp")
    frame.to_csv(temp, index=False)
    temp.replace(path)


def utc_now():
    return pd.Timestamp.now(tz="UTC")


def read_issued(directory):
    """Check the published history before allowing a new start to be appended."""
    previous = directory / "scores.csv"
    files = sorted((directory / "issued").glob("*.csv"))
    if not files:
        if previous.exists():
            raise ValueError("Previously scored forecasts are missing")
        return None
    fields = ["issued", "start", "hours", "benchmark_bp", "model_bp"]
    options = dict(parse_dates=["issued", "start"], date_format="ISO8601",
                   converters={"model_bp": float, "benchmark_bp": float}, usecols=fields)
    batches = []
    for path in files:
        batch = pd.read_csv(path, **options)
        if (len(batch) != len(HORIZONS) or batch.start.nunique() != 1
                or path.stem != batch.start.iloc[0].strftime("%Y%m%dT%H")):
            raise ValueError("Invalid hourly forecast file")
        batches.append(batch)
    records = pd.concat(batches, ignore_index=True)
    if previous.exists():
        prior = pd.read_csv(previous, **options)
        # Compare only the immutable issued fields. End prices may have just arrived.
        if len(records) < len(prior) or not (records.iloc[:len(prior)][fields] == prior[fields]).all().all():
            raise ValueError("Previously scored forecasts were removed, reordered or changed")
    return records


def run(directory, offline=False, *, now=utc_now):
    archive = directory / "issued"
    if not archive.is_dir() and any(p.name != ".lock" for p in directory.iterdir()):
        raise ValueError("Use an empty directory or an existing forecast log")
    records = read_issued(directory)
    opens = hourly_history().open
    cutoff = len(opens)
    path = directory / "opens.csv"
    if path.exists():
        recent = pd.read_csv(path, parse_dates=["timestamp"], converters={"open": float})
        opens = pd.concat([opens, recent.set_index("timestamp").open])
        validate_opens(opens)
    if not offline:
        opens = fetch_opens(opens, now().floor("h"))
        archive.mkdir(exist_ok=True)
        replace_csv(opens.iloc[cutoff:].reset_index(), path)
        target = opens.index[-1] + HOUR
        destination = archive / f"{target:%Y%m%dT%H}.csv"
        if not destination.exists():
            values = issue(opens, now)
            replace_csv(values, destination)
            records = values if records is None else pd.concat([records, values], ignore_index=True)
            print(f"Recorded forecasts for {target}.")
        else:
            print(f"Preserved existing forecasts for {target}.")

    if records is None:
        raise ValueError("No recorded forecasts available")
    scored = score(records, opens)
    summary = summarize(scored, opens.index[-1])
    snapshot = validation_snapshot(scored, opens.index[-1])
    replace_csv(scored, directory / "scores.csv")
    replace_csv(summary, directory / "summary.csv")
    # Publish one complete snapshot so readers never have to join changing CSVs.
    path = directory / REPORT.name
    temp = path.with_suffix(".tmp")
    temp.write_text(snapshot.model_dump_json(indent=2) + "\n", encoding="utf-8")
    temp.replace(path)
    print("Prospective forecasts only. n counts completed observations.")
    print(f"Prices through {opens.index[-1]}. Latest forecast start {scored.start.max()}.")
    display = summary.reindex(columns=["hours", "n", "pending", "missed_starts",
                                       "benchmark_rmse_bp", "model_rmse_bp", "gain_pct",
                                       "model_bias_bp"])
    print(display.round(3).to_string(index=False, na_rep="—"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", required=True, type=Path, help="Forecast log directory")
    parser.add_argument("--offline", action="store_true", help="Only rescore the local log")
    args = parser.parse_args()
    print(f"Forecast update started at {utc_now()} (offline={args.offline}).")
    args.directory.mkdir(parents=True, exist_ok=True)
    with (args.directory / ".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        run(args.directory, args.offline)
    print(f"Forecast update completed at {utc_now()}.")


if __name__ == "__main__":
    main()
