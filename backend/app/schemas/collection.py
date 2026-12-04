"""Collection request/response schemas."""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.schemas.analysis import AnalysisResult
from app.schemas.article import ContentType, SourceType
from app.schemas.enrichment import EnrichmentFields
from app.schemas.vision import VisionResult
from app.utils.dates import ensure_utc


class CollectionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    keywords: list[str] = Field(min_length=1, max_length=10)
    sources: list[SourceType] = Field(default_factory=list)
    start_date: datetime | None = None
    end_date: datetime | None = None
    max_results_per_source: int | None = Field(default=None, ge=1, le=200)

    @field_validator("keywords")
    @classmethod
    def _clean_keywords(cls, values: list[str]) -> list[str]:
        cleaned: list[str] = []
        seen: set[str] = set()
        for value in values:
            keyword = value.strip()
            if not keyword:
                continue
            if len(keyword) > 200:
                raise ValueError("each keyword must be at most 200 characters")
            key = keyword.casefold()
            if key not in seen:
                seen.add(key)
                cleaned.append(keyword)
        if not cleaned:
            raise ValueError("at least one non-empty keyword is required")
        return cleaned

    @field_validator("sources")
    @classmethod
    def _unique_sources(cls, values: list[SourceType]) -> list[SourceType]:
        seen: set[SourceType] = set()
        result: list[SourceType] = []
        for value in values:
            if value not in seen:
                seen.add(value)
                result.append(value)
        return result

    @field_validator("start_date", "end_date")
    @classmethod
    def _normalise_dates(cls, value: datetime | None) -> datetime | None:
        return ensure_utc(value) if value is not None else None

    @model_validator(mode="after")
    def _validate_range(self) -> CollectionRequest:
        if self.start_date and self.end_date and self.start_date > self.end_date:
            raise ValueError("start_date must be before or equal to end_date")
        return self


class RssArchiveRequest(CollectionRequest):
    """Internal-only broad ingestion; the public collect API still needs keywords."""

    keywords: list[str] = Field(default_factory=list, max_length=10)
    sources: list[SourceType] = Field(default_factory=lambda: [SourceType.RSS])

    @field_validator("keywords")
    @classmethod
    def _clean_keywords(cls, values: list[str]) -> list[str]:
        return CollectionRequest._clean_keywords(values) if values else []

    @model_validator(mode="after")
    def _rss_only(self) -> RssArchiveRequest:
        if self.sources != [SourceType.RSS]:
            raise ValueError("Broad ingestion is only supported for RSS")
        return self


class SourceRunStatus(StrEnum):
    SUCCESS = "success"
    PARTIAL = "partial"
    FAILED = "failed"
    SKIPPED = "skipped"


class CollectionRunStatus(StrEnum):
    COMPLETED = "completed"
    PARTIAL = "partial"
    FAILED = "failed"
    ALREADY_RUNNING = "already_running"


class FreshArticle(EnrichmentFields):
    """An article freshly retrieved from the internet during this collection run.

    The item is display-ready and is returned regardless of whether it was newly
    stored or already existed in the database.  ``id`` is populated only when the
    article was persisted during this run; ``is_new`` reflects that same fact.
    """

    id: int | None = None
    analysis: AnalysisResult | None = None
    visual: VisionResult | None = None
    is_new: bool = False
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
    search_keyword: str | None = None
    source_type: SourceType
    content_hash: str

    @field_validator("published_at")
    @classmethod
    def _normalise_date(cls, value: datetime | None) -> datetime | None:
        return ensure_utc(value) if value is not None else None


class SourceResult(BaseModel):
    source: str
    source_type: SourceType
    status: SourceRunStatus
    retrieved: int = 0
    stored: int = 0
    duplicates: int = 0
    skipped: int = 0
    errors: list[str] = Field(default_factory=list)
    duration_seconds: float = 0.0


class CollectionSummary(BaseModel):
    status: CollectionRunStatus
    keywords: list[str]
    retrieved_count: int = 0
    stored_count: int = 0
    duplicate_count: int = 0
    failed_source_count: int = 0
    skipped_source_count: int = 0
    source_results: list[SourceResult] = Field(default_factory=list)
    fresh_articles: list[FreshArticle] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)
    started_at: datetime
    finished_at: datetime
    duration_seconds: float


class SourceInfo(BaseModel):
    name: str
    source_type: SourceType
    enabled: bool
    configured: bool
    status: str
    description: str
    limitations: list[str] = Field(default_factory=list)
    details: dict[str, object] = Field(default_factory=dict)
