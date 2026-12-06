"""Async-klient til Bifrost, Dataforsyningens adresse-API (https://bifrost.dataforsyningen.dk).

Bifrost afløste DAWA, som lukkede 1. okt. 2026. Alle kald er POST med JSON og kræver en API-nøgle fra
dataforsyningen.dk som bearer token. Koordinater er EPSG:25832 (UTM 32N); vi regner om til lat/lon.
"""

from __future__ import annotations

from typing import Any

import httpx

from danmark_mcp.shared.cache import Cache, MemoryCache, make_key
from danmark_mcp.shared.errors import ToolError, source_unavailable
from danmark_mcp.shared.http import RateLimiter, make_http_client, request_with_retry

BASE_URL = "https://bifrost.dataforsyningen.dk/"
SOURCE_NAME = "Dataforsyningen (Bifrost)"
TTL_ADDRESS = 30 * 24 * 3600


class BifrostClient:
    def __init__(
        self,
        token: str,
        http: httpx.AsyncClient | None = None,
        cache: Cache | None = None,
        limiter: RateLimiter | None = None,
        base_url: str = BASE_URL,
    ) -> None:
        self.token = token
        self.http = http or make_http_client()
        self.cache = cache if cache is not None else MemoryCache()
        self.limiter = limiter or RateLimiter(per_second=5, concurrency=3)
        self.base_url = base_url

    async def _post(self, endpoint: str, body: dict[str, Any]) -> dict[str, Any]:
        key = make_key("bifrost", endpoint, body)  # nøglen indgår ikke i cache-nøglen
        cached = self.cache.get(key)
        if cached is not None:
            return cached
        headers = {"Authorization": f"Bearer {self.token}"}
        try:
            response = await request_with_retry(
                self.http, self.limiter, "POST", self.base_url + endpoint, json=body, headers=headers
            )
        except httpx.TimeoutException:
            raise source_unavailable(SOURCE_NAME, "timeout") from None
        except httpx.TransportError as e:
            raise source_unavailable(SOURCE_NAME, f"netværksfejl: {type(e).__name__}") from None
        if response.status_code in (401, 403):
            raise ToolError(
                "Dataforsyningen afviste API-nøglen (HTTP "
                f"{response.status_code}). Den er sikkert udløbet: nøgler på en personlig konto gælder højst "
                "14 dage. Sig til brugeren, at nøglen skal fornyes på dataforsyningen.dk under API-nøgler "
                "(Forny udløbsdato) og lægges i DATAFORSYNINGEN_TOKEN."
            )
        if response.status_code == 422:
            raise ToolError(f"Bifrost afviste forespørgslen: {response.text[:300]}")
        if response.status_code >= 400:
            raise source_unavailable(SOURCE_NAME, f"HTTP {response.status_code}")
        data = response.json()
        self.cache.set(key, data, TTL_ADDRESS)
        return data

    async def resolve(self, text: str, limit: int = 5) -> dict[str, Any]:
        """Fritekst-adresse → rangerede match (MatchResult)."""
        return await self._post("resolve", {"input": text, "limit": limit})
