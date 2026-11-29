"""Ingestion endpoints."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, status

from app.api.deps import CollectionServiceDep, SettingsDep
from app.collectors.registry import get_source_infos
from app.schemas.collection import (
    CollectionRequest,
    CollectionSummary,
    RssArchiveRequest,
    SourceInfo,
)
from app.services.collection_service import CollectionInProgressError

router = APIRouter(prefix="/ingestion", tags=["ingestion"])


@router.post("/rss/refresh", response_model=CollectionSummary)
async def refresh_rss(service: CollectionServiceDep) -> CollectionSummary:
    """Refresh all RSS topics without requiring a user search."""
    try:
        return await service.collect(RssArchiveRequest())
    except CollectionInProgressError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.post(
    "/collect",
    response_model=CollectionSummary,
    summary="Run a collection operation",
)
async def collect(
    request: CollectionRequest,
    service: CollectionServiceDep,
) -> CollectionSummary:
    try:
        return await service.collect(request)
    except CollectionInProgressError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc


@router.get(
    "/sources",
    response_model=list[SourceInfo],
    summary="List supported and configured data sources",
)
async def list_sources(settings: SettingsDep) -> list[SourceInfo]:
    return get_source_infos(settings)
