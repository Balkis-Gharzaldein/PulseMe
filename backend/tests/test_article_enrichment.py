import gzip
import time
from datetime import timedelta

import httpx
import pytest
from sqlalchemy import text, update
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.collectors.rss_collector import RssCollector
from app.database.connection import init_db
from app.database.models import Article
from app.database.repository import ArticleRepository
from app.schemas.collection import CollectionRequest
from app.services.article_enrichment import ArticleEnrichmentService
from app.services.collection_service import CollectionService
from app.utils.dates import utcnow
from tests.conftest import feed_settings, make_article
from tests.test_rss_collector import RSS_FULL

PARAGRAPH = (
    "تبحث هذه المقالة في تطور التقنيات الحديثة وأثرها على المجتمع والتعليم. "
    "ويوضح الباحثون كيف تساعد الأدوات الجديدة على تحسين الوصول إلى المعرفة، "
    "مع ضرورة التحقق من المعلومات وحماية خصوصية المستخدمين. "
)
HTML = (
    '<html><head><title>دراسة جديدة عن التقنية</title>'
    '<meta property="og:image" content="/images/hero.jpg">'
    '<meta name="twitter:image" content="https://cdn.example.com/other.jpg">'
    '</head><body><nav>Navigation</nav><article><h1>دراسة جديدة عن التقنية</h1>'
    + "".join(f"<p>{PARAGRAPH} النتيجة {i}.</p>" for i in range(5))
    + '</article><footer>Footer</footer></body></html>'
)


def config(settings, **kwargs):
    return settings.model_copy(update={
        "enrichment_enabled": True, "enrichment_allowed_domains": "example.com",
        "enrichment_request_delay_seconds": 0, "enrichment_timeout_seconds": 5,
        **kwargs,
    })


def mock_client(handler):
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


@pytest.mark.asyncio
async def test_extracts_main_text_and_prefers_og_image(settings):
    def handler(request):
        if request.url.path == "/robots.txt":
            return httpx.Response(200, text="User-agent: *\nAllow: /")
        return httpx.Response(200, text=HTML, headers={"content-type": "text/html"})

    async with mock_client(handler) as client:
        result = await ArticleEnrichmentService(config(settings), client=client).extract_url(
            "https://example.com/story"
        )
    assert result.status == "success"
    assert "الباحثون" in result.text
    assert "Navigation" not in result.text
    assert "Footer" not in result.text
    assert result.image_url == "https://example.com/images/hero.jpg"


@pytest.mark.asyncio
async def test_compressed_robots_and_article_are_not_decoded_twice(settings):
    def handler(request):
        body = "User-agent: *\nAllow: /" if request.url.path == "/robots.txt" else HTML
        return httpx.Response(200, content=gzip.compress(body.encode()), headers={
            "content-type": "text/html" if request.url.path != "/robots.txt" else "text/plain",
            "content-encoding": "gzip",
        })

    async with mock_client(handler) as client:
        result = await ArticleEnrichmentService(config(settings), client=client).extract_url(
            "https://example.com/story"
        )
    assert result.status == "success"
    assert result.image_url.endswith("hero.jpg")


@pytest.mark.asyncio
async def test_crawl_delay_is_observed_across_service_instances(settings):
    arrivals = []

    def handler(request):
        arrivals.append((request.url.path, time.monotonic()))
        if request.url.path == "/robots.txt":
            return httpx.Response(200, text="User-agent: *\nCrawl-delay: 0.03\nAllow: /")
        return httpx.Response(200, text=HTML, headers={"content-type": "text/html"})

    async with mock_client(handler) as client:
        for path in ("/one", "/two"):
            result = await ArticleEnrichmentService(config(settings), client=client).extract_url(
                "https://example.com" + path
            )
            assert result.status == "success"
    assert len(arrivals) == 3  # Cached robots, two page requests.
    assert arrivals[1][1] - arrivals[0][1] >= 0.03
    assert arrivals[2][1] - arrivals[1][1] >= 0.03


