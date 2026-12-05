"""Application configuration loaded from environment variables and .env files."""

from __future__ import annotations

import json
from functools import lru_cache
from typing import Any, Literal
from urllib.parse import urlparse

from pydantic import BaseModel, Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

DEFAULT_RSS_FEEDS: list[dict[str, Any]] = [
    {
        "name": "BBC Arabic",
        "url": "https://feeds.bbci.co.uk/arabic/rss.xml",
        "enabled": True,
    },
    {
        "name": "DW Arabic",
        "url": "https://rss.dw.com/rdf/rss-ar-all",
        "enabled": True,
    },
    {
        "name": "France 24 Arabic",
        "url": "https://www.france24.com/ar/rss",
        "enabled": True,
    },
    {
        "name": "Al Jazeera Arabic",
        "url": (
            "https://www.aljazeera.net/aljazeerarss/"
            "a7c186be-1baa-4bd4-9d80-a84db769f779/"
            "73d0e1b4-532f-45ef-b135-bfdff8b8cab9"
        ),
        "enabled": True,
    },
    {
        "name": "BBC Arabic SciTech",
        "url": "https://feeds.bbci.co.uk/arabic/scienceandtech/rss.xml",
        "enabled": True,
    },
    {
        "name": "DW Arabic Science",
        "url": "https://rss.dw.com/rdf/rss-ar-sci",
        "enabled": True,
    },
    {
        "name": "Tech-WD",
        "url": "https://www.tech-wd.com/wd/feed/",
        "enabled": True,
    },
    {
        "name": "ArabHardware",
        "url": "https://www.arabhardware.net/feed/",
        "enabled": True,
    },
]


def _validate_http_url(value: str) -> str:
    parsed = urlparse(value)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise ValueError(f"URL must be an absolute http(s) URL: {value!r}")
    if parsed.username or parsed.password:
        raise ValueError("URLs must not contain credentials")
    return value


class RssFeedConfig(BaseModel):
    """A single configurable RSS/Atom feed."""

    name: str = Field(min_length=1, max_length=200)
    url: str
    enabled: bool = True

    @field_validator("url")
    @classmethod
    def _check_url(cls, value: str) -> str:
        return _validate_http_url(value.strip())


class WebsiteSourceConfig(BaseModel):
    """Configuration for one permitted news website.

    A source must provide at least one discovery mechanism: ``sitemap_url``,
    ``search_url_template`` or a static ``article_urls`` list.  Extraction
    selectors are optional because structured metadata (JSON-LD/OpenGraph) is
    preferred and used automatically when available.
    """

    name: str = Field(min_length=1, max_length=200)
    base_url: str
    enabled: bool = True
    sitemap_url: str | None = None
    search_url_template: str | None = None
    article_urls: list[str] = Field(default_factory=list)
    article_link_selector: str | None = None
    title_selector: str | None = None
    content_selector: str | None = None
    date_selector: str | None = None
    author_selector: str | None = None
    max_articles: int | None = Field(default=None, ge=1, le=50)

    @field_validator("base_url")
    @classmethod
    def _check_base_url(cls, value: str) -> str:
        return _validate_http_url(value.strip())

    @field_validator("sitemap_url")
    @classmethod
    def _check_sitemap_url(cls, value: str | None) -> str | None:
        if value is None or not value.strip():
            return None
        return _validate_http_url(value.strip())

    @field_validator("search_url_template")
    @classmethod
    def _check_search_template(cls, value: str | None) -> str | None:
        if value is None or not value.strip():
            return None
        value = value.strip()
        _validate_http_url(value.replace("{keyword}", "keyword"))
        if "{keyword}" not in value:
            raise ValueError("search_url_template must contain the {keyword} placeholder")
        return value

    @field_validator("article_urls")
    @classmethod
    def _check_article_urls(cls, value: list[str]) -> list[str]:
        return [_validate_http_url(item.strip()) for item in value if item.strip()]

    @model_validator(mode="after")
    def _check_discovery(self) -> WebsiteSourceConfig:
        if not (self.sitemap_url or self.search_url_template or self.article_urls):
            raise ValueError(
                "website source must configure sitemap_url, search_url_template or article_urls"
            )
        return self


