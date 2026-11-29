"""Configurable collector for permitted news websites.

Discovery can use a news sitemap, a site search URL template, or a static list
of article URLs.  Extraction prefers structured JSON-LD/OpenGraph metadata and
only falls back to site-specific CSS selectors supplied in configuration.
robots.txt is checked before fetching pages.
"""

from __future__ import annotations

import json
import logging
import xml.etree.ElementTree as ET
from datetime import datetime
from typing import Any
from urllib.parse import quote_plus, urljoin, urlparse

from bs4 import BeautifulSoup

from app.collectors.base import (
    BaseCollector,
    CollectorError,
    CollectorNotConfiguredError,
    CollectorRequest,
    CollectorResult,
)
from app.config import Settings, WebsiteSourceConfig
from app.schemas.article import ContentType, RawArticle, SourceType
from app.services.cleaning_service import strip_html
from app.utils.dates import is_within_range, parse_datetime
from app.utils.http import HttpClient, RobotsChecker
from app.utils.language import detect_language, normalize_language
from app.utils.text import first_matching_keyword

logger = logging.getLogger("pulseme.collectors.website")

_ARTICLE_TYPES = {
    "newsarticle",
    "reportagenewsarticle",
    "article",
    "blogposting",
    "analysisnewsarticle",
}


