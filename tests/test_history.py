"""Historikken: hvert værktøjskald gemmes, og en død database må aldrig ødelægge et opslag."""

from __future__ import annotations

import asyncio

import pytest
from mcp import Client
from mcp.server.mcpserver import MCPServer

from danmark_mcp import history
from danmark_mcp.history import HistoryMiddleware, Lookup, history_middleware, make_history
from danmark_mcp.shared import trace

pytestmark = pytest.mark.anyio


class FakeStore:
    def __init__(self, error: Exception | None = None, delay: float = 0) -> None:
        self.saved: list[Lookup] = []
        self.error, self.delay = error, delay

    async def save(self, lookup: Lookup) -> None:
        await asyncio.sleep(self.delay)
        if self.error:
            raise self.error
        self.saved.append(lookup)

    async def latest(self, limit: int) -> list[dict]:
        return []


def make_server(store: FakeStore) -> MCPServer:
    server = MCPServer(name="test", middleware=[HistoryMiddleware(store, "http")])

    @server.tool(structured_output=False)
    def dobbelt(tal: int) -> str:
        if tal < 0:
            raise ValueError("kun positive tal")
        trace.record("Danmarks Statistik", "data FOLK1A", cached=True)
        return f"svar: {tal * 2}"

    return server


async def test_saves_successful_call() -> None:
    store = FakeStore()
    async with Client(make_server(store)) as client:
        await client.list_tools()  # kun værktøjskald gemmes
        await client.call_tool("dobbelt", {"tal": 21})
    [row] = store.saved
    assert (row.channel, row.tool, row.arguments, row.ok, row.answer) == ("http", "dobbelt", {"tal": 21}, True, "svar: 42")
    assert row.ms >= 0
    assert row.sources == [{"kilde": "Danmarks Statistik", "hvad": "data FOLK1A", "fra_cache": True, "ms": 0}]


async def test_saves_failed_call() -> None:
    store = FakeStore()
    async with Client(make_server(store)) as client:
        result = await client.call_tool("dobbelt", {"tal": -1})
    assert result.is_error
    [row] = store.saved
    assert row.ok is False and row.answer


@pytest.mark.parametrize("store", [FakeStore(error=OSError("nede")), FakeStore(delay=30)], ids=["nede", "hænger"])
async def test_broken_database_does_not_break_lookup(store: FakeStore, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(history, "SAVE_TIMEOUT", 0.05)
    async with Client(make_server(store)) as client:
        result = await client.call_tool("dobbelt", {"tal": 2})
    assert not result.is_error and result.content[0].text == "svar: 4"


async def test_off_without_database_url(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("DATABASE_URL", raising=False)
    assert make_history() is None and history_middleware(None, "stdio") == []
    monkeypatch.setenv("DATABASE_URL", "postgresql://x@localhost/x")
    assert len(history_middleware(make_history(), "stdio")) == 1
