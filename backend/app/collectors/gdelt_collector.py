"""GDELT 2.0 DOC API collector.

GDELT is treated strictly as a news/events metadata source.  Its DOC API
returns article titles, URLs, domains, dates and languages, but not article
body text, so records are stored as ``metadata`` only.
"""

from __future__ import annotations

import asyncio
import logging
import math
import time
from dataclasses import dataclass
from datetime import datetime
from typing import Any
from urllib.parse import urlencode

from app.collectors.base import (
    BaseCollector,
    CollectorError,
    CollectorRequest,
    CollectorResult,
)
from app.config import Settings
from app.schemas.article import ContentType, RawArticle, SourceType
from app.utils.dates import is_within_range, parse_datetime, utcnow
from app.utils.http import AsyncRateLimiter, FetchError, HttpClient, SourceParseError
from app.utils.language import detect_language, normalize_language
from app.utils.text import first_matching_keyword

logger = logging.getLogger("pulseme.collectors.gdelt")

GDELT_MIN_REQUEST_INTERVAL_SECONDS = 5.0


@dataclass
class _GdeltGate:
    loop: asyncio.AbstractEventLoop
    limiter: AsyncRateLimiter
    cooldown_until: float = 0.0


_GDELT_GATES: dict[int, _GdeltGate] = {}


def get_gdelt_gate(min_interval: float) -> _GdeltGate:
    """Return the process-wide GDELT gate for the running event loop."""

    interval = max(GDELT_MIN_REQUEST_INTERVAL_SECONDS, min_interval)
    loop = asyncio.get_running_loop()
    gate = _GDELT_GATES.get(id(loop))
    if gate is None or gate.loop is not loop:
        gate = _GdeltGate(loop=loop, limiter=AsyncRateLimiter(interval))
        _GDELT_GATES[id(loop)] = gate
    else:
        gate.limiter.min_interval = interval
    return gate


def reset_gdelt_gate() -> None:
    """Clear shared GDELT state (used by tests)."""

    _GDELT_GATES.clear()


class GdeltCollector(BaseCollector):
    source_type = SourceType.GDELT

    def __init__(self, http: HttpClient, settings: Settings):
        super().__init__(http)
        self.settings = settings

    @property
    def name(self) -> str:
        return "gdelt"

    async def collect(self, request: CollectorRequest) -> CollectorResult:
        if not self.settings.gdelt_enabled:
            raise CollectorError(self.name, "GDELT collection is disabled")

        self._request_interval = max(
            GDELT_MIN_REQUEST_INTERVAL_SECONDS,
            self.settings.gdelt_request_delay_seconds,
        )
        gate = get_gdelt_gate(self._request_interval)
        now = time.monotonic()
        if now < gate.cooldown_until:
            remaining = max(1, math.ceil(gate.cooldown_until - now))
            raise CollectorError(
                self.name,
                "GDELT is cooling down after rate limiting; "
                f"try again in {remaining}s",
            )

        max_records = min(
            request.max_results or self.settings.gdelt_max_records,
            self.settings.gdelt_max_records,
        )
        query = self._build_query(request.keywords)
        params: dict[str, str] = {
            "query": query,
            "mode": "artlist",
            "format": "json",
            "maxrecords": str(max_records),
            "sort": self.settings.gdelt_sort,
        }
        self._apply_dates(params, request.start_date, request.end_date)
        url = f"{self.settings.gdelt_base_url}?{urlencode(params)}"

        try:
            payload = await self.http.get_json(
                url,
                connect_timeout=self.settings.gdelt_connect_timeout_seconds,
                rate_limiter=gate.limiter,
                min_retry_delay=self._request_interval,
                max_retries=self.settings.gdelt_max_retries,
            )
        except SourceParseError as exc:
            raise CollectorError(
                self.name, f"GDELT returned an unparseable response: {exc}"
            ) from exc
        except FetchError as exc:
            if (
                exc.status_code == 429
                and self.settings.gdelt_cooldown_seconds > 0
            ):
                gate.cooldown_until = (
                    time.monotonic() + self.settings.gdelt_cooldown_seconds
                )
            raise CollectorError(self.name, f"GDELT request failed: {exc}") from exc
        except Exception as exc:
            raise CollectorError(self.name, f"GDELT request failed: {exc}") from exc

        items = self._extract_items(payload)
        articles: list[RawArticle] = []
        seen_urls: set[str] = set()
        for item in items:
            article = self._parse_item(item, request)
            if article is None:
                continue
            if article.source_url in seen_urls:
                continue
            if not is_within_range(article.published_at, request.start_date, request.end_date):
                continue
            seen_urls.add(article.source_url)
            articles.append(article)
            if len(articles) >= max_records:
                break

        logger.info(
            "gdelt_collected",
            extra={
                "query": query,
                "retrieved": len(articles),
                "raw_items": len(items),
            },
        )
        return CollectorResult(articles=articles)

    @staticmethod
    def _build_query(keywords: list[str]) -> str:
        terms = []
        for keyword in keywords:
            escaped = keyword.replace('"', " ").strip()
            if escaped:
                terms.append(f'"{escaped}"')
        if not terms:
            terms = [""]
        expression = terms[0] if len(terms) == 1 else f"({' OR '.join(terms)})"
        return f"{expression} sourcelang:arabic"

    def _apply_dates(
        self,
        params: dict[str, str],
        start_date: datetime | None,
        end_date: datetime | None,
    ) -> None:
        if start_date and end_date:
            params["startdatetime"] = start_date.strftime("%Y%m%d%H%M%S")
            params["enddatetime"] = end_date.strftime("%Y%m%d%H%M%S")
        elif start_date:
            params["startdatetime"] = start_date.strftime("%Y%m%d%H%M%S")
            params["enddatetime"] = utcnow().strftime("%Y%m%d%H%M%S")
        elif end_date:
            params["enddatetime"] = end_date.strftime("%Y%m%d%H%M%S")
            params["timespan"] = self.settings.gdelt_timespan
        else:
            params["timespan"] = self.settings.gdelt_timespan

    @staticmethod
    def _extract_items(payload: Any) -> list[dict[str, Any]]:
        if payload is None:
            return []
        if isinstance(payload, list):
            return [item for item in payload if isinstance(item, dict)]
        if isinstance(payload, dict):
            if "error" in payload:
                raise SourceParseError(f"GDELT error: {payload['error']}")
            articles = payload.get("articles", [])
            if isinstance(articles, list):
                return [item for item in articles if isinstance(item, dict)]
            raise SourceParseError("GDELT response has a non-list 'articles' field")
        raise SourceParseError(f"Unexpected GDELT payload type: {type(payload).__name__}")

    def _parse_item(
        self, item: dict[str, Any], request: CollectorRequest
    ) -> RawArticle | None:
        url = str(item.get("url") or "").strip()
        if not url:
            return None
        title = self.fallback_title(
            str(item.get("title") or ""), None, url
        )
        domain = str(item.get("domain") or "").strip() or "GDELT"
        language = normalize_language(
            str(item.get("language")) if item.get("language") is not None else None
        )
        if not language or language == "unknown":
            language = detect_language(title)
        published_at = parse_datetime(item.get("seendate"))
        matched = first_matching_keyword(title, request.keywords)
        return RawArticle(
            title=title,
            source_name=domain,
            source_url=url,
            content=None,
            excerpt=None,
            published_at=published_at,
            language=language,
            author=None,
            search_keyword=matched or request.keywords[0],
            source_type=self.source_type,
            content_type=ContentType.METADATA,
        )
