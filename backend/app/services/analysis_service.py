"""Offline inference owner, durable results and 72-hour text-level cache."""
import asyncio
import logging
import re
import time
from datetime import timedelta

from filelock import FileLock, Timeout
from sqlalchemy import delete, select

from app.database.models import (
    AnalysisCache,
    Article,
    ArticleAnalysis,
    ArticleEntity,
    ArticleSentiment,
)
from app.schemas.analysis import AnalysisItem, AnalysisResult
from app.schemas.article import ArticleOut
from app.services.arabic_nlp import MODEL_DIR, Engine, key_for
from app.services.entity_processing import normalize_entity, present_analysis
from app.services.managed_nlp import ManagedEngine
from app.services.resources import get_resources
from app.utils.dates import ensure_utc, utcnow

logger = logging.getLogger('pulseme.analysis')


async def thread_call(function, *args):
    """Cancellation must not release the gate while a CPU thread is still running."""
    task = asyncio.create_task(asyncio.to_thread(function, *args))
    try:
        return await asyncio.shield(task)
    except asyncio.CancelledError:
        await task
        raise


def prepare(item):
    """Retain exact surface text for entity offsets; never use search normalization."""
    title = (item.title or '').strip()
    for scope, field in [('extracted_lead', 'extracted_text'), ('content_lead', 'content'),
                         ('snippet', 'excerpt')]:
        body = getattr(item, field, None)
        if body and body.strip():
            return (title + '\n' + body.strip())[:4000], scope
    return title[:4000], 'title'


def input_for(article):
    return AnalysisItem(key=str(article.id), title=article.title[:1000],
                        content=(article.content or '')[:4000],
                        excerpt=(article.excerpt or '')[:4000],
                        extracted_text=(article.extracted_text or '')[:4000],
                        language=article.language)


def eligibility_reason(item, text):
    lang = item.language.lower().split('-')[0]
    if lang not in {'ar', 'ara', 'arabic', 'unknown'} or not re.search('[\u0621-\u064a]', text):
        return 'unsupported_language'
    if len(text.strip()) < 80:
        return 'insufficient_text'
    return None


async def read_live_analysis(session, item, version):
    """Read current cache and exact prepared input; never acquire an inference slot."""
    text, scope = prepare(item)
    key = key_for(text, version)
    body = dict(key=item.key, fingerprint=key, model_version=version, text_scope=scope,
                input_snapshot=text, status='pending')
    reason = eligibility_reason(item, text)
    if reason:
        body.update(status='skipped', reason=reason)
    else:
        row = await session.get(AnalysisCache, key)
        if row and ensure_utc(row.expires_at) > utcnow():
            body.update(row.result, status='cached', result_source='cache')
    return present_analysis(body, text)


async def read_article_analysis(session, article, version):
    attached, = await attach_analysis(session, [ArticleOut.model_validate(article)], version,
                                      include_snapshot=True)
    return attached.analysis.model_dump(mode='json')


async def analyze_article(session, article, worker):
    """On demand for one stored row; reuse permanent valid results before any model work."""
    item = input_for(article)
    text, scope = prepare(item)
    current = await read_article_analysis(session, article, worker.engine.version)
    complete = current['status'] in {'success', 'analyzed', 'cached'}
    unchanged_skip = (current['status'] == 'skipped' and
                      current.get('reason') == eligibility_reason(item, text))
    if (complete and not current.get('task_errors')) or unchanged_skip:
        return dict(current, key=str(article.id), result_source='archive')
    cached = await read_live_analysis(session, item, worker.engine.version)
    if (cached['status'] == 'pending' and worker.settings.analysis_enabled
            and worker.engine.status not in {'ready', 'idle'}):
        await worker.warm()
    result, = await worker.analyze(session, [item])
    key = key_for(text, worker.engine.version)
    await worker._save_archive_result(session, article, text, key, result, {})
    return dict(result, input_snapshot=text, text_scope=scope,
                result_source='cache' if result['status'] == 'cached' else 'inference')


