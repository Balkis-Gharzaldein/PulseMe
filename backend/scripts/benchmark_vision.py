"""One real image, sequential disposable FP32/INT8 workers; no image files or DB writes."""
import argparse
import asyncio
import hashlib
import json
import math
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT/'backend'))
from app.config import Settings  # noqa: E402
from app.services.image_fetch import fetch_image  # noqa: E402
from app.services.resources import get_resources  # noqa: E402
from app.services.vision_service import VisionService, project_result  # noqa: E402


async def main(args):
    started = time.monotonic()
    settings = Settings().model_copy(update={'resource_strict_mode': True,
        'resource_queue_seconds': 0, 'vision_worker_seconds': 35})
    records = []
    report = dict(image_url=args.url, database_writes=False)
    try:
        async with asyncio.timeout(48):
            data, mime = await fetch_image(args.url, settings)
            report.update(image_sha256=hashlib.sha256(data).hexdigest(), content_type=mime)
            for precision in ('fp32', 'int8'):
                config = settings.model_copy(update={'vision_precision': precision})
                service = VisionService(config)
                resources = get_resources(config)
                async with resources.slot('vision'):
                    raw = await service.run_child(data, resources, False)
                result = project_result(raw, config)
                result['precision'] = precision
                records.append(result)
        if len(records) == 2 and all(r.get('similarities') for r in records):
            a, b = records
            drift = [abs(a['similarities'][key]-b['similarities'][key])
                     for key in a['similarities']]
            va, vb = a['embedding'], b['embedding']
            cosine = sum(x*y for x, y in zip(va, vb, strict=True))/(
                math.sqrt(sum(x*x for x in va))*math.sqrt(sum(x*x for x in vb)))
            report['comparison'] = dict(max_sentiment_score_drift=max(drift),
                embedding_cosine=cosine, top_label_agreement=max(a['similarities'],
                key=a['similarities'].get) == max(b['similarities'], key=b['similarities'].get),
                interpreted_label_agreement=a.get('sentiment') == b.get('sentiment'))
            report['outcome'] = 'passed'
        else:
            report['outcome'] = 'failed'
    except Exception as exc:
        report.update(outcome='blocked_or_failed', reason=f'{type(exc).__name__}: {exc}')
    report.update(records=records, seconds=time.monotonic()-started,
                  parent_runtime_imports=[name for name in ('torch', 'onnxruntime', 'cv2', 'PIL')
                                          if name in sys.modules])
    output = ROOT/'reports'/f'cv-benchmark-{args.name}.json'
    assert output.parent.is_dir()
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    summary = dict(report)
    summary['records'] = [{k: v for k, v in row.items() if k != 'embedding'} for row in records]
    print(json.dumps(summary, ensure_ascii=True, indent=2))


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--url', required=True)
    parser.add_argument('--name', default='sample')
    asyncio.run(main(parser.parse_args()))
