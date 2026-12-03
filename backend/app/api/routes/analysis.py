"""Explicit local analysis; live results are never promoted to archive rows."""
from fastapi import APIRouter, BackgroundTasks, Query, Request
from sqlalchemy import func, select

from app.api.deps import SessionDep
from app.database.connection import get_session_factory
from app.database.models import Article
from app.schemas.analysis import LiveAnalysisRequest, LiveAnalysisResponse
from app.services.managed_nlp import ManagedEngine
from app.services.resources import get_resources

router = APIRouter(prefix='/analysis', tags=['analysis'])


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
    return LiveAnalysisResponse(results=results)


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
