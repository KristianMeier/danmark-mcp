"""Historik: gemmer hvert værktøjskald i PostgreSQL, når `DATABASE_URL` er sat.

Historikken er et ekstra lag. Er databasen nede, får klienten stadig sit svar; opslaget bliver bare
ikke gemt, og serveren skriver en advarsel i loggen. Tabellen oprettes af filerne i `db/`.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import time
from dataclasses import dataclass, field
from typing import Any, Literal, Protocol

from mcp.server.context import CallNext, HandlerResult, ServerMiddleware, ServerRequestContext
from mcp.types import CallToolResult

from danmark_mcp.shared import trace

log = logging.getLogger("danmark_mcp")
SAVE_TIMEOUT = 2.0
Channel = Literal["http", "stdio"]

INSERT = """
INSERT INTO opslag (kanal, vaerktoej, parametre, status, svar, varighed_ms, kildekald)
VALUES ($1, $2, $3::jsonb, $4, $5, $6, $7::jsonb)
"""
LATEST = """
SELECT id, tidspunkt, kanal, vaerktoej, parametre, status, svar, varighed_ms, kildekald
FROM opslag ORDER BY id DESC LIMIT $1
"""


@dataclass(frozen=True)
class Lookup:
    channel: Channel
    tool: str
    arguments: dict[str, Any]
    ok: bool
    answer: str
    ms: int
    sources: list[dict[str, Any]] = field(default_factory=list)


class HistoryStore(Protocol):
    async def save(self, lookup: Lookup) -> None: ...

    async def latest(self, limit: int) -> list[dict[str, Any]]: ...


class PostgresHistory:
    def __init__(self, url: str) -> None:
        self.url = url
        self._pool: Any = None
        self._lock = asyncio.Lock()

    async def _get_pool(self) -> Any:
        async with self._lock:
            if self._pool is None:
                import asyncpg  # kun nødvendig med historik: pip install danmark-mcp[history]

                self._pool = await asyncpg.create_pool(self.url, min_size=0, max_size=5, timeout=SAVE_TIMEOUT)
            return self._pool

    async def save(self, lookup: Lookup) -> None:
        pool = await self._get_pool()
        # Værdierne sendes som parametre ($1, $2 ...) og aldrig sat ind i SQL-teksten (SQL injection).
        # PostgreSQL kan ikke gemme NUL-tegn i tekst.
        await pool.execute(
            INSERT,
            lookup.channel,
            lookup.tool.replace("\x00", ""),
            json.dumps(lookup.arguments, ensure_ascii=False).replace("\\u0000", ""),
            "ok" if lookup.ok else "fejl",
            lookup.answer.replace("\x00", ""),
            lookup.ms,
            json.dumps(lookup.sources, ensure_ascii=False),
        )

    async def latest(self, limit: int) -> list[dict[str, Any]]:
        pool = await self._get_pool()
        rows = await pool.fetch(LATEST, limit, timeout=SAVE_TIMEOUT)
        return [
            dict(r) | {"tidspunkt": r["tidspunkt"].isoformat(), "parametre": json.loads(r["parametre"]), "kildekald": json.loads(r["kildekald"])}
            for r in rows
        ]


class HistoryMiddleware(ServerMiddleware[Any]):
    def __init__(self, store: HistoryStore, channel: Channel) -> None:
        self.store, self.channel = store, channel

    async def __call__(self, ctx: ServerRequestContext[Any, Any], call_next: CallNext) -> HandlerResult:
        if ctx.method != "tools/call":
            return await call_next(ctx)
        params = ctx.params or {}
        sources = trace.start()
        t0 = time.perf_counter()
        try:
            result = await call_next(ctx)
        except Exception as e:
            await self._save(params, False, f"{type(e).__name__}: {e}", t0, sources)
            raise
        ok, answer = read_result(result)
        await self._save(params, ok, answer, t0, sources)
        return result

    async def _save(self, params: Any, ok: bool, answer: str, t0: float, sources: list[dict[str, Any]]) -> None:
        ms = round((time.perf_counter() - t0) * 1000)
        lookup = Lookup(self.channel, str(params.get("name") or ""), dict(params.get("arguments") or {}), ok, answer, ms, list(sources))
        try:
            await asyncio.wait_for(self.store.save(lookup), SAVE_TIMEOUT)
        except Exception as e:  # historikken må aldrig ødelægge et opslag
            log.warning(json.dumps({"event": "history_error", "error": type(e).__name__}))


def read_result(result: Any) -> tuple[bool, str]:
    """(gik det godt, teksten i svaret). Resultatet er en model eller den færdige JSON, alt efter SDK-lag."""
    if isinstance(result, CallToolResult):
        return not result.is_error, "\n".join(c.text for c in result.content if c.type == "text")
    if isinstance(result, dict):
        return result.get("isError") is not True, "\n".join(c.get("text", "") for c in result.get("content", []) if c.get("type") == "text")
    return True, ""


def make_history() -> PostgresHistory | None:
    """None uden `DATABASE_URL`, så serveren virker uden database."""
    url = os.environ.get("DATABASE_URL", "").strip()
    return PostgresHistory(url) if url else None


def history_middleware(store: HistoryStore | None, channel: Channel) -> list[ServerMiddleware[Any]]:
    return [HistoryMiddleware(store, channel)] if store else []
