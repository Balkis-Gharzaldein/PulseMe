from __future__ import annotations

import time
from datetime import UTC, datetime

import httpx
import pytest

from app.collectors import gdelt_collector as gdelt_module
from app.collectors.base import CollectorError, CollectorRequest
from app.collectors.gdelt_collector import GdeltCollector
from app.schemas.article import ContentType

GDELT_PAYLOAD = {
    "articles": [
        {
            "url": "https://example.com/ai?utm_source=gdelt",
            "title": "الذكاء الاصطناعي يغير التعليم",
            "seendate": "20261120T104623Z",
            "domain": "example.com",
            "language": "Arabic",
            "sourcecountry": "Egypt",
        },
        {
            "url": "https://other.example.com/story",
            "title": "عنوان آخر",
            "seendate": "20261120T090000Z",
            "domain": "other.example.com",
            "language": "Arabic",
        },
        {
            "url": "https://example.com/old",
            "title": "الذكاء الاصطناعي قديماً",
            "seendate": "20260101T000000Z",
            "domain": "example.com",
            "language": "Arabic",
        },
        {
            "url": "",
            "title": "بلا رابط",
            "seendate": "20261120T090000Z",
            "domain": "example.com",
        },
    ]
}


@pytest.mark.asyncio
async def test_gdelt_parses_metadata_and_query(settings, http_factory) -> None:
    captured: dict[str, str] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured.update(dict(request.url.params))
        return httpx.Response(200, json=GDELT_PAYLOAD)

    collector = GdeltCollector(http_factory(handler), settings)
    result = await collector.collect(
        CollectorRequest(keywords=["الذكاء الاصطناعي", "التكنولوجيا"], max_results=10)
    )

    assert len(result.articles) == 3
    assert "sourcelang:arabic" in captured["query"]
    assert "الذكاء الاصطناعي" in captured["query"]
    assert captured["mode"] == "artlist"
    assert captured["format"] == "json"
    assert captured["timespan"] == "7d"

    first = result.articles[0]
    assert first.title == "الذكاء الاصطناعي يغير التعليم"
    assert first.source_name == "example.com"
    assert first.source_url == "https://example.com/ai?utm_source=gdelt"
    assert first.content is None
    assert first.content_type == ContentType.METADATA
    assert first.language == "ar"
    assert first.published_at == datetime(2026, 11, 20, 10, 46, 23, tzinfo=UTC)
    assert first.search_keyword == "الذكاء الاصطناعي"

    second = result.articles[1]
    assert second.search_keyword == "الذكاء الاصطناعي"


@pytest.mark.asyncio
async def test_gdelt_date_range_parameters(settings, http_factory) -> None:
    captured: dict[str, str] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured.update(dict(request.url.params))
        return httpx.Response(200, json={"articles": []})

    collector = GdeltCollector(http_factory(handler), settings)
    await collector.collect(
        CollectorRequest(
            keywords=["test"],
            start_date=datetime(2026, 1, 1, tzinfo=UTC),
            end_date=datetime(2026, 1, 2, tzinfo=UTC),
        )
    )
    assert captured["startdatetime"] == "20260101000000"
    assert captured["enddatetime"] == "20260102000000"


@pytest.mark.asyncio
async def test_gdelt_local_date_filter_and_limit(settings, http_factory) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=GDELT_PAYLOAD)

    collector = GdeltCollector(http_factory(handler), settings)
    result = await collector.collect(
        CollectorRequest(
            keywords=["الذكاء الاصطناعي"],
            start_date=datetime(2026, 11, 1, tzinfo=UTC),
            max_results=1,
        )
    )
    assert len(result.articles) == 1
    assert result.articles[0].published_at is not None
    assert result.articles[0].published_at.month == 11


@pytest.mark.asyncio
async def test_gdelt_non_json_response_raises_collector_error(settings, http_factory) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text="<html>not json</html>")

    collector = GdeltCollector(http_factory(handler), settings)
    with pytest.raises(CollectorError):
        await collector.collect(CollectorRequest(keywords=["test"]))


