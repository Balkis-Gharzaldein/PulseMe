"""Offline, isolated CPU benchmark. Writes measured results, never downloads models."""
import argparse
import json
import sqlite3
import statistics
import sys
import threading
import time
from pathlib import Path

import psutil

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'backend'))
from app.config import Settings  # noqa: E402
from app.services.arabic_nlp import Engine  # noqa: E402


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--mode', choices=['int8', 'fp32'], required=True)
    parser.add_argument('--tokens', type=int, default=256)
    args = parser.parse_args()
    process = psutil.Process()
    metrics = {'mode': args.mode, 'tokens': args.tokens, 'threads': 2,
               'available_start_mb': psutil.virtual_memory().available / 1048576,
               'peak_rss_mb': 0, 'peak_private_mb': 0, 'min_available_mb': float('inf')}
    stop = threading.Event()

    def sample():
        while not stop.is_set():
            memory = process.memory_info()
            metrics['peak_rss_mb'] = max(metrics['peak_rss_mb'], memory.rss / 1048576)
            metrics['peak_private_mb'] = max(metrics['peak_private_mb'],
                                           getattr(memory, 'private', memory.vms) / 1048576)
            metrics['min_available_mb'] = min(metrics['min_available_mb'],
                                              psutil.virtual_memory().available / 1048576)
            stop.wait(.05)

    sampler = threading.Thread(target=sample, daemon=True)
    sampler.start()
    try:
        engine = Engine(Settings(_env_file=None, analysis_quantize=args.mode == 'int8',
                                 analysis_max_tokens=args.tokens, analysis_torch_threads=2))
        start = time.perf_counter()
        engine.load()
        metrics['load_seconds'] = time.perf_counter() - start
        metrics['loaded_rss_mb'] = process.memory_info().rss / 1048576
        metrics['loaded_private_mb'] = process.memory_info().private / 1048576
        with sqlite3.connect((ROOT / 'pulseme.db').as_uri() + '?mode=ro', uri=True) as db:
            texts = [f'{r[0]}\n{r[1] or r[2] or ""}'[:4000] for r in db.execute(
                'SELECT title, content, excerpt FROM articles WHERE language=? '
                'ORDER BY id DESC LIMIT 20', ('ar',))]
        assert texts
        probes = ['أنا سعيد بهذا الإنجاز الرائع', 'هذا فشل كارثي وخسارة مؤلمة',
                  'اجتمع محمد مع وزارة الزراعة في القاهرة لمناقشة المشروع الجديد']
        metrics['smoke_results'] = engine.infer(probes)
        metrics['batches'] = []
        for size in (1, 2, 4):
            times, output = [], []
            start = time.perf_counter()
            for i in range(0, len(texts), size):
                batch = texts[i:i+size]
                tick = time.perf_counter()
                output.extend(engine.infer(batch))
                times.extend([(time.perf_counter()-tick)/len(batch)]*len(batch))
            elapsed = time.perf_counter()-start
            metrics['batches'].append(dict(batch_size=size, articles=len(output),
                elapsed_seconds=elapsed, articles_per_second=len(output)/elapsed,
                per_article_p50_seconds=statistics.median(times),
                per_article_p95_seconds=sorted(times)[int((len(times)-1)*.95)]))
        long_text = (texts[0] + ' ') * 100
        metrics['long_text'] = []
        for size in (1, 2, 4):
            tick = time.perf_counter()
            engine.infer([long_text] * size)
            elapsed = time.perf_counter()-tick
            metrics['long_text'].append(dict(batch_size=size, batch_seconds=elapsed,
                                              articles_per_second=size/elapsed))
        metrics['final_rss_mb'] = process.memory_info().rss / 1048576
    except Exception as exc:
        metrics['error'] = repr(exc)
        raise
    finally:
        stop.set()
        sampler.join()
        (ROOT / 'reports' / f'nlp-benchmark-{args.mode}-{args.tokens}.json').write_text(
            json.dumps(metrics, ensure_ascii=False, indent=2), encoding='utf-8')
        print(json.dumps(metrics, ensure_ascii=True, indent=2))


if __name__ == '__main__':
    main()
