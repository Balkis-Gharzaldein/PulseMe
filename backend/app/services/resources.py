"""One bounded heavy-work slot across NLP, Ollama and managed local discovery.

No model imports. A file lease also coordinates CLI processes. Cached reads never
enter the slot. Background callers yield immediately to interactive work.
"""
import asyncio
import logging
import time
import weakref
from contextlib import asynccontextmanager

from filelock import FileLock, Timeout

from app.services.arabic_nlp import MODEL_DIR

_COORDINATORS = weakref.WeakKeyDictionary()
logger = logging.getLogger('pulseme.resources')


class ResourceDeferred(RuntimeError):
    pass


class Resources:
    def __init__(self, settings, lock_path=None):
        self.settings = settings
        self.lock_path = lock_path or MODEL_DIR / 'resource.lock'
        self.active = None
        self.waiters = []
        self.reason = None
        self.started = None
        self.child_pid = None
        self.history = []
        self.queue = asyncio.Condition()
        self.foreground_requests = 0
        self.release_guard = None
        self.memory_admission = None
        self.profiles = {'sentiment': settings.resource_nlp_peak_mb,
                         'ner': settings.resource_nlp_peak_mb,
                         'qwen': settings.resource_qwen_peak_mb,
                         'search': settings.resource_search_peak_mb, 'search_running': 128,
                         'vision': settings.resource_vision_peak_mb, 'image_validation': 192}

    def register_profile(self, name, peak_mb):
        """Future workloads require an explicit measured budget; no vision model is loaded."""
        if not name or peak_mb <= 0 or self.active:
            raise ValueError('invalid_resource_profile')
        self.profiles[name] = peak_mb

    def admit(self, peak_mb):
        import psutil
        available = psutil.virtual_memory().available / 1048576
        required = peak_mb + self.settings.resource_reserve_mb
        self.memory_admission = dict(available_mb=round(available, 1), required_mb=required)
        return available >= required

    def status(self):
        return dict(mode='strict' if self.settings.resource_strict_mode else 'legacy',
                    active=self.active, child_pid=self.child_pid,
                    waiting=len(self.waiters), foreground_requests=self.foreground_requests,
                    reason=self.reason, memory_admission=self.memory_admission,
                    history=self.history[-12:])

    @asynccontextmanager
    async def slot(self, profile, *, background=False):
        if not self.settings.resource_strict_mode:
            yield
            return
        if self.release_guard is not None:
            if not await self.release_guard():
                self.reason = 'model_release_pending'
                raise ResourceDeferred('model_release_pending')
            self.release_guard = None
        peaks = self.profiles
        if profile not in peaks:
            raise ResourceDeferred('unregistered_resource_profile')
        if background and self.foreground_requests:
            raise ResourceDeferred('interactive_work_pending')
        ticket = (1 if background else 0, time.monotonic(), object())
        deadline = time.monotonic() + (0 if background else self.settings.resource_queue_seconds)
        lease = None
        async with self.queue:
            self.waiters.append(ticket)
        try:
            while True:
                async with self.queue:
                    first = min(self.waiters, key=lambda t: t[:2]) == ticket
                    if self.active is None and first:
                        self.lock_path.parent.mkdir(parents=True, exist_ok=True)
                        candidate = FileLock(str(self.lock_path), thread_local=False)
                        try:
                            candidate.acquire(timeout=0)
                        except Timeout:
                            self.reason = 'inference_busy'
                        else:
                            if self.admit(peaks[profile]):
                                lease = candidate
                                self.active, self.reason = profile, None
                                self.started = time.monotonic()
                                self.waiters.remove(ticket)
                                break
                            candidate.release()
                            self.reason = 'memory_pressure'
                            logger.warning('resource_memory_deferred: profile=%s memory=%s',
                                           profile, self.memory_admission)
                            # No active workload can free memory for us here. Do not turn
                            # host pressure into a long, misleading network/model timeout.
                            raise ResourceDeferred('memory_pressure')
                    else:
                        self.reason = 'inference_busy'
                if time.monotonic() >= deadline:
                    raise ResourceDeferred(self.reason)
                await asyncio.sleep(.25)
            try:
                yield
            finally:
                self.history.append(dict(profile=profile, seconds=time.monotonic()-self.started))
                self.history = self.history[-12:]
                self.child_pid = None
                self.active = None
                lease.release()
                lease = None
        finally:
            async with self.queue:
                if ticket in self.waiters:
                    self.waiters.remove(ticket)
                self.queue.notify_all()


def get_resources(settings):
    loop = asyncio.get_running_loop()
    registry = _COORDINATORS.setdefault(loop, {})
    key = settings.database_url
    if key not in registry:
        registry[key] = Resources(settings)
    return registry[key]
