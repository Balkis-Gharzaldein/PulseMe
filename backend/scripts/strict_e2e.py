"""One real browser run with memory monitoring and cleanup of owned processes only.

Requires the existing local Playwright helper path via --browser-script.
No model downloads, archive backfill or test-data insertion.
"""
import argparse
import asyncio
import json
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import httpx
import psutil

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT/'backend'))


async def serve(stop):
    import uvicorn
    server = uvicorn.Server(uvicorn.Config('app.main:app', host='127.0.0.1', port=8000,
                                          timeout_graceful_shutdown=10))

    async def watch():
        while not stop.exists():  # noqa: ASYNC110 -- stop signal is a file from another process
            await asyncio.sleep(.5)
        server.should_exit = True

    watcher = asyncio.create_task(watch())
    try:
        await server.serve()
    finally:
        watcher.cancel()


def stop_tree(pid):
    try:
        parent = psutil.Process(pid)
        children = parent.children(recursive=True)
        for p in children+[parent]:
            try:
                p.kill()
            except psutil.Error:
                pass
        psutil.wait_procs(children+[parent], timeout=5)
    except psutil.Error:
        pass


def main(args):
    tmp = Path(tempfile.gettempdir())/'opencode'
    tmp.mkdir(exist_ok=True)
    stop = tmp/f'strict-e2e-stop-{time.time_ns()}'
    report = dict(started=time.time(), samples=[], outcome='starting')
    owned, streams = [], []

    def start(argv, name, cwd):
        stream = (tmp/f'strict-e2e-{name}.log').open('w', encoding='utf-8')
        streams.append(stream)
        process = subprocess.Popen(argv, cwd=cwd, stdout=stream, stderr=subprocess.STDOUT)
        owned.append(process)
        return process

    def sample():
        memory = psutil.virtual_memory().available/1048576
        process_memory = []
        for process in owned:
            try:
                for p in [psutil.Process(process.pid)]+psutil.Process(process.pid).children(True):
                    try:
                        info = p.memory_info()
                        process_memory.append(dict(pid=p.pid, rss_mib=info.rss/1048576))
                    except psutil.Error:
                        pass
            except psutil.Error:
                pass
        report['samples'].append(dict(time=time.time(), available_mib=memory,
                                      processes=process_memory))
        (ROOT/'reports'/'strict-e2e-memory.json').write_text(json.dumps(report, indent=2),
                                                          encoding='utf-8')
        return memory

    try:
        with httpx.Client(trust_env=False, timeout=1) as client:
            for url in ['http://127.0.0.1:8000/health','http://localhost:3000']:
                try:
                    client.get(url)
                except httpx.HTTPError:
                    continue
                raise RuntimeError('port already in use; existing services left untouched')
            start([sys.executable, str(Path(__file__).resolve()), '--serve', str(stop)],
                  'backend', str(ROOT))
            start([shutil.which('node'), 'node_modules/next/dist/bin/next', 'start', '-p', '3000'],
                  'frontend', str(ROOT/'frontend'))
            ready = False
            for _ in range(45):
                if sample() < 512:
                    report['outcome'] = 'stopped_memory_startup'
                    return
                try:
                    ready = (client.get('http://127.0.0.1:8000/health').status_code == 200
                             and client.get('http://localhost:3000').status_code == 200)
                except httpx.HTTPError:
                    pass
                if ready:
                    break
                time.sleep(1)
            if not ready:
                raise RuntimeError('service_startup_failed')
            browser = start([shutil.which('node'), args.browser_script], 'browser', str(ROOT))
            deadline = time.monotonic()+420
            print('Real browser test running; memory guard is active', flush=True)
            while browser.poll() is None:
                if sample() < 512:
                    report['outcome'] = 'stopped_memory'
                    stop_tree(browser.pid)
                    return
                if time.monotonic() > deadline:
                    raise TimeoutError('single_test_deadline_exceeded')
                time.sleep(1)
            browser_report = json.loads((ROOT/'reports'/'strict-e2e-browser.json').read_text(
                encoding='utf-8'))
            report['outcome'] = browser_report['outcome']
            report['browser_exit'] = browser.returncode
    except Exception as exc:
        report['outcome'], report['error'] = 'failed', repr(exc)
    finally:
        stop.touch()
        if owned:
            try:
                owned[0].wait(timeout=20)
            except subprocess.TimeoutExpired:
                stop_tree(owned[0].pid)
        for p in reversed(owned):
            if p.poll() is None:
                stop_tree(p.pid)
        for stream in streams:
            stream.close()
        report['min_available_mib'] = min((s['available_mib'] for s in report['samples']),
                                           default=0)
        report['finished'] = time.time()
        (ROOT/'reports'/'strict-e2e-memory.json').write_text(json.dumps(report, indent=2),
                                                          encoding='utf-8')
        print(json.dumps({k:v for k,v in report.items() if k != 'samples'}, indent=2))


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--serve', type=Path)
    parser.add_argument('--browser-script')
    args = parser.parse_args()
    if args.serve:
        asyncio.run(serve(args.serve))
    else:
        main(args)