@pytest.mark.asyncio
async def test_unknown_publisher_and_explicit_policy_prohibition_never_fetch(settings):
    def forbidden(request):
        pytest.fail("Publisher policy should be checked before HTTP")

    async with mock_client(forbidden) as client:
        service = ArticleEnrichmentService(config(settings), client=client)
        result = await service.extract_url("https://www.bbc.com/arabic/story")
        assert result.status == "skipped"
        assert "permission" in result.reason
        result = await service.extract_url("https://unknown.example.org/news")
        assert result.reason == "publisher_policy_not_approved"


@pytest.mark.asyncio
async def test_robots_wildcard_denial_and_unavailable_robots_fail_closed(settings):
    calls = []

    def handler(request):
        calls.append(str(request.url))
        assert request.url.path == "/robots.txt"
        return httpx.Response(200, text="User-agent: *\nDisallow: /*/private/*$")

    async with mock_client(handler) as client:
        service = ArticleEnrichmentService(config(settings), client=client)
        result = await service.extract_url("https://example.com/news/private/story")
        assert result.reason == "robots_disallowed"
        await service.extract_url("https://example.com/news/private/other")
    assert len(calls) == 1


@pytest.mark.asyncio
async def test_robots_503_does_not_fetch_article(settings):
    async with mock_client(lambda request: httpx.Response(503)) as client:
        result = await ArticleEnrichmentService(config(settings), client=client).extract_url(
            "https://example.com/story"
        )
    assert result.status == "skipped"
    assert result.reason == "robots_unavailable_http_503"


@pytest.mark.asyncio
@pytest.mark.parametrize("status,expected", [(403, "skipped"), (404, "failed"), (500, "failed")])
async def test_unavailable_pages_are_not_retried(settings, status, expected):
    calls = []

    def handler(request):
        calls.append(request.url.path)
        return httpx.Response(404 if request.url.path == "/robots.txt" else status)

    async with mock_client(handler) as client:
        result = await ArticleEnrichmentService(config(settings), client=client).extract_url(
            "https://example.com/story"
        )
    assert result.status == expected
    assert str(status) in result.reason
    assert calls == ["/robots.txt", "/story"]


@pytest.mark.asyncio
async def test_429_sets_shared_host_cooldown_without_retry(settings):
    calls = []

    def handler(request):
        calls.append(request.url.path)
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        return httpx.Response(429, headers={"Retry-After": "900"})

    async with mock_client(handler) as client:
        first = await ArticleEnrichmentService(config(settings), client=client).extract_url(
            "https://example.com/first"
        )
        second = await ArticleEnrichmentService(config(settings), client=client).extract_url(
            "https://example.com/second"
        )
    assert first.reason == "http_429_rate_limited"
    assert second.reason == "host_cooldown_after_http_429"
    assert calls == ["/robots.txt", "/first"]


@pytest.mark.asyncio
async def test_redirect_cannot_escape_approved_publishers(settings):
    calls = []

    def handler(request):
        calls.append(request.url.host)
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        return httpx.Response(302, headers={"location": "http://127.0.0.1/private"})

    async with mock_client(handler) as client:
        result = await ArticleEnrichmentService(config(settings), client=client).extract_url(
            "https://example.com/story"
        )
    assert result.status == "skipped"
    assert result.reason == "unsafe_or_invalid_url"
    assert calls == ["example.com", "example.com"]


@pytest.mark.asyncio
async def test_timeout_preserves_clear_failure(settings):
    def handler(request):
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        raise httpx.ReadTimeout("timed out")

    async with mock_client(handler) as client:
        result = await ArticleEnrichmentService(config(settings), client=client).extract_url(
            "https://example.com/story"
        )
    assert result.reason == "timeout"


@pytest.mark.asyncio
@pytest.mark.parametrize("directive", ["noarchive", "nosnippet", "max-snippet: 0"])
async def test_page_directives_prevent_storage(settings, directive):
    def handler(request):
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        return httpx.Response(200, text=HTML, headers={
            "content-type": "text/html", "x-robots-tag": directive,
        })

    async with mock_client(handler) as client:
        result = await ArticleEnrichmentService(config(settings), client=client).extract_url(
            "https://example.com/story"
        )
    assert result.status == "skipped"
    assert result.text is None
    assert result.image_url is None