class WebsiteCollector(BaseCollector):
    source_type = SourceType.WEBSITE

    def __init__(self, http: HttpClient, settings: Settings):
        super().__init__(http)
        self.settings = settings
        self._robots = (
            RobotsChecker(
                http,
                settings.http_user_agent,
                fail_open=settings.website_robots_fail_open,
            )
            if settings.website_respect_robots
            else None
        )

    @property
    def name(self) -> str:
        return "website"

    async def collect(self, request: CollectorRequest) -> CollectorResult:
        sources = self.settings.enabled_website_sources
        if not sources:
            raise CollectorNotConfiguredError(
                self.name, "No enabled website sources are configured"
            )

        result = CollectorResult()
        successful_sources = 0
        for source in sources:
            try:
                articles, errors = await self._collect_source(source, request)
            except Exception as exc:
                message = f"{source.name} ({source.base_url}): {exc}"
                logger.error(
                    "website_source_failed",
                    extra={"source": source.name, "base_url": source.base_url},
                )
                result.errors.append(message)
                continue
            successful_sources += 1
            result.articles.extend(articles)
            result.errors.extend(errors)

        if successful_sources == 0:
            raise CollectorError(
                self.name,
                "All configured website sources failed",
                errors=result.errors or ["All configured website sources failed"],
            )

        if request.max_results is not None:
            result.articles = result.articles[: request.max_results]

        logger.info(
            "website_collected",
            extra={
                "retrieved": len(result.articles),
                "sources": len(sources),
                "successful_sources": successful_sources,
                "errors": len(result.errors),
            },
        )
        return result

    async def _collect_source(
        self, source: WebsiteSourceConfig, request: CollectorRequest
    ) -> tuple[list[RawArticle], list[str]]:
        max_articles = min(
            source.max_articles or self.settings.website_max_articles,
            request.max_results or self.settings.website_max_articles,
        )
        errors: list[str] = []
        url_keyword: dict[str, str] = {}

        for keyword in request.keywords:
            discovered, discovery_errors = await self._discover_urls(source, keyword, max_articles)
            errors.extend(discovery_errors)
            for url in discovered:
                url_keyword.setdefault(url, keyword)

        articles: list[RawArticle] = []
        seen_urls: set[str] = set()
        for url in url_keyword:
            if len(articles) >= max_articles:
                break
            if url in seen_urls:
                continue
            seen_urls.add(url)

            if self._robots is not None and not await self._robots.can_fetch(url):
                errors.append(f"robots.txt disallows {url}")
                continue
            try:
                html = await self.http.get_text(url)
            except Exception as exc:
                errors.append(f"fetch failed for {url}: {exc}")
                continue

            article = self._extract_article(html, url, source)
            if article is None:
                errors.append(f"could not extract article metadata from {url}")
                continue
            matched = first_matching_keyword(
                f"{article.title}\n{article.excerpt or ''}\n{article.content or ''}",
                request.keywords,
            )
            if matched is None:
                continue
            if not is_within_range(article.published_at, request.start_date, request.end_date):
                continue
            article = article.model_copy(
                update={"search_keyword": matched or url_keyword[url]}
            )
            articles.append(article)

        return articles, errors

    async def _discover_urls(
        self, source: WebsiteSourceConfig, keyword: str, limit: int
    ) -> tuple[list[str], list[str]]:
        errors: list[str] = []
        if source.sitemap_url:
            if self._robots is not None and not await self._robots.can_fetch(source.sitemap_url):
                return [], [f"robots.txt disallows sitemap {source.sitemap_url}"]
            try:
                return await self._discover_from_sitemap(source, keyword, limit), errors
            except Exception as exc:
                return [], [f"sitemap discovery failed for {source.sitemap_url}: {exc}"]

        if source.search_url_template:
            search_url = source.search_url_template.format(keyword=quote_plus(keyword))
            if self._robots is not None and not await self._robots.can_fetch(search_url):
                return [], [f"robots.txt disallows search URL {search_url}"]
            try:
                html = await self.http.get_text(search_url)
            except Exception as exc:
                return [], [f"search page fetch failed for {search_url}: {exc}"]
            urls = self._extract_links(html, search_url, source)
            return urls[: limit * 3], errors

        if source.article_urls:
            urls = [url for url in source.article_urls if _is_same_site(url, source.base_url)]
            return urls[: limit * 3], errors

        return [], ["website source has no discovery configuration"]

    async def _discover_from_sitemap(
        self, source: WebsiteSourceConfig, keyword: str, limit: int
    ) -> list[str]:
        assert source.sitemap_url is not None
        content = await self.http.get_bytes(source.sitemap_url)
        root = ET.fromstring(content)
        urls = self._parse_sitemap(root, source.sitemap_url)

        if _local_name(root.tag) == "sitemapindex":
            child_sitemaps = urls[:5]
            urls = []
            for child in child_sitemaps:
                try:
                    child_content = await self.http.get_bytes(child)
                    child_root = ET.fromstring(child_content)
                    urls.extend(self._parse_sitemap(child_root, child))
                except Exception as exc:
                    logger.warning(
                        "sitemap_child_failed",
                        extra={"sitemap": child, "error": str(exc)},
                    )

        from app.utils.text import normalize_for_matching

        needle = normalize_for_matching(keyword)
        matched = []
        unmatched = []
        for url, title in urls:
            haystack = normalize_for_matching(f"{title or ''} {url}")
            if needle and needle in haystack:
                matched.append(url)
            else:
                unmatched.append(url)
        selected = matched or unmatched
        return _dedupe(selected)[: max(limit * 3, 10)]

    @staticmethod
    def _parse_sitemap(root: ET.Element, base_url: str) -> list[tuple[str, str]]:
        results: list[tuple[str, str]] = []
        if _local_name(root.tag) == "sitemapindex":
            for node in root:
                if _local_name(node.tag) != "sitemap":
                    continue
                loc = _child_text(node, "loc")
                if loc:
                    results.append((urljoin(base_url, loc), ""))
            return results

        for node in root:
            if _local_name(node.tag) != "url":
                continue
            loc = _child_text(node, "loc")
            if not loc:
                continue
            title = _child_text(node, "title") or _descendant_text(node, "title") or ""
            results.append((urljoin(base_url, loc), title))
        return results

    @staticmethod
    def _extract_links(html: str, base_url: str, source: WebsiteSourceConfig) -> list[str]:
        soup = BeautifulSoup(html, "html.parser")
        selector = source.article_link_selector or "a[href]"
        try:
            nodes = soup.select(selector)
        except Exception:
            nodes = soup.select("a[href]")
        urls: list[str] = []
        for node in nodes:
            href = node.get("href")
            if not href:
                continue
            absolute = urljoin(base_url, href)
            if _is_same_site(absolute, source.base_url):
                urls.append(absolute.split("#", 1)[0])
        return _dedupe(urls)

    def _extract_article(
        self, html: str, url: str, source: WebsiteSourceConfig
    ) -> RawArticle | None:
        soup = BeautifulSoup(html, "html.parser")
        json_ld = _find_article_json_ld(soup)

        title = (
            _as_text(json_ld.get("headline"))
            or _as_text(json_ld.get("name"))
            or _first_text(soup, source.title_selector)
            or _meta_content(soup, "og:title", "twitter:title")
            or _first_text(soup, "h1")
            or _first_text(soup, "title")
        )
        excerpt = (
            _as_text(json_ld.get("description"))
            or _meta_content(soup, "og:description", "description", "twitter:description")
        )
        content = (
            _as_text(json_ld.get("articleBody"))
            or _selected_html_text(soup, source.content_selector)
            or _selected_html_text(soup, "article")
            or _selected_html_text(soup, "main")
        )
        if content:
            content = strip_html(content) or None
        if excerpt:
            excerpt = strip_html(excerpt) or None

        published_at = parse_datetime(
            json_ld.get("datePublished")
            or json_ld.get("dateModified")
            or _first_text(soup, source.date_selector)
            or _meta_content(
                soup,
                "article:published_time",
                "datePublished",
                "pubdate",
                "date",
            )
            or _time_datetime(soup)
        )
        author = (
            _author_text(json_ld.get("author"))
            or _first_text(soup, source.author_selector)
            or _meta_content(soup, "author", "article:author")
        )
        language = normalize_language(
            _as_text(json_ld.get("inLanguage"))
            or _meta_content(soup, "content-language", "og:locale")
            or (soup.html.get("lang") if soup.html else None)
        )
        if not language or language == "unknown":
            language = detect_language(title, excerpt, content)

        if not title:
            return None
        title = self.fallback_title(title, excerpt, url)

        if content:
            content_type = ContentType.FULL
        elif excerpt:
            content_type = ContentType.EXCERPT
        else:
            content_type = ContentType.METADATA

        return RawArticle(
            title=title,
            source_name=source.name,
            source_url=url,
            content=content,
            excerpt=excerpt,
            published_at=published_at,
            language=language,
            author=author,
            search_keyword=None,
            source_type=self.source_type,
            content_type=content_type,
        )


