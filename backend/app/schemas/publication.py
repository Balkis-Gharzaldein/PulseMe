"""Publication evidence, distinct from modification and discovery timestamps."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, field_validator

from app.utils.dates import ensure_utc


class PublicationFields(BaseModel):
    date_source: Literal["rss", "publisher", "search", "search_relative", "unknown"] = "unknown"
    date_precision: Literal["timestamp", "day", "hour", "minute", "unknown"] = "unknown"
    date_is_estimated: bool = False
    date_original_text: str | None = None
    date_observed_at: datetime | None = None
    modified_at: datetime | None = None

    @field_validator("date_observed_at", "modified_at")
    @classmethod
    def normalize_dates(cls, value):
        return ensure_utc(value) if value else None


class PublicationDate(PublicationFields):
    published_at: datetime | None = None

    @field_validator("published_at")
    @classmethod
    def normalize_published(cls, value):
        return ensure_utc(value) if value else None