@pytest.mark.asyncio
async def test_failed_text_extraction_still_keeps_image_url(settings):
    page = '<html><head><meta property="og:image" content="/photo.jpg"></head><body>x</body></html>'

    def handler(request):
        return httpx.Response(404) if request.url.path == "/robots.txt" else httpx.Response(
            200, text=page, headers={"content-type": "text/html"}
        )

    async with mock_client(handler) as client:
        result = await ArticleEnrichmentService(config(settings), client=client).extract_url(
            "https://example.com/story"
        )
    assert result.status == "failed"
    assert result.reason == "insufficient_article_text"
    assert result.image_url == "https://example.com/photo.jpg"


@pytest.mark.asyncio
@pytest.mark.parametrize("page,reason", [
    (HTML.replace("</head>", '<script type="application/ld+json">'
                  '{"@type":"NewsArticle","isAccessibleForFree":false}</script></head>'),
     "publisher_paywall"),
    ('<html><head><title>Just a moment...</title></head><body>Wait</body></html>',
     "access_challenge"),
])
async def test_paywalls_and_challenges_are_not_extracted(settings, page, reason):
    def handler(request):
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        return httpx.Response(200, text=page, headers={"content-type": "text/html"})

    async with mock_client(handler) as client:
        result = await ArticleEnrichmentService(config(settings), client=client).extract_url(
            "https://example.com/story"
        )
    assert result.status == "skipped"
    assert result.reason == reason
    assert result.text is None


@pytest.mark.asyncio
async def test_large_responses_are_bounded(settings):
    def handler(request):
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        return httpx.Response(200, text=HTML, headers={"content-type": "text/html"})

    async with mock_client(handler) as client:
        service = ArticleEnrichmentService(
            config(settings, enrichment_max_response_bytes=1024), client=client
        )
        result = await service.extract_url("https://example.com/story")
    assert result.reason == "response_too_large"


@pytest.mark.asyncio
async def test_unsafe_image_is_ignored_in_favor_of_valid_fallback(settings):
    page = HTML.replace('/images/hero.jpg', 'javascript:alert(1)')

    def handler(request):
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        return httpx.Response(200, text=page, headers={"content-type": "text/html"})

    async with mock_client(handler) as client:
        result = await ArticleEnrichmentService(config(settings), client=client).extract_url(
            "https://example.com/story"
        )
    assert result.image_url == "https://cdn.example.com/other.jpg"


@pytest.mark.asyncio
async def test_rss_collection_enriches_once_preserving_original_and_dedup(
    settings, session, http_factory
):
    calls = []

    def handler(request):
        calls.append(request.url.path)
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        return httpx.Response(200, text=HTML, headers={"content-type": "text/html"})

    options = feed_settings(config(settings), [{"name": "Test", "url": "https://example.com/rss"}])
    rss = RssCollector(http_factory(lambda _: httpx.Response(200, text=RSS_FULL)), options)
    async with mock_client(handler) as client:
        enricher = ArticleEnrichmentService(options, client=client)
        service = CollectionService(options, session, collectors={"rss": rss}, enricher=enricher)
        request = CollectionRequest(keywords=["الذكاء الاصطناعي"], sources=["rss"])
        first = await service.collect(request)
        second = await service.collect(request)
    assert first.stored_count == 1
    assert second.duplicate_count == 1
    assert calls == ["/robots.txt", "/articles/ai"]
    rows, total = await ArticleRepository(session).list_articles()
    assert total == 1
    assert rows[0].scraping_status == "success"
    assert rows[0].content_source == "web_scraping"
    assert "محتوى المقال الكامل" in rows[0].content  # Original feed body is unchanged.
    assert "ملخص قصير" in rows[0].excerpt
    assert "الباحثون" in rows[0].extracted_text
    assert rows[0].extracted_text_complete is False
    assert second.fresh_articles[0].scraping_status == "success"


