"""Resource policy tests do not load models or start local services."""
import asyncio
from contextlib import asynccontextmanager

import httpx
import pytest

from app.services.analysis_service import AnalysisWorker
from app.services.local_services import LocalServices
from app.services.managed_nlp import ManagedEngine
from app.services.query_expansion import QueryExpander
from app.services.resources import ResourceDeferred, Resources
from tests.test_analysis import item


def strict(settings):
    return settings.model_copy(update={'resource_strict_mode': True, 'analysis_enabled': True,
                                       'resource_queue_seconds': 1})


def test_optional_budget_and_admission_diagnostics(settings, monkeypatch, tmp_path):
    from types import SimpleNamespace

    monkeypatch.setattr('psutil.virtual_memory', lambda: SimpleNamespace(available=1000*1048576))
    normal = Resources(strict(settings), tmp_path/'normal.lock')
    assert not normal.admit(normal.profiles['search'])
    assert normal.status()['memory_admission'] == dict(available_mb=1000, required_mb=1664)
    optional = Resources(strict(settings).model_copy(update={
        'resource_reserve_mb': 256, 'resource_search_peak_mb': 640}), tmp_path/'optional.lock')
    assert optional.admit(optional.profiles['search'])
    assert optional.status()['memory_admission'] == dict(available_mb=1000, required_mb=896)


@pytest.mark.asyncio
async def test_background_yields_and_memory_rejection_never_enters_slot(settings, tmp_path):
    coordinator = Resources(strict(settings), tmp_path/'slot.lock')
    coordinator.admit = lambda _: False
    with pytest.raises(ResourceDeferred, match='memory_pressure'):
        async with coordinator.slot('ner', background=True):
            pytest.fail('must not start inference')
    assert coordinator.active is None
    coordinator.admit = lambda _: True
    coordinator.foreground_requests = 1
    with pytest.raises(ResourceDeferred, match='interactive_work_pending'):
        async with coordinator.slot('sentiment', background=True):
            pytest.fail('background must yield')


@pytest.mark.asyncio
async def test_interactive_memory_rejection_is_immediate(settings, tmp_path):
    config = strict(settings).model_copy(update={'resource_queue_seconds': 30})
    coordinator = Resources(config, tmp_path/'slot.lock')
    coordinator.admit = lambda _: False
    async with asyncio.timeout(1):
        with pytest.raises(ResourceDeferred, match='memory_pressure'):
            async with coordinator.slot('qwen'):
                pytest.fail('must not load under memory pressure')
    assert coordinator.active is None and not coordinator.waiters


@pytest.mark.asyncio
async def test_qwen_preserves_memory_reason_without_network(settings, monkeypatch):
    config = strict(settings).model_copy(update={'query_expansion_enabled': True})
    coordinator = Resources(config)
    coordinator.admit = lambda _: False
    monkeypatch.setattr('app.services.query_expansion.get_resources', lambda _: coordinator)

    def network(request):
        pytest.fail('denied profile must not contact Ollama')

    async with httpx.AsyncClient(transport=httpx.MockTransport(network)) as client:
        result = await QueryExpander(config, client=client).expand('الطاقة المتجددة')
    assert result.status == 'unavailable' and result.reason == 'memory_pressure'


@pytest.mark.asyncio
async def test_search_keeps_archive_and_does_not_repeat_denied_queries(session, settings):
    from app.database.repository import ArticleRepository
    from app.schemas.search import ExpansionResult, SearchRequest
    from app.services.search_service import SearchService
    from tests.conftest import make_article

    await ArticleRepository(session).add(make_article(title='أخبار الطاقة المتجددة'))

    class Provider:
        calls = 0

        async def search(self, request):
            self.calls += 1
            raise ResourceDeferred('memory_pressure')

    class Expander:
        async def expand(self, topic):
            return ExpansionResult(status='used', queries=['الطاقة المستدامة'])

    provider = Provider()
    config = strict(settings).model_copy(update={'search_provider': 'searxng'})
    result = await SearchService(config, session, discovery=provider,
                                  expander=Expander()).search(SearchRequest(
        keywords=['الطاقة'], sources=['rss', 'web_search']))
    assert provider.calls == 1
    assert result.articles and result.status == 'partial'
    assert result.source_results[-1].errors == ['memory_pressure']


@pytest.mark.asyncio
async def test_global_slot_serializes_profiles_and_releases_on_cancel(settings, tmp_path):
    coordinator = Resources(strict(settings), tmp_path/'slot.lock')
    coordinator.admit = lambda _: True
    entered, finish = asyncio.Event(), asyncio.Event()

    async def first():
        async with coordinator.slot('qwen'):
            entered.set()
            await finish.wait()

    one = asyncio.create_task(first())
    await entered.wait()
    with pytest.raises(ResourceDeferred, match='inference_busy'):
        async with coordinator.slot('ner', background=True):
            pytest.fail('competing profile admitted')
    one.cancel()
    with pytest.raises(asyncio.CancelledError):
        await one
    async with coordinator.slot('ner'):
        assert coordinator.active == 'ner'
    assert coordinator.active is None
    assert not coordinator.waiters


