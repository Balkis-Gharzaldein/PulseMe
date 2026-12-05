"""Image availability and visual interpretations are independent of Arabic NLP."""
from typing import Any

from pydantic import BaseModel, Field


class VisionResult(BaseModel):
    status: str = 'pending'
    reason: str | None = None
    image_key: str | None = None
    image_hash: str | None = None
    image_source: str | None = None
    validation: dict[str, Any] = Field(default_factory=dict)
    sentiment: str | None = None
    similarities: dict[str, float] = Field(default_factory=dict)
    themes: list[str] = Field(default_factory=list)
    theme_scores: dict[str, float] = Field(default_factory=dict)
    image_type: str | None = None
    image_type_scores: dict[str, float] = Field(default_factory=dict)
    suitable: bool | None = None
    face_count: int | None = None
    face_status: str = 'not_run'
    model_version: str | None = None
    metrics: dict[str, Any] = Field(default_factory=dict)
    thresholds_provisional: bool = True
    scene: str | None = None
    scene_scores: dict[str, float] = Field(default_factory=dict)
    model_info: dict[str, Any] = Field(default_factory=dict)
    preprocessing: dict[str, Any] = Field(default_factory=dict)
    face_detector: dict[str, Any] = Field(default_factory=dict)
    timings: dict[str, float] = Field(default_factory=dict)
    decision_policy: dict[str, Any] = Field(default_factory=dict)
    sentiment_ranking: list[str] = Field(default_factory=list)
    analyzed_at: str | None = None


class VisionRequest(BaseModel):
    image_key: str = Field(min_length=64, max_length=64, pattern=r'^[a-f0-9]+$')
