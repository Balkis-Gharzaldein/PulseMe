import gzip
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from bs4 import BeautifulSoup
from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.database.connection import init_db
from app.database.models import WebEnrichmentCache
from app.database.repository import ArticleRepository
from app.database.search_cache import SearchCacheRepository
from app.schemas.publication import PublicationDate
from app.schemas.search import SearchArticle, SearchRequest
from app.services.article_enrichment import ArticleEnrichmentService, EnrichmentResult
from app.services.search_service import SearchService
from app.services.searxng_discovery import SearxngDiscovery
from app.utils.dates import ensure_utc
from app.utils.publication_dates import (
    merge_publication,
    publisher_publication,
    reported_date,
    search_publication,
)
from tests.conftest import make_article
from tests.test_article_enrichment import HTML

NOW = datetime(2026, 11, 29, 12, tzinfo=UTC)


@pytest.mark.parametrize("label,delta,precision", [
    ("منذ 9 ساعة | المصري اليوم", timedelta(hours=9), "hour"),
    ("قبل ٣ ساعات | الناشر", timedelta(hours=3), "hour"),
    ("منذ ساعتين | الناشر", timedelta(hours=2), "hour"),
    ("5 hours ago | Publisher", timedelta(hours=5), "hour"),
    ("12m | Publisher", timedelta(minutes=12), "minute"),
    ("منذ 2 أيام | الناشر", timedelta(days=2), "day"),
])
def test_relative_metadata_is_an_explicit_estimate(label, delta, precision):
    result = search_publication({"metadata": label}, NOW)
    assert result.published_at == NOW - delta
    assert result.date_source == "search_relative"
    assert result.date_is_estimated is True
    assert result.date_precision == precision
    assert result.date_observed_at == NOW


@pytest.mark.parametrize("item", [
    {}, {"date": "2026"}, {"date": "November 2026"}, {"date": "March 3"},
    {"content": "This mentions 2020-01-01"}, {"metadata": "اليوم السابع"},
    {"metadata": "Hour | Publisher"}, {"publishedDate": "2099-01-01"},
])
def test_incomplete_irrelevant_or_implausible_dates_remain_unknown(item):
    assert search_publication(item, NOW).published_at is None


def test_reported_timestamp_beats_relative_metadata_and_is_utc():
    result = search_publication({"publishedDate": "2026-11-28T18:00:00+03:00",
                                 "metadata": "منذ 2 ساعة"}, NOW)
    assert result.published_at == datetime(2026, 11, 28, 15, tzinfo=UTC)
    assert result.date_source == "search"
    assert result.date_is_estimated is False
    assert reported_date("٢٨ نوفمبر ٢٠٢٦", "search", NOW).date_precision == "day"
    assert search_publication({"metadata": "منذ 9 ساعة | 2026-11-28"}, NOW).date_source == "search"


def test_jsonld_published_and_modified_remain_distinct():
    soup = BeautifulSoup('''<script type="application/ld+json">{"@graph":[
      {"@type":"Organization","datePublished":"2020-01-01"},
      {"@type":"NewsArticle","datePublished":"2026-11-25T12:00:00Z",
       "dateModified":"2026-11-28T10:00:00Z"}]}</script>''', "html.parser")
    result = publisher_publication(soup, NOW)
    assert result.published_at == datetime(2026, 11, 25, 12, tzinfo=UTC)
    assert result.modified_at == datetime(2026, 11, 28, 10, tzinfo=UTC)
    assert result.date_source == "publisher"
    assert not result.date_is_estimated


@pytest.mark.parametrize("html,expected", [
    ('<meta property="article:published_time" content="2026-11-20T10:00:00Z">', 20),
    ('<article><header><time datetime="2026-11-21">Published</time></header></article>', 21),
    ('<meta property="article:modified_time" content="2026-11-22T10:00:00Z">', None),
    ('<footer>Copyright 2026-11-20</footer>', None),
    ('<article><div class="comments"><time datetime="2026-11-20">'
     'Comment</time></div></article>', None),
])
def test_html_dates_need_publication_context(html, expected):
    result = publisher_publication(BeautifulSoup(html, "html.parser"), NOW)
    assert (result.published_at.day if result.published_at else None) == expected
    if "modified_time" in html:
        assert result.modified_at is not None


def test_unknown_cached_evidence_cannot_erase_a_reported_date():
    article = SearchArticle(title="خبر", source_name="Feed", source_url="https://example.com/a",
                            canonical_url="https://example.com/a", content_hash="hash",
                            language="ar",
                            content_type="excerpt", source_type="rss", origin="archive",
                            published_at=NOW - timedelta(days=2), date_source="rss")
    merged = merge_publication(article, PublicationDate().model_dump())
    assert merged.published_at == article.published_at
    estimate = search_publication({"metadata": "منذ 1 ساعة"}, NOW)
    assert merge_publication(article, estimate.model_dump()).date_source == "rss"


@pytest.mark.asyncio
async def test_live_hit_reuses_rss_publication_date_by_canonical_url(session, settings):
    stored = await ArticleRepository(session).add(make_article(title="أخبار الزراعة"))

    class Provider:
        async def search(self, request):
            return [SearchArticle(title=stored.title, source_name="Example",
                                  source_url=stored.source_url, canonical_url=stored.canonical_url,
                                  content_hash="other", language="ar", content_type="metadata",
                                  source_type="web_search", origin="live")]

    service = SearchService(settings.model_copy(update={"search_provider": "searxng"}),
                            session, discovery=Provider())
    result = await service.search(SearchRequest(
        keywords=["الزراعة"], sources=["web_search"], expand_query=False))
    assert result.articles[0].published_at == ensure_utc(stored.published_at)
    assert result.articles[0].date_source == "rss"
    assert not result.articles[0].date_is_estimated


