"""Date windows are enforced before enrichment, including cached discovery."""
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from sqlalchemy import update

from app.database.models import Article
from app.database.repository import ArticleRepository
from app.schemas.search import SearchRequest
from app.services.search_service import SearchService
from app.services.searxng_discovery import SearxngDiscovery
from tests.test_local_pipeline import Provider, article, local
from tests.test_search import save

NOW = datetime(2026, 12, 3, 12, tzinfo=UTC)


@pytest.mark.asyncio
async def test_week_window_archive_boundaries_unknown_dates_and_limit(
    session, settings, monkeypatch
):
    monkeypatch.setattr('app.services.search_service.utcnow', lambda: NOW)
    for suffix, date in [('fresh', NOW-timedelta(days=1)), ('edge', NOW-timedelta(days=7)),
                         ('old', NOW-timedelta(days=7, microseconds=1)),
                         ('future', NOW+timedelta(seconds=1))]:
        await save(session, title='AI news', suffix=suffix, published_at=date)
    unknown = await save(session, title='AI news', suffix='unknown')
    await session.execute(update(Article).where(Article.id == unknown.id).values(published_at=None))
    await session.commit()
    service = SearchService(settings, session)
    request = SearchRequest(keywords=['AI'], sources=['rss'], expand_query=False)
    all_results = await service.search(request)
    assert len(all_results.articles) == 5 and not all_results.last_week
    recent = await service.search(request.model_copy(update={'last_week': True}))
    assert recent.last_week
    assert {a.source_url.rsplit('/', 1)[-1] for a in recent.articles} == {'fresh', 'edge'}
    limited = await ArticleRepository(session).search_archive('"AI"', ['rss'], limit=1,
        start_date=NOW-timedelta(days=7), end_date=NOW)
    assert len(limited) == 1
    assert limited[0].source_url.rsplit('/', 1)[-1] in {'fresh', 'edge'}


@pytest.mark.asyncio
async def test_week_fallback_uses_publisher_date_without_overriding_rss(
    session, settings, monkeypatch
):
    monkeypatch.setattr('app.services.search_service.utcnow', lambda: NOW)
    await save(session, title='AI education Morocco', suffix='old-full',
               published_at=NOW-timedelta(days=9))
    publisher = await save(session, title='AI education', suffix='publisher')
    await session.execute(update(Article).where(Article.id == publisher.id).values(
        published_at=None, publisher_published_at=NOW-timedelta(days=2)))
    old_rss = await save(session, title='AI education', suffix='old-rss',
                         published_at=NOW-timedelta(days=9))
    await session.execute(update(Article).where(Article.id == old_rss.id).values(
        publisher_published_at=NOW-timedelta(days=1)))
    await session.commit()
    result = await SearchService(settings, session).search(SearchRequest(
        keywords=['AI education Morocco'], sources=['rss'], expand_query=False, last_week=True))
    assert result.archive_broadened
    assert [a.source_url.rsplit('/', 1)[-1] for a in result.articles] == ['publisher']


@pytest.mark.asyncio
async def test_week_live_cache_separation_rolling_cutoff_and_pre_enrichment(
    session, settings, monkeypatch
):
    monkeypatch.setattr('app.services.search_service.utcnow', lambda: NOW)
    provider = Provider([
        article(url='https://example.com/fresh', published_at=NOW-timedelta(days=1)),
        article(url='https://example.com/old', published_at=NOW-timedelta(days=9)),
        article(url='https://example.com/unknown'),
    ])
    enriched = []

    async def enrich(items, *args, **kwargs):
        enriched.append([a.source_url for a in items])
        return items, {}

    monkeypatch.setattr('app.services.search_service.enrich_results', enrich)
    service = SearchService(local(settings), session, discovery=provider)
    request = SearchRequest(keywords=['الزراعة'], sources=['web_search'], expand_query=False)
    assert len((await service.search(request)).articles) == 3
    week = request.model_copy(update={'last_week': True})
    recent = await service.search(week)
    assert len(recent.articles) == 1 and recent.articles[0].source_url.endswith('/fresh')
    assert enriched[-1] == ['https://example.com/fresh']
    assert len(provider.calls) == 2  # Unfiltered discovery must not serve the week request.
    monkeypatch.setattr('app.services.search_service.utcnow', lambda: NOW+timedelta(days=7))
    expired = await service.search(week)
    assert expired.discovery_cache_hit and not expired.articles
    assert enriched[-1] == [] and len(provider.calls) == 2


@pytest.mark.asyncio
@pytest.mark.parametrize('last_week, expected', [(False, 'month'), (True, 'week')])
async def test_searxng_date_range_parameter(settings, last_week, expected):
    def respond(request):
        assert request.url.params['time_range'] == expected
        return httpx.Response(200, json={'results': []})

    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
        await SearxngDiscovery(local(settings, searxng_time_range='month'), client=client).search(
            SearchRequest(keywords=['الزراعة'], last_week=last_week))
