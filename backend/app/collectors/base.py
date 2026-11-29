"""Base collector interface and shared collector types."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime

from app.schemas.article import RawArticle, SourceType
from app.utils.http import HttpClient
from app.utils.text import truncate


class CollectorError(RuntimeError):
    """A collector could not complete a source-level request."""

    def __init__(self, source: str, message: str, errors: list[str] | None = None):
        self.source = source
        self.errors = errors or [message]
        super().__init__(message)


class CollectorNotConfiguredError(CollectorError):
    """A collector is known but has no enabled configuration."""


@dataclass(frozen=True)
class CollectorRequest:
    keywords: list[str]
    start_date: datetime | None = None
    end_date: datetime | None = None
    max_results: int | None = None


@dataclass
class CollectorResult:
    articles: list[RawArticle] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)


class BaseCollector(ABC):
    """Every source adapter returns ``RawArticle`` objects in one format."""

    source_type: SourceType

    def __init__(self, http: HttpClient):
        self.http = http

    @property
    @abstractmethod
    def name(self) -> str: ...

    @abstractmethod
    async def collect(self, request: CollectorRequest) -> CollectorResult: ...

    async def aclose(self) -> None:
        return None

    @staticmethod
    def fallback_title(title: str | None, excerpt: str | None, url: str) -> str:
        cleaned = (title or "").strip()
        if cleaned:
            return truncate(cleaned, 1000) or cleaned
        excerpt_title = truncate((excerpt or "").strip(), 200)
        if excerpt_title:
            return excerpt_title
        return f"Untitled article ({url})"
