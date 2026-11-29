from __future__ import annotations

from datetime import UTC, datetime

import httpx
import pytest

from app.collectors.base import CollectorError, CollectorNotConfiguredError, CollectorRequest
from app.collectors.rss_collector import RssCollector
from app.schemas.article import ContentType
from app.services.cleaning_service import CleaningService
from tests.conftest import feed_settings

RSS_FULL = """<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0" xmlns:content="http://purl.org/rss/1.0/modules/content/">
  <channel>
    <title>Test Arabic Feed</title>
    <language>ar</language>
    <item>
      <title>الذكاء الاصطناعي يغير التعليم</title>
      <link>https://example.com/articles/ai?utm_source=rss&amp;at_medium=RSS</link>
      <description><![CDATA[<p>ملخص قصير عن الذكاء الاصطناعي.</p>]]></description>
      <content:encoded><![CDATA[
        <p>هذا هو محتوى المقال الكامل عن الذكاء الاصطناعي.</p>
      ]]></content:encoded>
      <pubDate>Fri, 20 Nov 2026 10:46:23 GMT</pubDate>
      <author>أحمد علي</author>
    </item>
    <item>
      <title>أخبار رياضية</title>
      <link>https://example.com/articles/sport</link>
      <description><![CDATA[مباراة كرة القدم]]></description>
      <pubDate>Fri, 20 Nov 2026 09:00:00 GMT</pubDate>
    </item>
  </channel>
</rss>
"""

RSS_EXCERPT = """<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0">
  <channel>
    <title>Excerpt Feed</title>
    <language>ar</language>
    <item>
      <link>https://example.com/articles/excerpt</link>
      <description><![CDATA[<p>ملخص فقط عن التكنولوجيا.</p>]]></description>
      <pubDate>Fri, 20 Nov 2026 10:46:23 GMT</pubDate>
    </item>
  </channel>
</rss>
"""


@pytest.mark.asyncio
async def test_rss_does_not_use_gdelt_connect_timeout(
    settings, http_factory, monkeypatch
) -> None:
    captured: dict[str, object] = {}

    async def fake_get_bytes(url: str, **kwargs):
        captured.update(kwargs)
        return RSS_FULL.encode()

    http = http_factory(lambda request: httpx.Response(200, text=RSS_FULL))
    monkeypatch.setattr(http, "get_bytes", fake_get_bytes)
    config = feed_settings(
        settings, [{"name": "Test Feed", "url": "https://example.com/rss"}]
    )
    collector = RssCollector(http, config)
    await collector.collect(CollectorRequest(keywords=["الذكاء الاصطناعي"]))

    assert captured == {}
    assert http._timeout.connect == settings.http_connect_timeout_seconds


@pytest.mark.asyncio
async def test_rss_collector_parses_full_content_and_filters_keywords(
    settings, http_factory
) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text=RSS_FULL, headers={"content-type": "application/rss+xml"})

    http = http_factory(handler)
    collector = RssCollector(
        http,
        feed_settings(
            settings,
            [{"name": "Test Arabic Feed", "url": "https://example.com/rss"}],
        ),
    )
    result = await collector.collect(CollectorRequest(keywords=["الذكاء الاصطناعي"]))

    assert len(result.articles) == 1
    article = result.articles[0]
    assert article.title == "الذكاء الاصطناعي يغير التعليم"
    assert article.content is not None
    assert "محتوى المقال الكامل" in article.content
    assert article.excerpt is not None
    assert "ملخص قصير" in article.excerpt
    assert article.content_type == ContentType.FULL
    assert article.source_name == "Test Arabic Feed"
    assert article.source_url.startswith("https://example.com/articles/ai")
    assert article.published_at == datetime(2026, 11, 20, 10, 46, 23, tzinfo=UTC)
    assert article.language == "ar"
    assert article.author == "أحمد علي"
    assert article.search_keyword == "الذكاء الاصطناعي"


