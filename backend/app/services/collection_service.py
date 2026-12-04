"""Collection orchestration: fetch, clean, deduplicate and persist."""

from __future__ import annotations

import asyncio
import logging
import time
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.collectors.base import (
    BaseCollector,
    CollectorError,
    CollectorNotConfiguredError,
    CollectorRequest,
    CollectorResult,
)
from app.collectors.registry import build_collectors
from app.config import Settings
from app.database.models import Article
from app.database.repository import ArticleRepository
from app.schemas.article import ArticleCreate, ContentType
from app.schemas.collection import (
    CollectionRequest,
    CollectionRunStatus,
    CollectionSummary,
    FreshArticle,
    SourceResult,
    SourceRunStatus,
)
from app.schemas.enrichment import EnrichmentFields
from app.services.article_enrichment import ArticleEnrichmentService
from app.services.cleaning_service import CleaningService
from app.services.deduplication_service import (
    DeduplicationService,
    build_identity,
    canonicalize_url,
)
from app.utils.dates import utcnow
from app.utils.http import HttpClient
from app.utils.text import truncate

logger = logging.getLogger("pulseme.collection")

_CONTENT_TYPE_RANK = {
    ContentType.FULL: 3,
    ContentType.EXCERPT: 2,
    ContentType.METADATA: 1,
}

_LOCKS: dict[int, asyncio.Lock] = {}


class CollectionInProgressError(RuntimeError):
    """Raised when a collection run is already active in this process."""


def get_collection_lock() -> asyncio.Lock:
    loop = asyncio.get_running_loop()
    lock = _LOCKS.get(id(loop))
    if lock is None:
        lock = asyncio.Lock()
        _LOCKS[id(loop)] = lock
    return lock


