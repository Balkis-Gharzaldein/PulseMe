import os
import sys

from fastapi import APIRouter, Request

from app.api.deps import SessionDep
from app.schemas.vision import VisionRequest, VisionResult
from app.services.resources import get_resources

router = APIRouter(prefix='/vision', tags=['vision'])


@router.get('/status')
async def status(request: Request):
    import psutil

    service = request.app.state.vision_service
    ready, reason = service.readiness()
    resources = get_resources(service.settings).status()
    return dict(ready=ready and service.settings.vision_enabled, reason=reason,
                precision=service.settings.vision_precision, api_model_loaded=False,
                worker_active=resources['active'] == 'vision', child_pid=resources['child_pid'],
                api_pid=os.getpid(), api_rss_mib=psutil.Process().memory_info().rss/1048576,
                api_runtime_imports=[name for name in ('torch', 'onnxruntime', 'cv2', 'PIL')
                                     if name in sys.modules])


@router.post('/analyze', response_model=VisionResult)
async def analyze(body: VisionRequest, request: Request, session: SessionDep):
    return await request.app.state.vision_service.process(session, body.image_key)


@router.post('/validate', response_model=VisionResult)
async def validate(body: VisionRequest, request: Request, session: SessionDep):
    return await request.app.state.vision_service.process(
        session, body.image_key, validate_only=True)
