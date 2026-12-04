"""Additive enrichment metadata; original RSS fields remain unchanged."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, field_validator

from app.utils.dates import ensure_utc

ScrapingStatus = Literal["pending", "success", "failed", "skipped"]


class EnrichmentFields(BaseModel):
    extracted_text: str | None = None
    main_image_url: str | None = None
    image_source: str | None = None
    content_source: Literal["rss", "web_scraping"] = "rss"
    scraping_status: ScrapingStatus = "pending"
    last_scraping_attempt: datetime | None = None
    scraping_error: str | None = None
    # Extraction is not proof of completeness, including RSS body content.
    extracted_text_complete: bool = False
    publisher_published_at: datetime | None = None
    publisher_modified_at: datetime | None = None
    publisher_date_precision: str = "unknown"

    @field_validator("last_scraping_attempt", "publisher_published_at", "publisher_modified_at")
    @classmethod
    def _attempt_utc(cls, value: datetime | None) -> datetime | None:
        return ensure_utc(value) if value else None
