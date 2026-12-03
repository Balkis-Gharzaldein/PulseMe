"""Original topic -> local expansion -> live news + RSS -> enrichment -> ranking."""

import asyncio
import hashlib
import json
import logging
import time
from datetime import timedelta

from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.database.repository import ArticleRepository
from app.database.search_cache import SearchCacheRepository
from app.schemas.article import ArticleOut, SourceType
from app.schemas.collection import SourceResult, SourceRunStatus
from app.schemas.search import ExpansionResult, SearchArticle, SearchRequest, SearchResponse
from app.services.collection_service import get_collection_lock
from app.services.news_discovery import BraveNewsDiscovery
from app.services.query_expansion import QueryExpander, anchored_to_topic
from app.services.resources import ResourceDeferred
from app.services.search_enrichment import apply_extracted_text, enrich_results
from app.services.search_matching import fts_expression, matches_query, query_terms, rank_article
from app.services.searxng_discovery import SearxngDiscovery
from app.utils.dates import ensure_utc, utcnow
from app.utils.http import HttpClient
from app.utils.publication_dates import merge_publication
from app.utils.text import normalize_for_matching, truncate

logger = logging.getLogger("pulseme.search")


def unique_queries(values: list[str]) -> list[str]:
    result, seen = [], set()
    for value in values:
        key = normalize_for_matching(value)
        if key and key not in seen:
            result.append(value)
            seen.add(key)
    return result


