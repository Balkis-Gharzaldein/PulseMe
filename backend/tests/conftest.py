from __future__ import annotations

import json
from collections.abc import AsyncIterator, Callable
from datetime import UTC, datetime
from typing import Any

import httpx
import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.collectors.gdelt_collector import reset_gdelt_gate
from app.config import Settings
from app.database import models  # noqa: F401
from app.database.connection import init_db
from app.schemas.article import ArticleCreate, ContentType, SourceType
from app.services.article_enrichment import reset_enrichment_state
from app.services.query_expansion import reset_expansion_state
from app.utils.http import HttpClient


@pytest.fixture(autouse=True)
def reset_shared_gdelt_gate():
    reset_gdelt_gate()
    reset_enrichment_state()
    reset_expansion_state()
    yield
    reset_gdelt_gate()
    reset_enrichment_state()
    reset_expansion_state()


@pytest.fixture
def settings(tmp_path) -> Settings:
    return Settings(
        _env_file=None,
        database_url=f"sqlite+aiosqlite:///{tmp_path / 'test.db'}",
        rss_feeds="[]",
        website_sources="[]",
        gdelt_enabled=True,
        http_max_retries=0,
        http_backoff_seconds=0,
        gdelt_request_delay_seconds=0,
        gdelt_max_retries=0,
        scheduler_enabled=False,
        enrichment_enabled=False,
        analysis_enabled=False,
        resource_strict_mode=False,
        search_provider="brave",
        query_expansion_enabled=False,
        log_json=False,
    )


@pytest_asyncio.fixture
async def engine(settings: Settings) -> AsyncIterator[AsyncEngine]:
    engine = create_async_engine(settings.database_url)
    await init_db(engine)
    yield engine
    await engine.dispose()


@pytest_asyncio.fixture
async def session_factory(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(engine, expire_on_commit=False)


@pytest_asyncio.fixture
async def session(
    session_factory: async_sessionmaker[AsyncSession],
) -> AsyncIterator[AsyncSession]:
    async with session_factory() as session:
        yield session


@pytest_asyncio.fixture
async def http_factory(
    settings: Settings,
) -> AsyncIterator[
    Callable[..., HttpClient]
]:
    clients: list[httpx.AsyncClient] = []

    def _make(
        handler: Callable[[httpx.Request], httpx.Response],
        client_settings: Settings | None = None,
    ) -> HttpClient:
        client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        clients.append(client)
        return HttpClient(client_settings or settings, client=client)

    yield _make
    for client in clients:
        await client.aclose()


def make_article(
    *,
    title: str = "عنوان تجريبي",
    content: str | None = "محتوى تجريبي كامل",
    excerpt: str | None = None,
    source_name: str = "Test Source",
    source_url: str = "https://example.com/article",
    canonical_url: str | None = None,
    published_at: datetime | None = None,
    language: str = "ar",
    author: str | None = None,
    search_keyword: str | None = "الذكاء الاصطناعي",
    source_type: SourceType = SourceType.RSS,
    content_type: ContentType | None = None,
    content_hash: str = "hash-1",
    collected_at: datetime | None = None,
) -> ArticleCreate:
    if canonical_url is None:
        canonical_url = source_url
    if content_type is None:
        if content:
            content_type = ContentType.FULL
        elif excerpt:
            content_type = ContentType.EXCERPT
        else:
            content_type = ContentType.METADATA
    return ArticleCreate(
        title=title,
        content=content,
        excerpt=excerpt,
        content_type=content_type,
        source_name=source_name,
        source_url=source_url,
        canonical_url=canonical_url,
        published_at=published_at or datetime(2026, 1, 1, 12, 0, tzinfo=UTC),
        language=language,
        author=author,
        collected_at=collected_at or datetime(2026, 1, 2, 12, 0, tzinfo=UTC),
        search_keyword=search_keyword,
        source_type=source_type,
        content_hash=content_hash,
    )


def feed_settings(settings: Settings, feeds: list[dict[str, Any]], **kwargs: Any) -> Settings:
    return settings.model_copy(
        update={
            "rss_feeds": json.dumps(feeds, ensure_ascii=False),
            **kwargs,
        }
    )


def website_settings(
    settings: Settings, sources: list[dict[str, Any]], **kwargs: Any
) -> Settings:
    return settings.model_copy(
        update={
            "website_sources": json.dumps(sources, ensure_ascii=False),
            **kwargs,
        }
    )
