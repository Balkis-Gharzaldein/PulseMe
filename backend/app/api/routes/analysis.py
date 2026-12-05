"""Explicit local analysis; live results are never promoted to archive rows."""
import asyncio

from fastapi import APIRouter, BackgroundTasks, HTTPException, Query, Request
from sqlalchemy import func, select

from app.api.deps import SessionDep
from app.database.connection import get_session_factory
from app.database.models import Article
from app.schemas.analysis import (
    AnalysisItem,
    AnalysisResult,
    LiveAnalysisRequest,
    LiveAnalysisResponse,
)
from app.services.analysis_service import (
    analyze_article,
    prepare,
    read_article_analysis,
    read_live_analysis,
)
from app.services.managed_nlp import ManagedEngine
from app.services.resources import get_resources

router = APIRouter(prefix='/analysis', tags=['analysis'])


@router.get('/article/{article_id}', response_model=AnalysisResult)
async def read_selected(article_id: int, request: Request, session: SessionDep):
    article = await session.get(Article, article_id)
    if article is None:
        raise HTTPException(status_code=404, detail='Article not found')
    return await read_article_analysis(
        session, article, request.app.state.analysis_worker.engine.version)


@router.post('/article/{article_id}', response_model=AnalysisResult)
async def analyze_selected(article_id: int, request: Request, session: SessionDep):
    article = await session.get(Article, article_id)
    if article is None:
        raise HTTPException(status_code=404, detail='Article not found')
    try:
        async with asyncio.timeout(110):
            return await analyze_article(session, article, request.app.state.analysis_worker)
    except TimeoutError:
        return dict(key=str(article_id), status='busy', reason='analysis_timeout')


@router.post('/live/read', response_model=AnalysisResult)
async def read_live(body: AnalysisItem, request: Request, session: SessionDep):
    return await read_live_analysis(session, body, request.app.state.analysis_worker.engine.version)


@router.get('/status')
async def status(request: Request, session: SessionDep):
    worker = request.app.state.analysis_worker
    counts = dict((await session.execute(select(
        Article.analysis_status, func.count()).group_by(Article.analysis_status))).all())
    resources = get_resources(worker.settings).status()
    return dict(status=worker.engine.status, reason=worker.engine.reason or resources['reason'],
                archive_counts=counts, archive_running=worker.archive_lock.locked(),
                archive_progress=worker.archive_progress,
                model_version=worker.engine.version, cache_hours=72,
                device='cpu', quantized=worker.settings.analysis_quantize,
                resources=resources,
                model_metrics=worker.engine.metrics if isinstance(worker.engine, ManagedEngine)
                else [])


@router.post('/live', response_model=LiveAnalysisResponse)
async def live(body: LiveAnalysisRequest, request: Request, session: SessionDep):
    worker = request.app.state.analysis_worker
    results = await worker.analyze(session, body.items)
    # Cache hits never load models. Explicit requests may retry a previously deferred warmup.
    if worker.settings.analysis_enabled and any(r['status'] == 'unavailable' for r in results):
        await worker.warm()
        results = await worker.analyze(session, body.items)
    snapshots = []
    for item, result in zip(body.items, results, strict=True):
        snapshots.append(dict(result, input_snapshot=prepare(item)[0],
            result_source='cache' if result['status'] == 'cached' else 'inference'))
    return LiveAnalysisResponse(results=snapshots)


@router.post('/archive', status_code=202)
async def archive(request: Request, background: BackgroundTasks,
                  limit: int = Query(default=1000, ge=1, le=10000),
                  budget: int = Query(default=120, ge=1, le=600)):
    worker = request.app.state.analysis_worker
    if worker.archive_lock.locked() or worker.engine.status not in {'ready', 'idle'}:
        return dict(status='busy' if worker.archive_lock.locked() else 'unavailable',
                    reason=worker.engine.reason)
    background.add_task(worker.archive, get_session_factory(), limit, budget)
    return dict(status='accepted', limit=limit, budget=budget)
