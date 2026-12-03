import asyncio
import json

import httpx
import pytest
from sqlalchemy import func, select

from app.api.routes import search as search_routes
from app.database.models import Article, WebEnrichmentCache
from app.database.repository import ArticleRepository
from app.schemas.search import ExpansionResult, SearchArticle, SearchRequest
from app.services.article_enrichment import ArticleEnrichmentService
from app.services.query_expansion import QueryExpander, clean_suggestions
from app.services.search_service import SearchService
from app.services.searxng_discovery import SearxngDiscovery
from tests.conftest import make_article
from tests.test_api import api_client
from tests.test_article_enrichment import HTML


def local(settings, **kwargs):
    return settings.model_copy(update={"search_provider": "searxng", **kwargs})


def article(title="الزراعة الحديثة", url="https://example.com/story", **kwargs):
    data = dict(title=title, source_url=url, canonical_url=url, source_name="Example",
                source_type="web_search", content_type="excerpt", content_hash=url,
                excerpt="تقرير عن الزراعة والمحاصيل", language="ar", origin="live")
    data.update(kwargs)
    return SearchArticle(**data)


class Provider:
    def __init__(self, items):
        self.items = items
        self.calls = []

    async def search(self, request):
        self.calls.append(request.keywords[0])
        return self.items


class Expander:
    def __init__(self, queries):
        self.queries = queries
        self.calls = 0

    async def expand(self, topic):
        self.calls += 1
        return ExpansionResult(status="used", queries=self.queries)


def test_expansion_validation_rejects_drift_translation_echo_and_unbounded_output():
    result = clean_suggestions([
        "بحث عن الزراعة", "كرة القدم", "search phrases for الزراعة", "http://bad.com",
        "الزراعة المستدامة", "الزراعة المستدامة", "القطاع الزراعي", "الزراعة الحديثة",
    ], "الزراعة", 2)
    assert result == ["الزراعة المستدامة", "القطاع الزراعي"]
    assert not clean_suggestions(["الذكاء الاصطناعي"], "الذكاء الاصطناعي في التعليم", 2)


@pytest.mark.asyncio
async def test_qwen_calls_local_model_and_caches_validated_phrases(settings):
    calls = []

    def handler(request):
        data = json.loads(request.content)
        calls.append(data)
        assert request.url.host == "127.0.0.1"
        assert data["model"] == "qwen2.5:0.5b"
        assert data["stream"] is False
        return httpx.Response(200, json={"message": {"content": json.dumps({
            "queries": ["الزراعة المستدامة", "القطاع الزراعي"],
        })}})

    config = local(settings, query_expansion_enabled=True)
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        expander = QueryExpander(config, client=client)
        first = await expander.expand("الزراعة")
        second = await expander.expand("الزراعة")
    assert first.status == "used" and len(first.queries) == 2
    assert second.cached is True
    assert len(calls) == 1


@pytest.mark.asyncio
async def test_qwen_invalid_json_and_timeout_fall_back_without_queries(settings):
    config = local(settings, query_expansion_enabled=True, query_expansion_timeout_seconds=0.01)

    async def handler(request):
        await asyncio.sleep(1)
        return httpx.Response(200, text="not json")

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        result = await QueryExpander(config, client=client).expand("الزراعة")
    assert result.status == "unavailable"
    assert result.queries == []


@pytest.mark.asyncio
async def test_searxng_uses_news_and_keeps_missing_dates_unknown(settings):
    def handler(request):
        assert request.url.params["categories"] == "news"
        assert request.url.params["language"] == "ar"
        assert request.url.params["q"] == "الزراعة"
        return httpx.Response(200, json={"results": [
            {"title": "الزراعة الحديثة", "url": "https://example.com/a?utm_source=rss",
             "content": "<b>تقرير</b> زراعي"},
            {"title": "Bad", "url": "javascript:alert(1)"},
            {"title": "Listing", "url": "https://example.com/category/news/"},
        ]})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        result = await SearxngDiscovery(local(settings), client=client).search(SearchRequest(
            keywords=["الزراعة"], sources=["web_search"],
        ))
    assert len(result) == 1
    assert result[0].published_at is None
    assert result[0].canonical_url == "https://example.com/a"
    assert result[0].content_type == "excerpt"
    assert result[0].content_source == "search_snippet"


@pytest.mark.asyncio
async def test_all_searxng_engines_unavailable_is_not_a_successful_empty_search(settings):
    def handler(request):
        return httpx.Response(200, json={"results": [], "unresponsive_engines": [["bing", "429"]]})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        with pytest.raises(ValueError):
            await SearxngDiscovery(local(settings), client=client).search(
                SearchRequest(keywords=["AI"])
            )


@pytest.mark.asyncio
async def test_original_topic_is_preserved_and_expansion_cannot_replace_it(session, settings):
    provider = Provider([
        article("تطور الزراعة في المنطقة", "https://example.com/direct"),
        article("مستقبل القطاع الزراعي", "https://example.com/related"),
        article("أخبار كرة القدم", "https://example.com/unrelated", excerpt="رياضة"),
    ])
    expander = Expander(["القطاع الزراعي", "كرة القدم"])
    service = SearchService(local(settings), session, discovery=provider, expander=expander)
    result = await service.search(
        SearchRequest(topic="الزراعة", keywords=["الزراعة"], sources=["web_search"])
    )
    assert result.original_topic == "الزراعة"
    assert result.keywords == ["الزراعة"]
    assert provider.calls[0] == "الزراعة"
    assert result.articles[0].source_url.endswith("direct")
    assert any(a.source_url.endswith("related") for a in result.articles)
    assert all(not a.source_url.endswith("unrelated") for a in result.articles)


