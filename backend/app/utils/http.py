"""Async HTTP client, retry policy, rate limiting and robots.txt handling."""

from __future__ import annotations

import asyncio
import json
import logging
import random
import time
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlparse, urlunsplit
from urllib.robotparser import RobotFileParser

import httpx

from app.config import Settings

logger = logging.getLogger("pulseme.http")

_SENSITIVE_QUERY_KEYS = {
    "access_token",
    "api_key",
    "apikey",
    "auth",
    "authorization",
    "key",
    "password",
    "secret",
    "sig",
    "signature",
    "token",
}


def redact_url(url: str) -> str:
    """Redact credentials and common secret query parameters from a URL."""

    try:
        parsed = urlparse(url)
    except ValueError:
        return url

    netloc = parsed.netloc
    if "@" in netloc:
        netloc = f"***@{netloc.rsplit('@', 1)[1]}"

    query = parsed.query
    if query:
        pairs = parse_qsl(query, keep_blank_values=True)
        query = urlencode(
            [
                (key, "***" if key.lower() in _SENSITIVE_QUERY_KEYS else value)
                for key, value in pairs
            ],
            doseq=True,
        )
    return urlunsplit((parsed.scheme, netloc, parsed.path, query, parsed.fragment))


def _exception_details(exc: BaseException) -> str:
    """Render an exception and its cause/context chain without losing empty messages."""

    parts: list[str] = []
    seen: set[int] = set()
    current: BaseException | None = exc
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        parts.append(f"{type(current).__module__}.{type(current).__name__}: {current!r}")
        current = current.__cause__ or current.__context__
    return " <- ".join(parts) if parts else "unknown exception"


class FetchError(RuntimeError):
    """A network request failed after retries or returned a non-retryable error."""

    def __init__(self, url: str, message: str, status_code: int | None = None):
        self.url = redact_url(url)
        self.status_code = status_code
        super().__init__(message or f"Request failed for {self.url}")


class SourceParseError(RuntimeError):
    """A source returned content that could not be parsed."""


class AsyncRateLimiter:
    """Serialise requests and enforce a minimum interval between them."""

    def __init__(self, min_interval_seconds: float):
        self.min_interval = max(0.0, min_interval_seconds)
        self._lock = asyncio.Lock()
        self._next_allowed = 0.0

    async def wait(self) -> None:
        if self.min_interval <= 0:
            return
        async with self._lock:
            loop = asyncio.get_running_loop()
            now = loop.time()
            delay = self._next_allowed - now
            if delay > 0:
                await asyncio.sleep(delay)
            self._next_allowed = loop.time() + self.min_interval


