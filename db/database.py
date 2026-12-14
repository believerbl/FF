"""
db/database.py — SQLite schema, connection helper, and all DB operations.

Tables
------
campaigns   : one row per outreach campaign (settings + status)
leads       : one row per target contact (full lifecycle)
send_logs   : audit trail for every send attempt
"""

import sqlite3
import contextlib
from datetime import datetime, timezone
from pathlib import Path
from config import DB_PATH


# ─────────────────────────── Connection helper ───────────────────────────────

def _connect() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(DB_PATH), detect_types=sqlite3.PARSE_DECLTYPES)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")   # crash-safe writes
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


@contextlib.contextmanager
def get_db():
    """Context manager that yields a connection and auto-commits or rolls back."""
    conn = _connect()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


# ─────────────────────────── Schema bootstrap ────────────────────────────────

SCHEMA = """
CREATE TABLE IF NOT EXISTS campaigns (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    name            TEXT    NOT NULL UNIQUE,
    daily_limit     INTEGER NOT NULL DEFAULT 20,
    min_delay_sec   INTEGER NOT NULL DEFAULT 180,
    max_delay_sec   INTEGER NOT NULL DEFAULT 420,
    status          TEXT    NOT NULL DEFAULT 'ACTIVE'
                            CHECK(status IN ('ACTIVE','PAUSED','DONE')),
    created_at      TEXT    NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS leads (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    campaign_id      INTEGER NOT NULL REFERENCES campaigns(id),
    company_name     TEXT    NOT NULL,
    contact_name     TEXT    NOT NULL DEFAULT 'Hiring Team',
    email            TEXT    NOT NULL,
    track            TEXT    NOT NULL DEFAULT 'GENERAL',
    custom_hook      TEXT,
    mx_valid         INTEGER NOT NULL DEFAULT 0,   -- 0=unchecked, 1=ok, -1=bad
    status           TEXT    NOT NULL DEFAULT 'PENDING'
                             CHECK(status IN (
                                 'PENDING','INVALID_DOMAIN','SENT',
                                 'BOUNCED','REPLIED','FOLLOWUP_SENT','OPTED_OUT'
                             )),
    message_id       TEXT,
    sent_at          TEXT,
    followup_due_at  TEXT,
    UNIQUE(campaign_id, email)
);

CREATE TABLE IF NOT EXISTS send_logs (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    lead_id          INTEGER NOT NULL REFERENCES leads(id),
    subject_used     TEXT,
    template_variant TEXT,
    attachment_path  TEXT,
    timestamp        TEXT    NOT NULL DEFAULT (datetime('now')),
    error_message    TEXT
);
"""


def init_db() -> None:
    """Create all tables if they don't exist yet."""
    with get_db() as conn:
        conn.executescript(SCHEMA)


# ─────────────────────────── Campaign operations ─────────────────────────────

def create_campaign(name: str, daily_limit: int, min_delay: int, max_delay: int) -> int:
    with get_db() as conn:
        cur = conn.execute(
            "INSERT INTO campaigns (name, daily_limit, min_delay_sec, max_delay_sec) "
            "VALUES (?, ?, ?, ?)",
            (name, daily_limit, min_delay, max_delay),
        )
        return cur.lastrowid


def get_campaign(name: str) -> sqlite3.Row | None:
    with get_db() as conn:
        return conn.execute(
            "SELECT * FROM campaigns WHERE name = ?", (name,)
        ).fetchone()


def list_campaigns() -> list[sqlite3.Row]:
    with get_db() as conn:
        return conn.execute("SELECT * FROM campaigns ORDER BY created_at DESC").fetchall()


# ─────────────────────────── Lead operations ─────────────────────────────────

def upsert_lead(campaign_id: int, company: str, contact: str,
                email: str, track: str, hook: str | None) -> tuple[int, bool]:
    """
    Insert a lead if it doesn't exist for this campaign.
    Returns (lead_id, was_inserted).
    """
    email = email.strip().lower()
    with get_db() as conn:
        existing = conn.execute(
            "SELECT id FROM leads WHERE campaign_id=? AND email=?",
            (campaign_id, email),
        ).fetchone()
        if existing:
            return existing["id"], False
        cur = conn.execute(
            "INSERT INTO leads (campaign_id, company_name, contact_name, email, track, custom_hook) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (campaign_id, company, contact, email, track.upper(), hook),
        )
        return cur.lastrowid, True


def get_pending_leads(campaign_id: int) -> list[sqlite3.Row]:
    with get_db() as conn:
        return conn.execute(
            "SELECT * FROM leads WHERE campaign_id=? AND status='PENDING' AND mx_valid=1 "
            "ORDER BY id",
            (campaign_id,),
        ).fetchall()


def get_all_leads(campaign_id: int) -> list[sqlite3.Row]:
    with get_db() as conn:
        return conn.execute(
            "SELECT * FROM leads WHERE campaign_id=? ORDER BY id",
            (campaign_id,),
        ).fetchall()


def mark_mx(lead_id: int, valid: bool) -> None:
    status = 1 if valid else -1
    with get_db() as conn:
        conn.execute(
            "UPDATE leads SET mx_valid=? WHERE id=?",
            (status, lead_id),
        )
        if not valid:
            conn.execute(
                "UPDATE leads SET status='INVALID_DOMAIN' WHERE id=?",
                (lead_id,),
            )


def mark_sent(lead_id: int, message_id: str) -> None:
    now = datetime.now(timezone.utc).isoformat()
    with get_db() as conn:
        conn.execute(
            "UPDATE leads SET status='SENT', message_id=?, sent_at=? WHERE id=?",
            (message_id, now, lead_id),
        )


def mark_failed(lead_id: int, error: str) -> None:
    with get_db() as conn:
        conn.execute(
            "INSERT INTO send_logs (lead_id, error_message) VALUES (?, ?)",
            (lead_id, error),
        )


def log_send(lead_id: int, subject: str, variant: str, attachment: str | None) -> None:
    with get_db() as conn:
        conn.execute(
            "INSERT INTO send_logs (lead_id, subject_used, template_variant, attachment_path) "
            "VALUES (?, ?, ?, ?)",
            (lead_id, subject, variant, attachment),
        )


def count_sent_today(campaign_id: int) -> int:
    with get_db() as conn:
        row = conn.execute(
            "SELECT COUNT(*) AS n FROM leads "
            "WHERE campaign_id=? AND sent_at IS NOT NULL "
            "  AND status IN ('SENT','BOUNCED','REPLIED','FOLLOWUP_SENT') "
            "  AND date(sent_at, '+5 hours', '+30 minutes') = date('now', '+5 hours', '+30 minutes')",
            (campaign_id,),
        ).fetchone()
        return row["n"] if row else 0


def campaign_bounce_rate(campaign_id: int) -> float:
    with get_db() as conn:
        row = conn.execute(
            "SELECT "
            "  SUM(CASE WHEN status='BOUNCED' THEN 1 ELSE 0 END) AS bounced, "
            "  SUM(CASE WHEN status IN ('SENT','BOUNCED','REPLIED','FOLLOWUP_SENT') THEN 1 ELSE 0 END) AS total "
            "FROM leads WHERE campaign_id=?",
            (campaign_id,),
        ).fetchone()
        if not row or not row["total"]:
            return 0.0
        return row["bounced"] / row["total"]


def get_lead_stats(campaign_id: int) -> dict:
    with get_db() as conn:
        rows = conn.execute(
            "SELECT status, COUNT(*) AS n FROM leads WHERE campaign_id=? GROUP BY status",
            (campaign_id,),
        ).fetchall()
        return {r["status"]: r["n"] for r in rows}
