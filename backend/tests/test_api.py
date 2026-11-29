from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime

import httpx
import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.api.deps import get_collection_service
from app.collectors.base import BaseCollector, CollectorRequest, CollectorResult
from app.config import get_settings
from app.database.connection import get_session
from app.main import create_app
from app.schemas.article import ContentType, RawArticle, SourceType
from app.services.collection_service import CollectionInProgressError, CollectionService
from tests.conftest import feed_settings


class FakeCollector(BaseCollector):
    def __init__(self, name: str, source_type: SourceType, articles: list[RawArticle]):
        self._name = name
        self.source_type = source_type
        self.articles = articles

    @property
    def name(self) -> str:
        return self._name

    async def collect(self, request: CollectorRequest) -> CollectorResult:
        return CollectorResult(articles=list(self.articles))


def raw(
    title: str,
    url: str,
    *,
    content: str | None = "محتوى كامل عن الذكاء الاصطناعي",
    source_name: str = "Test Feed",
    source_type: SourceType = SourceType.RSS,
) -> RawArticle:
    return RawArticle(
        title=title,
        source_name=source_name,
        source_url=url,
        content=content,
        excerpt=None,
        published_at=datetime(2026, 11, 20, 10, 0, tzinfo=UTC),
        language="ar",
        search_keyword="الذكاء الاصطناعي",
        source_type=source_type,
        content_type=ContentType.FULL if content else ContentType.METADATA,
    )


@asynccontextmanager
async def api_client(
    settings,
    session_factory: async_sessionmaker[AsyncSession],
    *,
    collectors: dict[str, BaseCollector] | None = None,
    service_override=None,
) -> AsyncIterator[httpx.AsyncClient]:
    app = create_app(settings)

    async def override_get_session():
        async with session_factory() as session:
            yield session

    if service_override is not None:
        app.dependency_overrides[get_collection_service] = lambda: service_override
    else:
        async def override_collection_service():
            async with session_factory() as session:
                yield CollectionService(settings, session, collectors=collectors or {})

        app.dependency_overrides[get_collection_service] = override_collection_service

    app.dependency_overrides[get_session] = override_get_session
    app.dependency_overrides[get_settings] = lambda: settings
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        yield client


@pytest.mark.asyncio
async def test_sources_endpoint(settings, session_factory) -> None:
    config = feed_settings(settings, [{"name": "Test Feed", "url": "https://example.com/rss"}])
    async with api_client(config, session_factory) as client:
        response = await client.get("/api/v1/ingestion/sources")
    assert response.status_code == 200
    data = response.json()
    by_name = {item["name"]: item for item in data}
    assert set(by_name) == {"gdelt", "rss", "website"}
    assert by_name["gdelt"]["enabled"] is True
    assert by_name["rss"]["enabled"] is True
    assert by_name["website"]["enabled"] is False


@pytest.mark.asyncio
async def test_collect_then_query_articles(settings, session_factory) -> None:
    config = feed_settings(settings, [{"name": "Test Feed", "url": "https://example.com/rss"}])
    collectors = {
        "gdelt": FakeCollector(
            "gdelt",
            SourceType.GDELT,
            [
                raw(
                    "خبر GDELT",
                    "https://example.com/gdelt",
                    content=None,
                    source_type=SourceType.GDELT,
                )
            ],
        ),
        "rss": FakeCollector(
            "rss",
            SourceType.RSS,
            [
                raw("خبر RSS", "https://example.com/rss-1"),
                raw("خبر آخر", "https://example.com/rss-2"),
            ],
        ),
    }
    async with api_client(config, session_factory, collectors=collectors) as client:
        response = await client.post(
            "/api/v1/ingestion/collect",
            json={
                "keywords": ["الذكاء الاصطناعي"],
                "sources": ["gdelt", "rss"],
            },
        )
        assert response.status_code == 200
        summary = response.json()
        assert summary["status"] == "completed"
        assert summary["retrieved_count"] == 3
        assert summary["stored_count"] == 3

        listing = await client.get("/api/v1/articles")
        assert listing.status_code == 200
        payload = listing.json()
        assert payload["total"] == 3
        assert len(payload["items"]) == 3
        article_id = payload["items"][0]["id"]

        detail = await client.get(f"/api/v1/articles/{article_id}")
        assert detail.status_code == 200
        assert detail.json()["language"] == "ar"
        assert detail.json()["published_at"].endswith("Z")

        filtered = await client.get("/api/v1/articles", params={"source_type": "gdelt"})
        assert filtered.status_code == 200
        assert filtered.json()["total"] == 1

        searched = await client.get("/api/v1/articles", params={"q": "RSS"})
        assert searched.status_code == 200
        assert searched.json()["total"] == 1

        paged = await client.get("/api/v1/articles", params={"page": 2, "page_size": 2})
        assert paged.status_code == 200
        assert paged.json()["page"] == 2
        assert len(paged.json()["items"]) == 1


@pytest.mark.asyncio
async def test_collect_validation_rejects_empty_keywords(settings, session_factory) -> None:
    async with api_client(settings, session_factory) as client:
        response = await client.post(
            "/api/v1/ingestion/collect",
            json={"keywords": [], "sources": ["rss"]},
        )
    assert response.status_code == 422


@pytest.mark.asyncio
async def test_article_not_found(settings, session_factory) -> None:
    async with api_client(settings, session_factory) as client:
        response = await client.get("/api/v1/articles/999")
    assert response.status_code == 404


@pytest.mark.asyncio
async def test_invalid_date_range_returns_422(settings, session_factory) -> None:
    async with api_client(settings, session_factory) as client:
        response = await client.get(
            "/api/v1/articles",
            params={
                "start_date": "2026-11-21T00:00:00Z",
                "end_date": "2026-11-20T00:00:00Z",
            },
        )
    assert response.status_code == 422


@pytest.mark.asyncio
async def test_collection_conflict_returns_409(settings, session_factory) -> None:
    class BusyService:
        async def collect(self, request):
            raise CollectionInProgressError("A collection run is already in progress")

    async with api_client(
        settings, session_factory, service_override=BusyService()
    ) as client:
        response = await client.post(
            "/api/v1/ingestion/collect",
            json={"keywords": ["الذكاء الاصطناعي"], "sources": ["rss"]},
        )
    assert response.status_code == 409


@pytest.mark.asyncio
async def test_health_endpoint(settings, session_factory) -> None:
    async with api_client(settings, session_factory) as client:
        response = await client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": "ok"}


@pytest.mark.asyncio
async def test_cors_allows_frontend_origin(settings, session_factory) -> None:
    async with api_client(settings, session_factory) as client:
        response = await client.get(
            "/health", headers={"Origin": "http://localhost:3000"}
        )
    assert response.status_code == 200
    assert response.headers.get("access-control-allow-origin") == "http://localhost:3000"