class AnalysisWorker:
    def __init__(self, settings, engine=None):
        self.settings = settings
        self.engine = engine or (ManagedEngine(settings) if settings.resource_strict_mode
                                  else Engine(settings))
        self.lock = asyncio.Lock()
        self.archive_lock = asyncio.Lock()
        self.lease = None
        self.archive_progress = {}
        self.injected = engine is not None

    def resources_available(self, loading=False):
        if self.injected:
            return True
        import psutil
        info = psutil.Process().memory_info()
        return (psutil.virtual_memory().available / 1048576 >= (
                    max(1536, self.settings.analysis_min_available_mb) if loading
                    else self.settings.analysis_min_available_mb)
                and getattr(info, 'private', info.rss) / 1048576
                <= self.settings.analysis_max_private_mb)

    async def warm(self):
        if not self.settings.analysis_enabled:
            self.engine.reason = 'disabled'
            return
        if isinstance(self.engine, ManagedEngine):
            self.engine.load()  # File/dependency checks only, never warm weights in strict mode.
            return
        async with self.lock:
            if self.engine.status == 'ready':
                return
            try:
                if not self.resources_available(loading=True):
                    self.engine.reason = 'memory_pressure'
                    return
                if not self.injected and self.lease is None:
                    MODEL_DIR.mkdir(parents=True, exist_ok=True)
                    lease = FileLock(str(MODEL_DIR / 'inference.lock'), thread_local=False)
                    lease.acquire(timeout=0)
                    self.lease = lease
                await thread_call(self.engine.load)
                logger.info('analysis_models_ready')
            except Exception as exc:
                if self.lease:
                    self.lease.release()
                    self.lease = None
                if isinstance(exc, Timeout):
                    self.engine.reason = 'another_worker_owns_models'
                elif self.engine.reason == 'not_loaded':
                    self.engine.reason = f'{type(exc).__name__}: {exc}'[:240]
                logger.exception('analysis_warmup_failed_search_remains_available')

    async def close(self):
        async with self.lock:
            if self.lease:
                self.lease.release()
                self.lease = None

    async def analyze(self, session, items, *, background=False):
        """All callers acquire this same gate; cache is checked inside it."""
        managed = isinstance(self.engine, ManagedEngine)
        if managed:
            # Reads of completed work must not queue behind a cold model load.
            hits = []
            for item in items:
                text, scope = prepare(item)
                key = key_for(text, self.engine.version)
                row = await session.get(AnalysisCache, key)
                if row and ensure_utc(row.expires_at) > utcnow():
                    hits.append(dict(row.result, key=item.key, fingerprint=key,
                                     text_scope=scope, status='cached'))
                else:
                    break
            if len(hits) == len(items):
                return [present_analysis(hit, prepare(item)[0])
                        for hit, item in zip(hits, items, strict=True)]
        resources = get_resources(self.settings) if managed else None
        if resources and not background:
            resources.foreground_requests += 1
        try:
            await asyncio.wait_for(self.lock.acquire(), timeout=(
                self.settings.resource_queue_seconds if managed else 10))
        except TimeoutError:
            if resources and not background:
                resources.foreground_requests -= 1
            return [dict(key=item.key, status='busy', reason='inference_busy') for item in items]
        except BaseException:
            if resources and not background:
                resources.foreground_requests -= 1
            raise
        try:
            results = await self._analyze_locked(session, items, background=background)
            return [present_analysis(result, prepare(item)[0])
                    for result, item in zip(results, items, strict=True)]
        finally:
            self.lock.release()
            if resources and not background:
                resources.foreground_requests -= 1

    async def _analyze_locked(self, session, items, *, background=False):
        now = utcnow()
        await session.execute(delete(AnalysisCache).where(AnalysisCache.expires_at <= now))
        await session.commit()
        results, missing = [], {}
        for item in items:
            text, scope = prepare(item)
            key = key_for(text, self.engine.version)
            result = dict(text_scope=scope, key=item.key, fingerprint=key,
                          model_version=self.engine.version)
            results.append(result)
            reason = eligibility_reason(item, text)
            if reason:
                result.update(status='skipped', reason=reason)
            elif cached := await session.get(AnalysisCache, key):
                result.update(**cached.result, status='cached')
            else:
                missing.setdefault(key, (text, []))[1].append(result)
        await session.commit()
        pairs = list(missing.items())
        managed = isinstance(self.engine, ManagedEngine)
        chunk = max(1, len(pairs)) if managed else self.settings.analysis_batch_size
        for i in range(0, len(pairs), chunk):
            batch = pairs[i:i+chunk]
            if not self.settings.analysis_enabled or self.engine.status not in {'ready', 'idle'}:
                for _, (_, group) in batch:
                    for result in group:
                        result.update(status='unavailable', reason=self.engine.reason)
                continue
            if not managed and not self.resources_available():
                for _, (_, group) in batch:
                    for result in group:
                        result.update(status='busy', reason='memory_pressure')
                continue
            try:
                if managed:
                    outputs = await self.engine.infer([v[0] for _, v in batch], session,
                                                       background=background)
                else:
                    outputs = await thread_call(self.engine.infer, [v[0] for _, v in batch])
                for (key, (_, group)), payload in zip(batch, outputs, strict=True):
                    errors = payload.get('task_errors', {})
                    payload = dict(payload, model_version=self.engine.version,
                                   analyzed_at=now.isoformat())
                    # Validate probabilities, labels and spans before persisting.
                    AnalysisResult(status='analyzed', **payload)
                    if not errors:
                        await session.merge(AnalysisCache(cache_key=key, result=payload,
                                                          expires_at=now+timedelta(hours=72)))
                    for result in group:
                        status = 'partial' if errors else 'analyzed'
                        if len(errors) == 2:
                            deferred = {'memory_pressure', 'inference_busy',
                                        'interactive_work_pending'}
                            status = ('busy' if any(e in deferred for e in errors.values())
                                      else 'failed')
                            result['reason'] = next(iter(errors.values()))
                        result.update(**payload, status=status)
                await session.commit()
            except Exception:
                await session.rollback()
                logger.exception('analysis_batch_failed')
                for _, (_, group) in batch:
                    for result in group:
                        result.update(status='failed', reason='inference_failed')
        return results

    async def archive(self, factory, limit=30, budget=60):
        if self.archive_lock.locked():
            return {'busy': 1}
        if self.engine.status not in {'ready', 'idle'}:
            return {'unavailable': 1}
        async with self.archive_lock:
            return await self._archive(factory, limit, budget)

    async def _archive(self, factory, limit, budget):
        counts = {}
        self.archive_progress = counts
        started, cursor = time.monotonic(), None
        async with factory() as session:
            while sum(counts.values()) < limit and time.monotonic()-started < budget:
                query = select(Article).order_by(Article.id.desc()).limit(32)
                if cursor is not None:
                    query = query.where(Article.id < cursor)
                rows = list((await session.scalars(query)).all())
                if not rows:
                    break
                cursor = rows[-1].id
                eligible = []
                for article in rows:
                    item = input_for(article)
                    text, _ = prepare(item)
                    key = key_for(text, self.engine.version)
                    if article.analysis_key == key:
                        if article.analysis_status in {'success', 'skipped'}:
                            continue
                        retry = article.analysis_retry_after
                        if retry and ensure_utc(retry) > utcnow():
                            continue
                    eligible.append((article, item, text, key))
                # Logical slice amortizes cold loads; Torch still uses micro-batches of two.
                size = (10 if isinstance(self.engine, ManagedEngine)
                        else self.settings.analysis_batch_size)
                for offset in range(0, len(eligible), size):
                    if sum(counts.values()) >= limit or time.monotonic()-started >= budget:
                        break
                    selected = eligible[offset:offset+min(size, limit-sum(counts.values()))]
                    results = await self.analyze(session, [r[1] for r in selected], background=True)
                    for (article, _, text, key), result in zip(selected, results, strict=True):
                        await self._save_archive_result(session, article, text, key, result, counts)
                    if any(r['status'] in {'busy', 'unavailable'} for r in results):
                        return counts
                    await asyncio.sleep(.01)
        return counts

    async def _save_archive_result(self, session, article, text, key, result, counts):
        article_id = article.id
        if result['status'] in {'busy', 'unavailable'}:
            counts[result['status']] = counts.get(result['status'], 0)+1
            return
        await session.refresh(article)
        if prepare(input_for(article))[0] != text:
            return
        errors = result.get('task_errors', {})
        if result['status'] in {'analyzed', 'cached', 'partial'}:
            if result.get('sentiment') and 'sentiment' not in errors:
                await session.execute(delete(ArticleSentiment).where(
                    ArticleSentiment.article_id == article_id))
                session.add(ArticleSentiment(article_id=article_id,
                    **result['sentiment'], text_scope=result['text_scope'],
                    text_snapshot=text, model_version=self.engine.version))
            if 'ner' not in errors:
                await session.execute(delete(ArticleEntity).where(
                    ArticleEntity.article_id == article_id))
                session.add_all([ArticleEntity(article_id=article_id, **entity,
                    normalized_text=normalize_entity(entity['text']),
                    model_version=self.engine.version) for entity in result.get('entities', [])])
        status = result['status']
        if status in {'analyzed', 'cached'}:
            status = 'success'
        if status in {'success', 'partial', 'skipped'}:
            saved = AnalysisResult(**dict(result, status=status)).model_dump(mode='json',
                exclude={'input_snapshot', 'stored_result', 'result_source'})
            await session.merge(ArticleAnalysis(article_id=article_id, result=saved,
                                                text_snapshot=text))
        article.analysis_key, article.analysis_status = key, status
        article.analysis_attempted_at = utcnow()
        article.analysis_error = result.get('reason') or (str(errors) if errors else None)
        deferred = {'memory_pressure', 'inference_busy', 'interactive_work_pending'}
        retry = timedelta(seconds=30) if any(e in deferred for e in errors.values()) else timedelta(
            hours=6)
        article.analysis_retry_after = (utcnow()+retry if status in {'partial', 'failed'} else None)
        await session.commit()
        counts[status] = counts.get(status, 0)+1


