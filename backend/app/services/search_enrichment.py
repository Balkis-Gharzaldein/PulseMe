"""Reuse archive/publisher extraction without replacing original RSS records."""

import asyncio
import time
from collections import Counter

from app.config import Settings
from app.database.search_cache import SearchCacheRepository
from app.schemas.article import ContentType
from app.schemas.publication import PublicationDate
from app.schemas.search import SearchArticle
from app.services.article_enrichment import (
    ArticleEnrichmentService,
    EnrichmentResult,
    EnrichmentStop,
)
from app.utils.publication_dates import merge_publication


def apply_extracted_text(article: SearchArticle) -> SearchArticle:
    if article.extracted_text:
        return article.model_copy(update={
            "content": article.extracted_text, "content_source": "web_scraping",
            "content_type": ContentType.EXCERPT, "extracted_text_complete": False,
        })
    return article


async def enrich_results(
    articles: list[SearchArticle], settings: Settings, cache: SearchCacheRepository,
    *, enricher: ArticleEnrichmentService | None = None,
) -> tuple[list[SearchArticle], dict[str, int]]:
    if not settings.enrichment_enabled:
        return articles, {}
    service = enricher or ArticleEnrichmentService(settings)
    result = list(articles)
    counts = Counter()
    requested_pages = 0
    deadline = time.monotonic() + settings.search_enrichment_timeout_seconds
    try:
        for index, article in enumerate(result[:20]):
            cached = await cache.get_enrichment(
                article.canonical_url, settings.enrichment_retry_hours
            )
            if cached is not None:
                fields = {key: value for key, value in cached.items()
                           if key not in PublicationDate.model_fields}
                if not fields.get('main_image_url'):
                    fields.pop('main_image_url', None)
                    fields.pop('image_source', None)
                enriched = article.model_copy(update=fields)
                result[index] = apply_extracted_text(merge_publication(enriched, cached))
                counts["cached"] += 1
                continue
            # Policy checks are local. A skipped publisher still keeps its snippet.
            outcome = None
            try:
                service._check_policy(article.source_url)
            except EnrichmentStop as exc:
                outcome = EnrichmentResult(exc.status, exc.reason)
            if outcome is None and (
                requested_pages >= settings.search_enrichment_max_pages or
                time.monotonic() >= deadline
            ):
                counts["deferred"] += 1
                continue
            attempt = await cache.claim_enrichment(article.canonical_url)
            if attempt is None:
                counts["deferred"] += 1
                continue
            if outcome is None:
                requested_pages += 1
                try:
                    outcome = await asyncio.wait_for(
                        service.extract_url(article.source_url),
                        timeout=max(0.01, deadline - time.monotonic()),
                    )
                except TimeoutError:
                    outcome = EnrichmentResult("failed", "search_enrichment_timeout")
            await cache.save_enrichment(
                article.canonical_url, attempt, outcome, settings.enrichment_retry_hours
            )
            counts[outcome.status] += 1
            result[index] = apply_extracted_text(article.model_copy(update={
                "extracted_text": outcome.text,
                "main_image_url": outcome.image_url or article.main_image_url,
                'image_source': 'publisher_metadata' if outcome.image_url else article.image_source,
                "scraping_status": outcome.status, "scraping_error": outcome.reason,
                "last_scraping_attempt": attempt, "extracted_text_complete": False,
            }))
            if outcome.publication:
                result[index] = merge_publication(result[index], outcome.publication.model_dump())
    finally:
        if enricher is None:
            await service.aclose()
    return result, dict(counts)
