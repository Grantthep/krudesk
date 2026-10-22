"""Weekly slots are stored as Bangkok wall-clock times and expanded into dated sessions on demand.

Thailand has no daylight saving, so a slot like "Mon 17:00" is always 10:00 UTC.
"""

from collections.abc import Iterable
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

BANGKOK = ZoneInfo("Asia/Bangkok")


def today_bkk(now: datetime | None = None) -> date:
    return (now or datetime.now(UTC)).astimezone(BANGKOK).date()


def at_bkk(day: date, t: time) -> datetime:
    return datetime.combine(day, t, BANGKOK)


def days_matching(weekdays: Iterable[int], start: date, end: date) -> list[date]:
    wanted = set(weekdays)
    return [
        start + timedelta(days=i)
        for i in range((end - start).days + 1)
        if (start + timedelta(days=i)).weekday() in wanted
    ]
