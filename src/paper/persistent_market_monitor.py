"""Monitor a BTC perpetual paper account under an exclusive process lock.

Checks market prices, updates SQLite heartbeats and evaluates paper stops.
No exchange orders are placed. The daily risk state must already exist.
"""

import argparse
import os
import sqlite3
import time
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from .sqlite_monitor_heartbeat import record_verified_equity_check
from .paper_startup import inspect_paper_startup
from .paper_stop_loss import evaluate_stop_exit

def revoke_heartbeat(database_path):
    """Fail closed after a detected monitor error; no auto-created database."""
    path = Path(database_path)
    if not path.is_file():
        raise RuntimeError("Database missing; cannot revoke heartbeat.")

    with sqlite3.connect(path, timeout=10) as conn:
        conn.execute("BEGIN IMMEDIATE")
        if conn.execute("PRAGMA user_version").fetchone()[0] != 1:
            raise RuntimeError("Unexpected SQLite schema; cannot revoke heartbeat.")
        # If the table is missing, trade opening already fails closed; do not
        # silently treat an unexpected schema as a successful revocation.
        table_exists = conn.execute(
            "SELECT 1 FROM sqlite_master "
            "WHERE type = 'table' AND name = 'monitor_heartbeat'"
        ).fetchone()

        if table_exists:
            conn.execute(
                "DELETE FROM monitor_heartbeat WHERE id = 1"
            )

def transition_to_exit_only_if_needed(
    db_path, remaining_cycles, interval_seconds
):
    """Switch an overnight position to exit-only monitoring.

    Must be called while the safe runner holds the monitor lock.
    """

    account = inspect_paper_startup(db_path)

    # Existing UTC day: continue normal monitoring.
    if account["saved_day"] == account["current_utc_day"]:
        return None

    # Immediately remove any old entry authorization.
    revoke_heartbeat(db_path)

    if account["saved_day"] > account["current_utc_day"]:
        raise RuntimeError(
            "Future-dated risk state. Monitoring blocked."
        )

    # A stale trading day with no open position requires
    # explicit rollover, not automatic initialization.
    if (
        account["open_positions"] != 1
        or account["status"]
        != "OPEN_POSITION_REQUIRES_RECONCILIATION"
    ):
        raise RuntimeError(
            "UTC day changed. Daily rollover required. "
            "New trading entries blocked."
        )

    # Import here to avoid a circular import at module startup.
    from .safe_monitor_runner import (
        validate_open_position_recovery,
        run_exit_only_monitor,
    )

    recovered = validate_open_position_recovery(
        Path(db_path),
        account,
        allow_previous_day=True,
    )

    print("UTC MIDNIGHT TRANSITION DETECTED", flush=True)
    print(
        "Existing position validated:",
        recovered["position_id"],
        flush=True,
    )
    print(
        "Switching to EXIT-ONLY monitoring.",
        flush=True,
    )
    print(
        "New trade entries: DISABLED",
        flush=True,
    )

    return run_exit_only_monitor(
        db_path=db_path,
        cycles=remaining_cycles,
        interval_seconds=interval_seconds,
    )


def run_monitor(database_path, cycles=3, interval_seconds=5):
    """Start the account's exclusive monitor. Zero cycles runs until stopped."""
    # The safe runner imports the loop below and owns the lock through cleanup.
    from .safe_monitor_runner import start_safe_monitor

    return start_safe_monitor(database_path, cycles, interval_seconds)


def _run_monitor_locked(database_path, cycles, interval_seconds):
    """Run after start_safe_monitor has acquired the lock and checked startup."""
    if not isinstance(cycles, int) or cycles < 0:
        raise ValueError("cycles must be a nonnegative integer")
    if not 0 <= interval_seconds <= 3600:
        raise ValueError("interval_seconds must be between 0 and 3600")

    path = Path(database_path)
    if not path.is_file():
        raise RuntimeError("Existing paper database required; monitoring stopped.")

    count = 0
    while cycles == 0 or count < cycles:
        remaining = 0 if cycles == 0 else cycles - count

        recovery_checks = transition_to_exit_only_if_needed(
            path,
            remaining_cycles=remaining,
            interval_seconds=interval_seconds,
        )

        if recovery_checks is not None:
            return count + recovery_checks
        try:
            # Fetch a verified BTC mark price and update account equity.
            snapshot = record_verified_equity_check(path)

            # Check whether an open position has reached its stop.
            stop_status, settlement_balance = evaluate_stop_exit(
                path,
                snapshot["mark_price"],
            )

            # Invalidate authorization after any settlement.
            if stop_status in {"SETTLED", "ALREADY_CLOSED"}:
                revoke_heartbeat(path)


        except Exception as exc:
            # First revoke any previous trade authorization.
            try:
                revoke_heartbeat(path)
            except Exception as revoke_exc:
                raise RuntimeError(
                    "Monitoring failed and heartbeat revocation failed. "
                    "Trade authorization must remain blocked."
                ) from revoke_exc

            # Midnight may have occurred during the price fetch
            # or equity evaluation, after our initial date check.
            try:
                state = inspect_paper_startup(path)
            except Exception as inspect_exc:
                raise RuntimeError(
                    "Monitoring failed; heartbeat revoked; "
                    "account state could not be verified."
                ) from inspect_exc

            if (
                state["saved_day"] < state["current_utc_day"]
                and state["status"]
                == "OPEN_POSITION_REQUIRES_RECONCILIATION"
            ):
                print(
                    "UTC day changed during monitoring check.",
                    flush=True,
                )
                print(
                    "Attempting EXIT-ONLY recovery.",
                    flush=True,
                )

                remaining = (
                    0 if cycles == 0 else cycles - count
                )

                try:
                    recovered_checks = (
                        transition_to_exit_only_if_needed(
                            path,
                            remaining_cycles=remaining,
                            interval_seconds=interval_seconds,
                        )
                    )
                except Exception as recovery_exc:
                    raise RuntimeError(
                        "Midnight exit-only recovery failed. "
                        "Heartbeat revoked; existing position "
                        "requires attention."
                    ) from recovery_exc

                return count + recovered_checks

            # Ordinary failures must still stop monitoring.
            raise RuntimeError(
                "Monitoring failed. Previous heartbeat revoked; "
                "no new paper opens."
            ) from exc


        count += 1
        status = "BLOCKED" if snapshot["trading_locked"] else "ALLOWED"
        print(
            f"Check {count}: "
            f"mark={Decimal(snapshot['mark_price']):.2f} USDT | "
            f"age={snapshot['mark_age_seconds']:.2f}s | "
            f"equity={snapshot['equity_usdt']} USDT | "
            f"daily risk={status}",
            flush=True,
        )
        if stop_status == "SETTLED":
            print(
                "AUTOMATIC PAPER STOP-LOSS EXECUTED | "
                f"Balance: {settlement_balance} USDT | "
                "Previous heartbeat revoked",
                flush=True,
            )

        if cycles == 0 or count < cycles:
            time.sleep(interval_seconds)
    return count


