"""One bounded raw news response; never substitute unrelated image-search results."""
import asyncio
import json
import sys
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT/'backend'))
from app.config import Settings  # noqa: E402
from app.services.searxng_discovery import SearxngDiscovery  # noqa: E402
from app.utils.image_metadata import search_image  # noqa: E402


async def main():
    settings = Settings().model_copy(update={'resource_strict_mode': True,
                                            'resource_queue_seconds': 0})
    discovery = SearxngDiscovery(settings, retain_session=True)
    report = dict(query='الذكاء الاصطناعي', substituted_image_search=False)
    try:
        async with asyncio.timeout(35):
            await discovery.start_session()
            async with httpx.AsyncClient(trust_env=False, timeout=10) as client:
                response = await client.get(settings.searxng_base_url.rstrip('/')+'/search',
                    params={'q': report['query'], 'format': 'json', 'language': 'ar',
                            'categories': 'news', 'time_range': settings.searxng_time_range})
                response.raise_for_status()
                payload = response.json()
            rows = payload.get('results', [])
            images = []
            for row in rows:
                url, source = search_image(row, settings.searxng_base_url)
                images.append(dict(article_url=row.get('url'), image_url=url, source=source,
                    image_fields={key: row.get(key) for key in (
                        'img_src', 'thumbnail', 'thumbnail_src', 'image_url') if row.get(key)}))
            report.update(outcome='completed', results=len(rows),
                images_available=sum(bool(row['image_url']) for row in images),
                unresponsive_engines=payload.get('unresponsive_engines', []), samples=images)
    except Exception as exc:
        report.update(outcome='blocked_or_failed', reason=f'{type(exc).__name__}: {exc}')
    finally:
        await discovery.end_session()
    assert (ROOT/'reports').is_dir()
    (ROOT/'reports/cv-searxng-images.json').write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(report, ensure_ascii=True, indent=2))


if __name__ == '__main__':
    asyncio.run(main())