def _local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1].lower()


def _child_text(node: ET.Element, name: str) -> str | None:
    for child in node:
        if _local_name(child.tag) == name.lower() and child.text:
            return child.text.strip()
    return None


def _descendant_text(node: ET.Element, name: str) -> str | None:
    for child in node.iter():
        if child is node:
            continue
        if _local_name(child.tag) == name.lower() and child.text:
            return child.text.strip()
    return None


def _dedupe(values: list[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for value in values:
        if value not in seen:
            seen.add(value)
            result.append(value)
    return result


def _is_same_site(url: str, base_url: str) -> bool:
    parsed = urlparse(url)
    base = urlparse(base_url)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        return False
    host = parsed.hostname.lower()
    base_host = (base.hostname or "").lower()
    return host == base_host or host.endswith(f".{base_host}")


def _flatten_json_ld(value: Any) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    if isinstance(value, list):
        for item in value:
            items.extend(_flatten_json_ld(item))
    elif isinstance(value, dict):
        graph = value.get("@graph")
        if isinstance(graph, list):
            items.extend(_flatten_json_ld(graph))
        items.append(value)
    return items


def _find_article_json_ld(soup: BeautifulSoup) -> dict[str, Any]:
    candidates: list[dict[str, Any]] = []
    for script in soup.find_all("script"):
        script_type = (script.get("type") or "").lower()
        if "ld+json" not in script_type:
            continue
        raw = script.string or script.get_text()
        if not raw:
            continue
        try:
            data = json.loads(raw)
        except (json.JSONDecodeError, TypeError):
            continue
        candidates.extend(_flatten_json_ld(data))

    for candidate in candidates:
        types = candidate.get("@type")
        if isinstance(types, str):
            types = [types]
        if not isinstance(types, list):
            continue
        if any(str(item).lower() in _ARTICLE_TYPES for item in types):
            return candidate
    return {}


def _as_text(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, str):
        return value.strip() or None
    if isinstance(value, dict):
        for key in ("name", "headline", "@value", "url"):
            text = _as_text(value.get(key))
            if text:
                return text
    if isinstance(value, list):
        parts = [_as_text(item) for item in value]
        joined = ", ".join(part for part in parts if part)
        return joined or None
    return str(value).strip() or None


def _author_text(value: Any) -> str | None:
    if isinstance(value, list):
        names = [_author_text(item) for item in value]
        joined = ", ".join(name for name in names if name)
        return joined or None
    return _as_text(value)


def _meta_content(soup: BeautifulSoup, *keys: str) -> str | None:
    for key in keys:
        node = soup.find("meta", attrs={"property": key}) or soup.find(
            "meta", attrs={"name": key}
        )
        if node and node.get("content"):
            return str(node["content"]).strip() or None
    return None


def _first_text(soup: BeautifulSoup, selector: str | None) -> str | None:
    if not selector:
        return None
    try:
        node = soup.select_one(selector)
    except Exception:
        return None
    if node is None:
        return None
    text = node.get_text(" ", strip=True)
    return text or None


def _selected_html_text(soup: BeautifulSoup, selector: str | None) -> str | None:
    if not selector:
        return None
    try:
        node = soup.select_one(selector)
    except Exception:
        return None
    if node is None:
        return None
    return str(node) or None


def _time_datetime(soup: BeautifulSoup) -> str | None:
    node = soup.find("time")
    if node:
        value = node.get("datetime") or node.get_text(" ", strip=True)
        if value:
            return str(value)
    return None


def _parse_date(value: str | None) -> datetime | None:
    return parse_datetime(value)
