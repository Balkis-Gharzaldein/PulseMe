"""Bounded public image downloads. DNS is checked AND the actual connection is pinned."""
import asyncio
import ipaddress
import socket
from urllib.parse import urljoin

import httpx

from app.services.article_enrichment import safe_http_url


class ImageFetchError(RuntimeError):
    pass


async def public_address(host, port):
    records = await asyncio.get_running_loop().getaddrinfo(
        host, port, type=socket.SOCK_STREAM)
    addresses = list(dict.fromkeys(row[4][0] for row in records))
    if not addresses or any(not ipaddress.ip_address(ip).is_global for ip in addresses):
        raise ImageFetchError('unsafe_image_address')
    return next((ip for ip in addresses if ':' not in ip), addresses[0])


async def fetch_image(url, settings, *, client=None):
    owned = client is None
    client = client or httpx.AsyncClient(trust_env=False, follow_redirects=False,
        timeout=httpx.Timeout(8, connect=4),
        limits=httpx.Limits(max_connections=1, max_keepalive_connections=0))
    try:
        async with asyncio.timeout(10):
            for _ in range(4):
                if not safe_http_url(url):
                    raise ImageFetchError('unsafe_image_url')
                original = httpx.URL(url)
                ip = await public_address(original.host, original.port or (
                    443 if original.scheme == 'https' else 80))
                # Keep Host and TLS SNI while connecting to the checked IP, not a second DNS result.
                request = client.build_request('GET', original.copy_with(host=ip),
                    headers={'Host': original.netloc.decode(),
                             'User-Agent': settings.http_user_agent,
                             'Accept': 'image/webp,image/*;q=0.8'},
                    extensions={'sni_hostname': original.host})
                response = await client.send(request, stream=True)
                try:
                    if response.is_redirect:
                        url = urljoin(url, response.headers.get('location', ''))
                        continue
                    if response.status_code != 200:
                        raise ImageFetchError(f'image_http_{response.status_code}')
                    mime = response.headers.get('content-type', '').split(';')[0].lower()
                    if mime and not (mime.startswith('image/') or
                                     mime == 'application/octet-stream'):
                        raise ImageFetchError('image_not_image_response')
                    size = response.headers.get('content-length')
                    if size and int(size) > settings.vision_max_bytes:
                        raise ImageFetchError('image_download_too_large')
                    data = bytearray()
                    async for chunk in response.aiter_bytes():
                        data.extend(chunk)
                        if len(data) > settings.vision_max_bytes:
                            raise ImageFetchError('image_download_too_large')
                    return bytes(data), mime
                finally:
                    await response.aclose()
            raise ImageFetchError('image_redirect_limit')
    finally:
        if owned:
            await client.aclose()
