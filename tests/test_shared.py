"""Fælles moduler: områdekoder, cache, HTTP-fejlhåndtering og formatering. Uden netværk."""

from __future__ import annotations

import httpx
import pytest

from danmark_mcp.shared.areas import registry
from danmark_mcp.shared.cache import MemoryCache, make_key
from danmark_mcp.shared.errors import SourceUnavailable
from danmark_mcp.shared.formatting import fmt_int, fmt_number, markdown_table, parse_number
from danmark_mcp.shared.http import RateLimiter, make_http_client
from danmark_mcp.sources.statbank.client import StatbankApiError, StatbankClient


@pytest.mark.parametrize(
    ("query", "name", "dst"),
    [
        ("Aarhus", "Aarhus", "751"),
        ("Århus", "Aarhus", "751"),
        ("aarhus kommune", "Aarhus", "751"),
        ("Københavns Kommune", "København", "101"),
        ("Kbh", "København", "101"),
        ("Midtjylland", "Region Midtjylland", "082"),
        ("0751", "Aarhus", "751"),
        ("Høje Taastrup", "Høje-Taastrup", "169"),
        ("Odence", "Odense", "461"),
        ("Danmark", "Hele landet", "000"),
    ],
)
def test_area_lookup(query: str, name: str, dst: str) -> None:
    hit = registry().find(query)[0]
    assert (hit.name, hit.dst) == (name, dst)


def test_area_registry_counts() -> None:
    areas = registry().areas
    assert sum(a.type == "kommune" for a in areas) == 99  # 98 kommuner + Christiansø
    assert sum(a.type == "region" for a in areas) == 5
    assert registry().find("Aarhus")[0].dagi == "0751"
    assert registry().find("Region Hovedstaden")[0].dagi == "1084"


def test_same_name_on_two_levels() -> None:
    types = [a.type for a in registry().find("Bornholm")]
    assert types == ["kommune", "landsdel"]


def test_formatting() -> None:
    assert fmt_int(2316) == "2.316"
    assert fmt_number(4.475) == "4,47" or fmt_number(4.475) == "4,48"
    assert fmt_number(1234567.0) == "1.234.567"
    assert parse_number("3,9") == 3.9
    assert parse_number("..") is None
    assert markdown_table(["A", "B"], [["x|y", "1"]], {1}) == "| A | B |\n|---|---:|\n| x\\|y | 1 |"


def test_memory_cache_expires() -> None:
    cache = MemoryCache()
    cache.set("k", 1, ttl=60)
    assert cache.get("k") == 1
    cache.set("k2", 2, ttl=-1)
    assert cache.get("k2") is None
    assert make_key("a", {"x": 1, "y": 2}) == make_key("a", {"y": 2, "x": 1})


def _client(handler) -> StatbankClient:  # noqa: ANN001
    http = make_http_client(transport=httpx.MockTransport(handler))
    return StatbankClient(http=http, cache=MemoryCache(), limiter=RateLimiter(per_second=1000, concurrency=5))


async def test_client_caches_responses() -> None:
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(200, json={"id": "T1", "text": "x", "variables": []})

    client = _client(handler)
    await client.tableinfo("t1")
    await client.tableinfo("T1")
    assert calls == 1


async def test_client_maps_api_error() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(400, json={"errorTypeCode": "EXTRACT-NOTFOUND", "message": "Tabel findes ikke: X"})

    with pytest.raises(StatbankApiError) as e:
        await _client(handler).tableinfo("X")
    assert e.value.code == "EXTRACT-NOTFOUND"


async def test_client_retries_then_reports_source_down() -> None:
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(503)

    with pytest.raises(SourceUnavailable, match="midlertidig"):
        await _client(handler).tableinfo("X")
    assert calls == 3  # 1 + 2 retries


async def test_client_retry_recovers() -> None:
    responses = iter([httpx.Response(429), httpx.Response(200, json={"id": "T1", "variables": []})])

    def handler(request: httpx.Request) -> httpx.Response:
        return next(responses)

    meta = await _client(handler).tableinfo("T1")
    assert meta.id == "T1"
