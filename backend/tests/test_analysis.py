"""Behavioral tests use a fake model; real offline inference is benchmarked separately."""
import asyncio
import threading
import time
from datetime import timedelta

import httpx
import pytest
from sqlalchemy import func, select

from app.database.connection import get_session
from app.database.models import (
    AnalysisCache,
    Article,
    ArticleAnalysis,
    ArticleEntity,
    ArticleSentiment,
)
from app.database.repository import ArticleRepository
from app.main import create_app
from app.schemas.analysis import AnalysisItem
from app.schemas.article import ArticleOut
from app.services.analysis_service import AnalysisWorker, attach_analysis
from app.services.arabic_nlp import decode_entities
from app.utils.dates import utcnow
from tests.conftest import make_article

TEXT = 'اجتمع محمد في القاهرة مع وزارة الزراعة لمناقشة المشروعات الجديدة. ' * 3


class FakeEngine:
    status, reason, version = 'ready', None, 'test-v1'

    def __init__(self):
        self.calls = 0
        self.fail_ner = False
        self.delay = 0

    def infer(self, texts):
        self.calls += 1
        time.sleep(self.delay)
        return [dict(sentiment=dict(label='neutral', confidence=.8,
                                    scores=dict(positive=.1, neutral=.8, negative=.1)),
                     entities=[] if self.fail_ner else [dict(text=t[:3], label='LOC',
                         confidence=.9, start_char=0, end_char=3)],
                     task_errors={'ner': 'inference_failed'} if self.fail_ner else {})
                for t in texts]


def worker(settings):
    return AnalysisWorker(settings.model_copy(update={'analysis_enabled': True}), FakeEngine())


def item(key='x', **kwargs):
    return AnalysisItem(key=key, title='أخبار الزراعة', content=TEXT, **kwargs)


@pytest.mark.asyncio
async def test_cache_deduplicates_text_expires_and_versions(session, settings):
    w = worker(settings)
    first = await w.analyze(session, [item('a'), item('b')])
    assert w.engine.calls == 1 and all(r['status'] == 'analyzed' for r in first)
    again = await w.analyze(session, [item()])
    assert again[0]['status'] == 'cached' and w.engine.calls == 1
    cached = await session.scalar(select(AnalysisCache))
    cached.expires_at = utcnow()-timedelta(seconds=1)
    await session.commit()
    await w.analyze(session, [item()])
    assert w.engine.calls == 2
    w.engine.version = 'test-v2'
    await w.analyze(session, [item()])
    assert w.engine.calls == 3
    assert await session.scalar(select(func.count()).select_from(Article)) == 0


@pytest.mark.asyncio
async def test_skip_and_unavailable_are_not_neutral(session, settings):
    w = worker(settings)
    result = await w.analyze(session, [item(language='en'),
        AnalysisItem(key='short', title='قصير')])
    assert all(r['status'] == 'skipped' and 'sentiment' not in r for r in result)
    w.engine.status = 'unavailable'
    result = await w.analyze(session, [item()])
    assert result[0]['status'] == 'unavailable' and w.engine.calls == 0


@pytest.mark.asyncio
async def test_archive_idempotency_staleness_and_retry(session_factory, session, settings):
    article = await ArticleRepository(session).add(make_article(content=TEXT))
    w = worker(settings)
    assert (await w.archive(session_factory)) == {'success': 1}
    assert (await w.archive(session_factory)) == {}
    assert w.engine.calls == 1
    await session.refresh(article)
    original_date = article.published_at
    loaded, = await attach_analysis(session, [ArticleOut.model_validate(article)], 'test-v1')
    assert loaded.analysis.sentiment.label == 'neutral'
    article.content += ' نص متغير'
    await session.commit()
    loaded, = await attach_analysis(session, [ArticleOut.model_validate(article)], 'test-v1')
    assert loaded.analysis.status == 'stale' and loaded.analysis.sentiment is None
    w.engine.fail_ner = True
    assert (await w.archive(session_factory)) == {'partial': 1}
    # Previous NER rows are retained on NER failure, never replaced with an empty result.
    assert await session.scalar(select(func.count()).select_from(ArticleEntity)) == 1
    assert await session.scalar(select(func.count()).select_from(ArticleSentiment)) == 1
    assert (await w.archive(session_factory)) == {}
    await session.refresh(article)
    assert article.published_at == original_date


