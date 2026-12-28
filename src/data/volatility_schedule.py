"""Manage the current user's hourly BTCUSDT forecast job on Linux."""

import argparse
import os
import shlex
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MARKER = b"# crypto-price-engine-volatility-hourly"


def job(root=ROOT):
    # Cron treats percent signs as newlines even inside shell quotes.
    if any(c in str(root) for c in "%\r\n"):
        raise ValueError("Unsupported character in project path")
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


def edited(current, install):
    """Only add or remove this checkout's exact entry, preserving other bytes."""
    entry = job()
    lines = current.splitlines(keepends=True)
    related = [line for line in lines if not line.lstrip().startswith(b"#")
               and (MARKER in line or b"src.data.volatility_forward" in line)]
    if related and related != [entry]:
        raise ValueError("A different forecast job already exists. The crontab was left unchanged.")
    if install and not related:
        if current and not current.endswith(b"\n"):
            raise ValueError("Existing crontab lacks a final newline")
        return current + entry
    if not install and related:
        return b"".join(line for line in lines if line != entry)
    return current


def manage(action):
    current = read_crontab()
    if action == "status":
        active = job() in current.splitlines(keepends=True)
        print("Hourly forecast job installed." if active else "Hourly forecast job absent.")
        return
    updated = edited(current, action == "install")
    if updated != current:
        if action == "install":
            (ROOT / "reports").mkdir(exist_ok=True)
        subprocess.run(["/usr/bin/crontab", "-n", "-"], input=updated, check=True)
        if read_crontab() != current:
            raise RuntimeError("The crontab changed during validation. No update made.")
        subprocess.run(["/usr/bin/crontab", "-"], input=updated, check=True)
        if read_crontab() != updated:
            raise RuntimeError("Could not verify the installed crontab")
    print("Hourly forecast job installed." if action == "install" else "Hourly forecast job absent.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("install", "status", "remove"))
    manage(parser.parse_args().action)
