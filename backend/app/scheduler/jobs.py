"""APScheduler job wiring for periodic collection."""

from __future__ import annotations

import logging
from datetime import UTC, datetime

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.config import Settings
from app.schemas.article import SourceType
from app.schemas.collection import CollectionRequest, RssArchiveRequest
from app.services.collection_service import CollectionInProgressError, CollectionService

logger = logging.getLogger("pulseme.scheduler")

JOB_ID = "pulseme_periodic_collection"


def build_scheduler(
    settings: Settings,
    session_factory: async_sessionmaker[AsyncSession],
) -> AsyncIOScheduler:
    scheduler = AsyncIOScheduler(timezone=settings.scheduler_timezone)
    async def scheduled_collection_job() -> None:
        keywords = settings.scheduler_keyword_list
        source_names = settings.scheduler_source_list or settings.default_source_names
        valid_sources = [
            SourceType(name) for name in source_names if name in settings.supported_sources
        ]
        if not valid_sources:
            logger.error("scheduled_collection_no_valid_sources", extra={"sources": source_names})
            return
        request = (
            CollectionRequest(keywords=keywords, sources=valid_sources)
            if keywords else RssArchiveRequest()
        )
        async with session_factory() as session:
            service = CollectionService(settings, session)
            try:
                summary = await service.collect(request)
                logger.info(
                    "scheduled_collection_finished",
                    extra={
                        "status": summary.status.value,
                        "stored": summary.stored_count,
                        "duplicates": summary.duplicate_count,
                        "failed_sources": summary.failed_source_count,
                    },
                )
            except CollectionInProgressError:
                logger.warning("scheduled_collection_skipped_already_running")
            except Exception:
                logger.exception("scheduled_collection_failed")

    startup = {"next_run_time": datetime.now(UTC)} if settings.scheduler_run_on_start else {}
    scheduler.add_job(
        scheduled_collection_job,
        trigger="interval",
        minutes=settings.scheduler_interval_minutes,
        id=JOB_ID,
        max_instances=1,
        coalesce=True,
        misfire_grace_time=300,
        replace_existing=True,
        **startup,
    )
    return scheduler
