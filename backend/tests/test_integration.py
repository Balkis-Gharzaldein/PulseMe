from __future__ import annotations

import httpx
import pytest
from sqlalchemy import select

from app.collectors.gdelt_collector import GdeltCollector
from app.collectors.rss_collector import RssCollector
from app.database.models import Article
from app.schemas.article import SourceType
from app.schemas.collection import CollectionRequest, CollectionRunStatus
from app.services.collection_service import CollectionService
from tests.conftest import feed_settings

RSS_XML = """<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0">
  <channel>
    <title>Test Feed</title>
    <language>ar</language>
    <item>
      <title>الذكاء الاصطناعي يغير التعليم</title>
      <link>https://example.com/rss-article</link>
      <description>&lt;p&gt;ملخص عربي عن الذكاء الاصطناعي.&lt;/p&gt;</description>
      <pubDate>Fri, 20 Nov 2026 10:00:00 GMT</pubDate>
      <author>سارة</author>
    </item>
  </channel>
</rss>
"""

GDELT_JSON = {
    "articles": [
        {
            "url": "https://example.org/gdelt-article",
            "title": "تطورات الذكاء الاصطناعي",
            "seendate": "20261120T100000Z",
            "domain": "example.org",
            "language": "Arabic",
        }
    ]
}


@pytest.mark.asyncio
async def test_full_collection_pipeline_with_real_collectors(
    session, settings, http_factory
) -> None:
    config = feed_settings(
        settings, [{"name": "Test Feed", "url": "https://example.com/rss"}]
    ).model_copy(
        update={
            "gdelt_enabled": True,
            "website_sources": "[]",
            "http_max_retries": 0,
            "gdelt_request_delay_seconds": 0,
        }
    )

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "api.gdeltproject.org":
            return httpx.Response(200, json=GDELT_JSON)
        if str(request.url) == "https://example.com/rss":
            return httpx.Response(
                200, text=RSS_XML, headers={"content-type": "application/rss+xml"}
            )
        return httpx.Response(404)

    http = http_factory(handler, config)
    service = CollectionService(
        config,
        session,
        collectors={
            "gdelt": GdeltCollector(http, config),
            "rss": RssCollector(http, config),
        },
    )
    summary = await service.collect(
        CollectionRequest(
            keywords=["الذكاء الاصطناعي"],
            sources=[SourceType.GDELT, SourceType.RSS],
        )
    )

    assert summary.status == CollectionRunStatus.COMPLETED
    assert summary.retrieved_count == 2
    assert summary.stored_count == 2
    assert summary.duplicate_count == 0

    articles = list((await session.execute(select(Article))).scalars().all())
    assert len(articles) == 2
    by_source = {article.source_type: article for article in articles}
    assert by_source["gdelt"].content is None
    assert by_source["gdelt"].content_type == "metadata"
    assert by_source["rss"].content_type == "excerpt"
    assert by_source["rss"].content is None
    assert by_source["rss"].excerpt == "ملخص عربي عن الذكاء الاصطناعي."
    assert by_source["rss"].language == "ar"
    assert by_source["rss"].author == "سارة"
