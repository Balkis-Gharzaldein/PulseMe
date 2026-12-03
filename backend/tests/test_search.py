import asyncio
from datetime import UTC, datetime

import httpx
import pytest
from pydantic import SecretStr
from sqlalchemy import delete, update

from app.database.models import Article
from app.database.repository import ArticleRepository
from app.schemas.search import SearchArticle, SearchRequest
from app.services.news_discovery import BraveNewsDiscovery
from app.services.search_service import SearchService
from tests.conftest import make_article
from tests.test_api import api_client


async def save(session, *, title="الذكاء الاصطناعي في التعليم", suffix="one", **kwargs):
    data = dict(title=title, content=None, excerpt=None,
                source_url=f"https://example.com/{suffix}", content_hash=f"hash-{suffix}",
                search_keyword=None, published_at=datetime(2020, 1, 1, tzinfo=UTC))
    data.update(kwargs)
    return await ArticleRepository(session).add(make_article(**data))


@pytest.mark.asyncio
async def test_archive_finds_old_articles_and_normalizes_arabic(session, settings):
    await save(session, title="الذَّكاء الإِصطناعي في التعليم")
    result = await SearchService(settings, session).search(SearchRequest(
        keywords=["الذكاء الاصطناعي"], sources=["rss"],
    ))
    assert len(result.articles) == 1
    assert result.articles[0].origin == "archive"
    assert result.articles[0].published_at.year == 2020
    assert result.articles[0].matched_in == "title"


@pytest.mark.asyncio
async def test_topic_requires_all_terms_but_not_adjacent_phrase(session, settings):
    await save(session, title="الذكاء في المدارس: مستقبل الاصطناعي والتعليم")
    await save(session, title="الذكاء في الرياضة", suffix="other")
    service = SearchService(settings, session)
    topic = await service.search(SearchRequest(keywords=["الذكاء الاصطناعي"], sources=["rss"]))
    phrase = await service.search(SearchRequest(
        keywords=["الذكاء الاصطناعي"], sources=["rss"], match_mode="phrase",
    ))
    assert len(topic.articles) == 1
    assert not topic.archive_broadened
    assert not phrase.articles
    assert not phrase.archive_broadened


@pytest.mark.asyncio
async def test_archive_broadens_only_when_full_topic_has_no_matches(session, settings):
    await save(session, title="الطاقة المتجددة ومستقبل الصناعة", suffix="energy")
    await save(session, title="أخبار المغرب", suffix="morocco")
    await save(session, title="أخبار الرياضة", suffix="unrelated")
    request = SearchRequest(topic="الطاقة المتجددة في المغرب",
                            keywords=["الطاقة المتجددة في المغرب"],
                            sources=["rss"], expand_query=False)
    service = SearchService(settings, session)
    result = await service.search(request)
    assert result.archive_broadened
    assert {a.title for a in result.articles} == {
        "الطاقة المتجددة ومستقبل الصناعة", "أخبار المغرب"}
    assert result.articles[0].title.startswith("الطاقة")
    assert all(a.origin == "archive" and a.matched_query for a in result.articles)
    phrase = await service.search(request.model_copy(update={"match_mode": "phrase"}))
    assert not phrase.articles and not phrase.archive_broadened
    await save(session, title="الطاقة المتجددة في المغرب", suffix="full")
    strict = await service.search(request)
    assert not strict.archive_broadened
    assert [a.title for a in strict.articles] == ["الطاقة المتجددة في المغرب"]


