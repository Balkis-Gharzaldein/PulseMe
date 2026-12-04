"""Keep publisher-supplied image metadata without fetching publisher HTML."""
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from app.services.article_enrichment import safe_http_url


def image_candidate(value, base):
    if not isinstance(value, str) or not value.strip():
        return None
    url = urljoin(base, value.strip())
    return url if len(url) <= 4096 and safe_http_url(url) else None


def rss_image(entry, base):
    for field, source in [('media_content', 'rss_media'), ('enclosures', 'rss_enclosure'),
                          ('media_thumbnail', 'rss_thumbnail')]:
        for item in entry.get(field, []) or []:
            raw = item.get('url') or item.get('href')
            mime = str(item.get('type', '')).lower()
            image = (field == 'media_thumbnail' or mime.startswith('image/')
                     or item.get('medium') == 'image'
                     or str(raw).lower().split('?')[0].endswith(
                         ('.jpg', '.jpeg', '.webp', '.png', '.avif', '.gif')))
            if image and (url := image_candidate(raw, base)):
                return url, source
    for html in [entry.get('summary', ''),
                 *(item.get('value', '') for item in entry.get('content', []) or [])]:
        if '<img' in html.lower():
            for tag in BeautifulSoup(html, 'html.parser').find_all('img'):
                if url := image_candidate(tag.get('src') or tag.get('data-src'), base):
                    return url, 'rss_html'
    return None, None


def search_image(item, base):
    for field in ('img_src', 'thumbnail', 'thumbnail_src', 'image_url'):
        value = item.get(field)
        if isinstance(value, dict):
            value = value.get('url') or value.get('src')
        if url := image_candidate(value, base):
            return url, 'search_thumbnail'
    return None, None
