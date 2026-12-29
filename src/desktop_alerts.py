"""Local GNOME/Freedesktop alerts for paper research. No exchange or ledger writes."""

import argparse
import fcntl
import json
import os
import subprocess
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from tempfile import NamedTemporaryFile

from fastapi import HTTPException

from src.api import app, dashboard


@dataclass(frozen=True)
class Alert:
    key: str
    title: str
    body: str
    critical: bool = False


def notify(alert):
    """Accept a delivery only when the desktop server returns a notification ID."""
    result = subprocess.run(
        ["notify-send", "--app-name=Price Engine", "--print-id",
         "--urgency=critical" if alert.critical else "--urgency=normal",
         "--icon=dialog-warning" if alert.critical else "--icon=dialog-information",
         "--", alert.title, alert.body],
        capture_output=True, text=True, timeout=5, check=True,
    )
    if not result.stdout.strip().isdigit() or int(result.stdout.strip()) <= 0:
        raise OSError("No desktop notification ID")
    return int(result.stdout.strip())


def candidates(state, now, monitor, paper, breakout):
    """Keep active conditions distinct from one-time signal announcements."""
    alerts = []
    if breakout and breakout["recent"]:
        row = breakout["recent"][0]
        start = row["start"]
        if (row["decision"] in {"LONG", "SHORT"} and row["state"] == "PENDING"
                and -timedelta(hours=1) <= now - start < timedelta(days=1)):
            alerts.append(Alert(
                "signal:" + start.isoformat(), "BTC/USDT · " + row["decision"] + " breakout",
                f"Paper research signal for {start:%b %d, %H:%M} UTC. No order placed.",
            ))

    risk_stale = paper and paper["risk_day"] != now.date().isoformat()
    if risk_stale:
        alerts.append(Alert("rollover:" + paper["risk_day"], "Paper risk day needs review",
                            "Check the account before rollover. New entries are blocked."))
    elif paper and paper["locked"]:
        alerts.append(Alert("lock:" + paper["risk_day"], "Paper daily loss limit reached",
                            "The daily lock is active. New paper entries are blocked.", True))

    exposed = bool((monitor and monitor["open_positions"]) or (paper and paper["positions"]))
    healthy = monitor and monitor["monitor_state"] in {"HEARTBEAT_RECENT", "EXIT_ONLY_VERIFIED"}
    if healthy and paper:
        state.pop("unhealthy_since", None)
        if state.get("recovery_due"):
            alerts.append(Alert("recovered", "Paper monitor restored",
                                "Verified exit-only checks resumed." if not monitor["risk_day_current"]
                                else "Verified mark-price checks resumed."))
    elif exposed:
        alerts.append(Alert("unprotected", "Paper position needs attention",
                            "An open position has no verified monitoring. Check System now.", True))
    elif not risk_stale:
        # Ignore brief reconnects and startup delays on a flat account.
        since = state.setdefault("unhealthy_since", now.timestamp())
        if now.timestamp() - since >= 30:
            body = ("The paper account or monitor status could not be read." if not monitor or not paper
                    else "The monitor is offline." if monitor["monitor_state"] == "OFFLINE"
                    else "No recent verified mark-price check.")
            alerts.append(Alert("monitor", "Paper monitoring unavailable", body + " Check System."))
    return alerts


def check(state, now, monitor, paper, breakout, send=notify):
    alerts = candidates(state, now, monitor, paper, breakout)
    old = set(state.get("active", []))
    active = []
    history = state.setdefault("history", [])
    failed = False
    for alert in sorted(alerts, key=lambda item: not item.critical):
        if alert.key not in old and alert.key not in (state.get("last_signal"), state.get("last_risk")):
            try:
                send(alert)
            except (OSError, subprocess.SubprocessError):
                failed = True
                print("Desktop delivery failed for", alert.title, flush=True)
                continue
            if alert.key.startswith("signal:"):
                state["last_signal"] = alert.key
            if alert.key.startswith(("lock:", "rollover:")):
                state["last_risk"] = alert.key
            if alert.key in {"monitor", "unprotected"}:
                state["recovery_due"] = True
            elif alert.key == "recovered":
                state.pop("recovery_due", None)
            history.insert(0, {"at": now.isoformat(), "title": alert.title, "body": alert.body})
            del history[12:]
            print("Desktop accepted", alert.title, flush=True)
        active.append(alert.key)
    state.update(active=active, failed=failed, checked_at=now.isoformat())


def save(path, state):
    with NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as file:
        json.dump(state, file)
    os.replace(file.name, path)


def run(path):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with path.with_suffix(".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        state = json.loads(path.read_text()) if path.exists() else {}
        while True:
            try:
                monitor = app.get_monitor_status()
            except HTTPException:
                monitor = None
            now = datetime.now(timezone.utc)
            paper = dashboard.available(dashboard.paper, app.PAPER_DB)
            breakout = dashboard.available(dashboard.breakout, now)
            check(state, now, monitor, paper, breakout)
            save(path, state)
            time.sleep(10)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--test", action="store_true", help="Send one labeled desktop test and exit")
    if parser.parse_args().test:
        print("Desktop accepted test ID", notify(Alert(
            "test", "Price Engine · Test notification",
            "Desktop alerts for paper signals, risk limits and monitoring are connected.",
        )))
    else:
        run(dashboard.ALERTS_FILE)
