"""User-facing search; ingestion remains a separate background operation."""

from fastapi import APIRouter, Request

from app.api.deps import SessionDep, SettingsDep
from app.collectors.registry import get_source_infos
from app.schemas.article import SourceType
from app.schemas.collection import SourceInfo
from app.schemas.search import SearchRequest, SearchResponse
from app.services.analysis_service import attach_analysis
from app.services.local_search_health import searxng_available
from app.services.local_services import managed_search
from app.services.search_service import SearchService
from app.services.vision_service import attach_visual

router = APIRouter(prefix="/search", tags=["search"])


@router.post("", response_model=SearchResponse)
async def search(request: SearchRequest, session: SessionDep, settings: SettingsDep,
                 http_request: Request):
    result = await SearchService(settings, session).search(request)
    result.articles = await attach_analysis(session, result.articles,
        http_request.app.state.analysis_worker.engine.version)
    result.articles = await attach_visual(session, result.articles, settings)
    return result


@router.get("/sources", response_model=list[SourceInfo])
async def sources(settings: SettingsDep):
    result = [item for item in get_source_infos(settings) if item.source_type != SourceType.GDELT]
    for item in result:
        if item.source_type == SourceType.RSS:
            # Existing archive articles remain searchable even if feeds are disabled.
            item.enabled = item.configured = True
            item.status = "ready"
            item.description = "Search saved RSS articles, refreshed in the background"
    local = settings.search_provider == "searxng"
    configured = bool(settings.searxng_base_url) if local else bool(
        settings.brave_search_api_key.get_secret_value()
    )
    available = await searxng_available(settings) if local and configured else configured
    result.append(SourceInfo(
        name="web_search", source_type=SourceType.WEB_SEARCH,
        enabled=available or (configured and managed_search(settings)), configured=configured,
        status=("ready" if available and local else "configured" if available else
                 "sleeping" if configured and managed_search(settings) else
                 "offline" if configured else "requires_setup"),
        description="Live Arabic news discovery via local SearXNG" if local else
                    "Arabic news discovery via Brave News Search",
        details={"provider": "SearXNG" if local else "Brave News",
                 "query_expansion_enabled": settings.query_expansion_enabled,
                 "query_expansion_model": settings.ollama_model},
    ))
    return result
