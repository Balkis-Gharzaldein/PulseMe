from datetime import UTC, datetime

from app.utils.dates import ensure_utc, parse_datetime


def test_parse_gdelt_date() -> None:
    value = parse_datetime("20261120T104623Z")
    assert value == datetime(2026, 11, 20, 10, 46, 23, tzinfo=UTC)


def test_parse_rfc822_date() -> None:
    value = parse_datetime("Fri, 20 Nov 2026 10:46:23 GMT")
    assert value == datetime(2026, 11, 20, 10, 46, 23, tzinfo=UTC)


def test_parse_naive_iso_assumes_utc() -> None:
    value = parse_datetime("2026-11-20T10:46:23")
    assert value == datetime(2026, 11, 20, 10, 46, 23, tzinfo=UTC)


def test_parse_invalid_date_returns_none() -> None:
    assert parse_datetime("not-a-date") is None
    assert parse_datetime("") is None
    assert parse_datetime("2026-13-45T99:99:99") is None


def test_ensure_utc_keeps_aware_datetime() -> None:
    source = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)
    assert ensure_utc(source) == source
