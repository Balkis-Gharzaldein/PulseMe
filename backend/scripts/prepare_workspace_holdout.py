"""Prepare at most 15 fresh candidate photos after the candidate freeze; infer no labels."""
import argparse
import asyncio
import csv
import hashlib
import html
import json
import random
import sqlite3
import sys
import time
from pathlib import Path

import feedparser
import httpx

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT/'backend'))
from app.config import Settings  # noqa: E402
from app.services.image_fetch import fetch_image  # noqa: E402
from app.services.resources import get_resources  # noqa: E402
from app.services.searxng_discovery import SearxngDiscovery  # noqa: E402
from app.services.vision_engine import decode_image  # noqa: E402
from app.utils.image_metadata import rss_image, search_image  # noqa: E402

QUERIES = {
    'celebration_candidates': 'احتفالات فوز منتخب كأس بطولة',
    'routine_candidates': 'فريق عمل مختبر أبحاث علمية',
    'disaster_candidates': 'دمار مباني زلزال فيضانات',
}
BROADER_QUERIES = {'routine_candidates': 'مختبر', 'disaster_candidates': 'زلزال',
                   'celebration_candidates': 'احتفالات'}


def checked_freeze():
    state = json.loads((ROOT/'reports/workspace-candidate-freeze.json').read_text(encoding='utf-8'))
    for filename, expected in state['code_sha256'].items():
        if hashlib.sha256((ROOT/filename).read_bytes()).hexdigest() != expected:
            raise RuntimeError('candidate_changed_after_freeze')
    return state


def old_examples():
    manifest = json.loads((ROOT/'reports/cv-evaluation/manifest.json').read_text(encoding='utf-8'))
    urls = {entry['image_url'] for entry in manifest}
    hashes = {entry['sha256'] for entry in manifest}
    with sqlite3.connect((ROOT/'pulseme.db').as_uri()+'?mode=ro', uri=True) as connection:
        hashes.update(row[0] for row in connection.execute('SELECT image_hash FROM vision_cache'))
    for name in ('cv-benchmark-techwd.json', 'cv-benchmark-techwd-fixed.json'):
        path = ROOT/'reports'/name
        if path.exists():
            row = json.loads(path.read_text(encoding='utf-8'))
            if row.get('image_sha256'):
                hashes.add(row['image_sha256'])
            if row.get('image_url'):
                urls.add(row['image_url'])
    return urls, hashes


def finish(directory, records, freeze):
    if len(records) != 15:
        print(f'{len(records)}/15 fresh candidates saved; balance is not yet human-verified.')
        return
    records = list(records)
    random.Random(20261204).shuffle(records)
    for index, row in enumerate(records, 1):
        row['id'] = f'{index:02}'
    manifest = dict(freeze_version=freeze['model_version'], freeze_at=freeze['frozen_at'],
        required_balance=dict(positive=5, neutral=5, negative=5),
        human_balance_verified=False, scored=False, images=records)
    (directory/'manifest.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2),
                                          encoding='utf-8')
    with (directory/'labels.csv').open('x', newline='', encoding='utf-8-sig') as stream:
        writer = csv.DictWriter(stream, fieldnames=['id', 'human_sentiment', 'human_themes',
            'human_face_count', 'ambiguous', 'notes'])
        writer.writeheader()
        writer.writerows(dict(id=row['id']) for row in records)
    cards = ''.join(f'<article><h2>{row["id"]} · {html.escape(row["publisher"])}</h2>'
        f'<img src="{row["file"]}" alt="{row["id"]}"></article>' for row in records)
    page = ('<!doctype html><html lang="en"><meta charset="utf-8">'
        '<title>PulseMe — fresh 15-image holdout</title><style>'
        'body{font-family:system-ui;background:#f5f8fc;color:#0b1f3a;margin:24px;line-height:1.7}'
        'main{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:16px}'
        'article{padding:16px;background:white;border:1px solid #e2e9f3;border-radius:18px}'
        'img{width:100%;height:260px;object-fit:contain}</style>'
        '<h1>Fresh 15-image holdout / مجموعة تقييم جديدة من 15 صورة</h1>'
        '<p>Prompts and thresholds were frozen before collection. No model predictions '
        'or suggested labels are shown. Label images independently, not their headlines.</p>'
        '<p dir="rtl">تم تثبيت المطالبات والعتبات قبل جمع الصور. لا توجد اقتراحات تصنيف '
        'أو نتائج نموذج. صنّف الصور بذاتها؛ لا تُجبر التصنيف لإكمال العدد.</p>'
        '<p>Edit labels.csv: human_sentiment = positive / neutral / negative. '
        'The final scored set must have exactly 5 of each. If the images do not meet '
        'that balance, report the mismatch; evaluation is blocked instead of changing labels.</p>'
        '<p>human_themes: semicolon-separated celebration;destruction;conflict;protest;calm;'
        'disaster;health_medicine;professional_work;agriculture;education_research;sports. '
        'Use none for no theme, blank if unlabelled. Face count is optional: clear frontal '
        'faces, not all people; leave uncertain counts blank and explain in notes.</p>'
        '<p>Mark ambiguous=yes where needed. These cases require review before a balanced '
        '15-image evaluation can be completed. Original annotations are never overwritten.</p>'
        '<main>'+cards+'</main></html>')
    (directory/'index.html').write_text(page, encoding='utf-8')
    print('15 fresh candidates ready. Human labels and exact 5/5/5 balance are required; unscored.')