@pytest.mark.asyncio
async def test_unexpected_enricher_error_does_not_fail_rss_collection(
    settings, session, http_factory
):
    class BrokenEnricher:
        async def enrich_pending(self, repository):
            raise RuntimeError("extractor unavailable")

    options = feed_settings(config(settings), [{"name": "Test", "url": "https://example.com/rss"}])
    rss = RssCollector(http_factory(lambda _: httpx.Response(200, text=RSS_FULL)), options)
    summary = await CollectionService(
        options, session, collectors={"rss": rss}, enricher=BrokenEnricher()
    ).collect(CollectionRequest(keywords=["الذكاء الاصطناعي"], sources=["rss"]))
    assert summary.status == "completed"
    assert summary.stored_count == 1
    assert len(summary.fresh_articles) == 1
    assert "محتوى المقال الكامل" in summary.fresh_articles[0].content


@pytest.mark.asyncio
async def test_article_api_exposes_separate_enrichment_fields(settings, session_factory):
    from tests.test_api import api_client

    async with session_factory() as session:
        article = await ArticleRepository(session).add(make_article())
        await session.execute(update(Article).where(Article.id == article.id).values(
            extracted_text=PARAGRAPH, main_image_url="https://example.com/hero.jpg",
            content_source="web_scraping", scraping_status="success",
            last_scraping_attempt=utcnow(),
        ))
        await session.commit()
        article_id = article.id
    async with api_client(settings, session_factory) as client:
        response = await client.get(f"/api/v1/articles/{article_id}")
    data = response.json()
    assert response.status_code == 200
    assert data["content"] == "محتوى تجريبي كامل"
    assert data["extracted_text"] == PARAGRAPH
    assert data["main_image_url"] == "https://example.com/hero.jpg"
    assert data["extracted_text_complete"] is False
    assert data["last_scraping_attempt"].endswith("Z")


@pytest.mark.asyncio
async def test_failed_attempt_waits_retry_window_and_preserves_rss(session, settings):
    article = await ArticleRepository(session).add(make_article())
    calls = []

    def handler(request):
        calls.append(request.url.path)
        return httpx.Response(404)

    repo = ArticleRepository(session)
    async with mock_client(handler) as client:
        service = ArticleEnrichmentService(config(settings), client=client)
        assert (await service.enrich_article(repo, article.id)).status == "failed"
        assert await service.enrich_article(repo, article.id) is None
        await session.execute(update(Article).where(Article.id == article.id).values(
            last_scraping_attempt=utcnow() - timedelta(days=2)
        ))
        await session.commit()
        assert (await service.enrich_article(repo, article.id)).status == "failed"
    await session.refresh(article)
    assert article.content == "محتوى تجريبي كامل"
    assert article.content_source == "rss"
    assert article.scraping_error == "http_404"
    assert calls.count("/article") == 2


@pytest.mark.asyncio
async def test_sqlite_migration_preserves_legacy_rows_and_is_idempotent(tmp_path):
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'legacy.db'}")
    try:
        async with engine.begin() as connection:
            await connection.execute(text("""
                CREATE TABLE articles (
                  id INTEGER PRIMARY KEY, title TEXT NOT NULL, content TEXT, excerpt TEXT,
                  content_type TEXT, source_name TEXT, source_url TEXT, canonical_url TEXT UNIQUE,
                  published_at DATETIME, language TEXT, author TEXT, collected_at DATETIME,
                  search_keyword TEXT, source_type TEXT, content_hash TEXT UNIQUE,
                  created_at DATETIME
                )
            """))
            await connection.execute(text("""
                INSERT INTO articles VALUES (
                  42, 'عنوان', 'النص الأصلي', 'مقتطف', 'full', 'Feed', 'https://example.com/a',
                  'https://example.com/a', NULL, 'ar', NULL, '2026-01-01', NULL, 'rss',
                  'original-hash', '2026-01-01'
                )
            """))
        await init_db(engine)
        await init_db(engine)
        async with async_sessionmaker(engine, expire_on_commit=False)() as session:
            article = await session.get(Article, 42)
            assert article.content == "النص الأصلي"
            assert article.content_hash == "original-hash"
            assert article.scraping_status == "pending"
            assert article.extracted_text is None
            assert article.extracted_text_complete is False
    finally:
        await engine.dispose()