@pytest.mark.asyncio
async def test_rss_summary_only_is_excerpt(settings, http_factory) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text=RSS_EXCERPT)

    collector = RssCollector(
        http_factory(handler),
        feed_settings(settings, [{"name": "Excerpt Feed", "url": "https://example.com/rss"}]),
    )
    result = await collector.collect(CollectorRequest(keywords=["التكنولوجيا"]))

    assert len(result.articles) == 1
    article = CleaningService().clean(result.articles[0])
    assert article.content is None
    assert article.excerpt == "ملخص فقط عن التكنولوجيا."
    assert article.content_type == ContentType.EXCERPT
    assert article.title.startswith("ملخص فقط")


@pytest.mark.asyncio
async def test_rss_missing_title_date_and_author_is_safe(settings, http_factory) -> None:
    xml = """<?xml version="1.0" encoding="UTF-8"?>
    <rss version="2.0"><channel><title>Feed</title>
      <item><link>https://example.com/no-metadata</link>
      <description><![CDATA[الذكاء الاصطناعي بلا عنوان أو تاريخ]]></description></item>
    </channel></rss>"""

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text=xml)

    collector = RssCollector(
        http_factory(handler),
        feed_settings(settings, [{"name": "Feed", "url": "https://example.com/rss"}]),
    )
    result = await collector.collect(CollectorRequest(keywords=["الذكاء الاصطناعي"]))
    article = result.articles[0]
    assert article.title == "الذكاء الاصطناعي بلا عنوان أو تاريخ"
    assert article.published_at is None
    assert article.author is None
    assert article.language == "ar"


@pytest.mark.asyncio
async def test_rss_alef_normalisation_matches_keyword(settings, http_factory) -> None:
    xml = """<?xml version="1.0" encoding="UTF-8"?>
    <rss version="2.0"><channel><title>Feed</title>
      <item><title>الذكاء الإصطناعي</title><link>https://example.com/a</link>
      <description>خبر</description></item>
    </channel></rss>"""

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text=xml)

    collector = RssCollector(
        http_factory(handler),
        feed_settings(settings, [{"name": "Feed", "url": "https://example.com/rss"}]),
    )
    result = await collector.collect(CollectorRequest(keywords=["الذكاء الاصطناعي"]))
    assert len(result.articles) == 1


@pytest.mark.asyncio
async def test_rss_invalid_feed_raises_collector_error(settings, http_factory) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text="this is not a feed")

    collector = RssCollector(
        http_factory(handler),
        feed_settings(settings, [{"name": "Bad", "url": "https://example.com/bad"}]),
    )
    with pytest.raises(CollectorError):
        await collector.collect(CollectorRequest(keywords=["test"]))


@pytest.mark.asyncio
async def test_rss_failure_in_one_feed_does_not_stop_others(settings, http_factory) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if "bad" in str(request.url):
            return httpx.Response(500, text="server error")
        return httpx.Response(200, text=RSS_EXCERPT)

    collector = RssCollector(
        http_factory(handler),
        feed_settings(
            settings,
            [
                {"name": "Bad", "url": "https://example.com/bad"},
                {"name": "Good", "url": "https://example.com/good"},
            ],
        ),
    )
    result = await collector.collect(CollectorRequest(keywords=["التكنولوجيا"]))
    assert len(result.articles) == 1
    assert result.errors
    assert "Bad" in result.errors[0]


@pytest.mark.asyncio
async def test_rss_date_range_filters_items(settings, http_factory) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text=RSS_EXCERPT)

    collector = RssCollector(
        http_factory(handler),
        feed_settings(settings, [{"name": "Feed", "url": "https://example.com/rss"}]),
    )
    result = await collector.collect(
        CollectorRequest(
            keywords=["التكنولوجيا"],
            start_date=datetime(2027, 1, 1, tzinfo=UTC),
        )
    )
    assert result.articles == []


@pytest.mark.asyncio
async def test_rss_no_enabled_feeds_raises_not_configured(settings, http_factory) -> None:
    collector = RssCollector(
        http_factory(lambda request: httpx.Response(200, text=RSS_EXCERPT)),
        feed_settings(settings, []),
    )
    with pytest.raises(CollectorNotConfiguredError):
        await collector.collect(CollectorRequest(keywords=["test"]))
