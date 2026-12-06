"""Fælles HTTP-lag: rate limiting, retries og cache for udgående kald til kilderne."""

from __future__ import annotations

import asyncio
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import httpx

USER_AGENT = "danmark-mcp/0.1 (MCP-server for danske offentlige data)"


class RateLimiter:
    """Højst `per_second` kald pr. sekund og `concurrency` samtidige kald til én kilde."""

    def __init__(self, per_second: float = 5.0, concurrency: int = 3) -> None:
        self._sem = asyncio.Semaphore(concurrency)
        self._interval = 1.0 / per_second
        self._lock = asyncio.Lock()
        self._next = 0.0

    @asynccontextmanager
    async def slot(self) -> AsyncIterator[None]:
        async with self._sem:
            async with self._lock:
                now = time.monotonic()
                wait = self._next - now
                if wait > 0:
                    await asyncio.sleep(wait)
                self._next = max(now, self._next) + self._interval
            yield


def make_http_client(transport: httpx.AsyncBaseTransport | None = None, timeout: float = 30.0) -> httpx.AsyncClient:
    return httpx.AsyncClient(
        transport=transport,
        timeout=httpx.Timeout(timeout, connect=10.0),
        headers={"User-Agent": USER_AGENT},
        follow_redirects=True,
    )


async def request_with_retry(
    http: httpx.AsyncClient,
    limiter: RateLimiter,
    method: str,
    url: str,
    *,
    retries: int = 2,
    **kwargs: object,
) -> httpx.Response:
    """Send et kald. Prøver igen ved 429, 5xx og netværksfejl. Andre svar returneres uændret."""
    delay = 0.5
    for attempt in range(retries + 1):
        try:
            async with limiter.slot():
                response = await http.request(method, url, **kwargs)  # type: ignore[arg-type]
        except httpx.TransportError:
            if attempt == retries:
                raise
        else:
            if response.status_code != 429 and response.status_code < 500:
                return response
            if attempt == retries:
                return response
        await asyncio.sleep(delay)
        delay *= 2
    raise AssertionError("unreachable")
