from __future__ import annotations

import httpx
import pytest

from app.utils.http import FetchError, redact_url


@pytest.mark.asyncio
async def test_empty_connect_timeout_message_is_actionable(settings, http_factory) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        try:
            raise TimeoutError()
        except TimeoutError as cause:
            raise httpx.ConnectTimeout("") from cause

    http = http_factory(handler)
    with pytest.raises(FetchError) as exc_info:
        await http.get_json("https://api.example.com/data?api_key=secret&page=1")

    message = str(exc_info.value)
    assert "ConnectTimeout" in message
    assert "ConnectTimeout('')" in message
    assert "TimeoutError" in message
    assert "https://api.example.com/data" in message
    assert "api_key=secret" not in message
    assert not message.rstrip().endswith(":")
    assert isinstance(exc_info.value.__cause__, httpx.ConnectTimeout)
    assert isinstance(exc_info.value.__cause__.__cause__, TimeoutError)


def test_redact_url_removes_credentials_and_secret_parameters() -> None:
    url = (
        "https://user:password@example.com/path?"
        "api_key=secret&token=abc&page=2&signature=xyz"
    )
    redacted = redact_url(url)

    assert "password" not in redacted
    assert "user:" not in redacted
    assert "secret" not in redacted
    assert "abc" not in redacted
    assert "xyz" not in redacted
    assert "page=2" in redacted
