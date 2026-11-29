"""Date parsing and timezone normalisation helpers."""

from __future__ import annotations

import calendar
from datetime import UTC, date, datetime, time
from typing import Any

from dateutil import parser as dateutil_parser


def utcnow() -> datetime:
    return datetime.now(UTC)


def ensure_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def parse_datetime(value: Any) -> datetime | None:
    """Parse common API/RSS date representations into a timezone-aware UTC datetime.

    Returns ``None`` for missing or invalid values instead of raising, so a bad
    date never discards an otherwise usable article.
    """

    if value is None:
        return None

    parsed: datetime | None = None
    if isinstance(value, datetime):
        parsed = value
    elif isinstance(value, date):
        parsed = datetime.combine(value, time.min, tzinfo=UTC)
    elif isinstance(value, (tuple, list)) and len(value) >= 6:
        try:
            parsed = datetime(
                int(value[0]),
                int(value[1]),
                int(value[2]),
                int(value[3]),
                int(value[4]),
                int(value[5]),
                tzinfo=UTC,
            )
        except (TypeError, ValueError):
            return None
    elif hasattr(value, "tm_year"):
        try:
            parsed = datetime(
                int(value.tm_year),
                int(value.tm_mon),
                int(value.tm_mday),
                int(value.tm_hour),
                int(value.tm_min),
                int(value.tm_sec),
                tzinfo=UTC,
            )
        except (TypeError, ValueError):
            return None
    elif isinstance(value, str):
        text = value.strip()
        if not text:
            return None
        parsed = _parse_string(text)
    else:
        return None

    if parsed is None:
        return None
    parsed = ensure_utc(parsed)
    if parsed.year < 1900 or parsed.year > 2100:
        return None
    return parsed


def _parse_string(text: str) -> datetime | None:
    try:
        return datetime.strptime(text, "%Y%m%dT%H%M%SZ").replace(tzinfo=UTC)
    except ValueError:
        pass
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        pass
    try:
        return dateutil_parser.parse(text, fuzzy=False)
    except (ValueError, OverflowError, TypeError):
        return None


def is_within_range(
    value: datetime | None, start: datetime | None, end: datetime | None
) -> bool:
    if value is None:
        return True
    if start is not None and value < start:
        return False
    if end is not None and value > end:
        return False
    return True


def timestamp_to_utc(value: float) -> datetime:
    return datetime.fromtimestamp(value, tz=UTC)


def struct_time_to_utc(value: Any) -> datetime | None:
    if value is None:
        return None
    try:
        return datetime.fromtimestamp(calendar.timegm(value), tz=UTC)
    except (TypeError, ValueError, OverflowError):
        return None
