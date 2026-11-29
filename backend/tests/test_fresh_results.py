from __future__ import annotations

from datetime import UTC, datetime

import pytest

from app.collectors.base import BaseCollector, CollectorError, CollectorRequest, CollectorResult
from app.schemas.article import ContentType, RawArticle, SourceType
from app.schemas.collection import CollectionRequest, CollectionRunStatus, SourceRunStatus
from app.services.collection_service import CollectionService
from tests.conftest import feed_settings


class FakeCollector(BaseCollector):
    def __init__(
        self,
        name: str,
        source_type: SourceType,
        articles: list[RawArticle],
        *,
        exception: Exception | None = None,
    ):
        self._name = name
        self.source_type = source_type
        self.articles = articles
        self.exception = exception

    @property
    def name(self) -> str:
        return self._name

    async def collect(self, request: CollectorRequest) -> CollectorResult:
        if self.exception is not None:
            raise self.exception
        return CollectorResult(articles=list(self.articles))


def raw(
    title: str,
    url: str,
    *,
    source_name: str = "Test",
    source_type: SourceType = SourceType.RSS,
    content: str | None = "محتوى كامل",
    content_type: ContentType | None = None,
) -> RawArticle:
    if content_type is None:
        content_type = ContentType.FULL if content else ContentType.METADATA
    return RawArticle(
        title=title,
        source_name=source_name,
        source_url=url,
        content=content,
        published_at=datetime(2026, 11, 20, 10, 0, tzinfo=UTC),
        language="ar",
        search_keyword="الذكاء الاصطناعي",
        source_type=source_type,
        content_type=content_type,
    )


def build_service(session, settings, *, gdelt=None, rss=None) -> CollectionService:
    collectors = {}
    if gdelt is not None:
        collectors["gdelt"] = gdelt
    if rss is not None:
        collectors["rss"] = rss
    return CollectionService(settings, session, collectors=collectors)


def request() -> CollectionRequest:
    return CollectionRequest(
        keywords=["الذكاء الاصطناعي"], sources=[SourceType.GDELT, SourceType.RSS]
    )


@pytest.mark.asyncio
async def test_fresh_articles_are_returned_for_new_items(session, settings) -> None:
    config = feed_settings(settings, [{"name": "Test", "url": "https://example.com/rss"}])
    service = build_service(
        session,
        config,
        gdelt=FakeCollector(
            "gdelt",
            SourceType.GDELT,
            [raw("خبر GDELT", "https://example.com/g", source_type=SourceType.GDELT, content=None)],
        ),
        rss=FakeCollector("rss", SourceType.RSS, [raw("خبر RSS", "https://example.com/r")]),
    )

    summary = await service.collect(request())

    assert summary.status == CollectionRunStatus.COMPLETED
    assert summary.stored_count == 2
    assert len(summary.fresh_articles) == 2
    assert {item.title for item in summary.fresh_articles} == {"خبر GDELT", "خبر RSS"}
    assert all(item.is_new for item in summary.fresh_articles)
    assert all(item.id is not None for item in summary.fresh_articles)


@pytest.mark.asyncio
async def test_repeated_run_returns_fresh_items_and_counts_duplicates(
    session, settings
) -> None:
    config = feed_settings(settings, [{"name": "Test", "url": "https://example.com/rss"}])
    article = raw("خبر", "https://example.com/repeated")
    service = build_service(
        session, config, rss=FakeCollector("rss", SourceType.RSS, [article])
    )
    single = CollectionRequest(keywords=["الذكاء الاصطناعي"], sources=[SourceType.RSS])

    first = await service.collect(single)
    second = await service.collect(single)

    assert first.stored_count == 1
    assert second.stored_count == 0
    assert second.duplicate_count == 1
    assert len(second.fresh_articles) == 1
    assert second.fresh_articles[0].is_new is False
    assert second.fresh_articles[0].id is None


@pytest.mark.asyncio
async def test_fresh_articles_collapse_duplicate_urls_across_sources(session, settings) -> None:
    config = feed_settings(settings, [{"name": "Test", "url": "https://example.com/rss"}])
    service = build_service(
        session,
        config,
        gdelt=FakeCollector(
            "gdelt",
            SourceType.GDELT,
            [
                raw(
                    "خبر",
                    "https://example.com/story?utm_source=gdelt",
                    source_type=SourceType.GDELT,
                    content=None,
                )
            ],
        ),
        rss=FakeCollector(
            "rss",
            SourceType.RSS,
            [raw("خبر", "https://example.com/story?at_medium=rss")],
        ),
    )

    summary = await service.collect(request())

    assert len(summary.fresh_articles) == 1
    assert summary.fresh_articles[0].content_type == ContentType.FULL


@pytest.mark.asyncio
async def test_fresh_articles_are_capped(session, settings) -> None:
    config = feed_settings(settings, [{"name": "Test", "url": "https://example.com/rss"}])
    config = config.model_copy(update={"collection_max_fresh_articles": 1})
    service = build_service(
        session,
        config,
        rss=FakeCollector(
            "rss",
            SourceType.RSS,
            [
                raw("خبر أول", "https://example.com/1"),
                raw("خبر ثان", "https://example.com/2"),
            ],
        ),
    )

    summary = await service.collect(
        CollectionRequest(keywords=["الذكاء الاصطناعي"], sources=[SourceType.RSS])
    )

    assert summary.retrieved_count == 2
    assert summary.stored_count == 2
    assert len(summary.fresh_articles) == 1


@pytest.mark.asyncio
async def test_partial_failure_still_returns_fresh_articles(session, settings) -> None:
    config = feed_settings(settings, [{"name": "Test", "url": "https://example.com/rss"}])
    service = build_service(
        session,
        config,
        gdelt=FakeCollector(
            "gdelt",
            SourceType.GDELT,
            [],
            exception=CollectorError("gdelt", "GDELT is unavailable"),
        ),
        rss=FakeCollector("rss", SourceType.RSS, [raw("خبر", "https://example.com/ok")]),
    )

    summary = await service.collect(request())

    assert summary.status == CollectionRunStatus.PARTIAL
    assert summary.source_results[0].status == SourceRunStatus.FAILED
    assert len(summary.fresh_articles) == 1


@pytest.mark.asyncio
async def test_all_sources_failed_returns_no_fresh_articles(session, settings) -> None:
    config = feed_settings(settings, [{"name": "Test", "url": "https://example.com/rss"}])
    service = build_service(
        session,
        config,
        gdelt=FakeCollector(
            "gdelt", SourceType.GDELT, [], exception=CollectorError("gdelt", "down")
        ),
        rss=FakeCollector("rss", SourceType.RSS, [], exception=CollectorError("rss", "down")),
    )

    summary = await service.collect(request())

    assert summary.status == CollectionRunStatus.FAILED
    assert summary.fresh_articles == []