@pytest.mark.asyncio
async def test_permitted_extraction_preserves_dates_when_text_is_short(settings):
    page = ('<html><head><meta property="article:published_time" '
            'content="2026-11-20T10:00:00Z"></head><body>x</body></html>')

    def handler(request):
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        return httpx.Response(200, content=gzip.compress(page.encode()),
                              headers={"content-type": "text/html", "content-encoding": "gzip"})

    config = settings.model_copy(update={"enrichment_allowed_domains": "example.com",
                                          "enrichment_request_delay_seconds": 0})
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        outcome = await ArticleEnrichmentService(config, client=client).extract_url("https://example.com/a")
    assert outcome.status == "failed"
    assert outcome.publication.date_source == "publisher"
    assert outcome.publication.published_at.day == 20


@pytest.mark.asyncio
async def test_cached_relative_date_keeps_its_original_observation_time(session, settings):
    calls = []

    def handler(request):
        calls.append(True)
        return httpx.Response(200, json={"results": [{"title": "أخبار الزراعة",
            "url": "https://example.com/a", "metadata": "منذ 9 ساعة | المصدر"}]})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        provider = SearxngDiscovery(settings, client=client)
        config = settings.model_copy(update={"search_provider": "searxng"})
        service = SearchService(config, session, discovery=provider)
        request = SearchRequest(keywords=["الزراعة"], sources=["web_search"], expand_query=False)
        first, second = await service.search(request), await service.search(request)
    assert len(calls) == 1
    assert second.discovery_cache_hit
    assert first.articles[0].published_at == second.articles[0].published_at
    assert first.articles[0].date_observed_at == second.articles[0].date_observed_at
    assert second.articles[0].date_is_estimated


@pytest.mark.asyncio
async def test_unknown_enrichment_cache_cannot_erase_search_estimate(session, settings):
    def handler(request):
        return httpx.Response(200, json={"results": [{"title": "أخبار الزراعة",
            "url": "https://example.com/a", "metadata": "منذ 9 ساعة | المصدر"}]})

    config = settings.model_copy(update={"search_provider": "searxng", "enrichment_enabled": True})
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        service = SearchService(config, session, discovery=SearxngDiscovery(config, client=client))
        request = SearchRequest(keywords=["الزراعة"], sources=["web_search"], expand_query=False)
        first, second = await service.search(request), await service.search(request)
    assert second.enrichment_counts["cached"] == 1
    assert second.articles[0].scraping_status == "skipped"
    assert second.articles[0].published_at == first.articles[0].published_at
    assert second.articles[0].date_source == "search_relative"


@pytest.mark.asyncio
async def test_rss_date_is_preserved_when_publisher_metadata_is_saved(session, settings):
    repository = ArticleRepository(session)
    stored = await repository.add(make_article())
    rss_date = ensure_utc(stored.published_at)
    page = HTML.replace("</head>", '<meta property="article:published_time" '
                        'content="2026-11-21T10:00:00Z"></head>')

    def handler(request):
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        return httpx.Response(200, text=page, headers={"content-type": "text/html"})

    config = settings.model_copy(update={"enrichment_enabled": True,
        "enrichment_allowed_domains": "example.com", "enrichment_request_delay_seconds": 0})
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        await ArticleEnrichmentService(config, client=client).enrich_article(repository, stored.id)
    await session.refresh(stored)
    assert ensure_utc(stored.published_at) == rss_date
    assert stored.publisher_published_at.day == 21
    assert repository.publication_for(stored)["date_source"] == "rss"


@pytest.mark.asyncio
async def test_date_cache_migration_is_additive_and_idempotent(tmp_path):
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'old-cache.db'}")
    try:
        async with engine.begin() as connection:
            await connection.execute(text('''CREATE TABLE web_enrichment_cache (
              canonical_url TEXT PRIMARY KEY, extracted_text TEXT, main_image_url TEXT,
              scraping_status TEXT NOT NULL, scraping_error TEXT, last_scraping_attempt DATETIME,
              retry_after DATETIME)'''))
            await connection.execute(text('''INSERT INTO web_enrichment_cache VALUES (
              'https://example.com/a', 'original extract', NULL, 'success',
              NULL, '2026-11-20', NULL)'''))
        await init_db(engine)
        await init_db(engine)
        async with async_sessionmaker(engine, expire_on_commit=False)() as session:
            cached = await session.get(WebEnrichmentCache, "https://example.com/a")
            assert cached.extracted_text == "original extract"
            assert cached.scraping_status == "success"
            assert cached.published_at is None
            assert cached.date_source == "unknown"
            cache = SearchCacheRepository(session)
            outcome = EnrichmentResult("success", text=HTML, publication=PublicationDate(
                published_at=NOW - timedelta(days=2), date_source="publisher"))
            # Successful rows are not automatically reclaimed for date backfill.
            assert await cache.claim_enrichment(cached.canonical_url) is None
            claimed = await cache.claim_enrichment("https://example.com/new")
            await cache.save_enrichment("https://example.com/new", claimed, outcome, 24)
            dates = await cache.get_enrichment("https://example.com/new")
            assert ensure_utc(dates["published_at"]) == NOW - timedelta(days=2)
            assert dates["date_source"] == "publisher"
    finally:
        await engine.dispose()
