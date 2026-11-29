"""Local time helpers. All user-facing dates are in the configured timezone."""

from __future__ import annotations

from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo

from atlas.config import get_settings


def tz() -> ZoneInfo:
    return ZoneInfo(get_settings().timezone)


def now_local() -> datetime:
    return datetime.now(tz())


def today() -> date:
    return now_local().date()


def local_to_utc_naive(dt: datetime) -> datetime:
    """A naive local datetime -> naive UTC (storage format)."""
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=tz())
    return dt.astimezone(UTC).replace(tzinfo=None)


def utc_naive_to_local(dt: datetime) -> datetime:
    return dt.replace(tzinfo=UTC).astimezone(tz())
