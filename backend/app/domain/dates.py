"""Calendar dates. 'Today' is the date in AcmeCorp's timezone."""

from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo

IST = ZoneInfo("Asia/Kolkata")


def today_ist() -> date:
    return datetime.now(IST).date()


def utc_now() -> datetime:
    return datetime.now(UTC)


def format_long_date(value: date) -> str:
    """19 September 2026. Built by hand because %-d is not portable."""
    return f"{value.day} {value:%B %Y}"