@pytest.mark.asyncio
async def test_live_api_limit_cache_and_no_article_insert(session_factory, settings):
    app = create_app(settings)
    app.state.analysis_worker = worker(settings)

    async def sessions():
        async with session_factory() as s:
            yield s

    app.dependency_overrides[get_session] = sessions
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app),
                                 base_url='http://test') as client:
        body = {'items': [item().model_dump()]}
        first = await client.post('/api/v1/analysis/live', json=body)
        assert first.status_code == 200
        assert first.json()['results'][0]['status'] == 'analyzed'
        again = await client.post('/api/v1/analysis/live', json=body)
        assert again.json()['results'][0]['status'] == 'cached'
        too_many = await client.post('/api/v1/analysis/live',
                                      json={'items': body['items']*11})
        assert too_many.status_code == 422
        assert (await client.get('/api/v1/analysis/status')).json()['archive_counts'] == {}


def test_bio_entity_spans_and_person_label():
    text = 'محمد في أبو ظبي'
    entities = decode_entities(text, [(0, 4), (5, 7), (8, 11), (12, 15)],
                               ['B-PERS', 'O', 'B-LOC', 'I-LOC'], [.9]*4)
    assert entities[0]['label'] == 'PER'
    assert entities[1]['text'] == 'أبو ظبي'


@pytest.mark.asyncio
async def test_concurrent_requests_share_inference(session_factory, settings):
    w = worker(settings)
    w.engine.delay = .05

    async def run():
        async with session_factory() as s:
            return await w.analyze(s, [item()])

    responses = await asyncio.gather(run(), run())
    assert w.engine.calls == 1
    assert {r[0]['status'] for r in responses} == {'cached', 'analyzed'}


@pytest.mark.asyncio
async def test_memory_gate_preserves_cached_results(session, settings):
    w = worker(settings)
    await w.analyze(session, [item()])
    w.resources_available = lambda **kwargs: False
    cached = await w.analyze(session, [item()])
    changed = item().model_copy(update={'content': TEXT+' نص مختلف'})
    blocked = await w.analyze(session, [changed])
    assert cached[0]['status'] == 'cached'
    assert blocked[0]['status'] == 'busy'
    assert blocked[0]['reason'] == 'memory_pressure'
    assert w.engine.calls == 1


@pytest.mark.asyncio
async def test_model_lease_is_exclusive_and_released(settings, tmp_path, monkeypatch):
    monkeypatch.setattr('app.services.analysis_service.MODEL_DIR', tmp_path)
    one, two = worker(settings), worker(settings)
    for w in (one, two):
        w.injected = False
        w.resources_available = lambda **kwargs: True
        w.engine.status, w.engine.reason = 'unavailable', 'not_loaded'
        w.engine.load = lambda engine=w.engine: setattr(engine, 'status', 'ready')
    try:
        await one.warm()
        await two.warm()
        assert one.engine.status == 'ready'
        assert two.engine.reason == 'another_worker_owns_models'
        assert two.engine.status == 'unavailable'
        await one.close()
        await two.warm()
        assert two.engine.status == 'ready'
    finally:
        await one.close()
        await two.close()


@pytest.mark.asyncio
async def test_cancelled_request_does_not_release_running_inference(session_factory, settings):
    w = worker(settings)
    started, finish = threading.Event(), threading.Event()
    original = w.engine.infer

    def blocking(texts):
        started.set()
        assert finish.wait(5)
        return original(texts)

    w.engine.infer = blocking
    async with session_factory() as session:
        task = asyncio.create_task(w.analyze(session, [item()]))
        try:
            assert await asyncio.to_thread(started.wait, 3)
            task.cancel()
            await asyncio.sleep(.02)
            assert w.lock.locked()
        finally:
            finish.set()
            with pytest.raises(asyncio.CancelledError):
                await task
        assert not w.lock.locked()


@pytest.mark.asyncio
async def test_skipped_archive_stays_skipped_after_attachment(session, session_factory, settings):
    article = await ArticleRepository(session).add(make_article(content='قصير'))
    w = worker(settings)
    assert await w.archive(session_factory) == {'skipped': 1}
    await session.refresh(article)
    result, = await attach_analysis(session, [ArticleOut.model_validate(article)], w.engine.version)
    assert result.analysis.status == 'skipped'
    assert result.analysis.reason == 'insufficient_text'


