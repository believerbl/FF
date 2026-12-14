"""
core/scheduler.py — Throttling, jitter delays, and business-hours guard.
"""

import random
import time
from datetime import datetime, timezone, timedelta
import zoneinfo

from rich.console import Console

from config import (
    DAILY_SEND_CAP,
    MIN_DELAY_SEC,
    MAX_DELAY_SEC,
    BIZ_HOUR_START,
    BIZ_MIN_START,
    BIZ_HOUR_END,
    BIZ_MIN_END,
    BOUNCE_RATE_THRESHOLD,
)
import db.database as db

console = Console()

try:
    IST = zoneinfo.ZoneInfo("Asia/Kolkata")
except zoneinfo.ZoneInfoNotFoundError:
    IST = timezone(timedelta(hours=5, minutes=30))


def _now_ist() -> datetime:
    return datetime.now(IST)


def is_business_hours() -> bool:
    """Return True if current IST time is Mon–Fri within the configured window."""
    now = _now_ist()
    if now.weekday() >= 5:   # Saturday=5, Sunday=6
        return False
    biz_start = now.replace(hour=BIZ_HOUR_START, minute=BIZ_MIN_START, second=0, microsecond=0)
    biz_end   = now.replace(hour=BIZ_HOUR_END,   minute=BIZ_MIN_END,   second=0, microsecond=0)
    return biz_start <= now <= biz_end


def wait_for_business_hours(poll_interval_sec: int = 60) -> None:
    """Block until we're inside business hours, printing a status every minute."""
    while not is_business_hours():
        now = _now_ist()
        console.print(
            f"[dim]  ⏸  Outside business hours ({now.strftime('%a %H:%M IST')}). "
            f"Waiting {poll_interval_sec}s…[/]"
        )
        time.sleep(poll_interval_sec)


def check_daily_cap(campaign_id: int, daily_limit: int | None = None) -> bool:
    """Return True if we can still send today (under the daily cap)."""
    sent = db.count_sent_today(campaign_id)
    cap  = daily_limit if daily_limit is not None else DAILY_SEND_CAP
    if sent >= cap:
        console.print(
            f"[yellow]  ⚠ Daily cap reached ({sent}/{cap}). "
            f"Resume tomorrow.[/]"
        )
        return False
    return True


def check_bounce_circuit_breaker(campaign_id: int) -> bool:
    """Return True if the campaign is safe to continue (bounce rate under threshold)."""
    rate = db.campaign_bounce_rate(campaign_id)
    if rate > BOUNCE_RATE_THRESHOLD:
        console.print(
            f"[bold red]  ✗ CIRCUIT BREAKER: Bounce rate {rate:.1%} exceeds "
            f"{BOUNCE_RATE_THRESHOLD:.0%} threshold. Campaign halted.[/]"
        )
        return False
    return True


def jitter_sleep(custom_min: int | None = None, custom_max: int | None = None) -> None:
    """Sleep a random human-like interval between sends."""
    lo = custom_min if custom_min is not None else MIN_DELAY_SEC
    hi = custom_max if custom_max is not None else MAX_DELAY_SEC
    delay = random.uniform(lo, hi)
    console.print(
        f"[dim]  ⏳ Sleeping {delay:.0f}s before next send…[/]"
    )
    time.sleep(delay)