class CollectionService:
    def __init__(
        self,
        settings: Settings,
        session: AsyncSession,
        *,
        collectors: dict[str, BaseCollector] | None = None,
        http: HttpClient | None = None,
        enricher: ArticleEnrichmentService | None = None,
    ):
        self.settings = settings
        self.session = session
        self.repository = ArticleRepository(session)
        self.cleaning = CleaningService()
        self.deduplication = DeduplicationService(self.repository)
        self._provided_collectors = collectors
        self.collectors: dict[str, BaseCollector] = dict(collectors or {})
        self._http = http
        self._owns_http = False
        self._enricher = enricher

    async def collect(self, request: CollectionRequest) -> CollectionSummary:
        lock = get_collection_lock()
        if lock.locked():
            raise CollectionInProgressError("A collection run is already in progress")
        async with lock:
            try:
                return await self._collect_locked(request)
            finally:
                await self._cleanup()

    async def _collect_locked(self, request: CollectionRequest) -> CollectionSummary:
        started_at = utcnow()
        started_monotonic = time.monotonic()
        self.deduplication.reset()
        self._ensure_collectors()

        requested = self._resolve_sources(request)
        source_results: dict[str, SourceResult] = {}
        fetched: dict[str, CollectorResult] = {}
        skipped: dict[str, str] = {}
        fresh_items: list[FreshArticle] = []

        tasks: list[tuple[str, asyncio.Task[Any]]] = []
        semaphore = asyncio.Semaphore(self.settings.collection_max_concurrency)

        async def run_source(source_name: str) -> None:
            async with semaphore:
                fetched[source_name] = await self._fetch_source(source_name, request)

        for source_name in requested:
            if not self._source_enabled(source_name):
                skipped[source_name] = f"source '{source_name}' is not enabled or configured"
                continue
            tasks.append((source_name, asyncio.create_task(run_source(source_name))))

        if tasks:
            await asyncio.gather(*(task for _, task in tasks), return_exceptions=True)

        errors: list[str] = []
        for source_name in requested:
            if source_name in skipped:
                source_results[source_name] = SourceResult(
                    source=source_name,
                    source_type=self._source_type(source_name),
                    status=SourceRunStatus.SKIPPED,
                    errors=[skipped[source_name]],
                )
                errors.append(f"{source_name}: {skipped[source_name]}")
                continue

            result = fetched.get(source_name)
            if result is None:
                source_results[source_name] = SourceResult(
                    source=source_name,
                    source_type=self._source_type(source_name),
                    status=SourceRunStatus.FAILED,
                    errors=["collector did not return a result"],
                )
                errors.append(f"{source_name}: collector did not return a result")
                continue

            source_result, collected = await self._persist_source(
                source_name, result, errors
            )
            source_results[source_name] = source_result
            fresh_items.extend(collected)

        if "rss" in requested and self.settings.enrichment_enabled:
            await self._enrich_rss(fresh_items)
        fresh_articles = self._prepare_fresh_articles(fresh_items)
        finished_at = utcnow()
        results = [source_results[name] for name in requested]
        failed_count = sum(1 for item in results if item.status == SourceRunStatus.FAILED)
        skipped_count = sum(1 for item in results if item.status == SourceRunStatus.SKIPPED)
        attempted = [item for item in results if item.status != SourceRunStatus.SKIPPED]
        retrieved = sum(item.retrieved for item in results)
        stored = sum(item.stored for item in results)
        duplicates = sum(item.duplicates for item in results)

        if not attempted:
            status = CollectionRunStatus.FAILED
        elif failed_count == len(attempted):
            status = CollectionRunStatus.FAILED
        elif failed_count or any(item.status == SourceRunStatus.PARTIAL for item in attempted):
            status = CollectionRunStatus.PARTIAL
        else:
            status = CollectionRunStatus.COMPLETED

        summary = CollectionSummary(
            status=status,
            keywords=request.keywords,
            retrieved_count=retrieved,
            stored_count=stored,
            duplicate_count=duplicates,
            failed_source_count=failed_count,
            skipped_source_count=skipped_count,
            source_results=results,
            fresh_articles=fresh_articles,
            errors=errors,
            started_at=started_at,
            finished_at=finished_at,
            duration_seconds=round(time.monotonic() - started_monotonic, 3),
        )
        logger.info(
            "collection_finished",
            extra={
                "status": summary.status.value,
                "keywords": summary.keywords,
                "retrieved": summary.retrieved_count,
                "stored": summary.stored_count,
                "duplicates": summary.duplicate_count,
                "failed_sources": summary.failed_source_count,
                "skipped_sources": summary.skipped_source_count,
                "duration_seconds": summary.duration_seconds,
            },
        )
        return summary

    async def _enrich_rss(self, fresh_items: list[FreshArticle]) -> None:
        enricher = self._enricher or ArticleEnrichmentService(self.settings)
        try:
            await enricher.enrich_pending(self.repository)
            urls = [item.canonical_url for item in fresh_items if item.source_type == "rss"]
            if urls:
                stored = (await self.session.scalars(
                    select(Article).where(Article.canonical_url.in_(urls))
                    .execution_options(populate_existing=True)
                )).all()
                by_url = {item.canonical_url: item for item in stored}
                for index, item in enumerate(fresh_items):
                    row = by_url.get(item.canonical_url)
                    if row is not None:
                        fields = EnrichmentFields.model_validate(row, from_attributes=True)
                        fresh_items[index] = item.model_copy(update=fields.model_dump())
        except Exception:
            await self.session.rollback()
            logger.exception("enrichment_failed_rss_content_preserved")
        finally:
            if self._enricher is None:
                await enricher.aclose()

    async def _fetch_source(
        self, source_name: str, request: CollectionRequest
    ) -> CollectorResult:
        collector = self.collectors[source_name]
        collector_request = CollectorRequest(
            keywords=request.keywords,
            start_date=request.start_date,
            end_date=request.end_date,
            max_results=request.max_results_per_source,
        )
        try:
            result = await collector.collect(collector_request)
            return result
        except CollectorNotConfiguredError as exc:
            logger.warning(
                "source_not_configured",
                extra={"source": source_name, "errors": exc.errors},
            )
            return CollectorResult(errors=exc.errors, articles=[])
        except CollectorError as exc:
            logger.exception(
                "source_failed",
                extra={"source": source_name, "errors": exc.errors},
            )
            return CollectorResult(errors=exc.errors, articles=[])
        except Exception as exc:
            logger.exception("source_unexpected_failure", extra={"source": source_name})
            return CollectorResult(errors=[f"unexpected collector error: {exc}"], articles=[])

    async def _persist_source(
        self, source_name: str, result: CollectorResult, summary_errors: list[str]
    ) -> tuple[SourceResult, list[FreshArticle]]:
        started = time.monotonic()
        source_result = SourceResult(
            source=source_name,
            source_type=self._source_type(source_name),
            status=SourceRunStatus.SUCCESS,
            retrieved=len(result.articles),
            errors=list(result.errors),
        )
        if result.errors:
            source_result.status = (
                SourceRunStatus.PARTIAL if result.articles else SourceRunStatus.FAILED
            )

        collected: list[FreshArticle] = []
        for raw in result.articles:
            cleaned = self.cleaning.clean(raw)
            identity = build_identity(cleaned)
            if not identity.canonical_url.startswith(("http://", "https://")):
                source_result.errors.append(
                    f"skipped article with invalid URL: {cleaned.source_url}"
                )
                source_result.skipped += 1
                continue

            fresh = self._fresh_article(cleaned, identity)

            duplicate = await self.deduplication.check(identity)
            if duplicate.is_duplicate:
                await self.repository.fill_missing_image(
                    identity.canonical_url, cleaned.main_image_url, cleaned.image_source)
                source_result.duplicates += 1
                collected.append(fresh)
                logger.debug(
                    "duplicate_skipped",
                    extra={
                        "url": identity.canonical_url,
                        "reason": duplicate.reason,
                        "source": source_name,
                    },
                )
                continue

            article = ArticleCreate(
                title=cleaned.title,
                content=cleaned.content,
                excerpt=cleaned.excerpt,
                content_type=cleaned.content_type,
                source_name=cleaned.source_name,
                source_url=cleaned.source_url,
                canonical_url=identity.canonical_url,
                published_at=cleaned.published_at,
                language=cleaned.language or "unknown",
                author=cleaned.author,
                collected_at=utcnow(),
                search_keyword=cleaned.search_keyword,
                source_type=cleaned.source_type,
                content_hash=identity.content_hash,
                main_image_url=cleaned.main_image_url, image_source=cleaned.image_source,
                content_source="web_scraping" if cleaned.source_type == "website" else "rss",
            )
            try:
                stored = await self.repository.add_if_new(article)
            except Exception as exc:
                await self.session.rollback()
                logger.exception(
                    "article_persistence_failed",
                    extra={"source": source_name, "url": identity.canonical_url},
                )
                source_result.errors.append(
                    f"database error for {identity.canonical_url}: {exc}"
                )
                collected.append(fresh)
                continue

            if stored is None:
                await self.repository.fill_missing_image(
                    identity.canonical_url, cleaned.main_image_url, cleaned.image_source)
                source_result.duplicates += 1
                collected.append(fresh)
                self.deduplication.register(identity)
            else:
                source_result.stored += 1
                collected.append(
                    self._fresh_article(
                        cleaned, identity, article_id=stored.id, is_new=True
                    )
                )
                self.deduplication.register(identity)

        if source_result.errors and source_result.status == SourceRunStatus.SUCCESS:
            source_result.status = SourceRunStatus.PARTIAL

        source_result.duration_seconds = round(time.monotonic() - started, 3)
        if source_result.errors:
            summary_errors.extend(
                f"{source_name}: {message}" for message in source_result.errors
            )
        return source_result, collected

    def _fresh_article(
        self,
        cleaned: Any,
        identity: Any,
        *,
        article_id: int | None = None,
        is_new: bool = False,
    ) -> FreshArticle:
        return FreshArticle(
            id=article_id,
            is_new=is_new,
            title=cleaned.title,
            content=truncate(
                cleaned.content, self.settings.collection_max_fresh_content_chars
            ),
            excerpt=cleaned.excerpt,
            content_type=cleaned.content_type,
            source_name=cleaned.source_name,
            source_url=cleaned.source_url,
            canonical_url=identity.canonical_url,
            published_at=cleaned.published_at,
            language=cleaned.language or "unknown",
            author=cleaned.author,
            search_keyword=cleaned.search_keyword,
            source_type=cleaned.source_type,
            content_hash=identity.content_hash,
            main_image_url=cleaned.main_image_url, image_source=cleaned.image_source,
            content_source="web_scraping" if cleaned.source_type == "website" else "rss",
        )

    def _prepare_fresh_articles(self, items: list[FreshArticle]) -> list[FreshArticle]:
        """Collapse exact duplicates and return a clean, bounded display list."""

        def richness(item: FreshArticle) -> tuple[int, int, int, bool, bool, bool]:
            return (
                _CONTENT_TYPE_RANK.get(item.content_type, 0),
                len(item.content or ""),
                len(item.excerpt or ""),
                item.published_at is not None,
                item.author is not None,
                item.id is not None,
            )

        by_url: dict[str, FreshArticle] = {}
        for item in items:
            current = by_url.get(item.canonical_url)
            if current is None or richness(item) > richness(current):
                by_url[item.canonical_url] = item

        by_hash: dict[str, FreshArticle] = {}
        for item in by_url.values():
            current = by_hash.get(item.content_hash)
            if current is None or richness(item) > richness(current):
                by_hash[item.content_hash] = item

        ordered = sorted(
            by_hash.values(),
            key=lambda item: item.published_at or datetime.min.replace(tzinfo=UTC),
            reverse=True,
        )
        return ordered[: self.settings.collection_max_fresh_articles]

    def _resolve_sources(self, request: CollectionRequest) -> list[str]:
        if request.sources:
            names = [source.value for source in request.sources]
        elif self.settings.default_source_names:
            names = self.settings.default_source_names
        else:
            names = self.settings.enabled_sources
        unique: list[str] = []
        for name in names:
            if name not in unique:
                unique.append(name)
        return unique

    def _source_enabled(self, source_name: str) -> bool:
        if source_name == "gdelt":
            return self.settings.gdelt_enabled
        if source_name == "rss":
            return bool(self.settings.enabled_rss_feeds)
        if source_name == "website":
            return bool(self.settings.enabled_website_sources)
        return False

    @staticmethod
    def _source_type(source_name: str):
        from app.schemas.article import SourceType

        try:
            return SourceType(source_name)
        except ValueError:
            return SourceType.GDELT

    def _ensure_collectors(self) -> None:
        if self.collectors:
            return
        if self._http is None:
            self._http = HttpClient(self.settings)
            self._owns_http = True
        self.collectors = build_collectors(self.settings, self._http)

    async def _cleanup(self) -> None:
        if self._owns_http and self._http is not None:
            await self._http.aclose()
            self._http = None
            self.collectors = {}


def canonicalize_source_url(url: str) -> str:
    """Expose URL canonicalisation for callers that only need the URL."""

    return canonicalize_url(url)
