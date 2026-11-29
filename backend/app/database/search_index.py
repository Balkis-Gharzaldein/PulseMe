"""Normalized SQLite FTS5 index, with automatic backfill and write triggers."""

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection


async def init_search_index(connection: AsyncConnection) -> None:
    exists = await connection.scalar(text(
        "SELECT name FROM sqlite_master WHERE name = 'articles_fts'"
    ))
    await connection.execute(text(
        "CREATE VIRTUAL TABLE IF NOT EXISTS articles_fts USING fts5("
        "title, excerpt, content, tokenize='unicode61 remove_diacritics 2')"
    ))
    await connection.execute(text("""
        CREATE TRIGGER IF NOT EXISTS articles_search_insert AFTER INSERT ON articles BEGIN
          INSERT INTO articles_fts(rowid, title, excerpt, content)
          VALUES (new.id, pulseme_normalize(new.title), pulseme_normalize(new.excerpt),
                  pulseme_normalize(new.content));
        END
    """))
    await connection.execute(text("""
        CREATE TRIGGER IF NOT EXISTS articles_search_delete AFTER DELETE ON articles BEGIN
          DELETE FROM articles_fts WHERE rowid = old.id;
        END
    """))
    await connection.execute(text("""
        CREATE TRIGGER IF NOT EXISTS articles_search_update AFTER UPDATE ON articles BEGIN
          DELETE FROM articles_fts WHERE rowid = old.id;
          INSERT INTO articles_fts(rowid, title, excerpt, content)
          VALUES (new.id, pulseme_normalize(new.title), pulseme_normalize(new.excerpt),
                  pulseme_normalize(new.content));
        END
    """))
    if not exists:
        await connection.execute(text("""
            INSERT INTO articles_fts(rowid, title, excerpt, content)
            SELECT id, pulseme_normalize(title), pulseme_normalize(excerpt),
                   pulseme_normalize(content) FROM articles
        """))
