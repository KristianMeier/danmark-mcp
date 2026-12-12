"""Historikken: hvert værktøjskald gemmes, og en død database må aldrig ødelægge et opslag."""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest
from mcp import Client
from mcp.server.mcpserver import MCPServer

from danmark_mcp import history
from danmark_mcp.history import HistoryMiddleware, Lookup, SqliteHistory, history_middleware, make_history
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


async def test_off_without_path(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.delenv("DANMARK_MCP_HISTORY", raising=False)
    assert make_history() is None and history_middleware(None, "stdio") == []
    monkeypatch.setenv("DANMARK_MCP_HISTORY", str(tmp_path / "historik.sqlite"))
    assert len(history_middleware(make_history(), "stdio")) == 1


def lookup(tool: str = "get_data", ok: bool = True) -> Lookup:
    return Lookup("stdio", tool, {"table_id": "FOLK1A", "område": "Ærø"}, ok, "svar: æøå", 7, [{"kilde": "DMI", "fra_cache": False}])


async def test_sqlite_creates_file_and_returns_newest_first(tmp_path: Path) -> None:
    path = tmp_path / "ny mappe" / "historik.sqlite"
    store = SqliteHistory(path)
    assert await store.latest(5) == []
    await store.save(lookup("første"))
    await store.save(lookup("'); DROP TABLE opslag; --", ok=False))
    rows = await SqliteHistory(path).latest(5)  # et nyt objekt: som efter en genstart
    assert [(r["id"], r["vaerktoej"], r["status"]) for r in rows] == [(2, "'); DROP TABLE opslag; --", "fejl"), (1, "første", "ok")]
    assert rows[1]["parametre"] == {"table_id": "FOLK1A", "område": "Ærø"}
    assert rows[1]["kildekald"] == [{"kilde": "DMI", "fra_cache": False}]
    assert rows[1]["svar"] == "svar: æøå" and rows[1]["tidspunkt"].endswith("+00:00")
    assert len(await store.latest(1)) == 1
    assert [p.name for p in path.parent.iterdir()] == ["historik.sqlite"]  # kun én fil at lægge i git


async def test_sqlite_handles_simultaneous_writers(tmp_path: Path) -> None:
    path = tmp_path / "historik.sqlite"
    await asyncio.gather(*(SqliteHistory(path).save(lookup()) for _ in range(20)))
    assert len(await SqliteHistory(path).latest(100)) == 20
