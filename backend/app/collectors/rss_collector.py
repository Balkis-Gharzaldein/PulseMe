"""Configurable RSS/Atom feed collector."""

from __future__ import annotations

import logging
from typing import Any
from urllib.parse import urljoin

import feedparser

from app.collectors.base import (
    BaseCollector,
    CollectorError,
    CollectorNotConfiguredError,
    CollectorRequest,
    CollectorResult,
)
from app.config import Settings
from app.schemas.article import ContentType, RawArticle, SourceType
from app.utils.dates import is_within_range, parse_datetime
from app.utils.http import HttpClient
from app.utils.image_metadata import rss_image
from app.utils.language import detect_language, normalize_language
from app.utils.text import first_matching_keyword

logger = logging.getLogger("pulseme.collectors.rss")


class RssCollector(BaseCollector):
    source_type = SourceType.RSS

    def __init__(self, http: HttpClient, settings: Settings):
        super().__init__(http)
        self.settings = settings

    @property
    def name(self) -> str:
        return "rss"

    async def collect(self, request: CollectorRequest) -> CollectorResult:
        feeds = self.settings.enabled_rss_feeds
        if not feeds:
            raise CollectorNotConfiguredError(self.name, "No enabled RSS feeds are configured")

        result = CollectorResult()
        successful_feeds = 0
        seen_urls: set[str] = set()

        for feed_config in feeds:
            if request.max_results is not None and len(result.articles) >= request.max_results:
                break
            per_feed_limit = self.settings.rss_max_items_per_feed
            if request.max_results is not None:
                per_feed_limit = min(per_feed_limit, request.max_results - len(result.articles))
            try:
                articles, feed_errors = await self._collect_feed(
                    feed_config.name,
                    feed_config.url,
                    request,
                    per_feed_limit,
                    seen_urls,
                )
            except Exception as exc:
                message = f"{feed_config.name} ({feed_config.url}): {exc}"
                logger.error(
                    "rss_feed_failed",
                    extra={"feed": feed_config.name, "url": feed_config.url},
                )
                result.errors.append(message)
                continue
            successful_feeds += 1
            result.errors.extend(feed_errors)
            result.articles.extend(articles)

        if successful_feeds == 0:
            raise CollectorError(
                self.name,
                "All configured RSS feeds failed",
                errors=result.errors or ["All configured RSS feeds failed"],
            )

        if request.max_results is not None:
            result.articles = result.articles[: request.max_results]

        logger.info(
            "rss_collected",
            extra={
                "retrieved": len(result.articles),
                "feeds": len(feeds),
                "successful_feeds": successful_feeds,
                "errors": len(result.errors),
            },
        )
        return result

    async def _collect_feed(
        self,
        feed_name: str,
        feed_url: str,
        request: CollectorRequest,
        limit: int,
        seen_urls: set[str],
    ) -> tuple[list[RawArticle], list[str]]:
        content = await self.http.get_bytes(feed_url)
        parsed = feedparser.parse(content)
        errors: list[str] = []

        entries = list(parsed.entries)
        if getattr(parsed, "bozo", False) and not entries:
            exception = getattr(parsed, "bozo_exception", "invalid feed")
            raise ValueError(f"invalid RSS/Atom feed: {exception}")

        feed_title = (parsed.feed.get("title") or "").strip() or feed_name
        feed_language = normalize_language(parsed.feed.get("language"))
        articles: list[RawArticle] = []

        for entry in entries:
            if len(articles) >= limit:
                break
            article = self._parse_entry(
                entry,
                feed_name=feed_name,
                feed_title=feed_title,
                feed_url=feed_url,
                feed_language=feed_language,
                request=request,
            )
            if article is None:
                continue
            if article.source_url in seen_urls:
                continue
            seen_urls.add(article.source_url)
            articles.append(article)

        if not entries:
            logger.warning("rss_feed_empty", extra={"feed": feed_name, "url": feed_url})

        return articles, errors

    def _parse_entry(
        self,
        entry: Any,
        *,
        feed_name: str,
        feed_title: str,
        feed_url: str,
        feed_language: str | None,
        request: CollectorRequest,
    ) -> RawArticle | None:
        link = entry.get("link") or entry.get("id")
        if not link:
            return None
        url = urljoin(feed_url, str(link).strip())

        content = _entry_content(entry)
        excerpt = _entry_summary(entry)
        title = self.fallback_title(entry.get("title"), excerpt, url)

        matched = first_matching_keyword(
            f"{title}\n{excerpt or ''}\n{content or ''}", request.keywords
        )
        if request.keywords and matched is None:
            return None

        published_at = parse_datetime(
            entry.get("published_parsed")
            or entry.get("updated_parsed")
            or entry.get("published")
            or entry.get("updated")
        )
        if not is_within_range(published_at, request.start_date, request.end_date):
            return None

        language = normalize_language(entry.get("language")) or feed_language
        if not language or language == "unknown":
            language = detect_language(title, excerpt, content)

        if content:
            content_type = ContentType.FULL
        elif excerpt:
            content_type = ContentType.EXCERPT
        else:
            content_type = ContentType.METADATA

        image, image_source = rss_image(entry, url)
        return RawArticle(
            title=title,
            source_name=feed_name or feed_title,
            source_url=url,
            content=content,
            excerpt=excerpt,
            published_at=published_at,
            language=language,
            author=_entry_author(entry),
            search_keyword=matched,
            source_type=self.source_type,
            content_type=content_type,
            main_image_url=image, image_source=image_source,
        )


def _entry_content(entry: Any) -> str | None:
    content_list = entry.get("content")
    if content_list:
        for item in content_list:
            value = item.get("value") if isinstance(item, dict) else None
            if value:
                return str(value)
    return None


def _entry_summary(entry: Any) -> str | None:
    for key in ("summary", "description"):
        value = entry.get(key)
        if value:
            return str(value)
    return None


def _entry_author(entry: Any) -> str | None:
    for key in ("author", "dc_creator", "creator"):
        value = entry.get(key)
        if value:
            return str(value)
    return None
