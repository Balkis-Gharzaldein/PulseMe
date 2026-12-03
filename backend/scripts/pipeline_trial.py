"""Exercise the real FastAPI search pipeline with local Ollama and SearXNG.

Run from the project root with Ubuntu/SearXNG and Ollama running:
  python backend/scripts/pipeline_trial.py --output reports/local-pipeline-trial.json
"""

import argparse
import asyncio
import json
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import httpx  # noqa: E402
from sqlalchemy import func, select  # noqa: E402
from sqlalchemy.engine import make_url  # noqa: E402
from sqlalchemy.ext.asyncio import async_sessionmaker  # noqa: E402

from app.config import Settings  # noqa: E402
from app.database.connection import build_engine, get_session, init_db  # noqa: E402
from app.database.models import Article  # noqa: E402
from app.main import create_app  # noqa: E402
from app.utils.dates import utcnow  # noqa: E402


def backup_archive(settings, output):
    if not output.parent.is_dir():
        raise ValueError("Report directory must exist")
    path = make_url(settings.database_url).database
    backup = output.with_suffix(".backup.sqlite3")
    if backup.exists() or output.exists():
        raise ValueError("Choose a new report filename; existing evidence is preserved")
    if path and Path(path).is_file():
        with sqlite3.connect(path) as source, sqlite3.connect(backup) as target:
            source.backup(target)


async def run(output):
    settings = Settings(scheduler_enabled=False)
    await asyncio.to_thread(backup_archive, settings, output)
    engine = build_engine(settings)
    try:
        await init_db(engine)
        factory = async_sessionmaker(engine, expire_on_commit=False)
        app = create_app(settings)

        async def sessions():
            async with factory() as session:
                yield session

        app.dependency_overrides[get_session] = sessions
        async with factory() as session:
            count_before = await session.scalar(select(func.count(Article.id)))
        records = []
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://pulseme-test", timeout=90,
        ) as client:
            sources = (await client.get("/api/v1/search/sources")).json()
            for topic in ["الزراعة", "التعليم", "الذكاء الاصطناعي", "الزراعة"]:
                response = await client.post("/api/v1/search", json={
                    "topic": topic, "keywords": [topic], "sources": ["rss", "web_search"],
                    "match_mode": "topic", "expand_query": True,
                })
                response.raise_for_status()
                result = response.json()
                record = {key: result[key] for key in (
                    "status", "original_topic", "queries_used", "expansion", "source_results",
                    "discovery_cache_hit", "enrichment_counts", "duration_seconds",
                )}
                record["article_count"] = len(result["articles"])
                record["archive_results"] = sum(
                    a["origin"] == "archive" for a in result["articles"]
                )
                record["live_results"] = sum(a["origin"] == "live" for a in result["articles"])
                record["reported_dates"] = sum(
                    bool(a["published_at"]) and not a.get("date_is_estimated", False)
                    for a in result["articles"]
                )
                record["estimated_dates"] = sum(
                    bool(a["published_at"]) and a.get("date_is_estimated", False)
                    for a in result["articles"]
                )
                record["unknown_dates"] = sum(not a["published_at"] for a in result["articles"])
                record["results"] = [{key: a.get(key) for key in (
                    "title", "source_name", "source_url", "origin", "published_at",
                    "relevance_score", "matched_query", "scraping_status", "scraping_error",
                    "main_image_url", "extracted_text_complete",
                    "date_source", "date_precision", "date_is_estimated", "date_original_text",
                    "date_observed_at", "modified_at",
                )} for a in result["articles"][:10]]
                records.append(record)
                print(json.dumps({k: v for k, v in record.items() if k != "results"},
                                 ensure_ascii=True))
        async with factory() as session:
            count_after = await session.scalar(select(func.count(Article.id)))
        report = {"generated_at": utcnow().isoformat(), "provider": settings.search_provider,
                  "model": settings.ollama_model, "sources": sources,
                  "archive_rows_before": count_before, "archive_rows_after": count_after,
                  "records": records}
        await asyncio.to_thread(output.write_text, json.dumps(report, ensure_ascii=False, indent=2),
                                encoding="utf-8")
        if count_before != count_after:
            raise RuntimeError("Search unexpectedly changed the RSS article count")
    finally:
        await engine.dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    asyncio.run(run(parser.parse_args().output))