@pytest.mark.asyncio
async def test_broader_archive_survives_memory_denial_without_loosening_live(session, settings):
    from app.services.resources import ResourceDeferred

    await save(session, title="الطاقة المتجددة", suffix="energy")
    config = settings.model_copy(update={"brave_search_api_key": SecretStr("test-key")})

    class Denied:
        async def search(self, request):
            raise ResourceDeferred("memory_pressure")

    request = SearchRequest(keywords=["الطاقة المتجددة في المغرب"], expand_query=False)
    result = await SearchService(config, session, discovery=Denied()).search(request)
    assert result.status == "partial" and result.archive_broadened
    assert len(result.articles) == 1
    assert result.source_results[-1].errors == ["memory_pressure"]

    class Live:
        async def search(self, request):
            return [SearchArticle(title="أخبار المغرب", source_name="Example",
                source_url="https://example.com/live", canonical_url="https://example.com/live",
                content_hash="live", source_type="web_search", origin="live",
                language="ar", content_type="metadata")]

    result = await SearchService(config, session, discovery=Live()).search(request)
    assert result.archive_broadened
    assert all(a.origin == "archive" for a in result.articles)


@pytest.mark.asyncio
async def test_search_ai_does_not_match_said_and_excludes_gdelt(session, settings):
    await save(session, title="The chairman said nothing")
    await save(session, title="New AI tools", suffix="ai")
    await save(session, title="AI news", suffix="gdelt", source_type="gdelt")
    result = await SearchService(settings, session).search(SearchRequest(
        keywords=["AI"], sources=["rss"],
    ))
    assert [a.title for a in result.articles] == ["New AI tools"]


@pytest.mark.asyncio
async def test_fts_tracks_updates_deletes_and_literal_operators(session, settings):
    item = await save(session, title="تقنية")
    await session.execute(update(Article).where(Article.id == item.id).values(title="روبوت"))
    await session.commit()
    service = SearchService(settings, session)
    assert not (await service.search(SearchRequest(keywords=["تقنية"], sources=["rss"]))).articles
    assert (await service.search(SearchRequest(keywords=["روبوت"], sources=["rss"]))).articles
    assert not (await service.search(SearchRequest(
        keywords=['" OR * NOT ('], sources=["rss"],
    ))).articles
    await session.execute(delete(Article).where(Article.id == item.id))
    await session.commit()
    assert not (await service.search(SearchRequest(keywords=["روبوت"], sources=["rss"]))).articles


@pytest.mark.asyncio
async def test_discovery_failure_preserves_archive_results(session, settings):
    await save(session)

    class Broken:
        async def search(self, request):
            raise RuntimeError("private-provider-detail")

    config = settings.model_copy(update={"brave_search_api_key": SecretStr("test-key")})
    result = await SearchService(config, session, discovery=Broken()).search(SearchRequest(
        keywords=["الذكاء الاصطناعي"],
    ))
    assert result.status == "partial"
    assert len(result.articles) == 1
    assert "private-provider-detail" not in result.model_dump_json()


@pytest.mark.asyncio
async def test_merge_deduplicates_canonical_urls(session, settings):
    stored = await save(session)
    live = SearchArticle(
        title=stored.title, source_name="Example", source_url=stored.source_url,
        canonical_url=stored.canonical_url, content_hash="different", language="ar",
        content_type="metadata", source_type="web_search", origin="live",
    )

    class Provider:
        async def search(self, request):
            return [live, live]

    config = settings.model_copy(update={"brave_search_api_key": SecretStr("test-key")})
    result = await SearchService(config, session, discovery=Provider()).search(SearchRequest(
        keywords=["الذكاء الاصطناعي"],
    ))
    assert len(result.articles) == 1
    assert result.articles[0].origin == "archive"
    assert sum(row.duplicates for row in result.source_results) == 2


@pytest.mark.asyncio
async def test_brave_adapter_cleans_snippets_dates_and_rejects_unsafe_links(settings, http_factory):
    def handler(request):
        assert request.headers["X-Subscription-Token"] == "server-only-key"
        assert request.url.params["search_lang"] == "ar"
        assert '"الذكاء الاصطناعي"' == request.url.params["q"]
        return httpx.Response(200, json={"results": [
            {"title": "الذكاء الاصطناعي", "url": "https://news.example.com/ai?utm_source=test",
             "description": "<b>خبر</b> عن التعليم", "page_age": "2026-11-20T10:00:00Z"},
            {"title": "bad", "url": "javascript:alert(1)"},
        ]})

    config = settings.model_copy(update={"brave_search_api_key": SecretStr("server-only-key")})
    articles = await BraveNewsDiscovery(config, http_factory(handler)).search(SearchRequest(
        keywords=["الذكاء الاصطناعي"], match_mode="phrase",
    ))
    assert len(articles) == 1
    assert articles[0].excerpt == "خبر\nعن التعليم"
    assert articles[0].content_type == "excerpt"
    assert articles[0].canonical_url == "https://news.example.com/ai"
    assert articles[0].published_at.year == 2026


