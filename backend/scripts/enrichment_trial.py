"""Reproducible, policy-aware 20-article trial using the configured archive.

Run from the project root:
  python backend/scripts/enrichment_trial.py --output reports/enrichment-trial.json
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import sqlite3
import sys
from collections import Counter
from pathlib import Path
from urllib.parse import urlparse

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import httpx  # noqa: E402
from sqlalchemy import func, select, update  # noqa: E402
from sqlalchemy.engine import make_url  # noqa: E402
from sqlalchemy.ext.asyncio import async_sessionmaker  # noqa: E402

from app.config import Settings  # noqa: E402
from app.database.connection import build_engine, init_db  # noqa: E402
from app.database.models import Article  # noqa: E402
from app.database.repository import ArticleRepository  # noqa: E402
from app.services.article_enrichment import ArticleEnrichmentService  # noqa: E402
from app.utils.dates import utcnow  # noqa: E402

SAMPLE = {"BBC Arabic": 4, "DW Arabic": 4, "France 24 Arabic": 3,
          "Al Jazeera Arabic": 3, "Tech-WD": 3, "ArabHardware": 3}


def fallback_fingerprint(rows) -> str:
    data = [(row.id, row.content, row.excerpt, row.content_hash) for row in rows]
    return hashlib.sha256(json.dumps(data, ensure_ascii=False).encode()).hexdigest()


def backup_archive(settings: Settings, output: Path) -> Path | None:
    if not output.parent.is_dir():
        raise ValueError("The report output directory must already exist")
    database = make_url(settings.database_url).database
    backup = None
    if settings.database_url.startswith("sqlite") and database and Path(database).is_file():
        backup = output.with_suffix(".backup.sqlite3")
        if backup.exists():
            raise ValueError("Backup already exists; choose another report output path")
        with sqlite3.connect(database) as source, sqlite3.connect(backup) as target:
            source.backup(target)
    return backup


async def run(output: Path, retry_robots_network_errors: bool = False) -> None:
    settings = Settings()
    backup = await asyncio.to_thread(backup_archive, settings, output)
    engine = build_engine(settings)
    requests = []

    async def record_request(request):
        requests.append(str(request.url))

    try:
        await init_db(engine)
        async with async_sessionmaker(engine, expire_on_commit=False)() as session:
            count_before = await session.scalar(select(func.count(Article.id)))
            rows = []
            for publisher, quota in SAMPLE.items():
                selected = list((await session.scalars(select(Article).where(
                    Article.source_type == "rss", Article.source_name == publisher,
                ).order_by(Article.published_at.desc(), Article.id.desc()).limit(quota))).all())
                if len(selected) != quota:
                    raise ValueError(f"Need {quota} archived articles from {publisher}")
                rows.extend(selected)
            fingerprint = fallback_fingerprint(rows)
            await session.commit()
            if retry_robots_network_errors:
                # An explicit diagnostic retry of robots retrieval only. Never
                # resets successful extractions, HTTP restrictions, or 429 states.
                retry_ids = [row.id for row in rows if row.scraping_status == "skipped"
                             and (row.scraping_error or "").startswith("robots_network_error")]
                if retry_ids:
                    await session.execute(update(Article).where(Article.id.in_(retry_ids)).values(
                        last_scraping_attempt=None, scraping_status="pending", scraping_error=None,
                    ))
                    await session.commit()
            repository = ArticleRepository(session)
            records = []
            async with httpx.AsyncClient(
                follow_redirects=False, event_hooks={"request": [record_request]},
            ) as client:
                enricher = ArticleEnrichmentService(settings, client=client)
                for row in rows:
                    before = len(requests)
                    outcome = await enricher.enrich_article(repository, row.id)
                    await session.refresh(row)
                    records.append({
                        "id": row.id, "publisher": row.source_name, "url": row.source_url,
                        "status": row.scraping_status, "reason": row.scraping_error,
                        "text_chars": len(row.extracted_text or ""),
                        "image_url": row.main_image_url,
                        "text_success": bool(row.extracted_text),
                        "image_success": bool(row.main_image_url),
                        "verified_complete": row.extracted_text_complete,
                        "attempted_at": row.last_scraping_attempt.isoformat()
                            if row.last_scraping_attempt else None,
                        "reused_or_retry_deferred": outcome is None,
                        "http_requests": requests[before:],
                    })
                    await session.commit()
            count_after = await session.scalar(select(func.count(Article.id)))
            unchanged = fingerprint == fallback_fingerprint(rows)
            article_requests = [url for url in requests if urlparse(url).path != "/robots.txt"]
            text_ok = sum(r["text_success"] for r in records)
            image_ok = sum(r["image_success"] for r in records)
            fetched_records = [r for r in records if any(
                urlparse(url).path != "/robots.txt" for url in r["http_requests"]
            )]
            report = {
                "generated_at": utcnow().isoformat(), "sample_size": len(records),
                "retry_robots_network_errors": retry_robots_network_errors,
                "allowed_domains": settings.enrichment_domain_list,
                "backup_path": str(backup) if backup else None,
                "archive_rows_before": count_before, "archive_rows_after": count_after,
                "original_rss_preserved": unchanged,
                "statuses": dict(Counter(r["status"] for r in records)),
                "text_success_count": text_ok, "text_success_rate": text_ok / len(records),
                "image_success_count": image_ok, "image_success_rate": image_ok / len(records),
                "article_http_requests": len(article_requests),
                "articles_with_page_requests": len(fetched_records),
                "text_success_among_requested": sum(r["text_success"] for r in fetched_records),
                "image_success_among_requested": sum(r["image_success"] for r in fetched_records),
                "articles": records,
            }
            await asyncio.to_thread(
                output.write_text, json.dumps(report, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            print(json.dumps({k: v for k, v in report.items() if k != "articles"}, indent=2))
            if not unchanged or count_before != count_after:
                raise RuntimeError("Trial unexpectedly modified original RSS rows or row count")
    finally:
        await engine.dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--retry-robots-network-errors", action="store_true")
    args = parser.parse_args()
    asyncio.run(run(args.output, args.retry_robots_network_errors))
