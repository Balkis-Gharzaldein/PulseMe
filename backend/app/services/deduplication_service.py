"""Canonical URL generation, content hashing and duplicate detection."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from typing import Protocol
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from app.schemas.article import RawArticle
from app.utils.text import normalize_for_hash

TRACKING_PARAMS = {
    "at_campaign",
    "at_medium",
    "fbclid",
    "gclid",
    "dclid",
    "msclkid",
    "mc_cid",
    "mc_eid",
    "maca",
    "traffic_source",
    "yclid",
    "igshid",
    "spm",
    "s_kwcid",
    "xtor",
    "_ga",
}

TRACKING_PREFIXES = ("utm_",)


@dataclass(frozen=True)
class ArticleIdentity:
    canonical_url: str
    content_hash: str


@dataclass(frozen=True)
class DuplicateCheck:
    is_duplicate: bool
    reason: str | None
    identity: ArticleIdentity


class DuplicateLookup(Protocol):
    async def exists_by_canonical_url(self, canonical_url: str) -> bool: ...

    async def exists_by_content_hash(self, content_hash: str) -> bool: ...


def canonicalize_url(url: str) -> str:
    """Return a stable canonical form of an article URL.

    Fragments, default ports, trailing slashes and known tracking parameters
    are removed.  Query parameters are sorted.  The original URL is always kept
    separately in the database for traceability.
    """

    raw = (url or "").strip()
    if not raw:
        return ""
    parsed = urlsplit(raw)
    if parsed.scheme.lower() not in {"http", "https"} or not parsed.hostname:
        return raw

    scheme = parsed.scheme.lower()
    host = parsed.hostname.lower()
    if ":" in host and not host.startswith("["):
        host = f"[{host}]"
    try:
        port = parsed.port
    except ValueError:
        port = None
    default_port = (scheme == "http" and port == 80) or (scheme == "https" and port == 443)
    netloc = host if not port or default_port else f"{host}:{port}"

    path = parsed.path or "/"
    if len(path) > 1 and path.endswith("/"):
        path = path.rstrip("/")

    query_pairs = []
    for key, value in parse_qsl(parsed.query, keep_blank_values=True):
        lowered = key.lower()
        if lowered in TRACKING_PARAMS or any(lowered.startswith(p) for p in TRACKING_PREFIXES):
            continue
        query_pairs.append((key, value))
    query_pairs.sort(key=lambda pair: (pair[0], pair[1]))
    query = urlencode(query_pairs, doseq=True)

    return urlunsplit((scheme, netloc, path, query, ""))


def compute_content_hash(
    title: str,
    content: str | None,
    excerpt: str | None,
    canonical_url: str,
) -> str:
    """Hash normalised title plus body (or canonical URL for metadata-only items)."""

    body = content or excerpt
    if body:
        material = f"{normalize_for_hash(title)}\n{normalize_for_hash(body)}"
    else:
        material = f"{normalize_for_hash(title)}\n{canonical_url}"
    if not material.strip():
        material = canonical_url
    return hashlib.sha256(material.encode("utf-8")).hexdigest()


def build_identity(raw: RawArticle) -> ArticleIdentity:
    canonical_url = canonicalize_url(raw.source_url)
    content_hash = compute_content_hash(
        raw.title, raw.content, raw.excerpt, canonical_url
    )
    return ArticleIdentity(canonical_url=canonical_url, content_hash=content_hash)


class DeduplicationService:
    """Check duplicates against the current run and persisted articles."""

    def __init__(self, lookup: DuplicateLookup | None = None):
        self.lookup = lookup
        self._seen_urls: set[str] = set()
        self._seen_hashes: set[str] = set()

    def reset(self) -> None:
        self._seen_urls.clear()
        self._seen_hashes.clear()

    async def check(self, identity: ArticleIdentity) -> DuplicateCheck:
        if identity.canonical_url in self._seen_urls:
            return DuplicateCheck(True, "duplicate_url_in_run", identity)
        if identity.content_hash in self._seen_hashes:
            return DuplicateCheck(True, "duplicate_content_in_run", identity)
        if self.lookup is not None:
            if await self.lookup.exists_by_canonical_url(identity.canonical_url):
                return DuplicateCheck(True, "duplicate_url_in_database", identity)
            if await self.lookup.exists_by_content_hash(identity.content_hash):
                return DuplicateCheck(True, "duplicate_content_in_database", identity)
        return DuplicateCheck(False, None, identity)

    def register(self, identity: ArticleIdentity) -> None:
        self._seen_urls.add(identity.canonical_url)
        self._seen_hashes.add(identity.content_hash)
