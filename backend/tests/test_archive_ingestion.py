import httpx
import pytest

from app.collectors.base import CollectorRequest
from app.collectors.rss_collector import RssCollector
from app.scheduler.jobs import JOB_ID, build_scheduler
from app.schemas.collection import RssArchiveRequest
from tests.conftest import feed_settings
from tests.test_rss_collector import RSS_FULL


@pytest.mark.asyncio
async def test_broad_rss_ingestion_includes_unrelated_topics(settings, http_factory):
    config = feed_settings(settings, [{"name": "Feed", "url": "https://example.com/rss"}])
    collector = RssCollector(http_factory(lambda _: httpx.Response(200, text=RSS_FULL)), config)
    result = await collector.collect(CollectorRequest(keywords=[]))
    assert len(result.articles) == 2
    assert any(a.title == "أخبار رياضية" for a in result.articles)
    assert all(a.search_keyword is None for a in result.articles)
    assert RssArchiveRequest().keywords == []
    with pytest.raises(ValueError):
        RssArchiveRequest(sources=["gdelt"])


def test_scheduler_empty_keywords_still_registers_job(settings, session_factory):
    scheduler = build_scheduler(settings, session_factory)
    assert scheduler.get_job(JOB_ID) is not None


def test_scheduler_without_startup_run_is_not_paused(settings, session_factory):
    config = settings.model_copy(update={"scheduler_run_on_start": False})
    scheduler = build_scheduler(config, session_factory)
    job = scheduler.get_job(JOB_ID)
    # An explicit None pauses APScheduler jobs. Omit it to schedule the first interval.
    assert not hasattr(job, "next_run_time")


@pytest.mark.asyncio
async def test_scheduled_job_uses_broad_rss_request(settings, session_factory, monkeypatch):
    from types import SimpleNamespace

    from app.scheduler import jobs

    captured = []

    class Service:
        def __init__(self, *args):
            pass

        async def collect(self, request):
            captured.append(request)
            return SimpleNamespace(status=SimpleNamespace(value="completed"),
                                   stored_count=0, duplicate_count=0, failed_source_count=0)

    monkeypatch.setattr(jobs, "CollectionService", Service)
    scheduler = build_scheduler(settings, session_factory)
    await scheduler.get_job(JOB_ID).func()
    assert isinstance(captured[0], RssArchiveRequest)
    assert captured[0].keywords == []
    assert captured[0].sources == ["rss"]
