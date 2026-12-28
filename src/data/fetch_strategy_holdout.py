"""Download public BTCUSDT historical inputs to a separate research cache."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from io import BytesIO
import json
import subprocess
import zipfile

BASE = "https://data.binance.vision/data/futures/um"
ROOT = Path(__file__).resolve().parents[2] / "data/futures/strategy_01"
MONTHS = ["2021-12"] + [f"{y}-{m:02d}" for y in (2022, 2023) for m in range(1, 13)]
REVERSION_ROOT = ROOT.with_name("strategy_02")
REVERSION_MONTHS = [f"{year}-{month:02d}" for year in (2020, 2021)
                    for month in range(1, 13) if (year, month) != (2021, 12)]


def archive(kind, period, root=ROOT):
    interval = "monthly" if len(period) == 7 else "daily"
    if kind == "klines":
        path = f"klines/BTCUSDT/1h/BTCUSDT-1h-{period}.zip"
    else:
        path = f"fundingRate/BTCUSDT/BTCUSDT-fundingRate-{period}.zip"
    return f"{BASE}/{interval}/{path}", root / Path(path).name


def download(pair):
    url, dest = pair
    if dest.exists():
        return True
    try:
        data = subprocess.check_output([
            "curl", "-q", "-fsS", "--max-time", "45", "--retry", "1", url,
        ], stderr=subprocess.PIPE)
        if dest.suffix == ".zip":
            with zipfile.ZipFile(BytesIO(data)) as z:
                if len(z.infolist()) != 1 or z.infolist()[0].file_size > 2_000_000 or z.testzip():
                    raise ValueError("Invalid monthly CSV archive")
        else:
            records = json.loads(data)
            if not isinstance(records, list) or not records:
                raise ValueError("Missing market data")
        with dest.open("xb") as f:
            f.write(data)
        return True
    except (ValueError, zipfile.BadZipFile, subprocess.CalledProcessError) as exc:
        print(dest.name, getattr(exc, "stderr", b"") or str(exc), flush=True)
        return False


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--experiment", choices=("01", "02"), default="01")
    args = parser.parse_args()
    reversion = args.experiment == "02"
    root, months = (REVERSION_ROOT, REVERSION_MONTHS) if reversion else (ROOT, MONTHS)
    root.mkdir(parents=True, exist_ok=True)
    history = [archive(kind, m, root) for m in months for kind in ("klines", "fundingRate")]
    api = "https://fapi.binance.com/fapi/v1/"
    window = "startTime=1793822400000&endTime=1798415999999"
    forward = [
        (api + f"klines?symbol=BTCUSDT&interval=1h&{window}&limit=1500", ROOT / "forward_klines.json"),
        (api + f"fundingRate?symbol=BTCUSDT&{window}&limit=1000", ROOT / "forward_funding.json"),
    ]
    files = history if reversion else forward + history
    with ThreadPoolExecutor(max_workers=6) as pool:
        ok = list(pool.map(download, files))
    print(f"Experiment {args.experiment}: {sum(ok)}/{len(files)} files cached.")
    if not all(ok):
        raise SystemExit("Incomplete download. Existing files retained for retry.")


if __name__ == "__main__":
    main()
