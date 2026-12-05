"""API-side image orchestration; models/decoders stay in disposable workers."""
import asyncio
import base64
import hashlib
import importlib.util
import json
import os
import sys
import time
from datetime import timedelta
from pathlib import Path

import httpx
from sqlalchemy import select

from app.database.models import ArticleImage, VisionCache
from app.schemas.vision import VisionResult
from app.services.image_fetch import ImageFetchError, fetch_image
from app.services.managed_nlp import stop_tree
from app.services.resources import ResourceDeferred, get_resources
from app.services.vision_spec import (
    SCENES,
    SENTIMENTS,
    THEMES,
    prompt_path,
    version_for,
    vision_path,
)
from app.utils.dates import ensure_utc, utcnow

BACKEND = Path(__file__).resolve().parents[2]


def fingerprint(image_hash, version):
    return hashlib.sha256(f'{image_hash}:{version}'.encode()).hexdigest()


def project_result(raw, settings):
    result = dict(raw)
    scores = result.get('similarities', {})
    if scores:
        ordered = sorted(SENTIMENTS, key=lambda label: scores[label], reverse=True)
        result['sentiment_ranking'] = ordered
        result['sentiment'] = (ordered[0] if scores[ordered[0]]-scores[ordered[1]] >=
                               settings.vision_sentiment_margin else None)
        theme_scores = result.get('theme_scores', {})
        baseline = result.get('image_type_scores', {}).get('photo', scores['neutral'])
        result['themes'] = [theme for theme in THEMES if theme_scores.get(theme, -1) >=
            settings.vision_theme_threshold and theme_scores[theme]-baseline >=
            settings.vision_theme_margin]
        scene_scores = result.get('scene_scores', {})
        ranked_scenes = sorted((key for key in SCENES if key in scene_scores),
                               key=scene_scores.__getitem__, reverse=True)
        result['scene'] = None
        if len(ranked_scenes) > 1:
            first, second = ranked_scenes[:2]
            if (scene_scores[first] >= settings.vision_scene_threshold
                    and scene_scores[first]-scene_scores[second] >= settings.vision_scene_margin
                    and result.get('image_type') == 'photo'):
                result['scene'] = first
        if result.get('suitable') is not True:
            result['sentiment'], result['themes'] = None, []
            result['scene'] = None
    result['decision_policy'] = dict(sentiment_margin=settings.vision_sentiment_margin,
        theme_threshold=settings.vision_theme_threshold, theme_margin=settings.vision_theme_margin,
        theme_baseline='generic_photo', scene_threshold=settings.vision_scene_threshold,
        scene_margin=settings.vision_scene_margin)
    result['thresholds_provisional'] = True
    return result


def reference_view(ref, settings, cache=None):
    body = dict(status='pending', image_key=ref.image_key, image_hash=ref.image_hash,
                image_source=ref.image_source, validation=ref.validation or {})
    if ref.validation and ref.validation.get('status') in {'unavailable', 'invalid'}:
        body.update(status='failed' if ref.validation['status'] == 'unavailable' else 'invalid',
                    reason=ref.validation.get('reason'))
        return body  # An old model cache cannot make a newly broken URL appear available.
    if cache and ensure_utc(cache.expires_at) > utcnow():
        body.update(project_result(cache.result, settings))
        if body['status'] == 'analyzed':
            body['status'] = 'cached'
    elif ref.validation:
        body['status'] = 'validated' if ref.validation.get('status') == 'valid' else 'invalid'
        body['reason'] = ref.validation.get('reason')
        if ref.validation.get('analysis_status') == 'failed':
            body.update(status='failed', reason=ref.validation.get('analysis_reason'))
    return body