@pytest.mark.asyncio
async def test_search_api_hides_gdelt_and_exposes_setup_without_secrets(settings, session_factory):
    async with api_client(settings, session_factory) as client:
        response = await client.get("/api/v1/search/sources")
        sources = {s["source_type"]: s for s in response.json()}
        assert "gdelt" not in sources
        assert sources["web_search"]["configured"] is False
        assert "api_key" not in response.text
        response = await client.post(
            "/api/v1/search", json={"keywords": ["AI"], "sources": ["rss"]}
        )
        assert response.status_code == 200
        assert response.json()["articles"] == []
        assert response.json()["status"] == "completed"
        assert (await client.post("/api/v1/search", json={"keywords": [" "]})).status_code == 422
        assert (await client.post("/api/v1/search", json={
            "keywords": ["AI"], "sources": ["gdelt"],
        })).status_code == 422


@pytest.mark.asyncio
async def test_title_match_beats_recent_excerpt_and_content_matches(session, settings):
    await save(session, title="AI in schools", suffix="title")
    await save(session, title="Education news", excerpt="AI in schools", suffix="excerpt",
               published_at=datetime.now(UTC))
    await save(session, title="Other news", content="AI in schools", suffix="content")
    await save(session, title="Unrelated", suffix="keyword", search_keyword="AI in schools")
    result = await SearchService(settings, session).search(SearchRequest(
        keywords=["AI in schools"], sources=["rss"],
    ))
    assert [a.matched_in for a in result.articles] == ["title", "excerpt", "content"]
    assert len(result.articles) == 3  # Stored search_keyword is never a content match.


@pytest.mark.asyncio
async def test_external_timeout_is_bounded_and_preserves_archive(session, settings):
    await save(session)
    cancelled = []

    class Slow:
        async def search(self, request):
            try:
                await asyncio.sleep(60)
            finally:
                cancelled.append(True)

    config = settings.model_copy(update={
        "brave_search_api_key": SecretStr("test-key"), "search_timeout_seconds": 0.1,
    })
    result = await SearchService(config, session, discovery=Slow()).search(SearchRequest(
        keywords=["الذكاء الاصطناعي"],
    ))
    assert result.status == "partial"
    assert len(result.articles) == 1
    assert cancelled
    assert any("timed out" in error for row in result.source_results for error in row.errors)


@pytest.mark.asyncio
async def test_missing_key_never_calls_provider(session, settings):
    class Unexpected:
        async def search(self, request):
            pytest.fail("Unconfigured provider should not be called")

    result = await SearchService(settings, session, discovery=Unexpected()).search(SearchRequest(
        keywords=["AI"], sources=["web_search"],
    ))
    assert result.status == "failed"
    assert result.source_results[0].status == "skipped"


@pytest.mark.asyncio
async def test_index_backfills_existing_database(tmp_path, settings):
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

    from app.database.connection import Base, init_db

    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'old.db'}")
    try:
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
        async with async_sessionmaker(engine, expire_on_commit=False)() as session:
            await save(session, title="خبر عن التعليم")
            await init_db(engine)
            await init_db(engine)  # Idempotent restart must not duplicate index rows.
            result = await SearchService(settings, session).search(SearchRequest(
                keywords=["التعليم"], sources=["rss"],
            ))
            assert len(result.articles) == 1
    finally:
        await engine.dispose()
