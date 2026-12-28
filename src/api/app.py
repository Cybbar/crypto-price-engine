from src.paper.incident_reader import read_incident_summaries
from fastapi import FastAPI
import sqlite3
from pathlib import Path
from fastapi import HTTPException
from datetime import date, datetime, timezone
from src.paper.monitor_liveness import monitor_is_running
from src.paper.sqlite_monitor_heartbeat import MAX_HEARTBEAT_AGE_SECONDS

app = FastAPI(
    title="Crypto Price Engine API",
    description="BTC/USDT perpetual futures paper-trading backend",
    version="0.1.0",
)


@app.get("/health")
def health_check():
    return {
        "status": "ok",
        "service": "crypto-price-engine",
        "mode": "paper",
        "real_trading_enabled": False,
    }


# Project root: crypto-price-engine/
ROOT = Path(__file__).resolve().parents[2]

PAPER_DB = ROOT / "data" / "paper" / "paper_account.sqlite3"


@app.get("/account")
def get_paper_account():
    """Read paper account information without modifying SQLite."""

    if not PAPER_DB.is_file():
        raise HTTPException(
            status_code=503,
            detail="Paper account database unavailable.",
        )

    try:
        with sqlite3.connect(
            PAPER_DB.resolve().as_uri() + "?mode=ro",
            uri=True,
            timeout=5,
        ) as conn:

            account = conn.execute(
                "SELECT balance, currency "
                "FROM account WHERE id=1"
            ).fetchone()

            if account is None:
                raise HTTPException(
                    status_code=503,
                    detail="Paper account not initialized.",
                )

            open_positions = conn.execute(
                "SELECT COUNT(*) FROM positions "
                "WHERE status='open'"
            ).fetchone()[0]

            risk = conn.execute(
                "SELECT utc_day, locked FROM daily_risk "
                "WHERE id=1"
            ).fetchone()

    except sqlite3.DatabaseError:
        raise HTTPException(
            status_code=503,
            detail="Paper account data unavailable.",
        )

    return {
        "mode": "paper",
        "cash_balance_usdt": account[0],
        "currency": account[1],
        "open_positions": open_positions,
        "daily_risk_date": risk[0] if risk else None,
        "daily_risk_locked": bool(risk[1]) if risk else None,
        "real_trading_enabled": False,
    }


@app.get("/positions")
def get_open_positions():
    """Read currently open paper positions."""

    if not PAPER_DB.is_file():
        raise HTTPException(
            status_code=503,
            detail="Paper database unavailable.",
        )

    try:
        with sqlite3.connect(
            PAPER_DB.resolve().as_uri() + "?mode=ro",
            uri=True,
            timeout=5,
        ) as conn:
            conn.row_factory = sqlite3.Row

            positions = conn.execute(
                """
                SELECT id, direction, entry_price,
                       stop_price, quantity_btc, status
                FROM positions
                WHERE status = 'open'
                """
            ).fetchall()

            result = [dict(row) for row in positions]

    except sqlite3.DatabaseError:
        raise HTTPException(
            status_code=503,
            detail="Unable to read paper positions.",
        )

    return {
        "mode": "paper",
        "open_positions": len(result),
        "positions": result,
        "real_trading_enabled": False,
    }


@app.get("/transactions")
def get_transactions():
    """Read the latest paper-trading transactions."""

    if not PAPER_DB.is_file():
        raise HTTPException(
            status_code=503,
            detail="Paper database unavailable.",
        )

    try:
        with sqlite3.connect(
            PAPER_DB.resolve().as_uri() + "?mode=ro",
            uri=True,
            timeout=5,
        ) as conn:
            conn.row_factory = sqlite3.Row

            rows = conn.execute(
                """
                SELECT id, position_id, kind, amount
                FROM transactions
                ORDER BY rowid DESC
                LIMIT 50
                """
            ).fetchall()

            transactions = [dict(row) for row in rows]

    except sqlite3.DatabaseError:
        raise HTTPException(
            status_code=503,
            detail="Unable to read transaction history.",
        )

    return {
        "mode": "paper",
        "count": len(transactions),
        "transactions": transactions,
        "real_trading_enabled": False,
    }


