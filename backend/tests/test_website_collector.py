from __future__ import annotations

from datetime import UTC, datetime

import httpx
import pytest

from app.collectors.base import CollectorNotConfiguredError, CollectorRequest
from app.collectors.website_collector import WebsiteCollector
from app.schemas.article import ContentType
from tests.conftest import website_settings

ROBOTS_ALLOW = "User-agent: *\nDisallow:\n"
SITEMAP = """<?xml version="1.0" encoding="UTF-8"?>
<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"
        xmlns:news="http://www.google.com/schemas/sitemap-news/0.9">
  <url>
    <loc>https://news.example.com/articles/ai</loc>
    <news:news>
      <news:publication>
        <news:name>News Example</news:name>
        <news:language>ar</news:language>
      </news:publication>
      <news:title>الذكاء الاصطناعي في التعليم</news:title>
      <news:publication_date>2026-11-20T10:00:00Z</news:publication_date>
    </news:news>
  </url>
  <url>
    <loc>https://news.example.com/articles/sport</loc>
    <news:news>
      <news:publication>
        <news:name>News Example</news:name>
        <news:language>ar</news:language>
      </news:publication>
      <news:title>أخبار الرياضة</news:title>
      <news:publication_date>2026-11-20T09:00:00Z</news:publication_date>
    </news:news>
  </url>
</urlset>
"""
ARTICLE = """<!doctype html>
<html lang="ar">
<head>
  <meta property="og:title" content="الذكاء الاصطناعي في التعليم">
  <script type="application/ld+json">
  {
    "@context": "https://schema.org",
    "@type": "NewsArticle",
    "headline": "الذكاء الاصطناعي في التعليم",
    "description": "ملخص عن الذكاء الاصطناعي.",
    "datePublished": "2026-11-20T10:00:00Z",
    "inLanguage": "ar",
    "author": {"@type": "Person", "name": "سارة محمد"}
  }
  </script>
</head>
<body>
  <nav>قائمة</nav>
  <div class="article-body"><p>هذا هو النص الكامل للمقال عن الذكاء الاصطناعي.</p></div>
</body>
</html>
"""


def _website_config(**overrides):
    config = {
        "name": "News Example",
        "base_url": "https://news.example.com",
        "sitemap_url": "https://news.example.com/sitemap.xml",
        "content_selector": ".article-body",
    }
    config.update(overrides)
    return config


@pytest.mark.asyncio
async def test_website_sitemap_jsonld_and_content_selector(settings, http_factory) -> None:
    requested: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requested.append(str(request.url))
        if request.url.path == "/robots.txt":
            return httpx.Response(200, text=ROBOTS_ALLOW)
        if request.url.path == "/sitemap.xml":
            return httpx.Response(200, text=SITEMAP, headers={"content-type": "application/xml"})
        if request.url.path == "/articles/ai":
            return httpx.Response(200, text=ARTICLE)
        return httpx.Response(404)

    collector = WebsiteCollector(
        http_factory(handler),
        website_settings(settings, [_website_config()]),
    )
    result = await collector.collect(CollectorRequest(keywords=["الذكاء الاصطناعي"]))

    assert len(result.articles) == 1
    article = result.articles[0]
    assert article.title == "الذكاء الاصطناعي في التعليم"
    assert article.content == "هذا هو النص الكامل للمقال عن الذكاء الاصطناعي."
    assert article.excerpt == "ملخص عن الذكاء الاصطناعي."
    assert article.content_type == ContentType.FULL
    assert article.source_name == "News Example"
    assert article.published_at == datetime(2026, 11, 20, 10, 0, tzinfo=UTC)
    assert article.author == "سارة محمد"
    assert article.language == "ar"
    assert article.search_keyword == "الذكاء الاصطناعي"
    assert not any("sport" in url for url in requested)


@pytest.mark.asyncio
async def test_website_respects_robots_disallow(settings, http_factory) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(200, text="User-agent: *\nDisallow: /articles/\n")
        return httpx.Response(200, text=ARTICLE)

    collector = WebsiteCollector(
        http_factory(handler),
        website_settings(settings, [_website_config(sitemap_url=None, article_urls=["https://news.example.com/articles/ai"])]),
    )
    result = await collector.collect(CollectorRequest(keywords=["الذكاء الاصطناعي"]))
    assert result.articles == []
    assert any("robots.txt disallows" in error for error in result.errors)


@pytest.mark.asyncio
async def test_website_open_graph_fallback_without_jsonld(settings, http_factory) -> None:
    html = """<html lang="ar"><head>
      <meta property="og:title" content="الذكاء الاصطناعي">
      <meta property="og:description" content="وصف">
      <meta property="article:published_time" content="2026-11-20T10:00:00Z">
    </head><body><article><p>محتوى كامل عن الذكاء الاصطناعي.</p></article></body></html>"""

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(200, text=ROBOTS_ALLOW)
        return httpx.Response(200, text=html)

    collector = WebsiteCollector(
        http_factory(handler),
        website_settings(
            settings,
            [_website_config(sitemap_url=None, content_selector=None, article_urls=["https://news.example.com/articles/ai"])],
        ),
    )
    result = await collector.collect(CollectorRequest(keywords=["الذكاء الاصطناعي"]))
    assert len(result.articles) == 1
    article = result.articles[0]
    assert article.content_type == ContentType.FULL
    assert "محتوى كامل" in (article.content or "")


@pytest.mark.asyncio
async def test_website_search_template_discovery(settings, http_factory) -> None:
    search_html = """<html><body>
      <a class="result" href="/articles/ai">الذكاء الاصطناعي</a>
    </body></html>"""

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(200, text=ROBOTS_ALLOW)
        if request.url.path == "/search":
            return httpx.Response(200, text=search_html)
        if request.url.path == "/articles/ai":
            return httpx.Response(200, text=ARTICLE)
        return httpx.Response(404)

    collector = WebsiteCollector(
        http_factory(handler),
        website_settings(
            settings,
            [
                _website_config(
                    sitemap_url=None,
                    search_url_template="https://news.example.com/search?q={keyword}",
                    article_link_selector="a.result",
                )
            ],
        ),
    )
    result = await collector.collect(CollectorRequest(keywords=["الذكاء الاصطناعي"]))
    assert len(result.articles) == 1
    assert result.articles[0].title == "الذكاء الاصطناعي في التعليم"


@pytest.mark.asyncio
async def test_website_keyword_filter_rejects_unrelated_article(settings, http_factory) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(200, text=ROBOTS_ALLOW)
        return httpx.Response(200, text=ARTICLE)

    collector = WebsiteCollector(
        http_factory(handler),
        website_settings(
            settings,
            [_website_config(sitemap_url=None, article_urls=["https://news.example.com/articles/ai"])],
        ),
    )
    result = await collector.collect(CollectorRequest(keywords=["كرة القدم"]))
    assert result.articles == []


@pytest.mark.asyncio
async def test_website_no_sources_raises_not_configured(settings, http_factory) -> None:
    collector = WebsiteCollector(
        http_factory(lambda request: httpx.Response(200, text="")),
        settings,
    )
    with pytest.raises(CollectorNotConfiguredError):
        await collector.collect(CollectorRequest(keywords=["test"]))
