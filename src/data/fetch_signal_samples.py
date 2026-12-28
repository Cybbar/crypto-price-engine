"""Cache public BTCUSDT samples on a calendar selected before scoring."""

import argparse
import gzip
import subprocess
import zlib
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from io import BytesIO

from .fetch_strategy_holdout import BASE, ROOT, download

SAMPLES = ROOT.with_name("predictive_signals")
DAYS = tuple(date(y, m, 1) for y in range(2020, 2027) for m in range(1, 13)
             if (y, m) >= (2020, 9))


def metrics_file(day):
    name = f"BTCUSDT-metrics-{day}.zip"
    return f"{BASE}/daily/metrics/BTCUSDT/{name}", SAMPLES / name


def liquidation_file(day):
    url = ("https://datasets.tardis.dev/v1/binance-futures/liquidations/"
           f"{day:%Y/%m/%d}/PERPETUALS.csv.gz")
    return url, SAMPLES / f"liquidations-{day}.csv.gz"


def download_liquidations(day):
    url, path = liquidation_file(day)
    if path.exists():
        return True
    # Retry with a fresh output buffer so a partial gzip stream from a
    # timed-out request cannot be prepended to a successful response.
    for _ in range(2):
        try:
            data = subprocess.check_output([
                "curl", "-qfsSL", "--proto", "=https", "--max-time", "90",
                "--max-filesize", "10000000", url,
            ])
            with gzip.GzipFile(fileobj=BytesIO(data)) as stream:
                if not stream.readline(512).startswith(b"exchange,symbol,timestamp,local_timestamp,"):
                    raise ValueError("Unexpected header")
                if len(stream.read(50_000_001)) > 50_000_000:
                    raise ValueError("Oversized liquidation sample")
        except (ValueError, gzip.BadGzipFile, EOFError, zlib.error, subprocess.CalledProcessError) as exc:
            print(day, str(exc), flush=True)
            continue
        with path.open("xb") as stream:
            stream.write(data)
        return True
    return False


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--series", choices=("interest", "liquidations", "both"), default="both")
    args = parser.parse_args()
    SAMPLES.mkdir(parents=True, exist_ok=True)
    results = []
    with ThreadPoolExecutor(max_workers=6) as pool:
        if args.series != "liquidations":
            results.extend(pool.map(download, map(metrics_file, DAYS)))
        if args.series != "interest":
            results.extend(pool.map(download_liquidations, DAYS))
    print(f"Sample files: {sum(results)}/{len(results)}")
    if not all(results):
        raise SystemExit("Incomplete data. Retry to fetch missing samples.")


if __name__ == "__main__":
    main()
