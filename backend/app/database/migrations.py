"""Small, idempotent additive migration for existing SQLite archives."""

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

ENRICHMENT_COLUMNS = {
    "extracted_text": "TEXT",
    "main_image_url": "TEXT",
    "content_source": "VARCHAR(16) NOT NULL DEFAULT 'rss' "
                      "CHECK (content_source IN ('rss', 'web_scraping'))",
    "scraping_status": "VARCHAR(16) NOT NULL DEFAULT 'pending' "
                       "CHECK (scraping_status IN ('pending','success','failed','skipped'))",
    "last_scraping_attempt": "DATETIME",
    "scraping_error": "TEXT",
    "extracted_text_complete": "BOOLEAN NOT NULL DEFAULT 0",
}


async def migrate_enrichment(connection: AsyncConnection) -> None:
    columns = {row[1] for row in (await connection.execute(text("PRAGMA table_info(articles)")))}
    for name, definition in ENRICHMENT_COLUMNS.items():
        if name not in columns:
            await connection.execute(text(f"ALTER TABLE articles ADD COLUMN {name} {definition}"))
    await connection.execute(text(
        "CREATE INDEX IF NOT EXISTS ix_articles_enrichment_queue "
        "ON articles(source_type, scraping_status, last_scraping_attempt)"
    ))
    # Website collector content already originated from the publisher website.
    await connection.execute(text(
        "UPDATE articles SET content_source='web_scraping' "
        "WHERE source_type='website' AND content_source='rss'"
    ))
