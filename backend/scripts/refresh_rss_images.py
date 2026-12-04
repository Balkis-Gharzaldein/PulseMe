"""One bounded metadata refresh for existing archive URLs only; no article/body reprocessing."""
import asyncio
import hashlib
import json
import sqlite3
import sys
from pathlib import Path
from urllib.parse import urljoin

import feedparser
import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT/'backend'))
from app.config import Settings  # noqa: E402
from app.database.connection import build_engine, init_db  # noqa: E402
from app.database.models import Article  # noqa: E402
from app.database.repository import ArticleRepository  # noqa: E402
from app.services.deduplication_service import canonicalize_url  # noqa: E402
from app.utils.image_metadata import rss_image  # noqa: E402


def snapshot():
    with sqlite3.connect((ROOT/'pulseme.db').as_uri()+'?mode=ro', uri=True) as connection:
        fields = [row[1] for row in connection.execute('PRAGMA table_info(articles)')
                  if row[1] not in {'main_image_url', 'image_source'}]
        query = 'SELECT '+','.join(fields)+' FROM articles ORDER BY id'
        rows = connection.execute(query).fetchall()
        analysis = connection.execute(
            'SELECT article_id,result,text_snapshot FROM article_analysis ORDER BY article_id'
        ).fetchall()
        images = dict(connection.execute(
            "SELECT id,main_image_url FROM articles WHERE main_image_url IS NOT NULL"
            " AND trim(main_image_url)<>''"))
    return dict(rows=len(rows), raw_sha256=hashlib.sha256(json.dumps(
        [rows, analysis], ensure_ascii=False).encode()).hexdigest(), existing_images=images)


async def main():
    settings = Settings()
    if not settings.database_url.endswith('pulseme.db'):
        raise RuntimeError('expected project archive database')
    backup = ROOT/'reports/cv-before.sqlite3'
    assert backup.parent.is_dir()
    if not backup.exists():
        with sqlite3.connect((ROOT/'pulseme.db').as_uri()+'?mode=ro', uri=True) as source:
            with sqlite3.connect(backup) as target:
                source.backup(target)
    before = snapshot()
    engine = build_engine(settings)
    await init_db(engine)
    records = []
    try:
        semaphore = asyncio.Semaphore(3)
        async with httpx.AsyncClient(trust_env=False, follow_redirects=True, timeout=8,
            headers={'User-Agent': settings.http_user_agent}) as client:
            async def fetch(feed):
                async with semaphore:
                    try:
                        async with asyncio.timeout(10):
                            async with client.stream('GET', feed.url) as response:
                                response.raise_for_status()
                                body = bytearray()
                                async for block in response.aiter_bytes():
                                    body.extend(block)
                                    if len(body) > 2500000:
                                        raise ValueError('feed_too_large')
                            entries = feedparser.parse(bytes(body)).entries
                            images = []
                            for entry in entries:
                                url = urljoin(feed.url, entry.get('link', ''))
                                image, image_source = rss_image(entry, url)
                                if image:
                                    images.append((canonicalize_url(url), image, image_source))
                            records.append(dict(feed=feed.name, entries=len(entries),
                                                image_candidates=len(images)))
                            return images
                    except Exception as exc:
                        records.append(dict(feed=feed.name, error=type(exc).__name__))
                        return []
            async with asyncio.timeout(35):
                groups = await asyncio.gather(*(fetch(feed) for feed in settings.enabled_rss_feeds))
        async with async_sessionmaker(engine, expire_on_commit=False)() as session:
            repo = ArticleRepository(session)
            for group in groups:
                for article_url, image, image_source in group:
                    await repo.fill_missing_image(article_url, image, image_source)
            rows = list((await session.scalars(select(Article))).all())
            by_source = {}
            for row in rows:
                entry = by_source.setdefault(row.source_name, dict(total=0, with_image=0))
                entry['total'] += 1
                entry['with_image'] += bool(row.main_image_url)
        after = snapshot()
        assert before['raw_sha256'] == after['raw_sha256'], 'original article/NLP data changed'
        assert all(after['existing_images'].get(key) == value
                   for key, value in before['existing_images'].items())
        report = dict(before_articles=before['rows'], after_articles=after['rows'],
            before_images=len(before['existing_images']),
            after_images=len(after['existing_images']),
            original_article_and_nlp_fields_preserved=True, previous_images_preserved=True,
            original_sha256=before['raw_sha256'], feeds=records, publishers=by_source)
        output = ROOT/'reports/cv-acquisition.json'
        output.write_text(json.dumps(report, indent=2), encoding='utf-8')
        print(json.dumps(report, ensure_ascii=True, indent=2))
    finally:
        await engine.dispose()


if __name__ == '__main__':
    asyncio.run(main())
