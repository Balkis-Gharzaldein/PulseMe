from __future__ import annotations

from datetime import UTC, datetime

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.repository import ArticleRepository
from app.schemas.article import ArticleOut, ContentType, SourceType
from tests.conftest import make_article


@pytest.mark.asyncio
async def test_add_and_get_article(session: AsyncSession) -> None:
    repository = ArticleRepository(session)
    article = make_article(title="مقال عربي", content="محتوى كامل", content_hash="h1")
    stored = await repository.add(article)

    assert stored.id is not None
    fetched = await repository.get_by_id(stored.id)
    assert fetched is not None
    assert fetched.title == "مقال عربي"
    assert fetched.content_type == ContentType.FULL
    assert await repository.exists_by_canonical_url(article.canonical_url)
    assert await repository.exists_by_content_hash(article.content_hash)


@pytest.mark.asyncio
async def test_duplicate_canonical_url_returns_none(session: AsyncSession) -> None:
    repository = ArticleRepository(session)
    first = make_article(source_url="https://example.com/a", content_hash="h1")
    second = make_article(source_url="https://example.com/a", content_hash="h2")

    assert await repository.add_if_new(first) is not None
    assert await repository.add_if_new(second) is None


@pytest.mark.asyncio
async def test_duplicate_content_hash_returns_none(session: AsyncSession) -> None:
    repository = ArticleRepository(session)
    first = make_article(source_url="https://example.com/a", content_hash="same")
    second = make_article(source_url="https://example.com/b", content_hash="same")

    assert await repository.add_if_new(first) is not None
    assert await repository.add_if_new(second) is None


@pytest.mark.asyncio
async def test_list_articles_filters_and_pagination(session: AsyncSession) -> None:
    repository = ArticleRepository(session)
    articles = [
        make_article(
            title="الذكاء الاصطناعي في التعليم",
            content="محتوى عن التكنولوجيا",
            source_name="BBC Arabic",
            source_url="https://example.com/1",
            published_at=datetime(2026, 1, 1, tzinfo=UTC),
            language="ar",
            content_hash="h1",
        ),
        make_article(
            title="Technology markets",
            content="English content",
            source_name="DW Arabic",
            source_url="https://example.com/2",
            published_at=datetime(2026, 1, 2, tzinfo=UTC),
            language="en",
            source_type=SourceType.GDELT,
            content_hash="h2",
        ),
        make_article(
            title="أخبار الرياضة",
            content="مباراة كرة القدم",
            source_name="BBC Arabic",
            source_url="https://example.com/3",
            published_at=datetime(2026, 1, 3, tzinfo=UTC),
            language="ar",
            content_hash="h3",
        ),
    ]
    for article in articles:
        await repository.add(article)

    items, total = await repository.list_articles(keyword="التكنولوجيا")
    assert total == 1
    assert items[0].source_name == "BBC Arabic"

    items, total = await repository.list_articles(source="dw arabic")
    assert total == 1
    assert items[0].source_type == SourceType.GDELT

    items, total = await repository.list_articles(language="ar")
    assert total == 2

    items, total = await repository.list_articles(
        start_date=datetime(2026, 1, 2, tzinfo=UTC),
        end_date=datetime(2026, 1, 3, tzinfo=UTC),
    )
    assert total == 2

    items, total = await repository.list_articles(page=2, page_size=2)
    assert total == 3
    assert len(items) == 1


@pytest.mark.asyncio
async def test_schema_serialises_naive_sqlite_datetimes_as_utc(session: AsyncSession) -> None:
    repository = ArticleRepository(session)
    stored = await repository.add(make_article(content_hash="h1"))
    output = ArticleOut.model_validate(stored)
    assert output.published_at is not None
    assert output.published_at.tzinfo is not None
    assert output.collected_at.tzinfo is not None
    assert output.created_at.tzinfo is not None
