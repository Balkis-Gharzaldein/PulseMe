"""Cheap readiness probes; never run a model or spend a search request here."""

import httpx

from app.config import Settings


async def searxng_available(settings: Settings) -> bool:
    try:
        async with httpx.AsyncClient(trust_env=False, timeout=2) as client:
            response = await client.get(settings.searxng_base_url.rstrip("/") + "/config")
            response.raise_for_status()
            data = response.json()
            return isinstance(data, dict) and bool(data.get("engines"))
    except (httpx.HTTPError, ValueError, TypeError):
        return False
