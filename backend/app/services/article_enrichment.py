"""Bounded, policy-aware publisher extraction, independent of RSS fallbacks."""

from __future__ import annotations

import asyncio
import ipaddress
import json
import logging
import re
import time
import weakref
from dataclasses import dataclass, field
from datetime import timedelta
from urllib.parse import urljoin, urlparse

import httpx
import trafilatura
from bs4 import BeautifulSoup
from protego import Protego

from app.config import Settings
from app.database.repository import ArticleRepository
from app.schemas.enrichment import ScrapingStatus
from app.schemas.publication import PublicationDate
from app.utils.dates import utcnow
from app.utils.http import _retry_after_seconds
from app.utils.publication_dates import publisher_publication
from app.utils.text import normalize_whitespace

logger = logging.getLogger("pulseme.enrichment")

POLICY_REASONS = {
    "bbc.com": "BBC prohibits automated scraping without permission",
    "bbc.co.uk": "BBC prohibits automated scraping without permission",
    "dw.com": "DW requires prior written permission for automated scraping",
    "aljazeera.net": "Al Jazeera requires prior written permission for automated scraping",
    "aljazeera.com": "Al Jazeera requires prior written permission for automated scraping",
}


class EnrichmentStop(Exception):
    def __init__(self, status: ScrapingStatus, reason: str):
        self.status = status
        self.reason = reason
        super().__init__(reason)


@dataclass
class HostState:
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    next_request: float = 0
    blocked_until: float = 0
    robots: dict[str, tuple[float, Protego | None, str | None]] = field(default_factory=dict)


_HOSTS: weakref.WeakKeyDictionary = weakref.WeakKeyDictionary()


def reset_enrichment_state() -> None:
    """Clear process-local request gates for isolated tests."""
    _HOSTS.clear()


def safe_http_url(url: str) -> bool:
    try:
        parsed = urlparse(url)
        host = (parsed.hostname or "").lower().rstrip(".")
        if (parsed.scheme not in {"http", "https"} or not host or parsed.username
                or parsed.password or parsed.port not in {None, 80, 443}
                or host == "localhost" or host.endswith((".localhost", ".local"))):
            return False
        try:
            return ipaddress.ip_address(host).is_global
        except ValueError:
            return "." in host
    except ValueError:
        return False


@dataclass
class EnrichmentResult:
    status: ScrapingStatus
    reason: str | None = None
    text: str | None = None
    image_url: str | None = None
    publication: PublicationDate | None = None