@pytest.mark.asyncio
async def test_gdelt_retries_on_429(settings, http_factory, monkeypatch) -> None:
    monkeypatch.setattr(gdelt_module, "GDELT_MIN_REQUEST_INTERVAL_SECONDS", 0.0)
    calls = {"count": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["count"] += 1
        if calls["count"] == 1:
            return httpx.Response(429, text="slow down")
        return httpx.Response(200, json={"articles": []})

    retry_settings = settings.model_copy(
        update={
            "http_max_retries": 1,
            "http_backoff_seconds": 0,
            "gdelt_max_retries": 1,
        }
    )
    collector = GdeltCollector(http_factory(handler, retry_settings), retry_settings)
    result = await collector.collect(CollectorRequest(keywords=["test"]))
    assert result.articles == []
    assert calls["count"] == 2


@pytest.mark.asyncio
async def test_gdelt_empty_response(settings, http_factory) -> None:
    collector = GdeltCollector(
        http_factory(lambda request: httpx.Response(200, json={"articles": []})),
        settings,
    )
    result = await collector.collect(CollectorRequest(keywords=["test"]))
    assert result.articles == []


@pytest.mark.asyncio
async def test_gdelt_disabled_raises(settings, http_factory) -> None:
    disabled = settings.model_copy(update={"gdelt_enabled": False})
    collector = GdeltCollector(
        http_factory(lambda request: httpx.Response(200, json={"articles": []})),
        disabled,
    )
    with pytest.raises(CollectorError):
        await collector.collect(CollectorRequest(keywords=["test"]))


def test_gdelt_query_builder_escapes_quotes() -> None:
    query = GdeltCollector._build_query(['الذكاء "الاصطناعي"', "technology"])
    assert "sourcelang:arabic" in query
    assert "technology" in query
    assert '"الذكاء  الاصطناعي"' in query


@pytest.mark.asyncio
async def test_gdelt_429_without_retry_after_uses_safe_interval(
    settings, http_factory, monkeypatch
) -> None:
    monkeypatch.setattr(gdelt_module, "GDELT_MIN_REQUEST_INTERVAL_SECONDS", 0.05)
    calls = {"count": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["count"] += 1
        if calls["count"] == 1:
            return httpx.Response(429, text="slow down")
        return httpx.Response(200, json={"articles": []})

    retry_settings = settings.model_copy(
        update={
            "http_max_retries": 1,
            "http_backoff_seconds": 0,
            "gdelt_max_retries": 1,
        }
    )
    collector = GdeltCollector(http_factory(handler, retry_settings), retry_settings)
    started = time.perf_counter()
    result = await collector.collect(CollectorRequest(keywords=["test"]))
    elapsed = time.perf_counter() - started

    assert result.articles == []
    assert calls["count"] == 2
    assert elapsed >= 0.05


@pytest.mark.asyncio
async def test_gdelt_429_honors_retry_after(settings, http_factory, monkeypatch) -> None:
    monkeypatch.setattr(gdelt_module, "GDELT_MIN_REQUEST_INTERVAL_SECONDS", 0.01)
    calls = {"count": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["count"] += 1
        if calls["count"] == 1:
            return httpx.Response(429, headers={"retry-after": "0.08"}, text="slow down")
        return httpx.Response(200, json={"articles": []})

    retry_settings = settings.model_copy(
        update={
            "http_max_retries": 1,
            "http_backoff_seconds": 0,
            "gdelt_max_retries": 1,
        }
    )
    collector = GdeltCollector(http_factory(handler, retry_settings), retry_settings)
    started = time.perf_counter()
    result = await collector.collect(CollectorRequest(keywords=["test"]))
    elapsed = time.perf_counter() - started

    assert result.articles == []
    assert calls["count"] == 2
    assert elapsed >= 0.08


@pytest.mark.asyncio
async def test_gdelt_final_429_error_is_explicit(settings, http_factory) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(429, text="slow down")

    collector = GdeltCollector(http_factory(handler), settings)
    with pytest.raises(CollectorError) as exc_info:
        await collector.collect(CollectorRequest(keywords=["test"]))

    message = str(exc_info.value)
    assert "GDELT request failed" in message
    assert "HTTP 429" in message
    assert "api.gdeltproject.org" in message


@pytest.mark.asyncio
async def test_gdelt_429_sets_shared_cooldown_across_collectors(
    settings, http_factory, monkeypatch
) -> None:
    monkeypatch.setattr(gdelt_module, "GDELT_MIN_REQUEST_INTERVAL_SECONDS", 0.0)
    cooled = settings.model_copy(
        update={"gdelt_max_retries": 0, "gdelt_cooldown_seconds": 60.0}
    )

    first = GdeltCollector(
        http_factory(lambda request: httpx.Response(429, text="slow down")),
        cooled,
    )
    with pytest.raises(CollectorError) as first_error:
        await first.collect(CollectorRequest(keywords=["test"]))
    assert "GDELT request failed" in str(first_error.value)

    calls = {"count": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["count"] += 1
        return httpx.Response(200, json={"articles": []})

    second = GdeltCollector(http_factory(handler), cooled)
    with pytest.raises(CollectorError) as second_error:
        await second.collect(CollectorRequest(keywords=["test"]))

    assert "cooling down" in str(second_error.value)
    assert calls["count"] == 0


@pytest.mark.asyncio
async def test_gdelt_uses_its_own_connect_timeout_and_interval(
    settings, http_factory, monkeypatch
) -> None:
    captured: dict[str, object] = {}

    async def fake_get_json(url: str, **kwargs):
        captured.update(kwargs)
        return {"articles": []}

    http = http_factory(lambda request: httpx.Response(200, json={"articles": []}))
    monkeypatch.setattr(http, "get_json", fake_get_json)
    config = settings.model_copy(
        update={"gdelt_connect_timeout_seconds": 25.0, "gdelt_request_delay_seconds": 0}
    )
    collector = GdeltCollector(http, config)
    await collector.collect(CollectorRequest(keywords=["test"]))

    assert captured["connect_timeout"] == 25.0
    assert captured["min_retry_delay"] >= 5.0
    limiter = captured["rate_limiter"]
    assert limiter.min_interval >= 5.0
    assert http._timeout.connect == config.http_connect_timeout_seconds
