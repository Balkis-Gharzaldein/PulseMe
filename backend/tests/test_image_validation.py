import io
import socket

import httpx
import pytest

from app.services.image_fetch import ImageFetchError, fetch_image, public_address


@pytest.mark.asyncio
async def test_dns_private_addresses_rejected(monkeypatch):
    async def resolve(*args, **kwargs):
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, '', ('127.0.0.1', 80))]

    monkeypatch.setattr('asyncio.get_running_loop', lambda: type('Loop', (), {
        'getaddrinfo': staticmethod(resolve)})())
    with pytest.raises(ImageFetchError, match='unsafe_image_address'):
        await public_address('example.com', 80)


@pytest.mark.asyncio
async def test_connection_pinned_and_redirect_revalidated(settings, monkeypatch):
    calls = []

    async def resolve(host, port):
        calls.append(host)
        return '93.184.216.34'

    monkeypatch.setattr('app.services.image_fetch.public_address', resolve)

    def respond(request):
        assert request.url.host == '93.184.216.34'
        assert request.headers['Host'] == 'example.com'
        assert request.extensions['sni_hostname'] == 'example.com'
        return httpx.Response(302, headers={'location': 'http://127.0.0.1/private'})

    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
        with pytest.raises(ImageFetchError, match='unsafe_image_url'):
            await fetch_image('https://example.com/image', settings, client=client)
    assert calls == ['example.com']


@pytest.mark.asyncio
@pytest.mark.parametrize('status, headers, content, reason', [
    (403, {}, b'', 'image_http_403'),
    (200, {'content-type': 'text/html'}, b'<html/>', 'image_not_image_response'),
    (200, {'content-type': 'image/png', 'content-length': '9000000'}, b'',
     'image_download_too_large'),
])
async def test_http_and_size_failures(settings, monkeypatch, status, headers, content, reason):
    async def resolve(*args):
        return '93.184.216.34'

    monkeypatch.setattr('app.services.image_fetch.public_address', resolve)
    async with httpx.AsyncClient(transport=httpx.MockTransport(
        lambda _: httpx.Response(status, headers=headers, content=content))) as client:
        with pytest.raises(ImageFetchError, match=reason):
            await fetch_image('https://example.com/image', settings, client=client)


def test_decode_formats_corruption_dimensions_and_pixel_guard():
    Image = pytest.importorskip('PIL.Image', reason='optional CV decoder dependency')

    from app.services.vision_engine import decode_image

    for format_name in ['PNG', 'JPEG', 'WEBP']:
        stream = io.BytesIO()
        Image.new('RGB', (240, 135), color=(120, 30, 20)).save(stream, format=format_name)
        image, metadata = decode_image(stream.getvalue(), 1000000)
        assert metadata['format'] == format_name and metadata['status'] == 'valid'
        assert 'low_resolution' in metadata['flags'] and 'low_detail' in metadata['flags']
        image.close()
    with pytest.raises(ValueError, match='image_decode_failed'):
        decode_image(b'not an image', 1000000)
    stream = io.BytesIO()
    Image.new('RGB', (1, 1)).save(stream, format='PNG')
    with pytest.raises(ValueError, match='image_too_small'):
        decode_image(stream.getvalue(), 1000000)
    stream = io.BytesIO()
    Image.new('RGB', (1200, 1000)).save(stream, format='PNG')
    with pytest.raises(ValueError, match='image_pixel_limit'):
        decode_image(stream.getvalue(), 1000000)
