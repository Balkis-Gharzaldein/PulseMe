"""User-facing search; ingestion remains a separate background operation."""

from fastapi import APIRouter

from app.api.deps import SessionDep, SettingsDep
from app.collectors.registry import get_source_infos
from app.schemas.article import SourceType
from app.schemas.collection import SourceInfo
from app.schemas.search import SearchRequest, SearchResponse
from app.services.search_service import SearchService

router = APIRouter(prefix="/search", tags=["search"])


@router.post("", response_model=SearchResponse)
async def search(request: SearchRequest, session: SessionDep, settings: SettingsDep):
    return await SearchService(settings, session).search(request)


@router.get("/sources", response_model=list[SourceInfo])
async def sources(settings: SettingsDep):
    result = [item for item in get_source_infos(settings) if item.source_type != SourceType.GDELT]
    for item in result:
        if item.source_type == SourceType.RSS:
            # Existing archive articles remain searchable even if feeds are disabled.
            item.enabled = item.configured = True
            item.status = "ready"
            item.description = "Search saved RSS articles, refreshed in the background"
    configured = bool(settings.brave_search_api_key.get_secret_value())
    result.append(SourceInfo(
        name="web_search", source_type=SourceType.WEB_SEARCH,
        enabled=configured, configured=configured,
        status="configured" if configured else "requires_setup",
        description="Optional live Arabic news discovery via Brave News Search",
        details={"provider": "Brave News", "live_verified": False},
    ))
    return result
