"""Read a single prospective forecast snapshot without fitting or fetching data."""

import argparse
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

from pydantic import (
    AwareDatetime, BaseModel, ConfigDict, NonNegativeFloat, NonNegativeInt, PositiveInt,
    model_validator,
)

REPORT = Path(__file__).resolve().parents[2] / "reports/volatility_forward/validation.json"
HOUR = timedelta(hours=1)
WINDOW = timedelta(days=30)
# The hourly job starts at minute 05 with a ten-minute time limit.
UPDATE_ALLOWANCE = timedelta(minutes=15)


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class Comparison(Record):
    n: PositiveInt
    model_rmse_bp: NonNegativeFloat
    benchmark_rmse_bp: NonNegativeFloat
    model_mae_bp: NonNegativeFloat
    benchmark_mae_bp: NonNegativeFloat
    model_bias_bp: float
    benchmark_bias_bp: float
    gain_pct: float | None


class Horizon(Record):
    hours: PositiveInt
    latest_model_bp: NonNegativeFloat
    latest_benchmark_bp: NonNegativeFloat
    completed: NonNegativeInt
    pending: NonNegativeInt
    review: Comparison | None
    non_overlapping: Comparison | None


class Snapshot(Record):
    first_start: AwareDatetime
    latest_start: AwareDatetime
    latest_issued: AwareDatetime
    prices_through: AwareDatetime
    next_outcome: AwareDatetime | None
    starts: PositiveInt
    review_starts: PositiveInt
    horizons: list[Horizon]

    @model_validator(mode="after")
    def check_snapshot(self):
        times = [self.first_start, self.latest_start, self.prices_through]
        if self.next_outcome is not None:
            times.append(self.next_outcome)
        if any(t.utcoffset() or t.minute or t.second or t.microsecond for t in times):
            raise ValueError("Expected UTC hourly boundaries")
        if not (self.first_start <= self.latest_start <= self.prices_through + HOUR
                and self.latest_start - HOUR <= self.latest_issued < self.latest_start):
            raise ValueError("Invalid forecast timing")
        slots = (self.latest_start - self.first_start) // HOUR + 1
        if (self.starts > slots or self.review_starts > self.starts
                or self.review_starts > WINDOW // HOUR
                or self.starts - self.review_starts > max(0, slots - WINDOW // HOUR)):
            raise ValueError("Inconsistent forecast coverage")
        if [item.hours for item in self.horizons] != [1, 4, 12, 24]:
            raise ValueError("Missing or duplicate forecast horizons")
        for item in self.horizons:
            count = item.review.n if item.review else 0
            subset = item.non_overlapping.n if item.non_overlapping else 0
            if (item.completed + item.pending != self.starts
                    or item.pending > item.hours + 1
                    or count > min(self.review_starts, item.completed)
                    or count + item.pending < self.review_starts
                    or subset > min(count, WINDOW // (item.hours * HOUR))):
                raise ValueError("Inconsistent forecast counts")
        if (any(item.pending for item in self.horizons) != (self.next_outcome is not None)
                or self.next_outcome is not None and self.next_outcome <= self.prices_through):
            raise ValueError("Inconsistent pending outcome")
        return self


def read_status(path, now):
    snapshot = Snapshot.model_validate_json(path.read_bytes())
    now = now.astimezone(timezone.utc)
    hour = now.replace(minute=0, second=0, microsecond=0)
    if snapshot.prices_through > hour or snapshot.latest_issued > now:
        raise ValueError("Forecast snapshot is in the future")
    # Offline rescoring must never make an old forecast look current.
    through = min(snapshot.latest_start - HOUR, snapshot.prices_through)
    if through == hour:
        state = "CURRENT"
    elif through == hour - HOUR and now < hour + UPDATE_ALLOWANCE:
        state = "AWAITING_UPDATE"
    else:
        state = "STALE"
    slots = (snapshot.latest_start - snapshot.first_start) // HOUR + 1
    last = snapshot.first_start + WINDOW - HOUR
    end = last + 24 * HOUR
    # A start can still be issued until its hourly boundary.
    trailing = max(0, (hour - snapshot.latest_start) // HOUR)
    review_trailing = max(0, (min(hour, last) - snapshot.latest_start) // HOUR)
    return {
        "collector_state": state,
        "research_only": True,
        "real_trading_enabled": False,
        "trailing_missing_starts": trailing,
        "missed_starts": slots - snapshot.starts,
        "review": {
            "last_start": last.isoformat(),
            "last_outcome": end.isoformat(),
            "trailing_missing_starts": review_trailing,
            "scheduled_starts": WINDOW // HOUR,
            "missed_starts": min(slots, WINDOW // HOUR) - snapshot.review_starts,
            "window_closed": snapshot.prices_through >= end,
        },
        **snapshot.model_dump(mode="json"),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", type=Path, default=REPORT.parent)
    args = parser.parse_args()
    try:
        status = read_status(args.directory / REPORT.name, datetime.now(timezone.utc))
    except (OSError, ValueError, OverflowError):
        parser.error("Forecast snapshot missing or invalid")
    print(json.dumps(status, indent=2, allow_nan=False))
    if status["collector_state"] == "STALE":
        raise SystemExit(1)


if __name__ == "__main__":
    main()
