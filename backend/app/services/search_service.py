"""Archive + optional live discovery, independently failed, deduplicated and ranked."""

import asyncio
import logging
import time

from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.database.repository import ArticleRepository
from app.schemas.article import ArticleOut, SourceType
from app.schemas.collection import SourceResult, SourceRunStatus
from app.schemas.search import SearchArticle, SearchRequest, SearchResponse
from app.services.collection_service import get_collection_lock
from app.services.news_discovery import BraveNewsDiscovery
from app.services.search_matching import fts_expression, matches_query, rank_article
from app.utils.dates import utcnow
from app.utils.http import HttpClient
from app.utils.text import normalize_for_matching, truncate

logger = logging.getLogger("pulseme.search")


class SearchService:
    def __init__(self, settings: Settings, session: AsyncSession, *, discovery=None):
        self.settings = settings
        self.repository = ArticleRepository(session)
        self.discovery = discovery

    async def search(self, request: SearchRequest) -> SearchResponse:
        started = time.monotonic()
        diagnostics: list[SourceResult] = []
        candidates: list[SearchArticle] = []
        archive_sources = [s for s in request.sources if s != "web_search"]

        async def archive() -> None:
            if not archive_sources:
                return
            before = time.monotonic()
            try:
                rows = await self.repository.search_archive(
                    fts_expression(request.keywords, request.match_mode), archive_sources
                )
                for row in rows:
                    data = ArticleOut.model_validate(row).model_dump(
                        exclude={"collected_at", "created_at"}
                    )
                    candidates.append(SearchArticle(**data, origin="archive"))
                for source in archive_sources:
                    diagnostics.append(SourceResult(
                        source=f"{source} archive", source_type=SourceType(source),
                        status=SourceRunStatus.SUCCESS,
                        retrieved=sum(row.source_type == source for row in rows),
                        duration_seconds=round(time.monotonic() - before, 3),
                    ))
            except Exception:
                logger.exception("archive_search_failed")
                for source in archive_sources:
                    diagnostics.append(SourceResult(
                        source=f"{source} archive", source_type=SourceType(source),
                        status=SourceRunStatus.FAILED, errors=["Archive search unavailable"],
                    ))

        async def external() -> None:
            if "web_search" not in request.sources:
                return
            before = time.monotonic()
            result = SourceResult(source="Brave News", source_type=SourceType.WEB_SEARCH,
                                  status=SourceRunStatus.SUCCESS)
            diagnostics.append(result)
            if not self.settings.brave_search_api_key.get_secret_value():
                result.status = SourceRunStatus.SKIPPED
                result.errors = ["External discovery requires BRAVE_SEARCH_API_KEY"]
                return
            http = None
            try:
                provider = self.discovery
                if provider is None:
                    http = HttpClient(self.settings)
                    provider = BraveNewsDiscovery(self.settings, http)
                items = await asyncio.wait_for(
                    provider.search(request), timeout=self.settings.search_timeout_seconds
                )
                result.retrieved = len(items)
                candidates.extend(items)
            except TimeoutError:
                result.status = SourceRunStatus.FAILED
                result.errors = ["External news search timed out"]
            except Exception:
                # Never copy provider response bodies or credentials into diagnostics.
                logger.warning("external_news_search_failed")
                result.status = SourceRunStatus.FAILED
                result.errors = ["External news search unavailable"]
            finally:
                if http is not None:
                    await http.aclose()
                result.duration_seconds = round(time.monotonic() - before, 3)

        await asyncio.gather(archive(), external())
        now = utcnow()
        ranked = sorted(
            (rank_article(a, request.keywords, now) for a in candidates
             if matches_query(a, request.keywords, request.match_mode)),
            key=lambda a: (a.relevance_score, a.origin == "archive"), reverse=True,
        )
        seen_urls, seen_hashes, seen_titles = set(), set(), set()
        articles = []
        for article in ranked:
            title_key = normalize_for_matching(article.title)
            if (article.canonical_url in seen_urls or article.content_hash in seen_hashes
                    or (len(title_key) >= 30 and title_key in seen_titles)):
                for row in diagnostics:
                    if row.source_type == article.source_type:
                        row.duplicates += 1
                        break
                continue
            seen_urls.add(article.canonical_url)
            seen_hashes.add(article.content_hash)
            seen_titles.add(title_key)
            articles.append(article)
        # A small publisher repetition penalty adds variety without eclipsing
        # substantially better matches. Scores remain inspectable in diagnostics.
        diversified = []
        publisher_counts: dict[str, int] = {}
        while articles and len(diversified) < request.max_results:
            best = max(articles, key=lambda a: a.relevance_score - min(
                2, 0.35 * publisher_counts.get(a.source_name.casefold(), 0)
            ))
            articles.remove(best)
            publisher = best.source_name.casefold()
            adjusted = best.relevance_score - min(2, 0.35 * publisher_counts.get(publisher, 0))
            publisher_counts[publisher] = publisher_counts.get(publisher, 0) + 1
            diversified.append(best.model_copy(update={
                "relevance_score": round(max(0, adjusted), 4),
                "content": truncate(best.content, self.settings.collection_max_fresh_content_chars),
            }))
        successes = sum(row.status == SourceRunStatus.SUCCESS for row in diagnostics)
        status = "completed" if successes == len(diagnostics) else "partial"
        if not successes:
            status = "failed"
        return SearchResponse(
            status=status, keywords=request.keywords, articles=diversified,
            source_results=diagnostics, archive_refreshing=get_collection_lock().locked(),
            duration_seconds=round(time.monotonic() - started, 3),
        )