class Settings(BaseSettings):
    """Runtime settings.

    Complex list-like settings are stored as JSON strings so that operators can
    configure them from a single ``.env`` file without custom parsing rules.
    """

    model_config = SettingsConfigDict(
        env_file=(".env", "backend/.env"),
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    app_name: str = "PulseMe"
    environment: str = "development"
    debug: bool = False
    api_prefix: str = "/api/v1"

    database_url: str = "sqlite+aiosqlite:///./pulseme.db"

    log_level: str = "INFO"
    log_json: bool = True

    http_timeout_seconds: float = Field(default=20.0, gt=0)
    http_connect_timeout_seconds: float = Field(default=5.0, gt=0)
    http_max_retries: int = Field(default=2, ge=0, le=5)
    http_backoff_seconds: float = Field(default=1.0, ge=0)
    http_max_response_bytes: int = Field(default=5_000_000, ge=1024)
    http_user_agent: str = (
        "PulseMeBot/0.1 (+https://example.com/pulseme; contact: admin@example.com)"
    )
    collection_max_concurrency: int = Field(default=3, ge=1, le=10)
    collection_max_fresh_articles: int = Field(default=200, ge=1, le=500)
    collection_max_fresh_content_chars: int = Field(default=20_000, ge=500)
    cors_allow_origins: str = "http://localhost:3000,http://127.0.0.1:3000"

    default_sources: str = "rss"

    gdelt_enabled: bool = False
    gdelt_base_url: str = "https://api.gdeltproject.org/api/v2/doc/doc"
    gdelt_max_records: int = Field(default=50, ge=1, le=250)
    gdelt_timespan: str = "7d"
    gdelt_sort: str = "datedesc"
    gdelt_request_delay_seconds: float = Field(default=5.0, ge=0)
    gdelt_connect_timeout_seconds: float = Field(default=20.0, gt=0)
    gdelt_max_retries: int = Field(default=1, ge=0, le=5)
    gdelt_cooldown_seconds: float = Field(default=600.0, ge=0)

    rss_feeds: str = json.dumps(DEFAULT_RSS_FEEDS, ensure_ascii=False)
    rss_max_items_per_feed: int = Field(default=50, ge=1, le=200)

    enrichment_enabled: bool = True
    # Exact hosts only. Add publishers only after reviewing their policies.
    enrichment_allowed_domains: str = "tech-wd.com,www.tech-wd.com"
    enrichment_max_articles_per_run: int = Field(default=20, ge=1, le=200)
    enrichment_timeout_seconds: float = Field(default=15.0, gt=0, le=120)
    enrichment_request_delay_seconds: float = Field(default=3.0, ge=1)
    enrichment_retry_hours: float = Field(default=24.0, ge=1)
    enrichment_min_text_chars: int = Field(default=200, ge=50)
    enrichment_max_response_bytes: int = Field(default=3_000_000, ge=1024)

    @property
    def enrichment_domain_list(self) -> list[str]:
        return [host.rstrip(".") for host in _split_csv(self.enrichment_allowed_domains)]

    website_sources: str = "[]"
    website_max_articles: int = Field(default=5, ge=1, le=50)
    website_respect_robots: bool = True
    website_robots_fail_open: bool = False

    # An empty keyword list means broad RSS ingestion, not an empty web query.
    scheduler_enabled: bool = True
    scheduler_interval_minutes: int = Field(default=15, ge=1)
    scheduler_keywords: str = "[]"
    scheduler_sources: str = "rss"
    scheduler_run_on_start: bool = True
    scheduler_timezone: str = "UTC"

    brave_search_api_key: SecretStr = SecretStr("")
    search_timeout_seconds: float = Field(default=10, gt=0, le=30)
    search_max_external_results: int = Field(default=20, ge=1, le=50)
    search_provider: Literal["searxng", "brave"] = "searxng"
    searxng_base_url: str = "http://localhost:8888"
    searxng_time_range: Literal["day", "month", "year", ""] = "month"
    search_max_queries: int = Field(default=3, ge=1, le=5)
    search_cache_seconds: int = Field(default=300, ge=0, le=3600)
    query_expansion_enabled: bool = True
    analysis_enabled: bool = True
    # Benchmarked: FP32 retained a missed PER and had a lower loading peak.
    analysis_quantize: bool = False
    analysis_torch_threads: int = Field(default=2, ge=1, le=8)
    analysis_batch_size: int = Field(default=2, ge=1, le=8)
    analysis_max_tokens: int = Field(default=256, ge=32, le=512)
    analysis_warmup_on_start: bool = False
    resource_strict_mode: bool = True
    resource_reserve_mb: int = Field(default=512, ge=256)
    resource_nlp_peak_mb: int = Field(default=768, ge=256)
    resource_qwen_peak_mb: int = Field(default=768, ge=256)
    resource_search_peak_mb: int = Field(default=1152, ge=128)
    resource_queue_seconds: float = Field(default=30, ge=0, le=60)
    resource_worker_seconds: float = Field(default=90, ge=5, le=120)
    vision_enabled: bool = True
    vision_precision: Literal['fp32', 'int8'] = 'fp32'
    resource_vision_peak_mb: int = Field(default=768, ge=256)
    vision_worker_seconds: float = Field(default=45, ge=5, le=60)
    vision_max_bytes: int = Field(default=5000000, ge=10000, le=10000000)
    vision_max_pixels: int = Field(default=12000000, ge=1000000, le=20000000)
    vision_threads: int = Field(default=2, ge=1, le=4)
    vision_cache_hours: int = Field(default=72, ge=1, le=168)
    vision_url_check_hours: int = Field(default=24, ge=1, le=72)
    vision_sentiment_margin: float = Field(default=.015, ge=0, le=1)
    vision_theme_threshold: float = Field(default=.23, ge=0, le=1)
    vision_theme_margin: float = Field(default=.01, ge=0, le=1)
    vision_scene_threshold: float = Field(default=.23, ge=0, le=1)
    vision_scene_margin: float = Field(default=.015, ge=0, le=1)
    vision_preprocessing: Literal['center_crop', 'letterbox'] = 'center_crop'
    vision_face_strategy: Literal['baseline', 'adaptive'] = 'adaptive'
    local_services_managed: bool = True
    local_service_startup_seconds: float = Field(default=20, ge=1, le=60)
    analysis_min_available_mb: int = Field(default=512, ge=128)
    analysis_max_private_mb: int = Field(default=2300, ge=512)
    analysis_interval_minutes: int = Field(default=10, ge=1)
    analysis_run_budget_seconds: int = Field(default=60, ge=1, le=600)
    analysis_max_articles_per_run: int = Field(default=30, ge=1, le=1000)
    ollama_base_url: str = "http://127.0.0.1:11434"
    ollama_model: str = "qwen2.5:0.5b"
    query_expansion_timeout_seconds: float = Field(default=20, gt=0, le=30)
    query_expansion_max_queries: int = Field(default=2, ge=0, le=3)
    search_enrichment_max_pages: int = Field(default=2, ge=0, le=5)
    search_enrichment_timeout_seconds: float = Field(default=10, gt=0, le=30)

    @property
    def rss_feed_configs(self) -> list[RssFeedConfig]:
        return self._parse_model_list(self.rss_feeds, RssFeedConfig, "RSS_FEEDS")

    @property
    def website_source_configs(self) -> list[WebsiteSourceConfig]:
        return self._parse_model_list(
            self.website_sources, WebsiteSourceConfig, "WEBSITE_SOURCES"
        )

    @property
    def enabled_rss_feeds(self) -> list[RssFeedConfig]:
        return [feed for feed in self.rss_feed_configs if feed.enabled]

    @property
    def enabled_website_sources(self) -> list[WebsiteSourceConfig]:
        return [source for source in self.website_source_configs if source.enabled]

    @property
    def default_source_names(self) -> list[str]:
        return _split_csv(self.default_sources)

    @property
    def scheduler_keyword_list(self) -> list[str]:
        return self._parse_string_list(self.scheduler_keywords, "SCHEDULER_KEYWORDS")

    @property
    def scheduler_source_list(self) -> list[str]:
        return _split_csv(self.scheduler_sources)

    @property
    def cors_origin_list(self) -> list[str]:
        return _split_csv_keep_case(self.cors_allow_origins)

    @property
    def supported_sources(self) -> list[str]:
        return ["gdelt", "rss", "website"]

    @property
    def enabled_sources(self) -> list[str]:
        sources: list[str] = []
        if self.gdelt_enabled:
            sources.append("gdelt")
        if self.enabled_rss_feeds:
            sources.append("rss")
        if self.enabled_website_sources:
            sources.append("website")
        return sources

    @staticmethod
    def _parse_model_list(raw: str, model: type[BaseModel], field_name: str) -> list[Any]:
        data = _load_json(raw, field_name)
        if not isinstance(data, list):
            raise ValueError(f"{field_name} must be a JSON array")
        return [model.model_validate(item) for item in data]

    @staticmethod
    def _parse_string_list(raw: str, field_name: str) -> list[str]:
        stripped = raw.strip()
        if not stripped:
            return []
        if stripped.startswith("["):
            data = _load_json(stripped, field_name)
            if not isinstance(data, list) or not all(isinstance(item, str) for item in data):
                raise ValueError(f"{field_name} must be a JSON array of strings")
            return [item.strip() for item in data if item.strip()]
        return _split_csv(stripped)


def _load_json(raw: str, field_name: str) -> Any:
    try:
        return json.loads(raw)
    except (json.JSONDecodeError, TypeError) as exc:
        raise ValueError(f"{field_name} must contain valid JSON: {exc}") from exc


def _split_csv(raw: str) -> list[str]:
    return [item.strip().lower() for item in raw.split(",") if item.strip()]


def _split_csv_keep_case(raw: str) -> list[str]:
    return [item.strip() for item in raw.split(",") if item.strip()]


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
