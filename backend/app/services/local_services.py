"""Bounded lifetimes for local services started by PulseMe, never unrelated WSL work."""
import asyncio
import os
import shutil
import weakref
from pathlib import Path
from urllib.parse import urlparse

import httpx

_SERVICES = weakref.WeakKeyDictionary()
KEEPER_PATH = Path(__file__).resolve().parents[3] / 'ops' / 'searxng' / 'keep_running.py'


def managed_search(settings):
    url = urlparse(settings.searxng_base_url)
    return bool(settings.resource_strict_mode and settings.local_services_managed
                and os.name == 'nt' and shutil.which('wsl.exe')
                and url.hostname in {'localhost', '127.0.0.1'} and url.port == 8888)


async def command(*args, deadline=15):
    process = await asyncio.create_subprocess_exec(*args, stdout=asyncio.subprocess.PIPE,
                                                    stderr=asyncio.subprocess.PIPE)
    try:
        stdout, stderr = await asyncio.wait_for(process.communicate(), deadline)
        if process.returncode:
            raise RuntimeError(stderr.decode(errors='replace')[-500:])
        return stdout
    finally:
        if process.returncode is None:
            process.kill()
        await process.wait()


async def finish_cleanup(function):
    task = asyncio.create_task(function())
    try:
        await asyncio.shield(task)
    except asyncio.CancelledError:
        await task
        raise


class LocalServices:
    def __init__(self, settings):
        self.settings = settings
        self.keeper = None
        self.ollama = None
        self.search_owned = False

    async def available(self, base, path):
        try:
            async with httpx.AsyncClient(trust_env=False, timeout=1) as client:
                response = await client.get(base.rstrip('/')+path)
                return response.status_code == 200
        except httpx.HTTPError:
            return False

    async def wait_ready(self, base, path):
        async with asyncio.timeout(self.settings.local_service_startup_seconds):
            while not await self.available(base, path):  # noqa: ASYNC110 -- bounded readiness probe
                await asyncio.sleep(.5)

    async def search_start(self):
        base = self.settings.searxng_base_url
        if await self.available(base, '/config'):
            return
        if not managed_search(self.settings):
            raise RuntimeError('local_search_unavailable')
        self.search_owned = True
        await command('wsl.exe', '-d', 'Ubuntu', '-u', 'root', '--exec', 'systemctl',
                      'start', 'pulseme-searxng.service',
                      deadline=self.settings.local_service_startup_seconds)
        linux_path = '/mnt/' + KEEPER_PATH.drive[0].lower() + KEEPER_PATH.as_posix()[2:]
        self.keeper = await asyncio.create_subprocess_exec(
            'wsl.exe', '-d', 'Ubuntu', '--exec', 'python3', linux_path, '--seconds', '60',
            stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL)
        await self.wait_ready(base, '/config')

    async def search_stop(self):
        if not self.search_owned:
            return
        try:
            await command('wsl.exe', '-d', 'Ubuntu', '-u', 'root', '--exec', 'systemctl',
                          'stop', 'pulseme-searxng.service', deadline=10)
        finally:
            if self.keeper and self.keeper.returncode is None:
                self.keeper.terminate()
                await self.keeper.wait()
            self.keeper, self.search_owned = None, False
        # WSL is shared with the user: never --shutdown or --terminate a distro.

    async def ollama_start(self):
        base = self.settings.ollama_base_url
        if await self.available(base, '/api/version'):
            return
        url = urlparse(base)
        executable = shutil.which('ollama')
        if not (self.settings.local_services_managed and executable
                and url.hostname in {'localhost', '127.0.0.1'} and url.port == 11434):
            raise RuntimeError('local_ollama_unavailable')
        self.ollama = await asyncio.create_subprocess_exec(
            executable, 'serve', stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.DEVNULL,
            env=dict(os.environ, OLLAMA_NUM_PARALLEL='1', OLLAMA_MAX_LOADED_MODELS='1'))
        await self.wait_ready(base, '/api/version')

    async def ollama_release(self):
        try:
            async with httpx.AsyncClient(trust_env=False, timeout=15) as client:
                response = await client.post(self.settings.ollama_base_url.rstrip('/')+
                    '/api/generate', json={'model': self.settings.ollama_model, 'keep_alive': 0})
                response.raise_for_status()
        finally:
            if self.ollama and self.ollama.returncode is None:
                self.ollama.terminate()
                try:
                    await asyncio.wait_for(self.ollama.wait(), 3)
                except TimeoutError:
                    self.ollama.kill()
                    await self.ollama.wait()
            self.ollama = None

    async def ollama_clear(self):
        try:
            # Windows can take just over two seconds to report a refused loopback
            # connection. A two-second connect limit misclassifies a stopped daemon
            # as unknown, leaving the shared AI slot permanently release-blocked.
            async with httpx.AsyncClient(
                trust_env=False, timeout=httpx.Timeout(2, connect=5)
            ) as client:
                response = await client.get(self.settings.ollama_base_url.rstrip('/')+'/api/ps')
                response.raise_for_status()
                return not any(m.get('name') == self.settings.ollama_model
                               for m in response.json().get('models', []))
        except httpx.ConnectError:
            return True
        except (httpx.HTTPError, ValueError):
            return False

    async def close(self):
        await self.search_stop()
        if self.ollama:
            await self.ollama_release()


def get_local_services(settings):
    registry = _SERVICES.setdefault(asyncio.get_running_loop(), {})
    if settings.database_url not in registry:
        registry[settings.database_url] = LocalServices(settings)
    return registry[settings.database_url]