class ArticleEnrichmentService:
    def __init__(self, settings: Settings, *, client: httpx.AsyncClient | None = None):
        self.settings = settings
        self._owns_client = client is None
        self.client = client or httpx.AsyncClient(
            follow_redirects=False, timeout=settings.enrichment_timeout_seconds,
            headers={"User-Agent": settings.http_user_agent},
            limits=httpx.Limits(max_connections=3, max_keepalive_connections=3),
        )

    async def aclose(self) -> None:
        if self._owns_client:
            await self.client.aclose()

    def _state(self, url: str) -> HostState:
        hosts = _HOSTS.setdefault(asyncio.get_running_loop(), {})
        return hosts.setdefault(urlparse(url).hostname, HostState())

    def _check_policy(self, url: str) -> None:
        if not safe_http_url(url):
            raise EnrichmentStop("skipped", "unsafe_or_invalid_url")
        host = urlparse(url).hostname.lower().rstrip(".")
        if host not in self.settings.enrichment_domain_list:
            reason = next((message for domain, message in POLICY_REASONS.items()
                           if host == domain or host.endswith("." + domain)),
                          "publisher_policy_not_approved")
            raise EnrichmentStop("skipped", reason)

    async def _get(self, url: str, *, delay: float = 0) -> httpx.Response:
        state = self._state(url)
        async with state.lock:
            now = time.monotonic()
            if now < state.blocked_until:
                raise EnrichmentStop("skipped", "host_cooldown_after_http_429")
            wait = state.next_request - now
            if wait > 0:
                await asyncio.sleep(wait)
            state.next_request = time.monotonic() + max(
                self.settings.enrichment_request_delay_seconds, delay
            )
            # Streaming enforces the size limit before loading an entire response.
            async with self.client.stream(
                "GET", url, follow_redirects=False,
                timeout=self.settings.enrichment_timeout_seconds,
                headers={"User-Agent": self.settings.http_user_agent},
            ) as response:
                if response.status_code == 429:
                    retry = _retry_after_seconds(response.headers.get("retry-after")) or 600
                    state.blocked_until = time.monotonic() + max(600, retry)
                    raise EnrichmentStop("failed", "http_429_rate_limited")
                chunks, size = [], 0
                async for chunk in response.aiter_bytes():
                    size += len(chunk)
                    if size > self.settings.enrichment_max_response_bytes:
                        raise EnrichmentStop("failed", "response_too_large")
                    chunks.append(chunk)
                # aiter_bytes() has already decoded gzip/deflate. Keeping the
                # original encoding header would make Response decode it twice.
                headers = dict(response.headers)
                headers.pop("content-encoding", None)
                headers.pop("content-length", None)
                return httpx.Response(response.status_code, headers=headers,
                                      content=b"".join(chunks), request=response.request)

    async def _robots(self, url: str) -> Protego:
        parsed = urlparse(url)
        origin = f"{parsed.scheme}://{parsed.netloc}"
        state = self._state(url)
        cached = state.robots.get(origin)
        if not cached or cached[0] < time.monotonic():
            parser, reason = None, None
            try:
                robots_url = origin + "/robots.txt"
                for _ in range(4):
                    self._check_policy(robots_url)
                    response = await self._get(robots_url)
                    if response.is_redirect:
                        robots_url = urljoin(robots_url, response.headers.get("location", ""))
                        continue
                    if response.status_code in {404, 410}:
                        parser = Protego.parse("")
                    elif response.status_code == 200:
                        if "<html" in response.text[:1000].lower():
                            reason = "robots_unavailable_html_response"
                        else:
                            parser = Protego.parse(response.text)
                    else:
                        reason = f"robots_unavailable_http_{response.status_code}"
                    break
                else:
                    reason = "robots_redirect_limit"
            except (httpx.HTTPError, EnrichmentStop) as exc:
                reason = (exc.reason if isinstance(exc, EnrichmentStop)
                          else f"robots_network_error:{type(exc).__name__}")
            state.robots[origin] = (time.monotonic() + 3600, parser, reason)
            cached = state.robots[origin]
        if cached[1] is None:
            raise EnrichmentStop("skipped", cached[2] or "robots_unavailable")
        return cached[1]

    async def _fetch_page(self, url: str) -> tuple[str, str, str]:
        for _ in range(6):
            self._check_policy(url)
            robots = await self._robots(url)
            agent = self.settings.http_user_agent.split("/", 1)[0]
            if not robots.can_fetch(url, agent):
                raise EnrichmentStop("skipped", "robots_disallowed")
            delay = robots.crawl_delay(agent) or 0
            rate = robots.request_rate(agent)
            if rate:
                delay = max(delay, rate.seconds / rate.requests)
            # Apply a newly learned Crawl-delay before the first article request.
            state = self._state(url)
            state.next_request = max(state.next_request, time.monotonic() + delay)
            response = await self._get(url, delay=delay)
            if response.is_redirect:
                location = response.headers.get("location")
                if not location:
                    raise EnrichmentStop("failed", "redirect_without_location")
                url = urljoin(url, location)
                continue  # Recheck approval and robots before touching the redirect target.
            if response.status_code in {401, 403, 451}:
                raise EnrichmentStop("skipped", f"access_restricted_http_{response.status_code}")
            if response.status_code != 200:
                raise EnrichmentStop("failed", f"http_{response.status_code}")
            if "html" not in response.headers.get("content-type", "").lower():
                raise EnrichmentStop("failed", "not_html")
            return response.text, url, response.headers.get("x-robots-tag", "")
        raise EnrichmentStop("failed", "article_redirect_limit")

    def _extract(self, html: str, url: str, robots_header: str) -> EnrichmentResult:
        soup = BeautifulSoup(html, "html.parser")
        directives = [robots_header]
        for meta in soup.find_all("meta"):
            if str(meta.get("name", "")).lower() in {
                "robots", self.settings.http_user_agent.split("/", 1)[0].lower()
            }:
                directives.append(str(meta.get("content", "")))
        rules = ",".join(directives).lower()
        tokens = set(re.split(r"[\s,;]+", rules))
        if tokens & {"none", "noindex", "nosnippet", "noarchive", "noai"} or re.search(
            r"max-snippet\s*:\s*0\b", rules
        ):
            return EnrichmentResult("skipped", "page_robots_restrict_extraction")
        title = soup.title.get_text(" ", strip=True).lower() if soup.title else ""
        if any(marker in title for marker in (
            "just a moment", "access denied", "verify you are human"
        )) or soup.select_one('input[type="password"], #challenge-form, .g-recaptcha'):
            return EnrichmentResult("skipped", "access_challenge")
        for script in soup.find_all("script", type="application/ld+json"):
            try:
                data = json.loads(script.string or script.get_text())
            except (ValueError, TypeError):
                continue
            if re.search(r'"isAccessibleForFree"\s*:\s*(?:false|"false")', json.dumps(data)):
                return EnrichmentResult("skipped", "publisher_paywall")
        publication = publisher_publication(soup)
        image = None
        if not tokens & {"noimageindex", "noimageai"}:
            images = []
            for selector, attr in [
                ('meta[property="og:image"]', "content"),
                ('meta[property="og:image:secure_url"]', "content"),
                ('meta[name="twitter:image"]', "content"),
                ('link[rel="image_src"]', "href"),
                ("article img", "src"), ("main img", "src"),
            ]:
                for tag in soup.select(selector):
                    candidate = urljoin(url, str(tag.get(attr, "")).strip())
                    if tag.get(attr) and safe_http_url(candidate):
                        try:
                            area = int(tag.get('width', 0))*int(tag.get('height', 0))
                        except (ValueError, TypeError):
                            area = 0
                        if not area and selector.startswith('meta'):
                            width = soup.select_one('meta[property="og:image:width"]')
                            height = soup.select_one('meta[property="og:image:height"]')
                            try:
                                area = int(width['content'])*int(height['content'])
                            except (TypeError, KeyError, ValueError):
                                area = 0
                        images.append((area or (1200*675 if selector.startswith(
                            ('meta', 'link')) else 640*360), candidate))
                    for part in str(tag.get('srcset', '')).split(','):
                        value = part.strip().rsplit(' ', 1)
                        if len(value) == 2 and value[1].endswith('w'):
                            try:
                                width = int(value[1][:-1])
                            except ValueError:
                                continue
                            source = urljoin(url, value[0])
                            if safe_http_url(source):
                                images.append((width*width*9/16, source))
            if images:
                image = max(images, key=lambda row: row[0])[1]
        try:
            extracted = trafilatura.extract(
                html, url=url, output_format="txt", include_comments=False,
                include_tables=False, include_images=False, favor_precision=True,
            )
            text = normalize_whitespace(extracted or "")
        except Exception:
            return EnrichmentResult("failed", "text_extraction_error", image_url=image,
                                    publication=publication)
        if len(text) < self.settings.enrichment_min_text_chars:
            return EnrichmentResult("failed", "insufficient_article_text", image_url=image,
                                    publication=publication)
        return EnrichmentResult("success", text=text, image_url=image, publication=publication)

    async def extract_url(self, url: str) -> EnrichmentResult:
        try:
            # Includes HTTP, host waits, redirects, and robots requests.
            async with asyncio.timeout(self.settings.enrichment_timeout_seconds):
                html, final_url, directives = await self._fetch_page(url)
            return await asyncio.to_thread(self._extract, html, final_url, directives)
        except EnrichmentStop as exc:
            return EnrichmentResult(exc.status, exc.reason)
        except (TimeoutError, httpx.TimeoutException):
            return EnrichmentResult("failed", "timeout")
        except httpx.HTTPError:
            return EnrichmentResult("failed", "network_error")
        except Exception:
            logger.exception("unexpected_article_enrichment_error")
            return EnrichmentResult("failed", "unexpected_extraction_error")

    async def enrich_article(self, repository: ArticleRepository, article_id: int):
        if not self.settings.enrichment_enabled:
            return None
        now = utcnow()
        cutoff = now - timedelta(hours=self.settings.enrichment_retry_hours)
        article = await repository.claim_enrichment(article_id, now, cutoff)
        if article is None:
            return None
        outcome = await self.extract_url(article.source_url)
        values = {"scraping_status": outcome.status, "scraping_error": outcome.reason,
                  "extracted_text_complete": False}
        if outcome.text:
            values.update(extracted_text=outcome.text, content_source="web_scraping")
        if outcome.image_url:
            values["main_image_url"] = outcome.image_url
            values['image_source'] = 'publisher_metadata'
        if outcome.publication:
            if outcome.publication.published_at:
                values.update(publisher_published_at=outcome.publication.published_at,
                              publisher_date_precision=outcome.publication.date_precision)
            if outcome.publication.modified_at:
                values["publisher_modified_at"] = outcome.publication.modified_at
        await repository.save_enrichment(article_id, now, values)
        return outcome

    async def enrich_pending(self, repository: ArticleRepository) -> None:
        cutoff = utcnow() - timedelta(hours=self.settings.enrichment_retry_hours)
        ids = await repository.enrichment_candidates(
            cutoff, self.settings.enrichment_max_articles_per_run
        )
        for article_id in ids:
            await self.enrich_article(repository, article_id)