@app.get("/incidents")
def get_paper_incidents():
    """Retrieve sanitized paper-trading incident summaries."""

    if not PAPER_DB.is_file():
        raise HTTPException(
            status_code=503,
            detail="Paper database unavailable.",
        )

    try:
        incidents = read_incident_summaries(
            PAPER_DB,
            limit=20,
        )

    except (RuntimeError, OSError, ValueError, UnicodeError):
        raise HTTPException(
            status_code=503,
            detail=(
                "Incident reports unavailable. "
                "Manual review required."
            ),
        )

    return {
        "mode": "paper",
        "count": len(incidents),
        "incidents": incidents,
        "real_trading_enabled": False,
    }


def _heartbeat_timing(checked_at, now):
    """Check freshness before rounding the age for display."""
    if checked_at is None:
        return False, None
    try:
        checked = datetime.fromisoformat(checked_at)
        age = (now - checked).total_seconds()
    except (ValueError, TypeError, OverflowError):
        return False, None
    return 0 <= age <= MAX_HEARTBEAT_AGE_SECONDS, round(age, 2)


@app.get("/monitor-status")
def get_monitor_status():
    """Read monitoring health. Exit-only checks never authorize new entries."""

    if not PAPER_DB.is_file():
        raise HTTPException(
            status_code=503,
            detail="Paper database unavailable.",
        )

    try:
        with sqlite3.connect(
            PAPER_DB.resolve().as_uri() + "?mode=ro",
            uri=True,
            timeout=5,
        ) as conn:
            # Read the position and both heartbeats from one SQLite snapshot.
            conn.execute("BEGIN")
            open_positions, position_id = conn.execute(
                "SELECT COUNT(*), MIN(id) FROM positions "
                "WHERE status='open'"
            ).fetchone()

            risk = conn.execute(
                "SELECT utc_day FROM daily_risk WHERE id=1"
            ).fetchone()

            # Each table is created on its first successful check.
            tables = {
                row[0] for row in conn.execute(
                    "SELECT name FROM sqlite_master WHERE type='table' "
                    "AND name IN ('monitor_heartbeat', 'exit_only_heartbeat')"
                )
            }

            heartbeat = None
            if "monitor_heartbeat" in tables:
                heartbeat = conn.execute(
                    "SELECT utc_day, checked_at_utc "
                    "FROM monitor_heartbeat WHERE id=1"
                ).fetchone()

            exit_heartbeat = None
            if open_positions == 1 and "exit_only_heartbeat" in tables:
                exit_heartbeat = conn.execute(
                    "SELECT checked_at_utc FROM exit_only_heartbeat "
                    "WHERE id=1 AND position_id=?",
                    (position_id,),
                ).fetchone()

        now = datetime.now(timezone.utc)
        today = now.date()
        try:
            risk_day = date.fromisoformat(risk[0]) if risk else None
        except (ValueError, TypeError):
            risk_day = None
        risk_day_current = risk_day == today

        heartbeat_day, checked_at = heartbeat or (None, None)
        heartbeat_recent, heartbeat_age = _heartbeat_timing(checked_at, now)
        heartbeat_recent = (
            heartbeat_recent and risk_day_current and heartbeat_day == today.isoformat()
        )

        exit_recent, exit_age = _heartbeat_timing(
            exit_heartbeat[0] if exit_heartbeat else None, now
        )
        exit_recent = exit_recent and risk_day is not None and risk_day < today

        lock_held = monitor_is_running(PAPER_DB)

        if not lock_held:
            state = "OFFLINE"
        elif open_positions and not risk_day_current:
            state = "EXIT_ONLY_VERIFIED" if exit_recent else "EXIT_ONLY_UNVERIFIED"
        elif heartbeat_recent:
            state = "HEARTBEAT_RECENT"
        else:
            state = "HEARTBEAT_STALE_OR_MISSING"

        return {
            "mode": "paper",
            "monitor_state": state,
            "monitor_lock_held": lock_held,
            "heartbeat_recent": heartbeat_recent,
            "heartbeat_age_seconds": heartbeat_age,
            "exit_only_heartbeat_recent": exit_recent,
            "exit_only_heartbeat_age_seconds": exit_age,
            "open_positions": open_positions,
            "risk_day_current": risk_day_current,
            "requires_attention": (
                open_positions > 0
                and state not in {"HEARTBEAT_RECENT", "EXIT_ONLY_VERIFIED"}
            ),
            "real_trading_enabled": False,
        }

    except (sqlite3.DatabaseError, OSError, RuntimeError):
        raise HTTPException(
            status_code=503,
            detail="Monitoring status unavailable.",
        )
