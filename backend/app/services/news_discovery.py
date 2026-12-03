"""Optional Brave News discovery. Provider snippets are never labelled full text."""

from urllib.parse import urlencode, urlparse

from app.config import Settings
from app.schemas.article import RawArticle, SourceType
from app.schemas.search import SearchArticle, SearchRequest
from app.services.cleaning_service import CleaningService
from app.services.deduplication_service import build_identity
from app.utils.http import HttpClient, SourceParseError
from app.utils.publication_dates import reported_date

BRAVE_NEWS_URL = "https://api.search.brave.com/res/v1/news/search"


class BraveNewsDiscovery:
    def __init__(self, settings: Settings, http: HttpClient):
        self.settings = settings
        self.http = http

    async def search(self, request: SearchRequest) -> list[SearchArticle]:
        # One provider call per search; an alternative chip is an explicit OR.
        terms = [keyword.replace('"', " ").strip() for keyword in request.keywords]
        query = " OR ".join(
            f'"{term}"' if request.match_mode == "phrase" else f"({term})"
            for term in terms
        )
        params = {"q": query, "search_lang": "ar", "country": "ALL",
                  "count": min(request.max_results, self.settings.search_max_external_results)}
        if request.last_week:
            params["freshness"] = "pw"
        payload = await self.http.get_json(
            f"{BRAVE_NEWS_URL}?{urlencode(params)}",
            headers={"X-Subscription-Token": self.settings.brave_search_api_key.get_secret_value()},
            max_retries=0,
        )
        if not isinstance(payload, dict) or not isinstance(payload.get("results"), list):
            raise SourceParseError("Brave News returned an unexpected response")
        articles = []
        cleaning = CleaningService()
        for item in payload["results"][: self.settings.search_max_external_results]:
            if not isinstance(item, dict):
                continue
            url = item.get("url")
            title = item.get("title")
            if not isinstance(url, str) or not isinstance(title, str) or not title.strip():
                continue
            parsed = urlparse(url)
            if (parsed.scheme not in {"http", "https"} or not parsed.hostname
                    or parsed.username or parsed.password):
                continue
            description = item.get("description")
            publication = reported_date(item.get("page_age"), "search")
            raw = cleaning.clean(RawArticle(
                title=title, source_name=parsed.hostname.removeprefix("www."),
                source_url=url, excerpt=description if isinstance(description, str) else None,
                published_at=publication.published_at,
                source_type=SourceType.WEB_SEARCH,
            ))
            identity = build_identity(raw)
            articles.append(SearchArticle(
                **raw.model_dump(exclude={"language"}), language=raw.language or "unknown",
                **publication.model_dump(exclude={"published_at"}),
                canonical_url=identity.canonical_url, content_hash=identity.content_hash,
                origin="live",
            ))
        return articles
