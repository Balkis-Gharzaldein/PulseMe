"""FastAPI application entry point."""

from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text

from app.api.deps import SessionDep
from app.api.routes import articles, ingestion, search
from app.config import Settings, get_settings
from app.database.connection import (
    configure_database,
    dispose_database,
    get_session_factory,
    init_db,
)
from app.scheduler.jobs import build_scheduler
from app.utils.logging import configure_logging, get_logger

logger = get_logger("pulseme.main")


def create_app(settings: Settings | None = None) -> FastAPI:
    app_settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        configure_logging(app_settings.log_level, app_settings.log_json)
        configure_database(app_settings)
        await init_db()
        scheduler = None
        if app_settings.scheduler_enabled:
            scheduler = build_scheduler(app_settings, get_session_factory())
            scheduler.start()
            app.state.scheduler = scheduler
            logger.info(
                "scheduler_started",
                extra={"interval_minutes": app_settings.scheduler_interval_minutes},
            )
        logger.info("application_started", extra={"environment": app_settings.environment})
        try:
            yield
        finally:
            if scheduler is not None:
                scheduler.shutdown(wait=False)
            await dispose_database()
            logger.info("application_stopped")

    app = FastAPI(
        title=app_settings.app_name,
        version="0.1.0",
        description=(
            "Arabic news archive and search, with background RSS ingestion "
            "and optional live news discovery."
        ),
        lifespan=lifespan,
    )
    app.state.settings = app_settings
    app.dependency_overrides[get_settings] = lambda: app_settings

    app.add_middleware(
        CORSMiddleware,
        allow_origins=app_settings.cors_origin_list,
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.include_router(ingestion.router, prefix=app_settings.api_prefix)
    app.include_router(articles.router, prefix=app_settings.api_prefix)
    app.include_router(search.router, prefix=app_settings.api_prefix)

    @app.get("/health", tags=["health"], summary="Health check")
    async def health(session: SessionDep) -> dict[str, str]:
        await session.execute(text("SELECT 1"))
        return {"status": "ok", "database": "ok"}

    @app.get("/", include_in_schema=False)
    async def root() -> dict[str, str]:
        return {
            "service": app_settings.app_name,
            "docs": "/docs",
            "api_prefix": app_settings.api_prefix,
        }

    return app


app = create_app()
