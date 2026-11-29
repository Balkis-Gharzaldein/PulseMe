"""SQLAlchemy ORM models.

The schema deliberately uses portable SQLAlchemy types so the SQLite MVP can
later move to PostgreSQL without redesigning the data model.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import Boolean, CheckConstraint, DateTime, Index, Integer, String, Text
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
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
