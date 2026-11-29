"""Search contract: archive results and optional live news discovery."""

from typing import Literal

from pydantic import BaseModel, Field, field_validator

from app.schemas.collection import CollectionRequest, FreshArticle, SourceResult

SearchSource = Literal["rss", "website", "web_search"]


class SearchRequest(BaseModel):
    keywords: list[str] = Field(min_length=1, max_length=10)
    sources: list[SearchSource] = Field(default_factory=lambda: ["rss", "web_search"])
    match_mode: Literal["topic", "phrase"] = "topic"
    max_results: int = Field(default=100, ge=1, le=200)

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


class SearchArticle(FreshArticle):
    origin: Literal["archive", "live"]
    relevance_score: float = 0
    matched_in: Literal["title", "excerpt", "content", "none"] = "none"


class SearchResponse(BaseModel):
    status: Literal["completed", "partial", "failed"]
    keywords: list[str]
    articles: list[SearchArticle] = Field(default_factory=list)
    source_results: list[SourceResult] = Field(default_factory=list)
    archive_refreshing: bool = False
    duration_seconds: float
