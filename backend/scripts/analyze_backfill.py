"""Resumable bounded backfill. Use --api if the API owns the model lease."""
import argparse
import asyncio
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.config import Settings  # noqa: E402
from app.database.connection import (  # noqa: E402
    configure_database,
    dispose_database,
    get_session_factory,
    init_db,
)
from app.services.analysis_service import AnalysisWorker  # noqa: E402


async def run(args):
    if args.api:
        import httpx
        async with httpx.AsyncClient(timeout=30) as client:
            response = await client.post(args.api.rstrip('/')+'/api/v1/analysis/archive',
                                         params={'limit': args.limit, 'budget': args.budget})
            response.raise_for_status()
            print(response.text)
        return
    settings = Settings(scheduler_enabled=False)
    configure_database(settings)
    await init_db()
    worker = AnalysisWorker(settings)
    start = time.perf_counter()
    try:
        await worker.warm()
        if worker.engine.status not in {'ready', 'idle'}:
            raise RuntimeError(worker.engine.reason)
        counts = await worker.archive(get_session_factory(), args.limit, args.budget)
        report = dict(counts=counts, elapsed_seconds=time.perf_counter()-start,
                      model_version=worker.engine.version)
        print(json.dumps(report, ensure_ascii=True, indent=2))
        if args.report:
            await asyncio.to_thread(Path(args.report).write_text,
                                    json.dumps(report, indent=2), encoding='utf-8')
    finally:
        await worker.close()
        await dispose_database()


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--limit', type=int, default=10000)
    parser.add_argument('--budget', type=int, default=600)
    parser.add_argument('--api')
    parser.add_argument('--report')
    asyncio.run(run(parser.parse_args()))
