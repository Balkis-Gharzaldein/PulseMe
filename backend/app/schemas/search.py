"""Search contract: archive results and optional live news discovery."""

from typing import Literal

from pydantic import BaseModel, Field, field_validator

from app.schemas.collection import CollectionRequest, FreshArticle, SourceResult
from app.schemas.publication import PublicationFields

SearchSource = Literal["rss", "website", "web_search"]


class SearchRequest(BaseModel):
    topic: str | None = Field(default=None, min_length=1, max_length=200)
    keywords: list[str] = Field(min_length=1, max_length=10)
    sources: list[SearchSource] = Field(default_factory=lambda: ["rss", "web_search"])
    match_mode: Literal["topic", "phrase"] = "topic"
    max_results: int = Field(default=100, ge=1, le=200)
    expand_query: bool = True
    last_week: bool = False

    @field_validator("topic")
    @classmethod
    def clean_topic(cls, value: str | None) -> str | None:
        if value is not None and not value.strip():
            raise ValueError("Topic must not be blank")
        return value.strip() if value is not None else None

    @field_validator("keywords")
    @classmethod
    def clean_keywords(cls, values: list[str]) -> list[str]:
        return CollectionRequest._clean_keywords(values)

    @field_validator("sources")
    @classmethod
    def clean_sources(cls, values: list[SearchSource]) -> list[SearchSource]:
        if not values:
            raise ValueError("Select at least one search source")
        return list(dict.fromkeys(values))


class SearchArticle(FreshArticle, PublicationFields):
    origin: Literal["archive", "live"]
    relevance_score: float = 0
    matched_in: Literal["title", "excerpt", "content", "none"] = "none"
    content_source: Literal["rss", "web_scraping", "search_snippet"] = "search_snippet"
    matched_query: str | None = None
    discovery_query: str | None = None


class ExpansionResult(BaseModel):
    status: Literal["used", "disabled", "skipped", "unavailable", "no_suggestions"]
    queries: list[str] = Field(default_factory=list)
    reason: str | None = None
    cached: bool = False


class SearchResponse(BaseModel):
    status: Literal["completed", "partial", "failed"]
    keywords: list[str]
    articles: list[SearchArticle] = Field(default_factory=list)
    source_results: list[SourceResult] = Field(default_factory=list)
    archive_refreshing: bool = False
    archive_broadened: bool = False
    last_week: bool = False
    duration_seconds: float
    original_topic: str = ""
    queries_used: list[str] = Field(default_factory=list)
    expansion: ExpansionResult = Field(default_factory=lambda: ExpansionResult(status="disabled"))
    discovery_cache_hit: bool = False
    enrichment_counts: dict[str, int] = Field(default_factory=dict)
