"""Article schemas shared by collectors, services, repository and API."""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.schemas.analysis import AnalysisResult
from app.schemas.enrichment import EnrichmentFields
from app.schemas.vision import VisionResult
from app.utils.dates import ensure_utc


class SourceType(StrEnum):
    GDELT = "gdelt"
    RSS = "rss"
    WEBSITE = "website"
    WEB_SEARCH = "web_search"


class ContentType(StrEnum):
    FULL = "full"
    EXCERPT = "excerpt"
    METADATA = "metadata"


class RawArticle(BaseModel):
    """Normalised collector output before cleaning and persistence."""

    title: str = Field(min_length=1)
    source_name: str = Field(min_length=1)
    source_url: str = Field(min_length=1)
    content: str | None = None
    excerpt: str | None = None
    published_at: datetime | None = None
    language: str | None = None
    author: str | None = None
    search_keyword: str | None = None
    source_type: SourceType
    content_type: ContentType = ContentType.METADATA
    main_image_url: str | None = None
    image_source: str | None = None

    @field_validator("published_at")
    @classmethod
    def _normalise_date(cls, value: datetime | None) -> datetime | None:
        return ensure_utc(value) if value is not None else None


class ArticleCreate(EnrichmentFields):
    """A cleaned, deduplicated article ready for insertion."""

    title: str
    content: str | None = None
    excerpt: str | None = None
    content_type: ContentType
    source_name: str
    source_url: str
    canonical_url: str
    published_at: datetime | None = None
    language: str
    author: str | None = None
    collected_at: datetime
    search_keyword: str | None = None
    source_type: SourceType
    content_hash: str

    @field_validator("published_at", "collected_at")
    @classmethod
    def _normalise_date(cls, value: datetime | None) -> datetime | None:
        return ensure_utc(value) if value is not None else None


class ArticleOut(EnrichmentFields):
    visual: VisionResult | None = None
    analysis: AnalysisResult | None = None
    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str
    content: str | None
    excerpt: str | None
    content_type: ContentType
    source_name: str
    source_url: str
    canonical_url: str
    published_at: datetime | None
    language: str
    author: str | None
    collected_at: datetime
    search_keyword: str | None
    source_type: SourceType
    content_hash: str
    created_at: datetime

    @field_validator("published_at", "collected_at", "created_at")
    @classmethod
    def _normalise_date(cls, value: datetime | None) -> datetime | None:
        return ensure_utc(value) if value is not None else None


class ArticleListResponse(BaseModel):
    items: list[ArticleOut]
    total: int
    page: int
    page_size: int
    pages: int
