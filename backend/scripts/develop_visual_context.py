"""Bounded development-only comparisons on the old set; never score the new holdout."""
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
from app.services.vision_spec import PROMPT_SHA256, version_for  # noqa: E402


async def main():
    directory = ROOT/'reports/cv-evaluation'
    entries = json.loads((directory/'manifest.json').read_text(encoding='utf-8'))
    output = ROOT/'reports/workspace-development.json'
    records = json.loads(output.read_text(encoding='utf-8')) if output.exists() else []
    started = time.monotonic()
    for mode in ('center_crop', 'letterbox'):
        config = Settings().model_copy(update={'vision_precision': 'fp32',
            'resource_strict_mode': True, 'resource_queue_seconds': 0,
            'vision_preprocessing': mode, 'vision_face_strategy': 'adaptive'})
        service, resources = VisionService(config), get_resources(config)
        for entry in entries:
            if entry['id'] not in {'02', '03', '04', '05', '09'}:
                continue
            if any(row['id'] == entry['id'] and row['version'] == version_for(config)
                   for row in records):
                continue
            if time.monotonic()-started > 36:
                print('Development checkpoint saved; resume unfinished cases only.')
                return
            data = (directory/entry['local_file']).read_bytes()
            assert hashlib.sha256(data).hexdigest() == entry['sha256']
            async with asyncio.timeout(12):
                async with resources.slot('vision'):
                    raw = await service.run_child(data, resources, False)
            if raw['status'] != 'analyzed':
                raise RuntimeError(raw.get('worker_error', raw.get('reason')))
            result = project_result(raw, config)
            result.pop('embedding', None)
            result.update(id=entry['id'], version=version_for(config), prompt_sha256=PROMPT_SHA256)
            records.append(result)
            output.write_text(json.dumps(records, ensure_ascii=False, indent=2), encoding='utf-8')
            print(json.dumps(dict(id=entry['id'], mode=mode, sentiment=result['sentiment'],
                themes=result['themes'], scene=result['scene'], faces=result['face_count'],
                peak_rss_mib=result['metrics']['peak_rss_mib'])), flush=True)


if __name__ == '__main__':
    asyncio.run(main())
