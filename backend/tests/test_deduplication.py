from __future__ import annotations

import pytest

from app.schemas.article import RawArticle, SourceType
from app.services.deduplication_service import (
    ArticleIdentity,
    DeduplicationService,
    build_identity,
    canonicalize_url,
    compute_content_hash,
)


def test_canonicalize_removes_tracking_fragment_and_trailing_slash() -> None:
    url = (
        "HTTPS://Example.COM:443/news/article/?utm_source=rss&b=2&a=1"
        "&at_medium=RSS&traffic_source=rss#comments"
    )
    assert canonicalize_url(url) == "https://example.com/news/article?a=1&b=2"


def test_canonicalize_keeps_non_tracking_query_parameters() -> None:
    url = "https://example.com/news?id=42&page=2&utm_campaign=x"
    assert canonicalize_url(url) == "https://example.com/news?id=42&page=2"


def test_content_hash_ignores_whitespace_and_punctuation() -> None:
    first = compute_content_hash("عنوان", "محتوى المقال.", None, "https://example.com/a")
    second = compute_content_hash("  عنوان ", "محتوى   المقال", None, "https://example.com/b")
    assert first == second


def test_metadata_only_hash_depends_on_url() -> None:
    first = compute_content_hash("Same title", None, None, "https://example.com/a")
    second = compute_content_hash("Same title", None, None, "https://example.com/b")
    assert first != second


def test_build_identity_canonicalises_url_and_hashes_content() -> None:
    raw = RawArticle(
        title="عنوان",
        content="محتوى",
        source_name="Test",
        source_url="https://example.com/a?utm_source=x",
        source_type=SourceType.RSS,
    )
    identity = build_identity(raw)
    assert identity.canonical_url == "https://example.com/a"
    assert len(identity.content_hash) == 64


class FakeLookup:
    def __init__(self, urls: set[str] | None = None, hashes: set[str] | None = None):
        self.urls = urls or set()
        self.hashes = hashes or set()

    async def exists_by_canonical_url(self, canonical_url: str) -> bool:
        return canonical_url in self.urls

    async def exists_by_content_hash(self, content_hash: str) -> bool:
        return content_hash in self.hashes


@pytest.mark.asyncio
async def test_in_run_duplicate_detection() -> None:
    service = DeduplicationService()
    identity = ArticleIdentity("https://example.com/a", "hash")
    assert not (await service.check(identity)).is_duplicate
    service.register(identity)
    duplicate = await service.check(identity)
    assert duplicate.is_duplicate
    assert duplicate.reason == "duplicate_url_in_run"


@pytest.mark.asyncio
async def test_database_duplicate_detection() -> None:
    lookup = FakeLookup(urls={"https://example.com/a"})
    service = DeduplicationService(lookup)
    duplicate = await service.check(ArticleIdentity("https://example.com/a", "hash"))
    assert duplicate.is_duplicate
    assert duplicate.reason == "duplicate_url_in_database"


@pytest.mark.asyncio
async def test_content_hash_duplicate_across_different_urls() -> None:
    lookup = FakeLookup(hashes={"same-hash"})
    service = DeduplicationService(lookup)
    duplicate = await service.check(ArticleIdentity("https://example.com/new", "same-hash"))
    assert duplicate.is_duplicate
    assert duplicate.reason == "duplicate_content_in_database"
