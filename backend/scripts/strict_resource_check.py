"""One focused lifecycle/quality check; does not repeat archive analysis."""
import asyncio
import json
import sys
import time
from pathlib import Path

import psutil

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'backend'))
from app.config import Settings  # noqa: E402
from app.database.connection import (  # noqa: E402
    configure_database,
    dispose_database,
    get_session_factory,
    init_db,
)
from app.services.managed_nlp import ManagedEngine  # noqa: E402
from app.services.resources import get_resources  # noqa: E402


async def main():
    settings = Settings(scheduler_enabled=False, resource_queue_seconds=0)
    configure_database(settings)
    await init_db()
    engine = ManagedEngine(settings)
    process = psutil.Process()
    report = dict(parent_before_rss_mib=process.memory_info().rss/1048576,
                  available_before_mib=psutil.virtual_memory().available/1048576)
    samples = []

    async def monitor():
        while True:
            children = process.children(recursive=True)
            memory = []
            for p in children:
                try:
                    memory.append(dict(pid=p.pid, rss_mib=p.memory_info().rss/1048576))
                except psutil.Error:
                    pass
            samples.append(dict(available_mib=psutil.virtual_memory().available/1048576,
                                children=memory))
            await asyncio.sleep(.1)

    monitoring = asyncio.create_task(monitor())
    try:
        texts = ['أنا سعيد بهذا الإنجاز الرائع', 'هذا فشل كارثي وخسارة مؤلمة',
                 'اجتمع محمد مع وزارة الزراعة في القاهرة لمناقشة المشروع الجديد']
        async with get_session_factory()() as session:
            started = time.perf_counter()
            output = await engine.infer(texts, session)
            report['seconds'] = time.perf_counter()-started
            report['output'] = output
            assert all(not r['task_errors'] for r in output), output
            reference = json.loads((ROOT/'reports'/'nlp-benchmark-fp32-256.json').read_text(
                encoding='utf-8'))['smoke_results']
            for actual, expected in zip(output, reference, strict=True):
                assert actual['sentiment']['label'] == expected['sentiment']['label']
                assert abs(actual['sentiment']['confidence']-
                           expected['sentiment']['confidence']) < .0001
                assert [(e['text'], e['label'], e['start_char'], e['end_char'])
                        for e in actual['entities']] == [
                    (e['text'], e['label'], e['start_char'], e['end_char'])
                    for e in expected['entities']]
            report['matches_existing_fp32'] = True
            before = engine.inference_calls
            cached = await engine.infer(texts, session)
            assert cached == output
            report['repeat_child_starts'] = engine.inference_calls-before
            assert report['repeat_child_starts'] == 0
        report['model_metrics'] = engine.metrics
        report['children_exited'] = all(not psutil.pid_exists(m['pid']) for m in engine.metrics)
        report['parent_has_torch'] = 'torch' in sys.modules
        report['parent_after_rss_mib'] = process.memory_info().rss/1048576
        report['min_available_mib'] = min(s['available_mib'] for s in samples)
        report['resources'] = get_resources(settings).status()
        assert report['children_exited'] and not report['parent_has_torch']
        assert report['resources']['active'] is None
    finally:
        report.setdefault('model_metrics', engine.metrics)
        report.setdefault('min_available_mib', min(
            (s['available_mib'] for s in samples), default=0))
        report.setdefault('parent_after_rss_mib', process.memory_info().rss/1048576)
        monitoring.cancel()
        try:
            await monitoring
        except asyncio.CancelledError:
            pass
        await dispose_database()
        (ROOT/'reports'/'strict-resource-check.json').write_text(
            json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
        print(json.dumps(report, ensure_ascii=True, indent=2))


if __name__ == '__main__':
    asyncio.run(main())
