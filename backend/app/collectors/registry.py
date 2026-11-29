"""Collector factory and source-status metadata."""

from __future__ import annotations

from app.collectors.base import BaseCollector
from app.collectors.gdelt_collector import GdeltCollector
from app.collectors.rss_collector import RssCollector
from app.collectors.website_collector import WebsiteCollector
from app.config import Settings
from app.schemas.article import SourceType
from app.schemas.collection import SourceInfo
from app.utils.http import HttpClient


def build_collectors(settings: Settings, http: HttpClient) -> dict[str, BaseCollector]:
    """Build all adapters so disabled sources can report a clear status."""

    return {
        "gdelt": GdeltCollector(http, settings),
        "rss": RssCollector(http, settings),
        "website": WebsiteCollector(http, settings),
    }


def get_source_infos(settings: Settings) -> list[SourceInfo]:
    feeds = settings.rss_feed_configs
    enabled_feeds = settings.enabled_rss_feeds
    websites = settings.website_source_configs
    enabled_websites = settings.enabled_website_sources

    return [
        SourceInfo(
            name="gdelt",
            source_type=SourceType.GDELT,
            enabled=settings.gdelt_enabled,
            configured=True,
            status="ready" if settings.gdelt_enabled else "disabled",
            description=(
                "GDELT 2.0 DOC API for Arabic news/event discovery. "
                "Returns metadata and article URLs only."
            ),
            limitations=[
                "No article body text; records are stored as metadata.",
                "GDELT enforces request rate limits and may return HTTP 429.",
                "Search is performed by GDELT using the supplied keywords.",
            ],
            details={
                "max_records": settings.gdelt_max_records,
                "timespan": settings.gdelt_timespan,
                "request_delay_seconds": settings.gdelt_request_delay_seconds,
            },
        ),
        SourceInfo(
            name="rss",
            source_type=SourceType.RSS,
            enabled=bool(enabled_feeds),
            configured=bool(feeds),
            status="ready" if enabled_feeds else ("disabled" if feeds else "misconfigured"),
            description="Configurable Arabic RSS/Atom news feeds.",
            limitations=[
                "Many feeds provide only a description/excerpt, not the full article.",
                "Feed item metadata varies by publisher.",
                "Keyword filtering is applied locally after parsing.",
            ],
            details={
                "feed_count": len(feeds),
                "enabled_feed_count": len(enabled_feeds),
                "feeds": [
                    {"name": feed.name, "url": feed.url, "enabled": feed.enabled}
                    for feed in feeds
                ],
            },
        ),
        SourceInfo(
            name="website",
            source_type=SourceType.WEBSITE,
            enabled=bool(enabled_websites),
            configured=bool(websites),
            status="ready" if enabled_websites else ("disabled" if websites else "misconfigured"),
            description=(
                "Configurable HTML extraction for explicitly permitted news websites. "
                "Discovery via sitemap, search template or static article URLs."
            ),
            limitations=[
                "No website source is enabled by default; operators must confirm permission.",
                "robots.txt is checked before fetching sitemap/search/article pages.",
                "Extraction prefers JSON-LD/OpenGraph and may fall back to CSS selectors.",
                "Sites without structured metadata or stable selectors may yield metadata only.",
            ],
            details={
                "source_count": len(websites),
                "enabled_source_count": len(enabled_websites),
                "sources": [
                    {
                        "name": source.name,
                        "base_url": source.base_url,
                        "enabled": source.enabled,
                    }
                    for source in websites
                ],
            },
        ),
    ]