def self_test():
    """No network or persistent files; test fresh checks, breach, and failure."""
    from .paper_database import initialize_paper_database
    from .sqlite_daily_risk import initialize_daily_risk_day
    from .sqlite_monitor_heartbeat import check_monitor_heartbeat_for_open
    from .atomic_trade_open import open_paper_position

    print("PAPER MARKET MONITOR SELF-TEST")
    print("-" * 40)
    with TemporaryDirectory() as directory:
        db = Path(directory) / "paper.sqlite3"
        initialize_paper_database(db, "1000")
        initialize_daily_risk_day(db)

        # Exercise an outage while the account is eligible for startup.
        with patch(
            "src.paper.live_equity_check.fetch_validated_mark_price",
            side_effect=[
                (Decimal("100000"), 0.2),
                RuntimeError("Simulated Binance outage"),
            ],
        ):
            try:
                run_monitor(db, cycles=2, interval_seconds=0)
            except RuntimeError as exc:
                assert "heartbeat revoked" in str(exc)
            else:
                raise AssertionError("Network failure was not detected")
        with sqlite3.connect(db) as conn:
            assert conn.execute("SELECT * FROM monitor_heartbeat").fetchone() is None
        print("Failed market-data fetch: MONITOR STOPPED")

        # Initial approved heartbeat is necessary to open a paper position.
        with patch(
            "src.paper.live_equity_check.fetch_validated_mark_price",
            return_value=(Decimal("100000"), 0.3),
        ):
            record_verified_equity_check(db)
        with sqlite3.connect(db) as conn:
            approved, _ = check_monitor_heartbeat_for_open(conn, "1000")
        assert approved
        print("Initial verified heartbeat: APPROVED")

        with patch(
                "src.paper.atomic_trade_open.monitor_is_running",
                return_value=True,
        ):
            open_paper_position(
                db, "monitor001", "long",
                "100000", "99000", "0.001",
            )
        print("Fictional open position: RECORDED")

        with patch(
            "src.paper.live_equity_check.fetch_validated_mark_price",
            side_effect=[
                (Decimal("99500"), 0.2),
                (Decimal("80000"), 0.2),
            ],
        ):
            assert run_monitor(db, cycles=2, interval_seconds=0) == 2
        with sqlite3.connect(db) as conn:
            locked = conn.execute(
                "SELECT locked FROM daily_risk WHERE id=1"
            ).fetchone()[0]
        assert locked == 1
        print("Unrealized loss breached daily limit: LOCKED")

        with patch("src.paper.live_equity_check.fetch_validated_mark_price") as fetch:
            try:
                run_monitor(db, cycles=1, interval_seconds=0)
            except RuntimeError as exc:
                assert "DAILY_LOCKED" in str(exc)
            else:
                raise AssertionError("Locked account restarted")
            fetch.assert_not_called()

        with sqlite3.connect(db) as conn:
            remaining = conn.execute(
                "SELECT COUNT(*) FROM monitor_heartbeat WHERE id=1"
            ).fetchone()[0]
            locked_after_restart = conn.execute(
                "SELECT locked FROM daily_risk WHERE id=1"
            ).fetchone()[0]
        assert remaining == 0
        assert locked_after_restart == 1
        print("Previous heartbeat: REVOKED")
        print("Daily loss lock: PERSISTED")
        print("Real orders: NONE")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--db", type=Path, help="Existing SQLite paper database; omit to self-test"
    )
    parser.add_argument(
        "--cycles", type=int, default=3,
        help="Number of checks, or 0 for continuous foreground checking (default 3)",
    )
    parser.add_argument(
        "--interval", type=float, default=5.0,
        help="Seconds between successful checks (default 5)",
    )
    args = parser.parse_args()
    if args.db is None:
        self_test()
    else:
        from .live_equity_check import PriceFeedUnavailable, mark_price_session

        try:
            with mark_price_session():
                run_monitor(args.db, args.cycles, args.interval)
        except RuntimeError as exc:
            # Normal monitoring wraps the feed error after revoking its heartbeat.
            # Exit-only monitoring propagates it directly. Never retry cleanup errors.
            if isinstance(exc, PriceFeedUnavailable) or isinstance(exc.__cause__, PriceFeedUnavailable):
                print("Public mark-price connection unavailable. Monitor stopped.", flush=True)
                raise SystemExit(os.EX_TEMPFAIL) from exc
            raise


if __name__ == "__main__":
    main()
