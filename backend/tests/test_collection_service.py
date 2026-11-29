from __future__ import annotations

import asyncio
from datetime import UTC, datetime

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.collectors.base import BaseCollector, CollectorError, CollectorRequest, CollectorResult
from app.database.models import Article
from app.schemas.article import ContentType, RawArticle, SourceType
from app.schemas.collection import CollectionRequest, CollectionRunStatus, SourceRunStatus
from app.services.collection_service import CollectionInProgressError, CollectionService
from tests.conftest import feed_settings


class FakeCollector(BaseCollector):
    def __init__(
        self,
        name: str,
        source_type: SourceType,
        articles: list[RawArticle],
        *,
        errors: list[str] | None = None,
        exception: Exception | None = None,
        started: asyncio.Event | None = None,
        release: asyncio.Event | None = None,
    ):
        self._name = name
        self.source_type = source_type
        self.articles = articles
        self.errors = errors or []
        self.exception = exception
        self.started = started
        self.release = release

    @property
    def name(self) -> str:
        return self._name

    async def collect(self, request: CollectorRequest) -> CollectorResult:
        if self.started is not None:
            self.started.set()
        if self.release is not None:
            await self.release.wait()
        if self.exception is not None:
            raise self.exception
        return CollectorResult(articles=list(self.articles), errors=list(self.errors))


def raw(
    title: str,
    url: str,
    *,
    source_name: str = "Test",
    source_type: SourceType = SourceType.RSS,
    content: str | None = "محتوى كامل",
    excerpt: str | None = None,
    published_at: datetime | None = None,
    language: str = "ar",
    author: str | None = None,
) -> RawArticle:
    return RawArticle(
        title=title,
        source_name=source_name,
        source_url=url,
        content=content,
        excerpt=excerpt,
        published_at=published_at,
        language=language,
        author=author,
        search_keyword="الذكاء الاصطناعي",
        source_type=source_type,
        content_type=ContentType.FULL if content else ContentType.METADATA,
    )


def build_service(
    session: AsyncSession,
    settings,
    *,
    gdelt: BaseCollector | None = None,
    rss: BaseCollector | None = None,
    website: BaseCollector | None = None,
) -> CollectionService:
    collectors = {}
    if gdelt is not None:
        collectors["gdelt"] = gdelt
    if rss is not None:
        collectors["rss"] = rss
    if website is not None:
        collectors["website"] = website
    return CollectionService(settings, session, collectors=collectors)


@pytest.mark.asyncio
async def test_collection_persists_and_deduplicates_across_sources(session, settings) -> None:
    config = feed_settings(settings, [{"name": "Test", "url": "https://example.com/rss"}])
    gdelt_article = raw(
        "خبر الذكاء الاصطناعي",
        "https://example.com/article?utm_source=gdelt",
        source_name="example.com",
        source_type=SourceType.GDELT,
        content=None,
        published_at=datetime(2026, 11, 20, 10, 0, tzinfo=UTC),
    )
    duplicate_article = raw(
        "خبر الذكاء الاصطناعي",
        "https://example.com/article?at_medium=rss",
        source_name="Test Feed",
    )
    unique_article = raw(
        "الذكاء الاصطناعي في التعليم",
        "https://example.com/second",
        source_name="Test Feed",
        published_at=datetime(2026, 11, 20, 11, 0, tzinfo=UTC),
        author="أحمد",
    )
    service = build_service(
        session,
        config,
        gdelt=FakeCollector("gdelt", SourceType.GDELT, [gdelt_article]),
        rss=FakeCollector("rss", SourceType.RSS, [duplicate_article, unique_article]),
    )
    request = CollectionRequest(
        keywords=["الذكاء الاصطناعي"], sources=[SourceType.GDELT, SourceType.RSS]
    )
    summary = await service.collect(request)

    assert summary.status == CollectionRunStatus.COMPLETED
    assert summary.retrieved_count == 3
    assert summary.stored_count == 2
    assert summary.duplicate_count == 1
    assert summary.failed_source_count == 0
    assert {item.source for item in summary.source_results} == {"gdelt", "rss"}

    articles = list((await session.execute(select(Article))).scalars().all())
    assert len(articles) == 2
    by_url = {article.canonical_url: article for article in articles}
    assert "https://example.com/article" in by_url
    assert by_url["https://example.com/article"].source_url.endswith("utm_source=gdelt")
    assert by_url["https://example.com/second"].author == "أحمد"
    assert by_url["https://example.com/second"].language == "ar"


@pytest.mark.asyncio
async def test_failure_in_one_source_does_not_stop_other(session, settings) -> None:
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
        rss=FakeCollector("rss", SourceType.RSS, [raw("خبر", "https://example.com/rss-article")]),
    )
    summary = await service.collect(
        CollectionRequest(
            keywords=["الذكاء الاصطناعي"], sources=[SourceType.GDELT, SourceType.RSS]
        )
    )

    assert summary.status == CollectionRunStatus.PARTIAL
    assert summary.failed_source_count == 1
    assert summary.stored_count == 1
    statuses = {item.source: item.status for item in summary.source_results}
    assert statuses["gdelt"] == SourceRunStatus.FAILED
    assert statuses["rss"] == SourceRunStatus.SUCCESS


@pytest.mark.asyncio
async def test_repeated_collection_skips_existing_articles(session, settings) -> None:
    config = feed_settings(settings, [{"name": "Test", "url": "https://example.com/rss"}])
    article = raw("خبر", "https://example.com/repeated")
    service = build_service(
        session,
        config,
        rss=FakeCollector("rss", SourceType.RSS, [article]),
    )
    request = CollectionRequest(keywords=["الذكاء الاصطناعي"], sources=[SourceType.RSS])

    first = await service.collect(request)
    second = await service.collect(request)

    assert first.stored_count == 1
    assert second.stored_count == 0
    assert second.duplicate_count == 1
    assert len(list((await session.execute(select(Article))).scalars().all())) == 1


