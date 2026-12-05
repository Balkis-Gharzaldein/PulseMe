"""Typed contracts shared by cached, archived and interactive NLP results."""
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field


class Sentiment(BaseModel):
    label: Literal['positive', 'neutral', 'negative']
    confidence: float = Field(ge=0, le=1)
    scores: dict[str, float]


class Entity(BaseModel):
    label: Literal['PER', 'ORG', 'LOC', 'MISC']
    text: str
    confidence: float = Field(ge=0, le=1)
    start_char: int = Field(ge=0)
    end_char: int = Field(gt=0)


class EntityGroup(BaseModel):
    label: Literal['PER', 'ORG', 'LOC', 'MISC']
    text: str
    normalized_text: str
    mention_count: int = Field(ge=1)
    confidence: float = Field(ge=0, le=1)
    variants: list[str] = Field(default_factory=list)
    mentions: list[Entity] = Field(default_factory=list)


class AnalysisResult(BaseModel):
    key: str = ''
    fingerprint: str | None = None
    status: Literal['pending', 'success', 'partial', 'analyzed', 'cached', 'failed',
                    'skipped', 'unavailable', 'busy', 'stale'] = 'pending'
    reason: str | None = None
    text_scope: str | None = None
    sentiment: Sentiment | None = None
    entities: list[Entity] = Field(default_factory=list)
    word_entities: list[Entity] | None = None
    entity_groups: list[EntityGroup] = Field(default_factory=list)
    processing_version: str | None = None
    entity_processing: dict[str, int] = Field(default_factory=dict)
    task_errors: dict[str, str] = Field(default_factory=dict)
    model_version: str | None = None
    analyzed_at: datetime | None = None
    input_snapshot: str | None = None
    stored_result: dict[str, Any] | None = None
    result_source: Literal['archive', 'cache', 'inference'] | None = None


class AnalysisItem(BaseModel):
    key: str = Field(min_length=1, max_length=2048)
    title: str = Field(max_length=1000)
    excerpt: str | None = Field(default=None, max_length=4000)
    content: str | None = Field(default=None, max_length=4000)
    extracted_text: str | None = Field(default=None, max_length=4000)
    language: str = Field(default='ar', max_length=16)


class LiveAnalysisRequest(BaseModel):
    items: list[AnalysisItem] = Field(min_length=1, max_length=10)


class LiveAnalysisResponse(BaseModel):
    results: list[AnalysisResult]