class SearchService:
    def __init__(self, settings: Settings, session: AsyncSession, *, discovery=None,
                 expander=None, enricher=None):
        self.settings = settings
        self.session = session
        self.repository = ArticleRepository(session)
        self.cache = SearchCacheRepository(session)
        self.discovery = discovery
        self.expander = expander or QueryExpander(settings)
        self.enricher = enricher

    async def search(self, request: SearchRequest) -> SearchResponse:
        started = time.monotonic()
        now = utcnow()
        cutoff = now - timedelta(days=7) if request.last_week else None
        date_bounds = dict(start_date=cutoff, end_date=now if cutoff else None)
        original = request.topic or " · ".join(request.keywords)
        originals = [request.topic] if request.topic else request.keywords
        expansion = ExpansionResult(status="disabled")
        if request.match_mode == "phrase":
            expansion = ExpansionResult(status="skipped", reason="exact_phrase_mode")
        elif request.expand_query:
            try:
                expansion = await self.expander.expand(original)
            except Exception:
                expansion = ExpansionResult(status="unavailable", reason="local_model_unavailable")
        # User-selected alternatives precede model suggestions in the live-query budget.
        alternatives = unique_queries(request.keywords + expansion.queries)
        queries = unique_queries(originals + alternatives)
        diagnostics, candidates, searched_queries = [], [], []
        archive_broadened = False
        broadened_urls = set()
        broad_terms = list(dict.fromkeys(term for q in originals for term in query_terms(q)))
        archive_sources = [source for source in request.sources if source != "web_search"]
        if archive_sources:
            before = time.monotonic()
            try:
                rows = await self.repository.search_archive(
                    fts_expression(queries, request.match_mode), archive_sources, **date_bounds
                )
                if not rows and request.match_mode != "phrase" and len(broad_terms) > 1:
                    rows = await self.repository.search_archive(
                        fts_expression(broad_terms, "topic"), archive_sources, **date_bounds
                    )
                    archive_broadened = bool(rows)
                    broadened_urls = {row.canonical_url for row in rows}
                searched_queries.extend(queries)
                for row in rows:
                    data = ArticleOut.model_validate(row).model_dump(
                        exclude={"collected_at", "created_at"}
                    )
                    archived = SearchArticle(**data, origin="archive")
                    archived = merge_publication(archived, self.repository.publication_for(row))
                    candidates.append(apply_extracted_text(archived))
                for source in archive_sources:
                    diagnostics.append(SourceResult(
                        source=f"{source} archive", source_type=SourceType(source),
                        status=SourceRunStatus.SUCCESS,
                        retrieved=sum(row.source_type == source for row in rows),
                        duration_seconds=round(time.monotonic() - before, 3),
                    ))
                await self.session.commit()
            except Exception:
                await self.session.rollback()
                logger.exception("archive_search_failed")
                for source in archive_sources:
                    diagnostics.append(SourceResult(
                        source=f"{source} archive", source_type=SourceType(source),
                        status=SourceRunStatus.FAILED, errors=["Archive search unavailable"],
                    ))

        cache_hit = False
        live_queries = queries[:self.settings.search_max_queries]
        if "web_search" in request.sources:
            before = time.monotonic()
            row = SourceResult(
                source=("SearXNG News" if self.settings.search_provider == "searxng"
                        else "Brave News"),
                source_type=SourceType.WEB_SEARCH, status=SourceRunStatus.SUCCESS,
            )
            diagnostics.append(row)
            if (self.settings.search_provider == "brave" and
                    not self.settings.brave_search_api_key.get_secret_value()):
                row.status = SourceRunStatus.SKIPPED
                row.errors = ["External discovery requires BRAVE_SEARCH_API_KEY"]
            else:
                items, errors, successful_queries, hits = [], [], 0, 0
                http = None
                provider = self.discovery
                if provider is None:
                    if self.settings.search_provider == "searxng":
                        provider = SearxngDiscovery(self.settings, retain_session=True)
                    else:
                        http = HttpClient(self.settings)
                        provider = BraveNewsDiscovery(self.settings, http)
                try:
                    startup = (self.settings.local_service_startup_seconds
                               if self.settings.resource_strict_mode else 0)
                    async with asyncio.timeout(self.settings.search_timeout_seconds + startup):
                        for query in live_queries:
                            searched_queries.append(query)
                            key = hashlib.sha256(json.dumps([
                                "publication-v1",
                                self.settings.search_provider, self.settings.searxng_base_url,
                                query, request.match_mode, self.settings.searxng_time_range,
                                request.last_week,
                                self.settings.search_max_external_results, request.max_results,
                            ], ensure_ascii=False).encode()).hexdigest()
                            cached = await self.cache.get_discovery(key)
                            if cached is not None:
                                items.extend(cached)
                                hits += 1
                                successful_queries += 1
                                continue
                            try:
                                found = await provider.search(request.model_copy(update={
                                    "keywords": [query],
                                }))
                                items.extend(found)
                                successful_queries += 1
                                provider_errors = getattr(provider, "errors", [])
                                errors.extend(provider_errors)
                                # Do not cache degraded results as a successful empty search.
                                if not provider_errors:
                                    await self.cache.put_discovery(
                                        key, found, self.settings.search_cache_seconds
                                    )
                            except ResourceDeferred as exc:
                                await self.session.rollback()
                                errors.append(str(exc))
                                break  # Do not repeat a denied workload for alternative queries.
                            except Exception:
                                await self.session.rollback()
                                errors.append("A live news query was unavailable")
                except TimeoutError:
                    errors.append("External news search timed out")
                finally:
                    if isinstance(provider, SearxngDiscovery):
                        await provider.end_session()
                    if http is not None:
                        await http.aclose()
                candidates.extend(items)
                row.retrieved = len(items)
                row.errors = list(dict.fromkeys(errors))
                cache_hit = hits == len(live_queries)
                if errors:
                    row.status = (SourceRunStatus.PARTIAL if successful_queries
                                  else SourceRunStatus.FAILED)
            row.duration_seconds = round(time.monotonic() - before, 3)

        # A discovery hit can reuse a saved publisher/RSS date even when the user
        # selected only web search. Canonical URL equality is required.
        try:
            evidence = await self.repository.publication_evidence(
                list({article.canonical_url for article in candidates})
            )
        except Exception:
            await self.session.rollback()
            logger.warning("saved_publication_dates_unavailable")
            evidence = {}
        candidates = [merge_publication(a, evidence[a.canonical_url])
                      if a.canonical_url in evidence else a for a in candidates]

        def rank(items):
            ranked = []
            for article in items:
                if cutoff and (article.published_at is None or not
                               cutoff <= ensure_utc(article.published_at) <= now):
                    continue
                direct = next((q for q in originals if matches_query(
                    article, [q], request.match_mode
                )), None)
                related = None
                if direct is None and request.match_mode != "phrase":
                    related = next((q for q in alternatives if any(
                        anchored_to_topic(q, topic) for topic in originals
                    ) and matches_query(article, [q], "topic")), None)
                if direct is None and related is None:
                    if article.origin == "archive" and article.canonical_url in broadened_urls:
                        direct = next((term for term in broad_terms if matches_query(
                            article, [term], "topic"
                        )), None)
                    if direct is None:
                        continue
                scored = rank_article(article, originals, utcnow())
                if related:
                    alternative_score = rank_article(article, [related], utcnow())
                    scored = scored.model_copy(update={
                        "relevance_score": round(scored.relevance_score + min(
                            3, alternative_score.relevance_score * 0.2
                        ), 4),
                        "matched_in": scored.matched_in if scored.matched_in != "none" else
                            alternative_score.matched_in,
                    })
                ranked.append(scored.model_copy(update={"matched_query": direct or related}))
            return sorted(ranked, key=lambda a: (
                a.relevance_score, bool(a.extracted_text), a.origin == "archive"
            ), reverse=True)

        # Collapse before scraping so query overlap cannot multiply page requests.
        seen_urls, seen_hashes, seen_titles, unique = set(), set(), set(), []
        for article in rank(candidates):
            title_key = normalize_for_matching(article.title)
            if (article.canonical_url in seen_urls or article.content_hash in seen_hashes
                    or (len(title_key) >= 30 and title_key in seen_titles)):
                for diagnostic in diagnostics:
                    if diagnostic.source_type == article.source_type:
                        diagnostic.duplicates += 1
                        break
                continue
            seen_urls.add(article.canonical_url)
            seen_hashes.add(article.content_hash)
            seen_titles.add(title_key)
            unique.append(article)
        enrichment_counts = {}
        try:
            unique, enrichment_counts = await enrich_results(
                unique, self.settings, self.cache, enricher=self.enricher
            )
        except Exception:
            await self.session.rollback()
            logger.exception("search_enrichment_failed_snippets_preserved")
        ranked = rank(unique)
        diversified, publisher_counts = [], {}
        while ranked and len(diversified) < request.max_results:
            best = max(ranked, key=lambda a: a.relevance_score - min(
                2, 0.35 * publisher_counts.get(a.source_name.casefold(), 0)
            ))
            ranked.remove(best)
            publisher = best.source_name.casefold()
            adjusted = best.relevance_score - min(2, 0.35 * publisher_counts.get(publisher, 0))
            publisher_counts[publisher] = publisher_counts.get(publisher, 0) + 1
            diversified.append(best.model_copy(update={
                "relevance_score": round(max(0, adjusted), 4),
                "content": truncate(best.content, self.settings.collection_max_fresh_content_chars),
                "extracted_text": truncate(
                    best.extracted_text, self.settings.collection_max_fresh_content_chars
                ),
            }))
        successful = sum(row.status in {SourceRunStatus.SUCCESS, SourceRunStatus.PARTIAL}
                         for row in diagnostics)
        status = ("completed" if all(row.status == SourceRunStatus.SUCCESS for row in diagnostics)
                  else "partial")
        if not successful:
            status = "failed"
        return SearchResponse(
            status=status, keywords=request.keywords, articles=diversified,
            source_results=diagnostics, archive_refreshing=get_collection_lock().locked(),
            duration_seconds=round(time.monotonic() - started, 3), original_topic=original,
            queries_used=unique_queries(searched_queries),
            archive_broadened=archive_broadened,
            last_week=request.last_week,
            expansion=expansion, discovery_cache_hit=cache_hit, enrichment_counts=enrichment_counts,
        )
