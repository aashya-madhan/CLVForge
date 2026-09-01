"""Date/time utilities used across the pipeline and API."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from typing import Optional


def utcnow() -> datetime:
    """Return current UTC datetime (timezone-aware)."""
    return datetime.now(timezone.utc)


def first_of_month(d: date) -> date:
    """Return the first day of the month for the given date."""
    return d.replace(day=1)


def months_between(start: date, end: date) -> int:
    """Return integer number of full months between two dates."""
    return (end.year - start.year) * 12 + (end.month - start.month)


def days_since(d: date, reference: Optional[date] = None) -> int:
    """Days elapsed from `d` to `reference` (defaults to today)."""
    ref = reference or date.today()
    return (ref - d).days


def horizon_to_days(horizon: str) -> int:
    """Convert horizon string ('90d', '180d', '365d', '1y', '2y') to days."""
    horizon = horizon.strip().lower()
    mapping = {
        "90d": 90, "180d": 180, "365d": 365,
        "1y": 365, "2y": 730, "3y": 1095,
    }
    if horizon in mapping:
        return mapping[horizon]
    if horizon.endswith("d"):
        return int(horizon[:-1])
    if horizon.endswith("y"):
        return int(horizon[:-1]) * 365
    raise ValueError(f"Unknown horizon format: {horizon!r}")