async def attach_visual(session, articles, settings):
    version = version_for(settings)
    output = []
    for article in articles:
        if not article.main_image_url:
            output.append(article.model_copy(update={'visual': VisionResult(status='missing')}))
            continue
        key = hashlib.sha256(json.dumps([article.canonical_url, article.main_image_url],
                                       ensure_ascii=False).encode()).hexdigest()
        ref = await session.get(ArticleImage, key)
        if ref is None:
            ref = ArticleImage(image_key=key, article_id=article.id,
                article_url=article.canonical_url, image_url=article.main_image_url,
                publisher=article.source_name, image_source=article.image_source,
                validation={})
            session.add(ref)
        cache = (await session.get(VisionCache, fingerprint(ref.image_hash, version))
                 if ref.image_hash else None)
        view = reference_view(ref, settings, cache)
        if not cache and ref.image_hash and ref.validation.get('status') == 'valid':
            previous = await session.scalar(select(VisionCache.cache_key).where(
                VisionCache.image_hash == ref.image_hash).limit(1))
            if previous:
                view.update(status='stale', reason='vision_processing_updated')
        output.append(article.model_copy(update={'visual': VisionResult(**view)}))
    await session.commit()
    return output


class VisionService:
    def __init__(self, settings):
        self.settings = settings
        self.lock = asyncio.Lock()

    def readiness(self):
        for dependency in ('PIL', 'onnxruntime', 'cv2'):
            if importlib.util.find_spec(dependency) is None:
                return False, 'vision_dependencies_missing'
        if not vision_path(self.settings.vision_precision).is_file() or not prompt_path().is_file():
            return False, 'vision_models_missing'
        return True, None

    async def process(self, session, key, *, validate_only=False):
        started = time.perf_counter()
        try:
            async with asyncio.timeout(55):
                result = await self._process(session, key, validate_only)
                return dict(result, metrics=dict(result.get('metrics', {}),
                    request_seconds=time.perf_counter()-started,
                    served_from_cache=result['status'] == 'cached'))
        except TimeoutError:
            return dict(status='deferred', image_key=key, reason='vision_timeout')

    async def _process(self, session, key, validate_only):
        ref = await session.get(ArticleImage, key)
        if not ref:
            return dict(status='missing', image_key=key, reason='image_reference_missing')
        version = version_for(self.settings)
        cache = (await session.get(VisionCache, fingerprint(ref.image_hash, version))
                 if ref.image_hash else None)
        fresh = ref.checked_at and ensure_utc(ref.checked_at) > utcnow()-timedelta(
            hours=self.settings.vision_url_check_hours)
        if (fresh and ref.validation.get('status') == 'valid' and cache
                and ensure_utc(cache.expires_at) > utcnow()):
            return reference_view(ref, self.settings, cache)
        if fresh and ref.validation.get('status') == 'unavailable' and ensure_utc(
                ref.checked_at) > utcnow()-timedelta(minutes=5):
            return dict(reference_view(ref, self.settings), status='failed',
                        reason=ref.validation.get('reason'))
        if not ref.image_hash:
            sibling = await session.scalar(select(ArticleImage).where(
                ArticleImage.image_url == ref.image_url,
                ArticleImage.image_hash.is_not(None),
                ArticleImage.checked_at > utcnow()-timedelta(
                    hours=self.settings.vision_url_check_hours)).limit(1))
            sibling_cache = (await session.get(VisionCache,
                fingerprint(sibling.image_hash, version)) if sibling else None)
            if sibling_cache and ensure_utc(sibling_cache.expires_at) > utcnow():
                ref.image_hash, ref.validation = sibling.image_hash, dict(sibling.validation)
                ref.checked_at = sibling.checked_at
                await session.commit()
                return reference_view(ref, self.settings, sibling_cache)
        if not validate_only:
            ready, reason = self.readiness()
            if not self.settings.vision_enabled or not ready:
                return dict(reference_view(ref, self.settings), status='unavailable',
                            reason=reason if ready is False else 'vision_disabled')
        await session.commit()  # Do not hold a read transaction during network/inference.
        resources = get_resources(self.settings)
        resources.foreground_requests += 1
        acquired = False
        try:
            await asyncio.wait_for(self.lock.acquire(), timeout=5)
            acquired = True
            async with resources.slot('image_validation' if validate_only else 'vision'):
                data, mime = await fetch_image(ref.image_url, self.settings)
                image_hash = hashlib.sha256(data).hexdigest()
                cache_key = fingerprint(image_hash, version)
                cache = await session.get(VisionCache, cache_key)
                if not validate_only and cache and ensure_utc(cache.expires_at) > utcnow():
                    raw = dict(cache.result)
                    if raw['status'] == 'analyzed':
                        raw['status'] = 'cached'
                else:
                    await session.commit()
                raw = await self.run_child(data, resources, validate_only)
                if raw.get('status') == 'analyzed' and 'analyzed_at' not in raw:
                    raw = dict(raw, analyzed_at=utcnow().isoformat())
                ref.image_hash = image_hash
                ref.validation = dict(raw.get('validation', {}), content_type=mime,
                                      reason=None if raw.get('validation', {}).get(
                                          'status') == 'valid' else raw.get('reason'),
                                      analysis_status=raw['status'],
                                      analysis_reason=raw.get('reason'))
                ref.checked_at = utcnow()
                if not validate_only and raw['status'] in {'analyzed', 'invalid'}:
                    await session.merge(VisionCache(cache_key=cache_key, image_hash=image_hash,
                        model_version=version, result=dict(raw, model_version=version),
                        expires_at=utcnow()+timedelta(hours=self.settings.vision_cache_hours)))
                await session.commit()
                return dict(project_result(raw, self.settings), image_key=key,
                            image_hash=image_hash, image_source=ref.image_source,
                            model_version=version)
        except ResourceDeferred as exc:
            return dict(reference_view(ref, self.settings), status='deferred', reason=str(exc))
        except TimeoutError:
            return dict(reference_view(ref, self.settings), status='deferred',
                        reason='vision_timeout' if acquired else 'inference_busy')
        except (ImageFetchError, httpx.HTTPError, OSError, RuntimeError) as exc:
            await session.rollback()
            reason = str(exc) if isinstance(exc, ImageFetchError) else (
                'memory_pressure' if 'memory_pressure' in str(exc) else 'image_or_worker_failed')
            record = await session.get(ArticleImage, key)
            if record and reason != 'memory_pressure':
                record.validation = dict(status='unavailable', reason=reason)
                record.checked_at = utcnow()
                await session.commit()
            return dict(status='failed', reason=reason, image_key=key)
        finally:
            if acquired:
                self.lock.release()
            resources.foreground_requests -= 1

    async def run_child(self, data, resources, validate_only):
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE='1', PYTHONIOENCODING='utf-8',
                   OMP_NUM_THREADS=str(self.settings.vision_threads), OPENBLAS_NUM_THREADS='1')
        process = await asyncio.create_subprocess_exec(sys.executable, '-m',
            'app.services.vision_process', cwd=str(BACKEND), env=env,
            stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE)
        resources.child_pid = process.pid
        try:
            request = dict(image=base64.b64encode(data).decode(), parent_pid=os.getpid(),
                reserve_mb=self.settings.resource_reserve_mb,
                max_pixels=self.settings.vision_max_pixels,
                precision=self.settings.vision_precision, threads=self.settings.vision_threads,
                preprocessing=self.settings.vision_preprocessing,
                face_strategy=self.settings.vision_face_strategy,
                validate_only=validate_only)
            body = json.dumps(request).encode()
            stdout, stderr = await asyncio.wait_for(process.communicate(body),
                self.settings.vision_worker_seconds)
            if process.returncode:
                raise RuntimeError(stderr.decode(errors='replace')[-1500:])
            return json.loads(stdout)
        finally:
            if process.returncode is None:
                await asyncio.to_thread(stop_tree, process.pid)
            await process.wait()
            resources.child_pid = None
