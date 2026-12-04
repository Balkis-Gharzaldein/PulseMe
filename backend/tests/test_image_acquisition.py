import httpx
import pytest

from app.database.repository import ArticleRepository
from app.schemas.search import SearchRequest
from app.services.search_service import SearchService
from app.services.searxng_discovery import SearxngDiscovery
from app.utils.image_metadata import rss_image
from tests.conftest import make_article


@pytest.mark.parametrize('entry, source', [
    ({'media_content': [{'url': '/photo.webp', 'medium': 'image'}]}, 'rss_media'),
    ({'media_thumbnail': [{'url': '/photo.webp'}]}, 'rss_thumbnail'),
    ({'enclosures': [{'href': '/photo.webp', 'type': 'image/webp'}]}, 'rss_enclosure'),
    ({'summary': '<p>خبر</p><img src="/photo.webp">'}, 'rss_html'),
])
def test_rss_image_metadata(entry, source):
    assert rss_image(entry, 'https://example.com/news') == (
        'https://example.com/photo.webp', source)


def test_video_and_private_urls_are_not_image_candidates():
    assert rss_image({'media_content': [{'url': '/video.mp4', 'type': 'video/mp4'}]},
                     'https://example.com') == (None, None)
    assert rss_image({'media_thumbnail': [{'url': 'http://127.0.0.1/image.png'}]},
                     'https://example.com') == (None, None)


@pytest.mark.asyncio
async def test_duplicate_image_update_is_additive_and_preserves_existing(session):
    repo = ArticleRepository(session)
    article = await repo.add(make_article())
    before = article.title, article.content_hash, article.content, article.analysis_key
    await repo.fill_missing_image(article.canonical_url,
                                  'https://cdn.example.com/a.jpg', 'rss_media')
    await session.refresh(article)
    assert article.main_image_url == 'https://cdn.example.com/a.jpg'
    await repo.fill_missing_image(article.canonical_url,
                                  'https://cdn.example.com/b.jpg', 'rss_media')
    await session.refresh(article)
    assert article.main_image_url == 'https://cdn.example.com/a.jpg'
    assert (article.title, article.content_hash, article.content, article.analysis_key) == before


@pytest.mark.asyncio
async def test_searxng_thumbnail_survives_unapproved_publisher_enrichment(session, settings):
    def respond(request):
        return httpx.Response(200, json={'results': [{
            'title': 'الذكاء الاصطناعي', 'url': 'https://example.com/news',
            'thumbnail': 'https://cdn.example.com/photo.jpg', 'content': 'خبر تقني'}]})

    config = settings.model_copy(update={'search_provider': 'searxng', 'enrichment_enabled': True})
    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
        provider = SearxngDiscovery(config, client=client)
        result = await SearchService(config, session, discovery=provider).search(SearchRequest(
            keywords=['الذكاء الاصطناعي'], sources=['web_search'], expand_query=False))
    assert len(result.articles) == 1
    assert result.articles[0].main_image_url == 'https://cdn.example.com/photo.jpg'
    assert result.articles[0].image_source == 'search_thumbnail'
