"""Small, idempotent additive migration for existing SQLite archives."""

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

ENRICHMENT_COLUMNS = {
    'image_source': 'VARCHAR(40)',
    'analysis_status': "VARCHAR(20) NOT NULL DEFAULT 'pending'",
    'analysis_retry_after': 'DATETIME',
    'analysis_error': 'TEXT', 'analysis_attempted_at': 'DATETIME', 'analysis_key': 'VARCHAR(64)',
    "extracted_text": "TEXT",
    "main_image_url": "TEXT",
    "content_source": "VARCHAR(16) NOT NULL DEFAULT 'rss' "
                      "CHECK (content_source IN ('rss', 'web_scraping'))",
    "scraping_status": "VARCHAR(16) NOT NULL DEFAULT 'pending' "
                       "CHECK (scraping_status IN ('pending','success','failed','skipped'))",
    "last_scraping_attempt": "DATETIME",
    "scraping_error": "TEXT",
    "extracted_text_complete": "BOOLEAN NOT NULL DEFAULT 0",
    "publisher_published_at": "DATETIME",
    "publisher_modified_at": "DATETIME",
    "publisher_date_precision": "VARCHAR(16) NOT NULL DEFAULT 'unknown'",
}

PUBLICATION_COLUMNS = {
    "published_at": "DATETIME", "modified_at": "DATETIME",
    "date_source": "VARCHAR(24) NOT NULL DEFAULT 'unknown'",
    "date_precision": "VARCHAR(16) NOT NULL DEFAULT 'unknown'",
    "date_is_estimated": "BOOLEAN NOT NULL DEFAULT 0", "date_original_text": "TEXT",
    "date_observed_at": "DATETIME",
}


async def migrate_enrichment(connection: AsyncConnection) -> None:
    columns = {row[1] for row in (await connection.execute(text("PRAGMA table_info(articles)")))}
    for name, definition in ENRICHMENT_COLUMNS.items():
        if name not in columns:
            await connection.execute(text(f"ALTER TABLE articles ADD COLUMN {name} {definition}"))
    await connection.execute(text(
        'CREATE INDEX IF NOT EXISTS ix_articles_analysis_queue '
        'ON articles(analysis_status, analysis_retry_after, id)'))
    cache_columns = {row[1] for row in (await connection.execute(
        text("PRAGMA table_info(web_enrichment_cache)")
    ))}
    for name, definition in PUBLICATION_COLUMNS.items():
        if cache_columns and name not in cache_columns:
            await connection.execute(text(
                f"ALTER TABLE web_enrichment_cache ADD COLUMN {name} {definition}"
            ))
    await connection.execute(text(
        "CREATE INDEX IF NOT EXISTS ix_articles_enrichment_queue "
        "ON articles(source_type, scraping_status, last_scraping_attempt)"
    ))
    # Website collector content already originated from the publisher website.
    await connection.execute(text(
        "UPDATE articles SET content_source='web_scraping' "
        "WHERE source_type='website' AND content_source='rss'"
    ))
