from __future__ import annotations

import inspect
import json
from collections.abc import AsyncIterator, Iterator
from pathlib import Path

import httpx
import pytest
from mcp import Client

from danmark_mcp.server import create_server
from danmark_mcp.shared.cache import MemoryCache
from danmark_mcp.shared.http import RateLimiter, make_http_client
from danmark_mcp.sources.statbank.client import StatbankClient
from danmark_mcp.sources.statbank.tools import StatbankService
from tests.vcr import Cassette

CASSETTES = Path(__file__).parent / "cassettes"


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    """Kør alle async tests med anyio (samme task for fixture og test, som MCP-klienten kræver)."""
    for item in items:
        if isinstance(item, pytest.Function) and inspect.iscoroutinefunction(item.function):
            item.add_marker(pytest.mark.anyio)


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


# Emnetræet er 1,5 MB. Vi gemmer kun hovedemnerne Borgere (1) og Arbejde og indkomst (2).
KEEP_SUBJECTS = {"1", "2"}


def trim_statbank(request: httpx.Request, text: str) -> str:
    if request.url.path.endswith("/subjects"):
        tree = json.loads(text)
        return json.dumps([t for t in tree if str(t["id"]) in KEEP_SUBJECTS], ensure_ascii=False)
    if request.url.path.endswith("/tableinfo") and text.startswith("{"):
        info = json.loads(text)
        info.pop("contacts", None)  # navne og telefonnumre på DST-medarbejdere hører ikke hjemme i repoet
        return json.dumps(info, ensure_ascii=False)
    return text


@pytest.fixture(scope="session")
def statbank_cassette() -> Iterator[Cassette]:
    cassette = Cassette(CASSETTES / "statbank.json", transform=trim_statbank)
    yield cassette
    cassette.save()


@pytest.fixture
async def statbank_service(statbank_cassette: Cassette) -> AsyncIterator[StatbankService]:
    http = make_http_client(transport=statbank_cassette.transport())
    client = StatbankClient(http=http, cache=MemoryCache(), limiter=RateLimiter(per_second=1000, concurrency=10))
    yield StatbankService(client)
    await http.aclose()


@pytest.fixture
async def mcp_client(statbank_service: StatbankService) -> AsyncIterator[Client]:
    async with Client(create_server(statbank=statbank_service)) as client:
        yield client


def text_of(result) -> str:  # noqa: ANN001
    return "\n".join(getattr(c, "text", "") for c in result.content)
