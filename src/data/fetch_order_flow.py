"""Fetch the BTCUSDT candles whose local CSV lacks taker-buy volume."""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

from .fetch_strategy_holdout import ROOT, archive, download

FLOW_ROOT = ROOT.with_name("order_flow")
PERIODS = tuple(
    f"{year}-{month:02d}" for year in (2024, 2025, 2026)
    for month in range(1, 13) if (year, month) <= (2026, 10)
) + tuple(f"2026-11-{day:02d}" for day in range(1, 5))
# The original local OHLCV files and public ZIPs differ on these UTC dates.
CHECK_DAYS = ("2024-03-27", "2024-03-28", "2024-10-28", "2025-01-14", "2026-11-04")


def check_file(day):
    start = int(datetime.fromisoformat(day).replace(tzinfo=timezone.utc).timestamp()) * 1000
    url = ("https://fapi.binance.com/fapi/v1/klines?symbol=BTCUSDT&interval=1h"
           f"&startTime={start}&endTime={start + 86_400_000 - 1}&limit=24")
    return url, FLOW_ROOT / f"rest-{day}.json"


def main():
    FLOW_ROOT.mkdir(parents=True, exist_ok=True)
    files = [archive("klines", period, FLOW_ROOT) for period in PERIODS]
    files.extend(map(check_file, CHECK_DAYS))
    with ThreadPoolExecutor(max_workers=4) as pool:
        cached = list(pool.map(download, files))
    print(f"Order flow archives cached: {sum(cached)}/{len(cached)}")
    if not all(cached):
        raise SystemExit("Incomplete candle history. Rerun to fetch missing files.")


if __name__ == "__main__":
    main()
