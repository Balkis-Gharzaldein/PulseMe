"""Lightweight API-side adapter. Each successful task exits before the next loads."""
import asyncio
import json
import logging
import os
import sys
from datetime import timedelta
from pathlib import Path

from app.database.models import AnalysisCache
from app.services.arabic_nlp import MODEL_DIR, MODELS, Engine, key_for
from app.services.resources import ResourceDeferred, get_resources
from app.utils.dates import ensure_utc, utcnow

BACKEND = Path(__file__).resolve().parents[2]
logger = logging.getLogger('pulseme.resources')


def stop_tree(pid):
    import psutil
    try:
        root = psutil.Process(pid)
        children = root.children(recursive=True)
        for child in children:
            try:
                child.kill()
            except psutil.Error:
                pass
        root.kill()
        psutil.wait_procs(children+[root], timeout=5)
    except psutil.Error:
        pass

class ManagedEngine:
    def __init__(self, settings):
        self.settings = settings
        # Constructing Engine is lightweight; it imports no ML framework.
        self.version = Engine(settings).version
        self.status, self.reason = 'idle', None
        self.inference_calls = 0
        self.metrics = []
        self.load()

    def load(self):
        """Validate local setup, not load weights. Idle is a healthy state."""
        import importlib.util
        if importlib.util.find_spec('torch') is None:
            self.status, self.reason = 'unavailable', 'torch_not_installed'
            return
        if importlib.util.find_spec('transformers') is None:
            self.status, self.reason = 'unavailable', 'transformers_not_installed'
            return
        for task, (_, revision) in MODELS.items():
            if not (MODEL_DIR / task / revision / 'pytorch_model.bin').is_file():
                self.status, self.reason = 'unavailable', 'models_missing'
                return
        self.status, self.reason = 'idle', None

    async def infer(self, texts, session, *, background=False):
        self.reason = None
        output = [dict(task_errors={}) for _ in texts]
        resources = get_resources(self.settings)
        for task in ('sentiment', 'ner'):
            key_name = 'entities' if task == 'ner' else 'sentiment'
            pending = []
            for i, text in enumerate(texts):
                key = key_for(text, self.version + ':' + task)
                cached = await session.get(AnalysisCache, key)
                if cached and ensure_utc(cached.expires_at) > utcnow():
                    output[i][key_name] = cached.result[key_name]
                    if task == 'ner' and 'word_entities' in cached.result:
                        output[i]['word_entities'] = cached.result['word_entities']
                else:
                    pending.append((i, text, key))
            await session.commit()
            if not pending:
                continue
            if self.reason in {'memory_pressure', 'inference_busy', 'interactive_work_pending'}:
                for i, _, _ in pending:
                    output[i]['task_errors'][task] = self.reason
                continue
            self.load()
            if self.status == 'unavailable':
                for i, _, _ in pending:
                    output[i]['task_errors'][task] = self.reason
                continue
            try:
                async with resources.slot(task, background=background):
                    self.status = 'loading'
                    payload = await self.run_child(task, [p[1] for p in pending], resources)
                    self.metrics.append(payload['metrics'])
                    self.metrics = self.metrics[-12:]
                    for (i, _, key), result in zip(pending, payload['results'], strict=True):
                        if task in result.get('task_errors', {}):
                            output[i]['task_errors'][task] = 'inference_failed'
                        else:
                            output[i][key_name] = result[key_name]
                            task_result = {key_name: result[key_name]}
                            if task == 'ner' and 'word_entities' in result:
                                task_result['word_entities'] = result['word_entities']
                                output[i]['word_entities'] = result['word_entities']
                            await session.merge(AnalysisCache(cache_key=key,
                                result=task_result,
                                expires_at=utcnow()+timedelta(hours=72)))
                    await session.commit()
            except ResourceDeferred as exc:
                for i, _, _ in pending:
                    output[i]['task_errors'][task] = str(exc)
                self.reason = str(exc)
            except Exception as exc:
                await session.rollback()
                detail = str(exc) or type(exc).__name__
                reason = ('memory_pressure' if 'memory_pressure' in detail else
                          'worker_timeout' if 'worker_timeout' in detail else 'worker_failed')
                self.metrics.append(dict(task=task, error=reason, detail=detail[-1000:]))
                logger.warning('disposable_worker_failed', extra={'task': task, 'detail': detail})
                for i, _, _ in pending:
                    output[i]['task_errors'][task] = reason
                self.reason = reason
            finally:
                self.status = 'idle'
        return output

    async def run_child(self, task, texts, resources):
        values = {k: getattr(self.settings, k) for k in (
            'analysis_quantize', 'analysis_torch_threads', 'analysis_batch_size',
            'analysis_max_tokens', 'resource_reserve_mb', 'analysis_max_private_mb')}
        environment = dict(os.environ, PYTHONDONTWRITEBYTECODE='1',
                           HF_HUB_OFFLINE='1', TRANSFORMERS_OFFLINE='1',
                           OMP_NUM_THREADS=str(self.settings.analysis_torch_threads),
                           TOKENIZERS_PARALLELISM='false', PYTHONIOENCODING='utf-8')
        process = await asyncio.create_subprocess_exec(
            sys.executable, '-m', 'app.services.nlp_process',
            cwd=str(BACKEND), env=environment,
            stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE)
        resources.child_pid = process.pid
        self.inference_calls += 1
        try:
            body = json.dumps(dict(task=task, texts=texts, settings=values,
                                   parent_pid=os.getpid())).encode('utf-8')
            stdout, stderr = await asyncio.wait_for(process.communicate(body),
                                                     self.settings.resource_worker_seconds)
            if process.returncode:
                raise RuntimeError(stderr.decode('utf-8', errors='replace')[-2000:])
            result = json.loads(stdout)
            if len(result['results']) != len(texts):
                raise ValueError('worker_result_count_mismatch')
            return result
        except TimeoutError as exc:
            raise RuntimeError(f'{task}: worker_timeout after '
                               f'{self.settings.resource_worker_seconds}s') from exc
        finally:
            if process.returncode is None:
                await asyncio.to_thread(stop_tree, process.pid)
            await process.wait()
            resources.child_pid = None
