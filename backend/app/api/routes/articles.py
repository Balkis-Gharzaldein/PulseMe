"""Article query endpoints."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from fastapi import APIRouter, HTTPException, Query, status

from app.api.deps import SessionDep, SettingsDep
from app.database.repository import ArticleRepository
from app.schemas.article import ArticleListResponse, ArticleOut, SourceType
from app.services.analysis_service import attach_analysis
from app.services.vision_service import attach_visual
from app.utils.dates import ensure_utc

router = APIRouter(prefix="/articles", tags=["articles"])


@router.get(
    "",
    response_model=ArticleListResponse,
    summary="List stored articles with filters and pagination",
)
async def list_articles(
    session: SessionDep,
    settings: SettingsDep,
    q: str | None = Query(default=None, max_length=500, description="Keyword search"),
    source: str | None = Query(default=None, max_length=255),
    source_type: SourceType | None = Query(default=None),
    language: str | None = Query(default=None, max_length=16),
    start_date: datetime | None = Query(default=None),
    end_date: datetime | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    sort_by: Literal["published_at", "collected_at", "created_at", "id"] = Query(
        default="published_at"
    ),
    sort_order: Literal["asc", "desc"] = Query(default="desc"),
) -> ArticleListResponse:
    start = ensure_utc(start_date) if start_date else None
    end = ensure_utc(end_date) if end_date else None
    if start and end and start > end:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="start_date must be before or equal to end_date",
        )

    repository = ArticleRepository(session)
    items, total = await repository.list_articles(
        keyword=q,
        source=source,
        source_type=source_type,
        language=language,
        start_date=start,
        end_date=end,
        page=page,
        page_size=page_size,
        sort_by=sort_by,
        sort_order=sort_order,
    )
    pages = (total + page_size - 1) // page_size if total else 0
    return ArticleListResponse(
        items=await attach_visual(session, await attach_analysis(
            session, [ArticleOut.model_validate(item) for item in items]), settings),
        total=total,
        page=page,
        page_size=page_size,
        pages=pages,
    )


@router.get(
    "/{article_id}",
    response_model=ArticleOut,
    summary="Retrieve one stored article",
)
async def get_article(article_id: int, session: SessionDep, settings: SettingsDep) -> ArticleOut:
    repository = ArticleRepository(session)
    article = await repository.get_by_id(article_id)
    if article is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Article {article_id} not found",
        )
    attached = await attach_analysis(session, [ArticleOut.model_validate(article)])
    return (await attach_visual(session, attached, settings))[0]
