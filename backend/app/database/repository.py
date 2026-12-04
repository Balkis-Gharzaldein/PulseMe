"""Repository layer for article persistence and querying."""

from __future__ import annotations

import logging
from datetime import datetime
from typing import Literal

from sqlalchemy import func, or_, select, text, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models import Article
from app.schemas.article import ArticleCreate, SourceType
from app.schemas.publication import PublicationDate

logger = logging.getLogger("pulseme.repository")

SortField = Literal["published_at", "collected_at", "created_at", "id"]
SortOrder = Literal["asc", "desc"]


class ArticleRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def exists_by_canonical_url(self, canonical_url: str) -> bool:
        stmt = select(Article.id).where(Article.canonical_url == canonical_url).limit(1)
        return (await self.session.execute(stmt)).scalar_one_or_none() is not None

    async def exists_by_content_hash(self, content_hash: str) -> bool:
        stmt = select(Article.id).where(Article.content_hash == content_hash).limit(1)
        return (await self.session.execute(stmt)).scalar_one_or_none() is not None

    async def add(self, article: ArticleCreate) -> Article:
        model = Article(**article.model_dump())
        self.session.add(model)
        try:
            await self.session.commit()
        except IntegrityError:
            await self.session.rollback()
            raise
        await self.session.refresh(model)
        return model

    async def add_if_new(self, article: ArticleCreate) -> Article | None:
        """Insert an article, returning ``None`` if a unique constraint conflicts."""

        model = Article(**article.model_dump())
        self.session.add(model)
        try:
            await self.session.commit()
        except IntegrityError:
            await self.session.rollback()
            logger.info(
                "duplicate_article_rejected",
                extra={
                    "canonical_url": article.canonical_url,
                    "content_hash": article.content_hash,
                    "source_name": article.source_name,
                },
            )
            return None
        await self.session.refresh(model)
        return model

    async def get_by_id(self, article_id: int) -> Article | None:
        return await self.session.get(Article, article_id)

    async def fill_missing_image(self, canonical_url, image_url, image_source):
        if image_url:
            await self.session.execute(update(Article).where(
                Article.canonical_url == canonical_url,
                or_(Article.main_image_url.is_(None), Article.main_image_url == ''),
            ).values(main_image_url=image_url, image_source=image_source))
            await self.session.commit()

    async def publication_evidence(self, urls: list[str]) -> dict[str, dict]:
        if not urls:
            return {}
        rows = (await self.session.scalars(select(Article).where(
            Article.canonical_url.in_(urls)
        ))).all()
        evidence = {row.canonical_url: self.publication_for(row) for row in rows}
        await self.session.commit()
        return evidence

    @staticmethod
    def publication_for(row: Article) -> dict:
        published = row.published_at or row.publisher_published_at
        reported_source = {"rss": "rss", "website": "publisher"}.get(row.source_type, "search")
        source = reported_source if row.published_at else (
            "publisher" if row.publisher_published_at else "unknown"
        )
        return PublicationDate(
            published_at=published, modified_at=row.publisher_modified_at, date_source=source,
            date_precision="timestamp" if row.published_at else row.publisher_date_precision,
            date_observed_at=row.last_scraping_attempt if source == "publisher" else None,
        ).model_dump()

    async def enrichment_candidates(self, cutoff: datetime, limit: int) -> list[int]:
        result = await self.session.scalars(
            select(Article.id).where(
                Article.source_type == SourceType.RSS.value,
                Article.scraping_status != "success",
                or_(Article.last_scraping_attempt.is_(None),
                    Article.last_scraping_attempt < cutoff),
            ).order_by(Article.last_scraping_attempt.is_not(None), Article.id).limit(limit)
        )
        ids = list(result.all())
        await self.session.commit()  # Do not keep a read transaction open during HTTP calls.
        return ids

    async def claim_enrichment(
        self, article_id: int, now: datetime, cutoff: datetime
    ) -> Article | None:
        result = await self.session.execute(update(Article).where(
            Article.id == article_id, Article.source_type == SourceType.RSS.value,
            Article.scraping_status != "success",
            or_(Article.last_scraping_attempt.is_(None), Article.last_scraping_attempt < cutoff),
        ).values(last_scraping_attempt=now, scraping_status="pending", scraping_error=None)
            .execution_options(synchronize_session=False))
        await self.session.commit()
        if result.rowcount != 1:
            return None
        article = await self.get_by_id(article_id)
        if article is None:
            return None
        await self.session.refresh(article)
        await self.session.commit()
        return article

    async def save_enrichment(self, article_id: int, attempt: datetime, values: dict) -> None:
        await self.session.execute(update(Article).where(
            Article.id == article_id, Article.last_scraping_attempt == attempt,
            Article.scraping_status == "pending",
        ).values(**values).execution_options(synchronize_session=False))
        await self.session.commit()

    async def search_archive(
        self, expression: str, sources: list[str], limit: int = 500,
        *, start_date: datetime | None = None, end_date: datetime | None = None,
    ) -> list[Article]:
        if not expression or not sources:
            return []
        if self.session.bind.dialect.name != "sqlite":
            raise ValueError("Ranked archive search currently requires SQLite FTS5")
        # SQL parameters hold the FTS expression; user text never becomes SQL.
        ids = (await self.session.execute(text(
            "SELECT a.id FROM articles_fts JOIN articles a ON a.id = articles_fts.rowid "
            "WHERE articles_fts MATCH :query AND "
            "((:rss = 1 AND a.source_type = 'rss') OR "
            "(:website = 1 AND a.source_type = 'website')) "
            "AND (:start_date IS NULL OR julianday(COALESCE(a.published_at, "
            "a.publisher_published_at)) >= julianday(:start_date)) "
            "AND (:end_date IS NULL OR julianday(COALESCE(a.published_at, "
            "a.publisher_published_at)) <= julianday(:end_date)) "
            "ORDER BY bm25(articles_fts, 6.0, 3.0, 1.0), a.published_at DESC LIMIT :limit"
        ), {"query": expression, "rss": int("rss" in sources),
            "website": int("website" in sources), "limit": limit,
            "start_date": start_date.isoformat() if start_date else None,
            "end_date": end_date.isoformat() if end_date else None})).scalars().all()
        if not ids:
            return []
        return list((await self.session.scalars(select(Article).where(Article.id.in_(ids)))).all())

    async def list_articles(
        self,
        *,
        keyword: str | None = None,
        source: str | None = None,
        source_type: SourceType | None = None,
        language: str | None = None,
        start_date: datetime | None = None,
        end_date: datetime | None = None,
        page: int = 1,
        page_size: int = 20,
        sort_by: SortField = "published_at",
        sort_order: SortOrder = "desc",
    ) -> tuple[list[Article], int]:
        conditions = []
        if keyword:
            pattern = f"%{_escape_like(keyword)}%"
            conditions.append(
                or_(
                    Article.title.ilike(pattern, escape="\\"),
                    Article.content.ilike(pattern, escape="\\"),
                    Article.excerpt.ilike(pattern, escape="\\"),
                    Article.search_keyword.ilike(pattern, escape="\\"),
                )
            )
        if source:
            conditions.append(func.lower(Article.source_name) == source.strip().lower())
        if source_type is not None:
            conditions.append(Article.source_type == source_type.value)
        if language:
            conditions.append(func.lower(Article.language) == language.strip().lower())
        if start_date is not None:
            conditions.append(Article.published_at >= start_date)
        if end_date is not None:
            conditions.append(Article.published_at <= end_date)

        count_stmt = select(func.count(Article.id))
        if conditions:
            count_stmt = count_stmt.where(*conditions)
        total = int((await self.session.execute(count_stmt)).scalar_one())

        sort_column = getattr(Article, sort_by)
        order_expression = sort_column.asc() if sort_order == "asc" else sort_column.desc()
        stmt = select(Article)
        if conditions:
            stmt = stmt.where(*conditions)
        if sort_by == "published_at":
            stmt = stmt.order_by(Article.published_at.is_(None), order_expression)
        else:
            stmt = stmt.order_by(order_expression)
        stmt = stmt.offset(max(0, (page - 1) * page_size)).limit(page_size)

        result = await self.session.execute(stmt)
        return list(result.scalars().all()), total


def _escape_like(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
