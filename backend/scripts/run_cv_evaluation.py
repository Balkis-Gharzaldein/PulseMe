"""Checkpointed predictions/benchmarks for the ten-image set; human labels stay untouched."""
import argparse
import asyncio
import hashlib
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT/'backend'))
from app.config import Settings  # noqa: E402
from app.services.resources import get_resources  # noqa: E402
from app.services.vision_service import VisionService, project_result  # noqa: E402
from app.services.vision_spec import model_version  # noqa: E402


async def main(budget):
    directory = ROOT/'reports/cv-evaluation'
    manifest = json.loads((directory/'manifest.json').read_text(encoding='utf-8'))
    output = directory/'predictions.json'
    records = json.loads(output.read_text()) if output.exists() else []
    started = time.monotonic()
    for precision in ('fp32', 'int8'):
        settings = Settings().model_copy(update={'resource_strict_mode': True,
            'resource_queue_seconds': 0, 'vision_precision': precision,
            'vision_worker_seconds': 35})
        service, resources = VisionService(settings), get_resources(settings)
        for entry in manifest:
            if any(row['id'] == entry['id'] and row['precision'] == precision and
                   row['model_version'] == model_version(precision) for row in records):
                continue
            remaining = budget-(time.monotonic()-started)
            if remaining < 8:
                print(f'budget checkpoint: {len(records)}/20 predictions saved; resume command')
                return
            data = (directory/entry['local_file']).read_bytes()
            if hashlib.sha256(data).hexdigest() != entry['sha256']:
                raise RuntimeError('evaluation_image_changed')
            async with asyncio.timeout(min(remaining, 40)):
                async with resources.slot('vision'):
                    raw = await service.run_child(data, resources, False)
            if raw['status'] != 'analyzed':
                raise RuntimeError(raw.get('worker_error') or raw.get('reason'))
            result = dict(project_result(raw, settings), id=entry['id'], precision=precision,
                model_version=model_version(precision), image_sha256=entry['sha256'])
            result.pop('embedding', None)
            records.append(result)
            pending = output.with_suffix('.pending.json')
            pending.write_text(json.dumps(records, ensure_ascii=False, indent=2), encoding='utf-8')
            pending.replace(output)
            print(f'{precision} image {entry["id"]}/10 saved; '
                  f'peak={raw["metrics"]["peak_rss_mib"]:.1f}MiB', flush=True)
    print('20/20 predictions complete; labels.csv still requires human labels.', flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--budget', type=int, default=45)
    asyncio.run(main(parser.parse_args().budget))
