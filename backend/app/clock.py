"""IST business clock.

All business rules use Indian Standard Time. The *business date* defaults to the
assessment reference date (2026-11-10) so the seeded sample data behaves exactly
as described in the brief. Set TOOLROOM_BUSINESS_DATE=today to use the live date.
"""
import os
from datetime import date, datetime, timedelta, timezone

IST = timezone(timedelta(hours=5, minutes=30))
DEFAULT_BUSINESS_DATE = "2026-11-10"


def now_ist() -> datetime:
    """Real current time in IST."""
    return datetime.now(IST)


def _override() -> str:
    return os.getenv("TOOLROOM_BUSINESS_DATE", DEFAULT_BUSINESS_DATE).strip().lower()


def today_ist() -> date:
    """Business date in IST."""
    value = _override()
    if value in ("", "today", "live"):
        return now_ist().date()
    try:
        return date.fromisoformat(value)
    except ValueError:
        return now_ist().date()


def now() -> datetime:
    """Effective business timestamp: live IST time-of-day on the business date."""
    live = now_ist()
    d = today_ist()
    return live.replace(year=d.year, month=d.month, day=d.day)


def ist_dt(d: date, hour: int = 9, minute: int = 0) -> datetime:
    """Build an IST-aware datetime for a given date (used by the seed)."""
    return datetime(d.year, d.month, d.day, hour, minute, 0, tzinfo=IST)


def to_ist(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=IST)
    return dt.astimezone(IST)


def iso(dt: datetime | None) -> str | None:
    dt = to_ist(dt)
    return dt.isoformat(timespec="seconds") if dt else None