class HttpClient:
    """Small wrapper around ``httpx.AsyncClient`` with retries and limits."""

    def __init__(
        self,
        settings: Settings,
        client: httpx.AsyncClient | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
    ):
        self.settings = settings
        self._owns_client = client is None
        if client is not None:
            self._client = client
        else:
            self._client = httpx.AsyncClient(
                transport=transport,
                follow_redirects=True,
                headers={"User-Agent": settings.http_user_agent},
                limits=httpx.Limits(
                    max_connections=max(10, settings.collection_max_concurrency * 4),
                    max_keepalive_connections=5,
                ),
            )
        self._timeout = httpx.Timeout(
            connect=settings.http_connect_timeout_seconds,
            read=settings.http_timeout_seconds,
            write=settings.http_timeout_seconds,
            pool=settings.http_connect_timeout_seconds,
        )

    async def __aenter__(self) -> HttpClient:
        return self

    async def __aexit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        await self.aclose()

    async def aclose(self) -> None:
        if self._owns_client:
            await self._client.aclose()

    async def get_text(
        self,
        url: str,
        *,
        headers: dict[str, str] | None = None,
        max_retries: int | None = None,
    ) -> str:
        response = await self._request(url, headers=headers, max_retries=max_retries)
        return response.text

    async def get_bytes(
        self,
        url: str,
        *,
        headers: dict[str, str] | None = None,
        max_retries: int | None = None,
    ) -> bytes:
        response = await self._request(url, headers=headers, max_retries=max_retries)
        return response.content

    async def get_json(
        self,
        url: str,
        *,
        headers: dict[str, str] | None = None,
        max_retries: int | None = None,
        connect_timeout: float | None = None,
        rate_limiter: AsyncRateLimiter | None = None,
        min_retry_delay: float = 0.0,
    ) -> Any:
        response = await self._request(
            url,
            headers={**(headers or {}), "Accept": "application/json"},
            max_retries=max_retries,
            connect_timeout=connect_timeout,
            rate_limiter=rate_limiter,
            min_retry_delay=min_retry_delay,
        )
        content_type = response.headers.get("content-type", "").lower()
        body = response.text
        safe_url = redact_url(url)
        try:
            return json.loads(body)
        except json.JSONDecodeError as exc:
            snippet = body.strip().replace("\n", " ")[:200]
            raise SourceParseError(
                f"Expected JSON from {safe_url} "
                f"(content-type={content_type or 'unknown'}): {snippet!r}"
            ) from exc

    async def _request(
        self,
        url: str,
        *,
        headers: dict[str, str] | None = None,
        max_retries: int | None = None,
        connect_timeout: float | None = None,
        rate_limiter: AsyncRateLimiter | None = None,
        min_retry_delay: float = 0.0,
    ) -> httpx.Response:
        retries = self.settings.http_max_retries if max_retries is None else max_retries
        attempts = max(1, retries + 1)
        last_error: Exception | None = None
        safe_url = redact_url(url)
        timeout = self._timeout_for(connect_timeout)

        for attempt in range(attempts):
            if rate_limiter is not None:
                await rate_limiter.wait()
            try:
                response = await self._client.get(
                    url,
                    headers={"User-Agent": self.settings.http_user_agent, **(headers or {})},
                    timeout=timeout,
                )
            except (httpx.TimeoutException, httpx.TransportError) as exc:
                last_error = exc
                details = _exception_details(exc)
                if attempt < attempts - 1:
                    await self._backoff(attempt, None, min_delay=min_retry_delay)
                    logger.warning(
                        "http_retry",
                        extra={
                            "url": safe_url,
                            "attempt": attempt + 1,
                            "error_type": type(exc).__name__,
                            "error": details,
                        },
                    )
                    continue
                raise FetchError(
                    url,
                    f"Request failed after {attempts} attempt(s) for {safe_url}: {details}",
                ) from exc

            if response.status_code in {429, 500, 502, 503, 504}:
                if attempt < attempts - 1:
                    retry_after = _retry_after_seconds(response.headers.get("retry-after"))
                    await self._backoff(
                        attempt, retry_after, min_delay=min_retry_delay
                    )
                    logger.warning(
                        "http_retry",
                        extra={
                            "url": safe_url,
                            "attempt": attempt + 1,
                            "status": response.status_code,
                            "retry_after": retry_after,
                        },
                    )
                    continue
                raise FetchError(
                    url,
                    f"HTTP {response.status_code} after {attempts} attempt(s) "
                    f"for {safe_url}",
                    status_code=response.status_code,
                )

            if response.status_code >= 400:
                body = response.text.strip()[:200]
                detail = f": {body}" if body else ""
                raise FetchError(
                    url,
                    f"HTTP {response.status_code} for {safe_url}{detail}",
                    status_code=response.status_code,
                )

            content_length = response.headers.get("content-length")
            if content_length and int(content_length) > self.settings.http_max_response_bytes:
                raise FetchError(
                    url,
                    f"Response too large for {safe_url} ({content_length} bytes > "
                    f"{self.settings.http_max_response_bytes})",
                )
            if len(response.content) > self.settings.http_max_response_bytes:
                raise FetchError(
                    url,
                    f"Response too large for {safe_url} ({len(response.content)} bytes > "
                    f"{self.settings.http_max_response_bytes})",
                )
            return response

        details = _exception_details(last_error) if last_error is not None else "unknown error"
        raise FetchError(url, f"Request failed for {safe_url}: {details}") from last_error

    def _timeout_for(self, connect_timeout: float | None) -> httpx.Timeout:
        if connect_timeout is None:
            return self._timeout
        return httpx.Timeout(
            connect=connect_timeout,
            read=self._timeout.read,
            write=self._timeout.write,
            pool=self._timeout.pool,
        )

    async def _backoff(
        self,
        attempt: int,
        retry_after: float | None,
        *,
        min_delay: float = 0.0,
    ) -> None:
        if retry_after is not None:
            delay = max(retry_after, min_delay)
        else:
            delay = max(min_delay, self.settings.http_backoff_seconds * (2**attempt))
            delay += random.uniform(0, 0.25) if delay else 0
        if delay > 0:
            await asyncio.sleep(delay)


def _retry_after_seconds(value: str | None) -> float | None:
    if not value:
        return None
    try:
        return float(value)
    except ValueError:
        pass
    try:
        parsed = parsedate_to_datetime(value)
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=UTC)
        return max(0.0, (parsed - datetime.now(UTC)).total_seconds())
    except (TypeError, ValueError):
        return None


class RobotsChecker:
    """Cached robots.txt policy checker for website collection."""

    def __init__(
        self,
        http: HttpClient,
        user_agent: str,
        *,
        fail_open: bool = False,
        cache_ttl_seconds: float = 3600.0,
    ):
        self.http = http
        self.user_agent = user_agent
        self.fail_open = fail_open
        self.cache_ttl_seconds = cache_ttl_seconds
        self._cache: dict[str, tuple[float, RobotFileParser | None]] = {}

    async def can_fetch(self, url: str) -> bool:
        parsed = urlparse(url)
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            return False
        base = f"{parsed.scheme}://{parsed.netloc}"
        parser = await self._get_parser(base)
        if parser is None:
            return self.fail_open
        return parser.can_fetch(self.user_agent, url)

    async def _get_parser(self, base: str) -> RobotFileParser | None:
        now = time.monotonic()
        cached = self._cache.get(base)
        if cached and cached[0] > now:
            return cached[1]

        robots_url = f"{base}/robots.txt"
        parser: RobotFileParser | None = None
        try:
            text = await self.http.get_text(robots_url, max_retries=0)
            parser = RobotFileParser()
            parser.parse(text.splitlines())
        except FetchError as exc:
            if exc.status_code in {404, 410}:
                parser = RobotFileParser()
                parser.parse([])
            else:
                logger.warning(
                    "robots_unavailable",
                    extra={"robots_url": robots_url, "error": str(exc)},
                )
                parser = None
        self._cache[base] = (now + self.cache_ttl_seconds, parser)
        return parser
