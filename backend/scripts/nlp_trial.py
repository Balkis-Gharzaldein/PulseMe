"""Real archive + API/cache proof, with a pre-migration backup and field fingerprint."""
import argparse
import asyncio
import hashlib
import json
import sqlite3
import sys
import time
from collections import Counter
from pathlib import Path

import httpx
from sqlalchemy import func, select

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'backend'))
from app.config import Settings  # noqa: E402
from app.database.connection import (  # noqa: E402
    configure_database,
    dispose_database,
    get_session,
    get_session_factory,
    init_db,
)
from app.database.models import Article, ArticleEntity, ArticleSentiment, DiscoveryCache  # noqa: E402
from app.main import create_app  # noqa: E402
from app.schemas.search import SearchRequest  # noqa: E402
from app.services.analysis_service import AnalysisWorker  # noqa: E402
from app.services.search_service import SearchService  # noqa: E402


def fingerprint(backup=False):
    with sqlite3.connect((ROOT / 'pulseme.db').as_uri()+'?mode=ro', uri=True) as db:
        if backup:
            target = ROOT / 'reports' / 'nlp-before.sqlite3'
            if not target.exists():
                with sqlite3.connect(target) as dest:
                    db.backup(dest)
        columns = [r[1] for r in db.execute('PRAGMA table_info(articles)')
                   if not r[1].startswith('analysis_')]
        values = db.execute('SELECT '+','.join(columns)+' FROM articles ORDER BY id').fetchall()
        return dict(rows=len(values), sha256=hashlib.sha256(
            json.dumps(values, ensure_ascii=False).encode()).hexdigest())


async def capture():
    from app.services.searxng_discovery import SearxngDiscovery
    settings = Settings()
    provider = SearxngDiscovery(settings)
    items = await provider.search(SearchRequest(keywords=['الزراعة'],
        sources=['web_search'], expand_query=False, max_results=10))
    assert items, getattr(provider, 'errors', [])
    payload = dict(source='fresh SearXNG discovery, captured before model load',
                   articles=[a.model_dump(mode='json') for a in items[:10]])
    await asyncio.to_thread((ROOT/'reports'/'nlp-searxng-input.json').write_text,
        json.dumps(payload, ensure_ascii=False, indent=2), encoding='utf-8')
    print('Fresh SearXNG articles:', len(payload['articles']))


async def main(output, source=None):
    report = {'before': await asyncio.to_thread(fingerprint, True)}
    settings = Settings(scheduler_enabled=False, query_expansion_enabled=False)
    configure_database(settings)
    await init_db()
    factory = get_session_factory()
    worker = AnalysisWorker(settings)
    try:
        await worker.warm()
        assert worker.engine.status == 'ready', worker.engine.reason
        started = time.perf_counter()
        report['backfill'] = await worker.archive(factory, 10000, 600)
        report['backfill_seconds'] = time.perf_counter()-started
        async with factory() as session:
            report['archive_counts'] = dict((await session.execute(select(
                Article.analysis_status, func.count()).group_by(Article.analysis_status))).all())
            report['sentiment_rows'] = await session.scalar(select(func.count()).select_from(
                ArticleSentiment))
            report['entity_mentions'] = await session.scalar(select(func.count()).select_from(
                ArticleEntity))
            if source:
                from app.schemas.search import SearchArticle
                captured = json.loads(await asyncio.to_thread(
                    Path(source).read_text, encoding='utf-8'))
                items = [SearchArticle(**r) for r in captured['articles']]
                report['live_input_source'] = captured['source']
            else:
                result = await SearchService(settings, session).search(SearchRequest(
                    topic='الزراعة', keywords=['الزراعة'], sources=['web_search'],
                    expand_query=False, max_results=10))
                items = result.articles
                report['live_input_source'] = 'fresh SearXNG request'
            if not items:
                # Reuse actual previously retrieved search payloads, clearly distinguished.
                cached = await session.scalar(select(DiscoveryCache).limit(1))
                raw = json.loads(cached.payload) if cached else []
                from app.schemas.search import SearchArticle
                items = [SearchArticle(**r) for r in raw[:10]]
                report['live_input_source'] = 'saved SearXNG payload; provider unavailable'
            app = create_app(settings)
            app.state.analysis_worker = worker

            async def sessions():
                async with factory() as s:
                    yield s

            app.dependency_overrides[get_session] = sessions
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app),
                                         base_url='http://test') as client:
                body = dict(items=[dict(key=a.canonical_url, title=a.title[:1000],
                    content=(a.content or '')[:4000], excerpt=(a.excerpt or '')[:4000],
                    extracted_text=(a.extracted_text or '')[:4000], language=a.language)
                    for a in items[:10]])
                assert body['items'], 'No genuine search payload available'
                for label in ('first', 'repeat'):
                    before = worker.engine.inference_calls
                    tick = time.perf_counter()
                    response = await client.post('/api/v1/analysis/live', json=body)
                    response.raise_for_status()
                    payload = response.json()
                    report[label] = dict(seconds=time.perf_counter()-tick,
                        inference_calls=worker.engine.inference_calls-before,
                        statuses=dict(Counter(r['status'] for r in payload['results'])),
                        results=payload['results'])
                assert report['repeat']['inference_calls'] == 0
                search = await client.post('/api/v1/search', json=dict(
                    keywords=['الذكاء الاصطناعي'], sources=['rss'], expand_query=False))
                search.raise_for_status()
                report['archive_api_results'] = len(search.json()['articles'])
                report['archive_api_with_sentiment'] = sum(
                    bool((a.get('analysis') or {}).get('sentiment'))
                    for a in search.json()['articles'])
                # Real API fixtures for browser verification; existing articles, not fake data.
                fixture = dict(search.json())
                live_by_key = {r['key']: r for r in report['first']['results']}
                for a in items[:10]:
                    a.analysis = None
                fixture['articles'] += [a.model_dump(mode='json') for a in items[:10]]
                await asyncio.to_thread((ROOT/'reports'/'nlp-ui-fixture.json').write_text,
                    json.dumps(fixture, ensure_ascii=False, indent=2), encoding='utf-8')
                report['live_keys'] = list(live_by_key)
        report['after'] = await asyncio.to_thread(fingerprint)
        report['original_article_fields_preserved'] = report['before'] == report['after']
        assert report['original_article_fields_preserved']
    finally:
        await worker.close()
        await dispose_database()
        await asyncio.to_thread((ROOT/'reports'/output).write_text,
            json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
        print(json.dumps({k:v for k,v in report.items() if k not in ('first', 'repeat')},
                         ensure_ascii=True, indent=2))


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--report', default='nlp-trial.json')
    parser.add_argument('--input')
    parser.add_argument('--capture', action='store_true')
    args = parser.parse_args()
    asyncio.run(capture() if args.capture else main(args.report, args.input))
