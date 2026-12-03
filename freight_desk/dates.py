"""Date parsing and business-day arithmetic (Monday to Friday, no holidays)."""
from __future__ import annotations

from datetime import date, datetime, timedelta

DATE_FORMATS = ("%Y-%m-%d", "%m/%d/%Y")


def parse_date(raw: object) -> date | None:
    """Turn 'YYYY-MM-DD' or 'M/D/YYYY' text into a date, or return None for anything else (including non-text)."""
    if not isinstance(raw, str) or not raw:
        return None
    text = raw.strip()
    for fmt in DATE_FORMATS:
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    return None


def is_business_day(d: date) -> bool:
    """Return True if the date is a Monday through Friday."""
    return d.weekday() < 5


def next_business_day(d: date) -> date:
    """Return the first business day strictly after the given date."""
    return add_business_days(d, 1)


def add_business_days(d: date, n: int) -> date:
    """Move forward n business days from the given date, skipping weekends."""
    current = d
    remaining = n
    while remaining > 0:
        current += timedelta(days=1)
        if is_business_day(current):
            remaining -= 1
    return current


def subtract_business_days(d: date, n: int) -> date:
    """Move back n business days from the given date, skipping weekends."""
    current = d
    remaining = n
    while remaining > 0:
        current -= timedelta(days=1)
        if is_business_day(current):
            remaining -= 1
    return current