@pytest.mark.asyncio
async def test_selected_archive_read_analyze_reuse_and_snapshot(session, settings):
    from app.services.analysis_service import analyze_article, read_article_analysis

    article = await ArticleRepository(session).add(make_article(content=TEXT))
    w = worker(settings)
    pending = await read_article_analysis(session, article, w.engine.version)
    assert pending['status'] == 'pending' and w.engine.calls == 0
    first = await analyze_article(session, article, w)
    assert first['status'] == 'analyzed' and w.engine.calls == 1
    saved = await session.get(ArticleAnalysis, article.id)
    original = dict(saved.result)
    read = await read_article_analysis(session, article, w.engine.version)
    assert read['input_snapshot'] == saved.text_snapshot
    assert read['stored_result'] == original
    assert read['entities'] == original['entities']
    # Durable article results remain usable after the short-lived cache has expired.
    cache = await session.scalar(select(AnalysisCache))
    cache.expires_at = utcnow() - timedelta(seconds=1)
    await session.commit()
    again = await analyze_article(session, article, w)
    assert again['result_source'] == 'archive' and w.engine.calls == 1
    assert saved.result == original
    article.content += ' نص جديد'
    await session.commit()
    stale = await read_article_analysis(session, article, w.engine.version)
    assert stale['status'] == 'stale' and stale['sentiment'] is None
    assert stale['stored_result'] == original and w.engine.calls == 1
    refreshed = await analyze_article(session, article, w)
    assert refreshed['status'] == 'analyzed' and w.engine.calls == 2
    assert refreshed['input_snapshot'].endswith(' نص جديد')


@pytest.mark.asyncio
async def test_selected_live_read_never_infers_or_inserts(session, settings):
    from app.services.analysis_service import read_live_analysis

    w = worker(settings)
    pending = await read_live_analysis(session, item(), w.engine.version)
    assert pending['status'] == 'pending' and w.engine.calls == 0
    await w.analyze(session, [item('other-key')])
    cached = await read_live_analysis(session, item(), w.engine.version)
    assert cached['status'] == 'cached' and cached['key'] == 'x'
    assert cached['input_snapshot'].endswith(TEXT.strip())
    assert w.engine.calls == 1
    assert await session.scalar(select(func.count()).select_from(Article)) == 0


@pytest.mark.asyncio
async def test_selected_api_read_and_explicit_action(session_factory, session, settings):
    article = await ArticleRepository(session).add(make_article(content=TEXT))
    app = create_app(settings)
    app.state.analysis_worker = worker(settings)

    async def sessions():
        async with session_factory() as s:
            yield s

    app.dependency_overrides[get_session] = sessions
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app),
                                 base_url='http://test') as client:
        path = f'/api/v1/analysis/article/{article.id}'
        assert (await client.get(path)).json()['status'] == 'pending'
        assert (await client.post('/api/v1/analysis/live/read', json=item().model_dump()
                                  )).json()['status'] == 'pending'
        assert app.state.analysis_worker.engine.calls == 0
        assert (await client.post(path)).json()['status'] == 'analyzed'
        read = (await client.get(path)).json()
        assert read['status'] == 'success' and read['input_snapshot']
        assert read['stored_result']['sentiment']['scores']['neutral'] == .8
        assert (await client.post(path)).json()['result_source'] == 'archive'
        assert app.state.analysis_worker.engine.calls == 1
        assert (await client.get('/api/v1/analysis/article/999999')).status_code == 404


@pytest.mark.asyncio
async def test_selected_archive_cache_hit_does_not_warm_unloaded_model(session, settings):
    from app.services.analysis_service import analyze_article, input_for

    article = await ArticleRepository(session).add(make_article(content=TEXT))
    w = worker(settings)
    await w.analyze(session, [input_for(article)])
    w.engine.status = 'unavailable'

    async def unexpected_warm():
        pytest.fail('A cache hit must not warm models')

    w.warm = unexpected_warm
    result = await analyze_article(session, article, w)
    assert result['status'] == 'cached' and result['result_source'] == 'cache'
    assert w.engine.calls == 1
    assert article.analysis_status == 'success'