@pytest.mark.asyncio
async def test_task_cache_resumes_only_failed_stage(session, settings, monkeypatch):
    config = strict(settings)
    monkeypatch.setattr(ManagedEngine, 'load', lambda self: setattr(self, 'status', 'idle'))
    engine = ManagedEngine(config)
    stages = []

    class Slots:
        @asynccontextmanager
        async def slot(self, profile, **kwargs):
            yield

    monkeypatch.setattr('app.services.managed_nlp.get_resources', lambda _: Slots())

    async def child(task, texts, resources):
        stages.append(task)
        if stages == ['sentiment', 'ner']:
            raise RuntimeError('memory_pressure')
        values = ([{'sentiment': {'label': 'neutral', 'confidence': .8,
            'scores': {'neutral': .8, 'positive': .1, 'negative': .1}}, 'task_errors': {}}
            for _ in texts] if task == 'sentiment' else
            [{'entities': [], 'task_errors': {}} for _ in texts])
        return dict(results=values, metrics=dict(task=task))

    monkeypatch.setattr(engine, 'run_child', child)
    first = await engine.infer(['نص الاختبار'], session)
    assert first[0]['sentiment']['label'] == 'neutral'
    assert first[0]['task_errors']['ner'] == 'memory_pressure'
    second = await engine.infer(['نص الاختبار'], session)
    assert not second[0]['task_errors']
    assert stages == ['sentiment', 'ner', 'ner']
    await engine.infer(['نص الاختبار'], session)
    assert len(stages) == 3


@pytest.mark.asyncio
async def test_full_cache_hit_does_not_request_resources(session, settings, monkeypatch):
    monkeypatch.setattr(ManagedEngine, 'load', lambda self: setattr(self, 'status', 'idle'))
    w = AnalysisWorker(strict(settings))

    async def output(texts, s, **kwargs):
        return [dict(sentiment=dict(label='neutral', confidence=.8,
                    scores=dict(neutral=.8, positive=.1, negative=.1)), entities=[],
                    task_errors={}) for _ in texts]

    monkeypatch.setattr(w.engine, 'infer', output)
    await w.analyze(session, [item()])
    async with w.lock:
        result = await w.analyze(session, [item()])
    assert result[0]['status'] == 'cached'


@pytest.mark.asyncio
async def test_qwen_strict_request_unloads_and_limits_cpu(settings, monkeypatch):
    config = strict(settings).model_copy(update={'query_expansion_enabled': True})
    coordinator = Resources(config)
    coordinator.admit = lambda _: True
    monkeypatch.setattr('app.services.query_expansion.get_resources', lambda _: coordinator)

    def respond(request):
        import json
        payload = json.loads(request.content)
        assert payload['keep_alive'] == 0
        assert payload['options']['num_thread'] == config.analysis_torch_threads
        return httpx.Response(200, json={'message': {'content':
            '{"queries":["الزراعة المستدامة"]}'}})

    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
        result = await QueryExpander(config, client=client).expand('الزراعة')
    assert result.status == 'used'
    assert coordinator.active is None


@pytest.mark.asyncio
async def test_external_services_are_not_stopped(settings, monkeypatch):
    services = LocalServices(strict(settings))

    async def available(*args):
        return True

    monkeypatch.setattr(services, 'available', available)
    await services.search_start()
    await services.ollama_start()
    assert services.keeper is None and services.ollama is None
    assert not services.search_owned
    await services.close()


@pytest.mark.asyncio
@pytest.mark.parametrize('state, admitted', [
    ('windows_refused', True), ('unloaded', True), ('loaded', False), ('timeout', False),
])
async def test_ollama_release_guard_allows_stopped_daemon_but_not_unknown_or_loaded(
    settings, monkeypatch, tmp_path, state, admitted
):
    config = strict(settings)
    services = LocalServices(config)
    coordinator = Resources(config, tmp_path/'release.lock')
    coordinator.admit = lambda _: True
    coordinator.release_guard = services.ollama_clear
    client_type = httpx.AsyncClient

    def respond(request):
        if state == 'windows_refused':
            # On Windows refusal may arrive after ~2.05s, not within 2s.
            if request.extensions['timeout']['connect'] < 3:
                raise httpx.ConnectTimeout('refusal not yet reported', request=request)
            raise httpx.ConnectError('connection refused', request=request)
        if state == 'timeout':
            raise httpx.ConnectTimeout('unreachable daemon', request=request)
        return httpx.Response(200, json={'models': (
            [{'name': config.ollama_model}] if state == 'loaded' else [])})

    monkeypatch.setattr('app.services.local_services.httpx.AsyncClient',
        lambda **kwargs: client_type(transport=httpx.MockTransport(respond), **kwargs))
    if admitted:
        async with coordinator.slot('search_running'):
            assert coordinator.active == 'search_running'
            assert coordinator.release_guard is None
    else:
        with pytest.raises(ResourceDeferred, match='model_release_pending'):
            async with coordinator.slot('search_running'):
                pytest.fail('loaded or unconfirmed model must block competing work')
        assert coordinator.status()['reason'] == 'model_release_pending'
    assert coordinator.active is None


@pytest.mark.asyncio
async def test_background_lease_released_after_worker_crash(session, settings, tmp_path,
                                                          monkeypatch):
    config = strict(settings)
    monkeypatch.setattr(ManagedEngine, 'load', lambda self: setattr(self, 'status', 'idle'))
    coordinator = Resources(config, tmp_path/'slot.lock')
    coordinator.admit = lambda _: True
    monkeypatch.setattr('app.services.managed_nlp.get_resources', lambda _: coordinator)
    engine = ManagedEngine(config)

    async def crash(*args):
        raise RuntimeError('worker_crashed')

    monkeypatch.setattr(engine, 'run_child', crash)
    output = await engine.infer(['مثال'], session)
    assert len(output[0]['task_errors']) == 2
    assert coordinator.active is None and coordinator.child_pid is None
    async with coordinator.slot('qwen'):
        assert coordinator.active == 'qwen'