async def main(budget, fill_empty=False, rss_fallback=False):
    freeze = checked_freeze()
    directory = ROOT/'reports/workspace-evaluation'
    directory.mkdir(exist_ok=True)
    (directory/'images').mkdir(exist_ok=True)
    if (directory/'manifest.json').exists():
        print('Fresh candidate set exists; labels/photos preserved. No inference or downloads run.')
        return
    pool_path = directory/'candidate-pool.json'
    config = Settings().model_copy(update={'resource_strict_mode': True,
        'resource_queue_seconds': 0, 'local_service_startup_seconds': 15,
        'search_timeout_seconds': 8})
    if rss_fallback:
        pools = json.loads(pool_path.read_text(encoding='utf-8')) if pool_path.exists() else {}
        sem = asyncio.Semaphore(3)
        async with httpx.AsyncClient(trust_env=False, follow_redirects=True, timeout=8,
            headers={'User-Agent': config.http_user_agent}) as client:
            async def feed_images(feed):
                async with sem:
                    try:
                        async with asyncio.timeout(10):
                            async with client.stream('GET', feed.url) as response:
                                response.raise_for_status()
                                body = bytearray()
                                async for block in response.aiter_bytes():
                                    body.extend(block)
                                    if len(body) > 2500000:
                                        raise ValueError('feed_too_large')
                            images = []
                            for entry in feedparser.parse(bytes(body)).entries:
                                image, source = rss_image(entry, entry.get('link') or feed.url)
                                if image and entry.get('link'):
                                    images.append(dict(article_url=entry['link'], image_url=image,
                                        publisher=feed.name, provenance=source,
                                        headline_for_selection=entry.get('title', '')))
                            return images
                    except Exception as exc:
                        print(f'RSS metadata skipped {feed.name}: {type(exc).__name__}', flush=True)
                        return []
            rows = await asyncio.gather(*(feed_images(feed) for feed in config.enabled_rss_feeds
                if feed.name in {'BBC Arabic', 'France 24 Arabic', 'Tech-WD', 'ArabHardware'}))
        images = [image for group in rows for image in group]
        adverse = ('قصف', 'غزة', 'زلزال', 'فيضان', 'حرائق', 'حريق', 'قتلى', 'ضحايا',
                   'حرب', 'دمار', 'هجوم', 'غرق')
        disaster = [row for row in images if any(word in row['headline_for_selection']
                                               for word in adverse)]
        routine = [row for row in images if row not in disaster]
        for name, rows in [('routine_candidates', routine), ('disaster_candidates', disaster)]:
            present = pools.setdefault(name, [])
            known = {row['image_url'] for row in present}
            present.extend(row for row in rows if row['image_url'] not in known)
            print(f'{name}: {len(present)} metadata candidates (not human labels)', flush=True)
        pool_path.write_text(json.dumps(pools, ensure_ascii=False, indent=2), encoding='utf-8')
        return
    if not pool_path.exists() or fill_empty:
        discovery = SearxngDiscovery(config, retain_session=True)
        pools = json.loads(pool_path.read_text(encoding='utf-8')) if pool_path.exists() else {}
        attempts = []
        try:
            async with asyncio.timeout(40):
                await discovery.start_session()
                async with httpx.AsyncClient(trust_env=False, timeout=8) as client:
                    for name, query in QUERIES.items():
                        if pools.get(name):
                            continue
                        if fill_empty:
                            query = BROADER_QUERIES[name]
                        response = await client.get(config.searxng_base_url.rstrip('/')+'/search',
                            params=dict(q=query, categories='news', language='ar', format='json'))
                        response.raise_for_status()
                        payload = response.json()
                        attempts.append(dict(group=name, query=query,
                            unresponsive_engines=payload.get('unresponsive_engines', []),
                            raw_results=len(payload.get('results', []))))
                        pools[name] = []
                        for row in payload.get('results', []):
                            image, source = search_image(row, config.searxng_base_url)
                            if image and row.get('url'):
                                pools[name].append(dict(article_url=row['url'], image_url=image,
                                    publisher=httpx.URL(row['url']).host, provenance=source))
                        print(f'{name}: {len(pools[name])} candidate URLs', flush=True)
                        if payload.get('unresponsive_engines'):
                            print(json.dumps(attempts[-1], ensure_ascii=True), flush=True)
                        await asyncio.sleep(3)
        finally:
            await discovery.end_session()
        pool_path.write_text(json.dumps(pools, ensure_ascii=False, indent=2), encoding='utf-8')
        (directory/'metadata-attempts.json').write_text(json.dumps(attempts, ensure_ascii=False,
                                                                indent=2), encoding='utf-8')
        print('Candidate metadata checkpoint saved; rerun for bounded validation (no scoring).')
        return
    pools = json.loads(pool_path.read_text(encoding='utf-8'))
    state_path = directory/'selection.json'
    records = json.loads(state_path.read_text(encoding='utf-8')) if state_path.exists() else []
    rejected_path = directory/'skipped-candidates.json'
    rejected = (json.loads(rejected_path.read_text(encoding='utf-8'))
                if rejected_path.exists() else [])
    excluded_urls, excluded_hashes = old_examples()
    excluded_urls.update(row['image_url'] for row in records)
    excluded_urls.update(row['image_url'] for row in rejected)
    excluded_hashes.update(row['sha256'] for row in records)
    started = time.monotonic()
    async with get_resources(config).slot('image_validation'):
        for group, candidates in pools.items():
            # Prefer provided full-size publishers over small BBC thumbnails; never rewrite URLs.
            priorities = {'France 24 Arabic': 0, 'Tech-WD': 1, 'ArabHardware': 2, 'BBC Arabic': 3}
            candidates = sorted(candidates, key=lambda row: priorities.get(row['publisher'], 0))
            for row in candidates:
                if sum(item['selection_group'] == group for item in records) >= 5:
                    break
                if row['image_url'] in excluded_urls:
                    continue
                if group == 'routine_candidates' and sum(
                        item['selection_group'] == group and item['publisher'] == row['publisher']
                        for item in records) >= 2:
                    continue
                if time.monotonic()-started > budget-10:
                    print(f'Checkpoint: {len(records)}/15; rerun unfinished candidate validation.')
                    return
                try:
                    data, mime = await fetch_image(row['image_url'], config)
                    sha = hashlib.sha256(data).hexdigest()
                    if sha in excluded_hashes:
                        rejected.append(dict(image_url=row['image_url'],
                                             reason='previously_analyzed_or_duplicate'))
                        rejected_path.write_text(json.dumps(rejected, indent=2), encoding='utf-8')
                        excluded_urls.add(row['image_url'])
                        continue
                    image, validation = decode_image(data, config.vision_max_pixels)
                    image.close()
                except Exception as exc:
                    rejected.append(dict(image_url=row['image_url'], reason=type(exc).__name__))
                    rejected_path.write_text(json.dumps(rejected, indent=2), encoding='utf-8')
                    excluded_urls.add(row['image_url'])
                    print(f'Candidate skipped: {type(exc).__name__}', flush=True)
                    continue
                filename = f'images/candidate-{len(records)+1:02}.img'
                (directory/filename).write_bytes(data)
                records.append(dict(row, sha256=sha, file=filename, validation=validation,
                                    mime=mime, selection_group=group))
                excluded_urls.add(row['image_url'])
                excluded_hashes.add(sha)
                state_path.write_text(json.dumps(records, ensure_ascii=False, indent=2),
                                      encoding='utf-8')
                print(f'Fresh candidate {len(records)}/15 validated; no model inference.',
                      flush=True)
    finish(directory, records, freeze)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--budget', type=int, default=40)
    parser.add_argument('--fill-empty', action='store_true')
    parser.add_argument('--rss-fallback', action='store_true')
    args = parser.parse_args()
    asyncio.run(main(args.budget, args.fill_empty, args.rss_fallback))
