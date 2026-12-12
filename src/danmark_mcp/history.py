"""Historik: gemmer hvert værktøjskald i en SQLite-fil, når `DANMARK_MCP_HISTORY` peger på en.

SQLite er en database i én almindelig fil, så den kan ligge i projektmappen og følge med i git.
Historikken er et ekstra lag. Kan filen ikke bruges, får klienten stadig sit svar; opslaget bliver bare
ikke gemt, og serveren skriver en advarsel i loggen.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import sqlite3
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal, Protocol

from mcp.server.context import CallNext, HandlerResult, ServerMiddleware, ServerRequestContext
from mcp.types import CallToolResult

from danmark_mcp.shared import trace

log = logging.getLogger("danmark_mcp")
SAVE_TIMEOUT = 2.0  # så længe venter klienten højst på historikken
BUSY_TIMEOUT = 10.0  # så længe venter selve skrivningen, hvis en anden proces (f.eks. Claude-appens) skriver
Channel = Literal["http", "stdio"]

# Én række = ét opslag, som en AI (eller du) har lavet gennem serveren.
SCHEMA = """
CREATE TABLE IF NOT EXISTS opslag (
    id          INTEGER PRIMARY KEY,            -- nummer, som databasen selv tæller op
    tidspunkt   TEXT    NOT NULL,               -- UTC, f.eks. 2026-12-12T13:10:43+00:00
    kanal       TEXT    NOT NULL CHECK (kanal IN ('http', 'stdio')), -- hvordan klienten er forbundet
    vaerktoej   TEXT    NOT NULL,               -- f.eks. get_data
    parametre   TEXT    NOT NULL DEFAULT '{}',  -- JSON, f.eks. {"table_id": "FOLK1A", ...}
    status      TEXT    NOT NULL CHECK (status IN ('ok', 'fejl')),
    svar        TEXT    NOT NULL DEFAULT '',    -- den tekst, AI'en fik tilbage
    varighed_ms INTEGER NOT NULL CHECK (varighed_ms >= 0),
    kildekald   TEXT    NOT NULL DEFAULT '[]'   -- JSON: hvilke kilder serveren spurgte, og om svaret lå i cachen
)
"""
INSERT = """
INSERT INTO opslag (tidspunkt, kanal, vaerktoej, parametre, status, svar, varighed_ms, kildekald)
VALUES (?, ?, ?, ?, ?, ?, ?, ?)
"""
LATEST = """
SELECT id, tidspunkt, kanal, vaerktoej, parametre, status, svar, varighed_ms, kildekald
FROM opslag ORDER BY id DESC LIMIT ?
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


class SqliteHistory:
    """Åbner filen på ny ved hvert kald, så `git pull` kan skifte den ud, mens serveren kører."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)

    @contextmanager
    def _open(self) -> Iterator[sqlite3.Connection]:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(self.path, timeout=BUSY_TIMEOUT)
        try:
            conn.row_factory = sqlite3.Row
            with conn:  # gemmer ændringerne samlet, eller slet ikke hvis noget fejler
                conn.execute(SCHEMA)
                yield conn
        finally:
            conn.close()

    def _save(self, lookup: Lookup) -> None:
        row = (
            datetime.now(UTC).isoformat(),
            lookup.channel,
            lookup.tool,
            json.dumps(lookup.arguments, ensure_ascii=False),
            "ok" if lookup.ok else "fejl",
            lookup.answer,
            lookup.ms,
            json.dumps(lookup.sources, ensure_ascii=False),
        )
        with self._open() as conn:
            conn.execute(INSERT, row)  # værdierne sendes ved siden af SQL-teksten (?), aldrig inde i den (SQL injection)

    def _latest(self, limit: int) -> list[dict[str, Any]]:
        with self._open() as conn:
            rows = conn.execute(LATEST, (limit,)).fetchall()
        return [dict(r) | {"parametre": json.loads(r["parametre"]), "kildekald": json.loads(r["kildekald"])} for r in rows]

    # sqlite3 blokerer, mens den læser og skriver, så arbejdet sker i en tråd ved siden af serveren
    async def save(self, lookup: Lookup) -> None:
        await asyncio.to_thread(self._save, lookup)

    async def latest(self, limit: int) -> list[dict[str, Any]]:
        return await asyncio.to_thread(self._latest, limit)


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


def make_history() -> SqliteHistory | None:
    """None uden `DANMARK_MCP_HISTORY`, så serveren virker uden database."""
    path = os.environ.get("DANMARK_MCP_HISTORY", "").strip()
    return SqliteHistory(path) if path else None


def history_middleware(store: HistoryStore | None, channel: Channel) -> list[ServerMiddleware[Any]]:
    return [HistoryMiddleware(store, channel)] if store else []
