"""Manage the current user's BTCUSDT forecast and breakout jobs on Linux."""

import argparse
import os
import shlex
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MARKER = b"# crypto-price-engine-volatility-hourly"
BREAKOUT_MARKER = b"# crypto-price-engine-breakout-daily"


def job(root=ROOT, *, breakout=False):
    # Cron treats percent signs as newlines even inside shell quotes.
    if any(c in str(root) for c in "%\r\n"):
        raise ValueError("Unsupported character in project path")
    if breakout:
        # Cron uses local time. Check UTC in the shell before starting Python.
        command = (
            r'15,45 * * * * if [ "$(/usr/bin/date -u +\%H)" = 00 ]; then '
            f"cd {shlex.quote(str(root))} && /usr/bin/timeout -k 30s 10m "
            ".venv/bin/python -B -u -m src.data.breakout_forward "
            ">> reports/breakout-collector.log 2>&1; fi"
        )
        return os.fsencode(command) + b" " + BREAKOUT_MARKER + b"\n"
    command = (
        f"5 * * * * cd {shlex.quote(str(root))} && "
        "/usr/bin/timeout -k 30s 10m .venv/bin/python -B -u -m src.data.volatility_forward "
        "--directory reports/volatility_forward >> reports/volatility-collector.log 2>&1"
    )
    return os.fsencode(command) + b" " + MARKER + b"\n"


def read_crontab():
    result = subprocess.run(["/usr/bin/crontab", "-l"], capture_output=True,
                            env={**os.environ, "LC_ALL": "C"}, check=False)
    if result.returncode == 1 and result.stderr.startswith(b"no crontab for "):
        return b""
    result.check_returncode()
    return result.stdout


def edited(current, install, *, breakout=False):
    """Only add or remove this checkout's exact entry, preserving other bytes."""
    entry = job(breakout=breakout)
    marker = BREAKOUT_MARKER if breakout else MARKER
    module = b"src.data.breakout_forward" if breakout else b"src.data.volatility_forward"
    lines = current.splitlines(keepends=True)
    related = [line for line in lines if not line.lstrip().startswith(b"#")
               and (marker in line or module in line)]
    if related and related != [entry]:
        raise ValueError("A different forecast job already exists. The crontab was left unchanged.")
    if install and not related:
        if current and not current.endswith(b"\n"):
            raise ValueError("Existing crontab lacks a final newline")
        return current + entry
    if not install and related:
        return b"".join(line for line in lines if line != entry)
    return current


def manage(action, *, breakout=False):
    current = read_crontab()
    label = "Daily breakout" if breakout else "Hourly forecast"
    if action == "status":
        active = job(breakout=breakout) in current.splitlines(keepends=True)
        print(f"{label} job installed." if active else f"{label} job absent.")
        return
    updated = edited(current, action == "install", breakout=breakout)
    if updated != current:
        if action == "install":
            (ROOT / "reports").mkdir(exist_ok=True)
        subprocess.run(["/usr/bin/crontab", "-n", "-"], input=updated, check=True)
        if read_crontab() != current:
            raise RuntimeError("The crontab changed during validation. No update made.")
        subprocess.run(["/usr/bin/crontab", "-"], input=updated, check=True)
        if read_crontab() != updated:
            raise RuntimeError("Could not verify the installed crontab")
    print(f"{label} job installed." if action == "install" else f"{label} job absent.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("install", "status", "remove"))
    parser.add_argument("--breakout", action="store_true", help="Manage the separate daily breakout job")
    args = parser.parse_args()
    manage(args.action, breakout=args.breakout)
