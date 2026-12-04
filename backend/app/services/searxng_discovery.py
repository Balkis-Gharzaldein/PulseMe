"""Free local SearXNG discovery; returns real publisher URLs and supplied dates only."""

from urllib.parse import urlparse

import httpx

from app.config import Settings
from app.schemas.article import RawArticle, SourceType
from app.schemas.search import SearchArticle, SearchRequest
from app.services.article_enrichment import safe_http_url
from app.services.cleaning_service import CleaningService
from app.services.deduplication_service import build_identity
from app.services.local_services import finish_cleanup, get_local_services, managed_search
from app.services.resources import get_resources
from app.utils.dates import utcnow
from app.utils.image_metadata import search_image
from app.utils.publication_dates import search_publication


class SearxngDiscovery:
    def __init__(self, settings: Settings, *, client: httpx.AsyncClient | None = None,
                 retain_session=False):
        self.settings = settings
        self.client = client
        self.errors: list[str] = []
        self.retain_session = retain_session
        self.session = None

    async def start_session(self):
        if self.session or self.client is not None or not managed_search(self.settings):
            return
        services = get_local_services(self.settings)
        running = await services.available(self.settings.searxng_base_url, '/config')
        slot = get_resources(self.settings).slot('search_running' if running else 'search')
        await slot.__aenter__()
        self.session = slot
        try:
            await services.search_start()
        except BaseException:
            await self.end_session()
            raise

    async def end_session(self):
        if self.session is None:
            return
        slot, self.session = self.session, None
        try:
            await finish_cleanup(get_local_services(self.settings).search_stop)
        finally:
            await slot.__aexit__(None, None, None)

    async def search(self, request: SearchRequest) -> list[SearchArticle]:
        client = self.client or httpx.AsyncClient(trust_env=False)
        query = request.keywords[0]
        if request.match_mode == "phrase":
            query = '"' + query.replace('"', " ") + '"'
        try:
            await self.start_session()
            response = await client.get(
                self.settings.searxng_base_url.rstrip("/") + "/search",
                params={"q": query, "format": "json", "language": "ar", "categories": "news",
                        "time_range": "week" if request.last_week else
                            self.settings.searxng_time_range, "safesearch": 1},
                timeout=self.settings.search_timeout_seconds,
            )
            response.raise_for_status()
            if len(response.content) > self.settings.http_max_response_bytes:
                raise ValueError("SearXNG response exceeds size limit")
            payload = response.json()
            if not isinstance(payload, dict) or not isinstance(payload.get("results"), list):
                raise ValueError("Unexpected SearXNG response")
            if not payload["results"] and payload.get("unresponsive_engines"):
                raise ValueError("All requested search engines were unavailable")
            self.errors = [f"Search engine unavailable: {row[0]}"
                           for row in payload.get("unresponsive_engines", []) if row]
            articles = []
            observed_at = utcnow()
            for item in payload["results"][:self.settings.search_max_external_results]:
                if not isinstance(item, dict):
                    continue
                title, url = item.get("title"), item.get("url")
                if (not isinstance(title, str) or not title.strip() or not isinstance(url, str)
                        or len(url) > 2048 or not safe_http_url(url)):
                    continue
                if any(part in urlparse(url).path for part in ("/category/", "/tag/", "/search/")):
                    continue  # Known listing pages are not individual articles.
                snippet = item.get("content")
                publication = search_publication(item, observed_at)
                image, image_source = search_image(item, self.settings.searxng_base_url)
                raw = CleaningService().clean(RawArticle(
                    title=title, source_name=urlparse(url).hostname.removeprefix("www."),
                    source_url=url, excerpt=snippet if isinstance(snippet, str) else None,
                    published_at=publication.published_at,
                    source_type=SourceType.WEB_SEARCH,
                    main_image_url=image, image_source=image_source,
                ))
                identity = build_identity(raw)
                articles.append(SearchArticle(
                    **raw.model_dump(exclude={"language"}), language=raw.language or "unknown",
                    **publication.model_dump(exclude={"published_at"}),
                    canonical_url=identity.canonical_url, content_hash=identity.content_hash,
                    origin="live", content_source="search_snippet",
                    discovery_query=request.keywords[0],
                ))
            return articles
        finally:
            if not self.retain_session:
                await self.end_session()
            if self.client is None:
                await client.aclose()
