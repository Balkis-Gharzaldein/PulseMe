"""SQLAlchemy ORM models.

The schema deliberately uses portable SQLAlchemy types so the SQLite MVP can
later move to PostgreSQL without redesigning the data model.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database.connection import Base
from app.utils.dates import utcnow


class Article(Base):
    __tablename__ = "articles"
    __table_args__ = (
        CheckConstraint(
            "content_type IN ('full', 'excerpt', 'metadata')",
            name="ck_articles_content_type",
        ),
        CheckConstraint(
            "source_type IN ('gdelt', 'rss', 'website')",
            name="ck_articles_source_type",
        ),
        Index("ix_articles_source_published", "source_name", "published_at"),
        Index("ix_articles_type_published", "source_type", "published_at"),
        CheckConstraint(
            "scraping_status IN ('pending', 'success', 'failed', 'skipped')",
            name="ck_articles_scraping_status",
        ),
        CheckConstraint(
            "content_source IN ('rss', 'web_scraping')", name="ck_articles_content_source",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    analysis_status: Mapped[str] = mapped_column(String(20), server_default='pending')
    analysis_key: Mapped[str | None] = mapped_column(String(64))
    analysis_error: Mapped[str | None] = mapped_column(Text)
    analysis_attempted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    analysis_retry_after: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    title: Mapped[str] = mapped_column(String(1000), nullable=False)
    content: Mapped[str | None] = mapped_column(Text, nullable=True)
    excerpt: Mapped[str | None] = mapped_column(Text, nullable=True)
    content_type: Mapped[str] = mapped_column(String(16), nullable=False)
    source_name: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    source_url: Mapped[str] = mapped_column(Text, nullable=False)
    canonical_url: Mapped[str] = mapped_column(String(2048), nullable=False, unique=True)
    published_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True, index=True
    )
    language: Mapped[str] = mapped_column(String(16), nullable=False, index=True)
    author: Mapped[str | None] = mapped_column(String(500), nullable=True)
    collected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    search_keyword: Mapped[str | None] = mapped_column(String(255), nullable=True, index=True)
    source_type: Mapped[str] = mapped_column(String(16), nullable=False, index=True)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    extracted_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    main_image_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    image_source: Mapped[str | None] = mapped_column(String(40), nullable=True)
    content_source: Mapped[str] = mapped_column(
        String(16), nullable=False, default="rss", server_default="rss"
    )
    scraping_status: Mapped[str] = mapped_column(
        String(16), nullable=False, default="pending", server_default="pending"
    )
    last_scraping_attempt: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    scraping_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    extracted_text_complete: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="0"
    )
    publisher_published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    publisher_modified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    publisher_date_precision: Mapped[str] = mapped_column(
        String(16), nullable=False, default="unknown", server_default="unknown"
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )


class ArticleSentiment(Base):
    __tablename__ = 'article_sentiment'
    article_id: Mapped[int] = mapped_column(
        ForeignKey('articles.id', ondelete='CASCADE'), primary_key=True)
    label: Mapped[str] = mapped_column(String(16), index=True)
    confidence: Mapped[float] = mapped_column(Float)
    scores: Mapped[dict] = mapped_column(JSON)
    text_snapshot: Mapped[str] = mapped_column(Text)
    text_scope: Mapped[str] = mapped_column(String(20))
    model_version: Mapped[str] = mapped_column(Text)
    analyzed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ArticleEntity(Base):
    __tablename__ = 'article_entities'
    article_id: Mapped[int] = mapped_column(
        ForeignKey('articles.id', ondelete='CASCADE'), primary_key=True)
    start_char: Mapped[int] = mapped_column(primary_key=True)
    end_char: Mapped[int]
    label: Mapped[str] = mapped_column(String(12), index=True)
    text: Mapped[str] = mapped_column(Text)
    confidence: Mapped[float] = mapped_column(Float)
    normalized_text: Mapped[str] = mapped_column(Text, default='')
    model_version: Mapped[str] = mapped_column(Text, default='')
    analyzed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ArticleAnalysis(Base):
    """A completed NER task may legitimately have zero mentions."""
    __tablename__ = 'article_analysis'
    article_id: Mapped[int] = mapped_column(
        ForeignKey('articles.id', ondelete='CASCADE'), primary_key=True)
    result: Mapped[dict] = mapped_column(JSON)
    text_snapshot: Mapped[str] = mapped_column(Text)


class AnalysisCache(Base):
    __tablename__ = 'analysis_cache'
    cache_key: Mapped[str] = mapped_column(String(64), primary_key=True)
    result: Mapped[dict] = mapped_column(JSON)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)


class DiscoveryCache(Base):
    """Short-lived provider results, separate from collected RSS/website records."""

    __tablename__ = "discovery_cache"
    cache_key: Mapped[str] = mapped_column(String(64), primary_key=True)
    payload: Mapped[str] = mapped_column(Text, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, index=True
    )


class WebEnrichmentCache(Base):
    """Canonical-URL extraction cache with a recoverable, atomic request lease."""

    __tablename__ = "web_enrichment_cache"
    canonical_url: Mapped[str] = mapped_column(String(2048), primary_key=True)
    extracted_text: Mapped[str | None] = mapped_column(Text)
    main_image_url: Mapped[str | None] = mapped_column(Text)
    scraping_status: Mapped[str] = mapped_column(String(16), nullable=False)
    scraping_error: Mapped[str | None] = mapped_column(Text)
    last_scraping_attempt: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    retry_after: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    modified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    date_source: Mapped[str] = mapped_column(String(24), nullable=False, server_default="unknown")
    date_precision: Mapped[str] = mapped_column(
        String(16), nullable=False, server_default="unknown"
    )
    date_is_estimated: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="0")
    date_original_text: Mapped[str | None] = mapped_column(Text)
    date_observed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ArticleImage(Base):
    """Image references issued by article/search responses, including cache-only live news."""
    __tablename__ = 'article_images'
    image_key: Mapped[str] = mapped_column(String(64), primary_key=True)
    article_id: Mapped[int | None] = mapped_column(ForeignKey('articles.id', ondelete='CASCADE'))
    article_url: Mapped[str] = mapped_column(Text)
    image_url: Mapped[str] = mapped_column(Text)
    publisher: Mapped[str] = mapped_column(String(255))
    image_source: Mapped[str | None] = mapped_column(String(40))
    image_hash: Mapped[str | None] = mapped_column(String(64), index=True)
    validation: Mapped[dict] = mapped_column(JSON, default=dict)
    checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class VisionCache(Base):
    __tablename__ = 'vision_cache'
    cache_key: Mapped[str] = mapped_column(String(64), primary_key=True)
    image_hash: Mapped[str] = mapped_column(String(64), index=True)
    model_version: Mapped[str] = mapped_column(String(180))
    result: Mapped[dict] = mapped_column(JSON)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
