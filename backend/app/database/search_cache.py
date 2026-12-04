"""SQLite caches for live discovery and publisher extraction; RSS rows stay unchanged."""

import json
from datetime import timedelta

from sqlalchemy import delete, select, update
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models import Article, DiscoveryCache, WebEnrichmentCache
from app.database.repository import ArticleRepository
from app.schemas.publication import PublicationDate
from app.schemas.search import SearchArticle
from app.utils.dates import ensure_utc, utcnow


class SearchCacheRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def get_discovery(self, key: str) -> list[SearchArticle] | None:
        row = await self.session.get(DiscoveryCache, key)
        payload = row.payload if row and ensure_utc(row.expires_at) > utcnow() else None
        await self.session.commit()
        if payload is None:
            return None
        try:
            return [SearchArticle.model_validate(item) for item in json.loads(payload)]
        except (ValueError, TypeError):
            return None

    async def put_discovery(self, key: str, articles: list[SearchArticle], ttl: int) -> None:
        if ttl <= 0:
            return
        now = utcnow()
        await self.session.execute(delete(DiscoveryCache).where(DiscoveryCache.expires_at < now))
        payload = json.dumps([a.model_dump(mode="json") for a in articles], ensure_ascii=False)
        statement = insert(DiscoveryCache).values(
            cache_key=key, payload=payload, expires_at=now + timedelta(seconds=ttl)
        )
        await self.session.execute(statement.on_conflict_do_update(
            index_elements=["cache_key"], set_={
                "payload": payload, "expires_at": now + timedelta(seconds=ttl),
            },
        ))
        await self.session.commit()

    async def get_enrichment(self, url: str, retry_hours: float = 24) -> dict | None:
        row = await self.session.scalar(select(Article).where(Article.canonical_url == url))
        if row and (row.scraping_status == "success" or (
            row.last_scraping_attempt and ensure_utc(row.last_scraping_attempt) >
            utcnow() - timedelta(hours=retry_hours)
        )):
            values = self._fields(row)
            await self.session.commit()
            return values
        cached = await self.session.get(WebEnrichmentCache, url)
        values = None
        if cached and (cached.scraping_status == "success" or (
            cached.retry_after and ensure_utc(cached.retry_after) > utcnow()
        )):
            values = self._fields(cached)
        await self.session.commit()
        return values

    @staticmethod
    def _fields(row) -> dict:
        fields = {key: getattr(row, key) for key in (
            "extracted_text", "main_image_url", "scraping_status", "scraping_error",
            "last_scraping_attempt",
        )}
        fields['image_source'] = getattr(row, 'image_source', None) or (
            'publisher_metadata' if row.main_image_url else None)
        fields.update(ArticleRepository.publication_for(row) if isinstance(row, Article) else
                      {key: getattr(row, key) for key in PublicationDate.model_fields})
        return fields

    async def claim_enrichment(self, url: str):
        now = utcnow()
        values = {"canonical_url": url, "scraping_status": "pending", "scraping_error": None,
                  "last_scraping_attempt": now, "retry_after": now + timedelta(seconds=60)}
        statement = insert(WebEnrichmentCache).values(**values)
        result = await self.session.execute(statement.on_conflict_do_update(
            index_elements=["canonical_url"], set_=values,
            where=(WebEnrichmentCache.scraping_status != "success") &
                  (WebEnrichmentCache.retry_after <= now),
        ))
        await self.session.commit()
        return now if result.rowcount == 1 else None

    async def save_enrichment(self, url: str, attempt, outcome, retry_hours: float):
        dates = {}
        if outcome.publication:
            if outcome.publication.published_at:
                dates.update(outcome.publication.model_dump(exclude={"modified_at"}))
            if outcome.publication.modified_at:
                dates["modified_at"] = outcome.publication.modified_at
        await self.session.execute(update(WebEnrichmentCache).where(
            WebEnrichmentCache.canonical_url == url,
            WebEnrichmentCache.last_scraping_attempt == attempt,
        ).values(
            extracted_text=outcome.text, main_image_url=outcome.image_url,
            scraping_status=outcome.status, scraping_error=outcome.reason,
            retry_after=None if outcome.status == "success" else
                utcnow() + timedelta(hours=retry_hours),
            **dates,
        ).execution_options(synchronize_session=False))
        await self.session.commit()
