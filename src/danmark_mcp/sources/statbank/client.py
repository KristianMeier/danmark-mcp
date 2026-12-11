"""Async-klient til Statistikbankens API (https://api.statbank.dk/v1/).

Alle kald er POST med JSON. Svar caches: metadata i 24 timer, dataudtræk i 6 timer.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import httpx

from danmark_mcp.shared import trace
from danmark_mcp.shared.cache import Cache, MemoryCache, make_key
from danmark_mcp.shared.errors import ToolError, source_unavailable
from danmark_mcp.shared.http import RateLimiter, make_http_client, request_with_retry

BASE_URL = "https://api.statbank.dk/v1/"
TTL_META = 24 * 3600
TTL_DATA = 6 * 3600
SOURCE_NAME = "Statistikbanken"


class StatbankApiError(ToolError):
    """Fejl, som API'et selv har meldt (HTTP 400 med errorTypeCode)."""

    def __init__(self, code: str, message: str) -> None:
        self.code = code
        self.api_message = message
        super().__init__(f"Statistikbanken afviste kaldet ({code}): {message}")


@dataclass
class Variable:
    id: str
    text: str
    elimination: bool
    time: bool
    values: list[tuple[str, str]]  # (kode, tekst)
    map: str | None = None

    @property
    def codes(self) -> list[str]:
        return [c for c, _ in self.values]


@dataclass
class TableMeta:
    id: str
    text: str
    description: str
    unit: str
    updated: str
    variables: list[Variable]
    footnote: str | None = None
    documentation_url: str | None = None
    raw: dict[str, Any] = field(default_factory=dict, repr=False)

    @property
    def updated_date(self) -> str:
        return self.updated[:10]

    @property
    def time_variable(self) -> Variable | None:
        return next((v for v in self.variables if v.time), None)

    @classmethod
    def from_api(cls, info: dict[str, Any]) -> TableMeta:
        variables = [
            Variable(
                id=v["id"],
                text=v["text"],
                elimination=bool(v.get("elimination")),
                time=bool(v.get("time")),
                values=[(x["id"], x["text"]) for x in v.get("values", [])],
                map=v.get("map"),
            )
            for v in info.get("variables", [])
        ]
        footnote = info.get("footnote")
        if isinstance(footnote, dict):
            footnote = footnote.get("text")
        doc = info.get("documentation") or {}
        return cls(
            id=info["id"],
            text=info.get("text", ""),
            description=info.get("description", ""),
            unit=info.get("unit", ""),
            updated=info.get("updated", ""),
            variables=variables,
            footnote=footnote or None,
            documentation_url=doc.get("url") if isinstance(doc, dict) else None,
            raw=info,
        )


class StatbankClient:
    def __init__(
        self,
        http: httpx.AsyncClient | None = None,
        cache: Cache | None = None,
        limiter: RateLimiter | None = None,
        base_url: str = BASE_URL,
    ) -> None:
        self.http = http or make_http_client()
        self.cache = cache if cache is not None else MemoryCache()
        self.limiter = limiter or RateLimiter(per_second=5, concurrency=3)
        self.base_url = base_url

    async def _post(self, endpoint: str, body: dict[str, Any], ttl: float, as_text: bool = False) -> Any:
        key = make_key("statbank", endpoint, body)
        what = f"{endpoint} {body.get('table', '')}".strip()
        cached = self.cache.get(key)
        if cached is not None:
            trace.record(SOURCE_NAME, what, cached=True)
            return cached
        try:
            with trace.fetching(SOURCE_NAME, what):
                response = await request_with_retry(self.http, self.limiter, "POST", self.base_url + endpoint, json=body)
        except httpx.TimeoutException:
            raise source_unavailable(SOURCE_NAME, "timeout") from None
        except httpx.TransportError as e:
            raise source_unavailable(SOURCE_NAME, f"netværksfejl: {type(e).__name__}") from None
        if response.status_code == 400:
            try:
                err = response.json()
            except ValueError:
                err = {}
            raise StatbankApiError(err.get("errorTypeCode", "BAD-REQUEST"), err.get("message", response.text[:300]))
        if response.status_code >= 400:
            raise source_unavailable(SOURCE_NAME, f"HTTP {response.status_code}")
        result: Any = response.text.lstrip("﻿") if as_text else response.json()
        self.cache.set(key, result, ttl)
        return result

    async def subject_tree(self) -> list[dict[str, Any]]:
        """Hele emnetræet med tabeller (ca. 1,5 MB, caches i 24 timer)."""
        body = {"format": "JSON", "lang": "da", "recursive": True, "includeTables": True}
        return await self._post("subjects", body, TTL_META)

    async def tableinfo(self, table_id: str) -> TableMeta:
        info = await self._post("tableinfo", {"table": table_id.upper(), "format": "JSON", "lang": "da"}, TTL_META)
        return TableMeta.from_api(info)

    async def data_csv(self, table_id: str, variables: list[dict[str, Any]]) -> str:
        body = {"table": table_id.upper(), "format": "CSV", "lang": "da", "variables": variables}
        return await self._post("data", body, TTL_DATA, as_text=True)
