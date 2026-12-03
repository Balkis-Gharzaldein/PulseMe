"""Disposable single-model CPU worker. JSON over pipes; no web/DB access."""
import json
import os
import sys
import threading
import time


def main():
    import psutil

    from app.config import Settings
    from app.services.arabic_nlp import Engine

    request = json.load(sys.stdin)
    settings = Settings(_env_file=None, **request['settings'])
    parents = {os.getppid(), request.get('parent_pid', os.getppid())}

    def watch_parent():
        while all(psutil.pid_exists(pid) for pid in parents):
            info = psutil.Process().memory_info()
            if (psutil.virtual_memory().available/1048576 < settings.resource_reserve_mb or
                    getattr(info, 'private', info.vms)/1048576 > settings.analysis_max_private_mb):
                print('memory_pressure', file=sys.stderr, flush=True)
                os._exit(75)
            time.sleep(1)
        os._exit(70)  # No DB writes in the worker; release an orphaned model immediately.

    threading.Thread(target=watch_parent, daemon=True).start()
    task = request['task']
    assert task in ('sentiment', 'ner')
    engine = Engine(settings)
    started = time.perf_counter()
    engine.load([task])
    loaded = time.perf_counter()
    results = []
    size = settings.analysis_batch_size
    for i in range(0, len(request['texts']), size):
        if psutil.virtual_memory().available / 1048576 < settings.resource_reserve_mb:
            raise MemoryError('memory_pressure')
        results.extend(engine.infer(request['texts'][i:i+size]))
    memory = psutil.Process().memory_info()
    json.dump(dict(results=results, metrics=dict(task=task, pid=os.getpid(),
        load_seconds=loaded-started,
        total_seconds=time.perf_counter()-started, rss_mib=memory.rss/1048576,
        peak_rss_mib=getattr(memory, 'peak_wset', memory.rss)/1048576,
        private_mib=getattr(memory, 'private', memory.vms)/1048576)), sys.stdout)


if __name__ == '__main__':
    main()