@pytest.mark.asyncio
async def test_disabled_source_is_skipped(session, settings) -> None:
    config = feed_settings(
        settings,
        [{"name": "Test", "url": "https://example.com/rss"}],
    )
    config = config.model_copy(update={"gdelt_enabled": False})
    service = build_service(
        session,
        config,
        gdelt=FakeCollector("gdelt", SourceType.GDELT, [raw("gdelt", "https://example.com/g")]),
        rss=FakeCollector("rss", SourceType.RSS, [raw("rss", "https://example.com/r")]),
    )
    summary = await service.collect(
        CollectionRequest(
            keywords=["الذكاء الاصطناعي"], sources=[SourceType.GDELT, SourceType.RSS]
        )
    )

    assert summary.skipped_source_count == 1
    assert summary.stored_count == 1
    assert summary.status == CollectionRunStatus.COMPLETED
    statuses = {item.source: item.status for item in summary.source_results}
    assert statuses["gdelt"] == SourceRunStatus.SKIPPED


@pytest.mark.asyncio
async def test_invalid_url_is_skipped(session, settings) -> None:
    config = feed_settings(settings, [{"name": "Test", "url": "https://example.com/rss"}])
    service = build_service(
        session,
        config,
        rss=FakeCollector("rss", SourceType.RSS, [raw("خبر", "not-a-url")]),
    )
    summary = await service.collect(
        CollectionRequest(keywords=["الذكاء الاصطناعي"], sources=[SourceType.RSS])
    )
    assert summary.stored_count == 0
    assert summary.source_results[0].status == SourceRunStatus.PARTIAL
    assert any("invalid URL" in error for error in summary.errors)


@pytest.mark.asyncio
async def test_partial_source_errors_are_reported(session, settings) -> None:
    config = feed_settings(settings, [{"name": "Test", "url": "https://example.com/rss"}])
    service = build_service(
        session,
        config,
        rss=FakeCollector(
            "rss",
            SourceType.RSS,
            [raw("خبر", "https://example.com/partial")],
            errors=["one feed failed"],
        ),
    )
    summary = await service.collect(
        CollectionRequest(keywords=["الذكاء الاصطناعي"], sources=[SourceType.RSS])
    )
    assert summary.status == CollectionRunStatus.PARTIAL
    assert summary.source_results[0].status == SourceRunStatus.PARTIAL
    assert summary.stored_count == 1


@pytest.mark.asyncio
async def test_overlapping_collection_is_rejected(session, settings) -> None:
    config = feed_settings(settings, [{"name": "Test", "url": "https://example.com/rss"}])
    started = asyncio.Event()
    release = asyncio.Event()
    service = build_service(
        session,
        config,
        rss=FakeCollector(
            "rss",
            SourceType.RSS,
            [raw("خبر", "https://example.com/slow")],
            started=started,
            release=release,
        ),
    )
    request = CollectionRequest(keywords=["الذكاء الاصطناعي"], sources=[SourceType.RSS])
    task = asyncio.create_task(service.collect(request))
    await started.wait()

    with pytest.raises(CollectionInProgressError):
        await service.collect(request)

    release.set()
    summary = await task
    assert summary.stored_count == 1


@pytest.mark.asyncio
async def test_no_enabled_sources_returns_failed(session, settings) -> None:
    config = settings.model_copy(
        update={"gdelt_enabled": False, "rss_feeds": "[]", "website_sources": "[]"}
    )
    service = build_service(session, config)
    summary = await service.collect(
        CollectionRequest(
            keywords=["الذكاء الاصطناعي"],
            sources=[SourceType.GDELT, SourceType.RSS],
        )
    )
    assert summary.status == CollectionRunStatus.FAILED
    assert summary.skipped_source_count == 2
    assert summary.stored_count == 0


@pytest.mark.asyncio
async def test_missing_metadata_and_invalid_date_are_safe(session, settings) -> None:
    config = feed_settings(settings, [{"name": "Test", "url": "https://example.com/rss"}])
    article = RawArticle(
        title="خبر بلا تاريخ",
        source_name="Test",
        source_url="https://example.com/no-date",
        excerpt="<p>ملخص عربي.</p>",
        published_at=None,
        language=None,
        source_type=SourceType.RSS,
        content_type=ContentType.EXCERPT,
    )
    service = build_service(
        session,
        config,
        rss=FakeCollector("rss", SourceType.RSS, [article]),
    )
    summary = await service.collect(
        CollectionRequest(keywords=["الذكاء الاصطناعي"], sources=[SourceType.RSS])
    )
    assert summary.stored_count == 1
    stored = (await session.execute(select(Article))).scalar_one()
    assert stored.published_at is None
    assert stored.content is None
    assert stored.excerpt == "ملخص عربي."
    assert stored.content_type == "excerpt"
    assert stored.language == "ar"


@pytest.mark.asyncio
async def test_html_is_cleaned_before_persistence(session, settings) -> None:
    config = feed_settings(settings, [{"name": "Test", "url": "https://example.com/rss"}])
    article = raw(
        "خبر",
        "https://example.com/html",
        content="<article><script>x()</script><p>نص نظيف.</p></article>",
    )
    service = build_service(
        session,
        config,
        rss=FakeCollector("rss", SourceType.RSS, [article]),
    )
    await service.collect(
        CollectionRequest(keywords=["الذكاء الاصطناعي"], sources=[SourceType.RSS])
    )
    stored = (await session.execute(select(Article))).scalar_one()
    assert stored.content == "نص نظيف."
    assert "script" not in (stored.content or "")