@pytest.mark.asyncio
async def test_exact_phrase_never_uses_llm_expansion(session, settings):
    expander = Expander(["القطاع الزراعي"])
    provider = Provider([article("القطاع الزراعي", excerpt="محاصيل وإنتاج زراعي")])
    service = SearchService(local(settings), session, discovery=provider, expander=expander)
    result = await service.search(
        SearchRequest(keywords=["الزراعة"], sources=["web_search"], match_mode="phrase")
    )
    assert expander.calls == 0
    assert provider.calls == ["الزراعة"]
    assert result.expansion.status == "skipped"
    assert not result.articles


@pytest.mark.asyncio
async def test_discovery_cache_avoids_repeat_search_queries(session, settings):
    provider = Provider([article()])
    service = SearchService(local(settings), session, discovery=provider)
    request = SearchRequest(keywords=["الزراعة"], sources=["web_search"], expand_query=False)
    first = await service.search(request)
    second = await service.search(request)
    assert first.articles and second.articles
    assert not first.discovery_cache_hit
    assert second.discovery_cache_hit
    assert len(provider.calls) == 1


@pytest.mark.asyncio
async def test_live_search_failure_keeps_rss_results(session, settings):
    await ArticleRepository(session).add(make_article(title="الزراعة الحديثة"))

    class Broken:
        async def search(self, request):
            raise httpx.ConnectError("offline")

    result = await SearchService(local(settings), session, discovery=Broken()).search(SearchRequest(
        keywords=["الزراعة"], expand_query=False,
    ))
    assert result.status == "partial"
    assert len(result.articles) == 1
    assert result.articles[0].origin == "archive"


@pytest.mark.asyncio
async def test_search_scrapes_permitted_page_once_and_caches_separately(session, settings):
    requests = []

    def handler(request):
        requests.append(request.url.path)
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        return httpx.Response(200, text=HTML, headers={"content-type": "text/html"})

    config = local(settings, enrichment_enabled=True, enrichment_allowed_domains="example.com",
                   enrichment_request_delay_seconds=0)
    provider = Provider([article()])
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        enricher = ArticleEnrichmentService(config, client=client)
        service = SearchService(config, session, discovery=provider, enricher=enricher)
        query = SearchRequest(keywords=["الزراعة"], sources=["web_search"], expand_query=False)
        first = await service.search(query)
        second = await service.search(query)
    assert first.articles[0].extracted_text
    assert first.articles[0].main_image_url.endswith("hero.jpg")
    assert first.articles[0].content_type != "full"
    assert first.articles[0].extracted_text_complete is False
    assert second.enrichment_counts["cached"] == 1
    assert requests == ["/robots.txt", "/story"]
    assert await session.scalar(select(func.count(Article.id))) == 0
    assert await session.scalar(select(func.count(WebEnrichmentCache.canonical_url))) == 1


@pytest.mark.asyncio
async def test_restricted_publisher_still_returns_link_and_snippet(session, settings):
    provider = Provider([article(url="https://www.bbc.com/arabic/article")])
    result = await SearchService(
        local(settings, enrichment_enabled=True), session, discovery=provider,
    ).search(SearchRequest(keywords=["الزراعة"], sources=["web_search"], expand_query=False))
    assert len(result.articles) == 1
    assert result.articles[0].scraping_status == "skipped"
    assert result.articles[0].excerpt
    assert result.articles[0].source_url.startswith("https://www.bbc.com/")


@pytest.mark.asyncio
async def test_previously_enriched_rss_is_reused_without_overwriting_original(session, settings):
    stored = await ArticleRepository(session).add(make_article(title="الزراعة الحديثة").model_copy(
        update={"scraping_status": "success", "extracted_text": "نص مستخرج عن الزراعة",
                "main_image_url": "https://example.com/image.jpg", "content_source": "web_scraping"}
    ))
    original_content = stored.content
    service = SearchService(local(settings, enrichment_enabled=True), session)
    result = await service.search(SearchRequest(
        keywords=["الزراعة"], sources=["rss"], expand_query=False,
    ))
    assert result.articles[0].content == "نص مستخرج عن الزراعة"
    assert result.articles[0].content_type != "full"
    await session.refresh(stored)
    assert stored.content == original_content


@pytest.mark.asyncio
async def test_source_picker_reports_local_service_readiness(
    settings, session_factory, monkeypatch
):
    async def online(settings):
        return True

    monkeypatch.setattr(search_routes, "searxng_available", online)
    async with api_client(local(settings), session_factory) as client:
        response = await client.get("/api/v1/search/sources")
    source = next(s for s in response.json() if s["source_type"] == "web_search")
    assert source["enabled"] is True
    assert source["status"] == "ready"
    assert source["details"]["provider"] == "SearXNG"

    async def offline(settings):
        return False

    monkeypatch.setattr(search_routes, "searxng_available", offline)
    async with api_client(local(settings), session_factory) as client:
        response = await client.get("/api/v1/search/sources")
    source = next(s for s in response.json() if s["source_type"] == "web_search")
    assert source["configured"] is True
    assert source["enabled"] is False
    assert source["status"] == "offline"