async def attach_analysis(session, articles, version=None, *, include_snapshot=False):
    ids = [a.id for a in articles if a.id is not None]
    saved = {r.article_id: r for r in await session.scalars(
        select(ArticleAnalysis).where(ArticleAnalysis.article_id.in_(ids)))} if ids else {}
    originals = {r.id: r for r in await session.scalars(
        select(Article).where(Article.id.in_(ids)))} if ids else {}
    output = []
    for article in articles:
        analysis = None
        row = saved.get(article.id)
        if row:
            analysis = dict(row.result)
            original = originals.get(article.id)
            changed = original and prepare(input_for(original))[0] != row.text_snapshot
            model_changed = (version and analysis.get('model_version') != version
                             and analysis.get('status') != 'skipped')
            if changed or model_changed:
                analysis.update(status='stale', sentiment=None, entities=[], reason='input_changed')
                if (original and version and original.analysis_status == 'failed'
                        and original.analysis_key == key_for(prepare(input_for(original))[0],
                                                             version)):
                    analysis.update(status='failed', reason=original.analysis_error)
            analysis = present_analysis(analysis, row.text_snapshot)
            if include_snapshot:
                analysis.update(input_snapshot=row.text_snapshot, stored_result=dict(row.result),
                                result_source='archive')
        elif article.id is not None:
            original = originals.get(article.id)
            # Failed attempts have no ArticleAnalysis payload; do not relabel them pending.
            status = original.analysis_status if original else 'pending'
            analysis = dict(status=status if status in {'failed', 'skipped'} else 'pending',
                            reason=original.analysis_error if original else None)
        output.append(article.model_copy(update={
            'analysis': AnalysisResult(**analysis) if analysis else None}))
    return output
