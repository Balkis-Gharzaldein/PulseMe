import pytest
from sqlalchemy import func, select

from app.database.models import Article, ArticleImage, VisionCache
from app.schemas.search import SearchArticle
from app.services.vision_service import VisionService, attach_visual


def article(url='https://example.com/story', image='https://cdn.example.com/photo.jpg'):
    return SearchArticle(title='خبر', source_name='Example', source_url=url, canonical_url=url,
        content_hash=url, language='ar', source_type='web_search', origin='live',
        content_type='metadata', main_image_url=image, image_source='search_thumbnail')


@pytest.mark.asyncio
async def test_issued_references_cache_and_duplicate_image_no_live_article_insert(
    session, settings, monkeypatch
):
    service = VisionService(settings)
    monkeypatch.setattr(service, 'readiness', lambda: (True, None))
    calls = []

    async def fetch(*args):
        return b'identical-image-bytes', 'image/jpeg'

    async def child(*args):
        calls.append(True)
        return dict(status='analyzed', validation=dict(status='valid', width=640, height=480),
            similarities=dict(positive=.2, neutral=.3, negative=.1), face_count=0,
            face_status='success', suitable=True)

    monkeypatch.setattr('app.services.vision_service.fetch_image', fetch)
    monkeypatch.setattr(service, 'run_child', child)
    first, second = await attach_visual(session, [article(), article('https://example.com/two')],
                                         settings)
    a = await service.process(session, first.visual.image_key)
    b = await service.process(session, second.visual.image_key)
    assert a['status'] == 'analyzed' and b['status'] == 'cached'
    assert a['image_hash'] == b['image_hash'] and len(calls) == 1
    monkeypatch.setattr(service, 'readiness', lambda: (False, 'vision_models_missing'))
    again = await service.process(session, first.visual.image_key)
    assert again['status'] == 'cached' and len(calls) == 1
    assert await session.scalar(select(func.count()).select_from(Article)) == 0
    assert await session.scalar(select(func.count()).select_from(ArticleImage)) == 2
    assert await session.scalar(select(func.count()).select_from(VisionCache)) == 1


@pytest.mark.asyncio
async def test_unissued_url_reference_cannot_be_fetched(session, settings, monkeypatch):
    async def unexpected(*args):
        pytest.fail('unknown reference must not fetch any URL')

    monkeypatch.setattr('app.services.vision_service.fetch_image', unexpected)
    result = await VisionService(settings).process(session, '0'*64)
    assert result['status'] == 'missing'


@pytest.mark.asyncio
async def test_missing_image_not_covered_and_validation_failure_preserved(session, settings,
                                                                        monkeypatch):
    from app.services.image_fetch import ImageFetchError

    missing, = await attach_visual(session, [article(image=None)], settings)
    assert missing.visual.status == 'missing'
    issued, = await attach_visual(session, [article()], settings)

    async def denied(*args):
        raise ImageFetchError('image_http_403')

    monkeypatch.setattr('app.services.vision_service.fetch_image', denied)
    result = await VisionService(settings).process(session, issued.visual.image_key,
                                                    validate_only=True)
    assert result['status'] == 'failed' and result['reason'] == 'image_http_403'
    row = await session.get(ArticleImage, issued.visual.image_key)
    assert row.validation['reason'] == 'image_http_403'


@pytest.mark.asyncio
async def test_broken_url_state_takes_precedence_over_old_model_cache(
    session, settings, monkeypatch
):
    from datetime import timedelta

    from app.services.vision_service import fingerprint
    from app.services.vision_spec import model_version
    from app.utils.dates import utcnow

    issued, = await attach_visual(session, [article()], settings)
    row = await session.get(ArticleImage, issued.visual.image_key)
    row.image_hash = 'old-bytes'
    row.validation = dict(status='unavailable', reason='image_http_404')
    row.checked_at = utcnow()
    version = model_version(settings.vision_precision)
    session.add(VisionCache(cache_key=fingerprint(row.image_hash, version),
        image_hash=row.image_hash, model_version=version,
        result=dict(status='analyzed', validation=dict(status='valid')),
        expires_at=utcnow()+timedelta(hours=72)))
    await session.commit()
    displayed, = await attach_visual(session, [article()], settings)
    assert displayed.visual.status == 'failed'
    assert displayed.visual.reason == 'image_http_404'


@pytest.mark.asyncio
async def test_model_failure_preserves_valid_image_and_failure_status(
    session, settings, monkeypatch
):
    service = VisionService(settings)
    monkeypatch.setattr(service, 'readiness', lambda: (True, None))

    async def fetch(*args):
        return b'image-bytes', 'image/jpeg'

    async def child(*args):
        return dict(status='failed', reason='vision_inference_failed',
                    validation=dict(status='valid', width=640, height=480))

    monkeypatch.setattr('app.services.vision_service.fetch_image', fetch)
    monkeypatch.setattr(service, 'run_child', child)
    issued, = await attach_visual(session, [article()], settings)
    await service.process(session, issued.visual.image_key)
    displayed, = await attach_visual(session, [article()], settings)
    assert displayed.visual.status == 'failed'
    assert displayed.visual.validation['status'] == 'valid'
    assert displayed.visual.reason == 'vision_inference_failed'


@pytest.mark.asyncio
async def test_worker_timeout_is_not_mislabeled_as_queue_busy(session, settings, monkeypatch):
    service = VisionService(settings)
    monkeypatch.setattr(service, 'readiness', lambda: (True, None))

    async def fetch(*args):
        return b'image', 'image/jpeg'

    async def child(*args):
        raise TimeoutError()

    monkeypatch.setattr('app.services.vision_service.fetch_image', fetch)
    monkeypatch.setattr(service, 'run_child', child)
    issued, = await attach_visual(session, [article()], settings)
    result = await service.process(session, issued.visual.image_key)
    assert result['status'] == 'deferred' and result['reason'] == 'vision_timeout'
    assert not service.lock.locked()
