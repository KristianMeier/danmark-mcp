from __future__ import annotations

import inspect
import json
import os
from collections.abc import AsyncIterator, Iterator
from pathlib import Path

import httpx
import pytest
from mcp import Client

from danmark_mcp.server import create_server
from danmark_mcp.shared.cache import MemoryCache
from danmark_mcp.shared.config import load_dotenv
from danmark_mcp.shared.http import RateLimiter, make_http_client
from danmark_mcp.sources.dmi.client import DmiClient
from danmark_mcp.sources.dmi.tools import DmiService
from danmark_mcp.sources.geo.client import BifrostClient
from danmark_mcp.sources.geo.tools import GeoService
from danmark_mcp.sources.statbank.client import StatbankClient
from danmark_mcp.sources.statbank.tools import StatbankService
from tests.vcr import Cassette

CASSETTES = Path(__file__).parent / "cassettes"
FAST = {"per_second": 1000, "concurrency": 10}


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
    client = StatbankClient(http=http, cache=MemoryCache(), limiter=RateLimiter(**FAST))
    yield StatbankService(client)
    await http.aclose()


# DMI's stationslister er 1-3 MB. Vi gemmer kun aktive danske stationer i den gældende version og de
# felter, klienten bruger.
STATION_FIELDS = {"stationId", "name", "type", "country", "status", "validFrom", "validTo", "parameterId", "owner", "operationFrom"}


def trim_dmi(request: httpx.Request, text: str) -> str:
    if request.url.path.endswith("/collections/station/items"):
        data = json.loads(text)
        data["features"] = [
            {"geometry": f["geometry"], "properties": {k: v for k, v in f["properties"].items() if k in STATION_FIELDS}}
            for f in data["features"]
            if f["properties"].get("country") == "DNK" and f["properties"].get("validTo") is None
        ]
        data.pop("links", None)
        return json.dumps(data, ensure_ascii=False)
    if "features" in text:
        data = json.loads(text)
        data.pop("links", None)  # links gentager URL'en og fylder bare
        for f in data.get("features", []):
            f.pop("id", None)
        return json.dumps(data, ensure_ascii=False)
    return text


@pytest.fixture(scope="session")
def dmi_cassette() -> Iterator[Cassette]:
    cassette = Cassette(CASSETTES / "dmi.json", transform=trim_dmi)
    yield cassette
    cassette.save()


BIFROST_CASSETTE = CASSETTES / "bifrost.json"


def bifrost_token() -> str:
    """Rigtig nøgle kun ved optagelse. Ved afspilning bruges en dummy (nøglen indgår ikke i optagelsen)."""
    load_dotenv(Path(__file__).parents[1] / ".env")
    if os.environ.get("VCR_RECORD") == "1":
        token = os.environ.get("DATAFORSYNINGEN_TOKEN")
        if not token:
            pytest.skip("Optagelse af Bifrost kræver DATAFORSYNINGEN_TOKEN i .env")
        return token
    if not BIFROST_CASSETTE.exists():
        pytest.skip("Ingen optagede Bifrost-svar endnu (kræver DATAFORSYNINGEN_TOKEN og VCR_RECORD=1)")
    return "test-token"


@pytest.fixture(scope="session")
def bifrost_cassette() -> Iterator[Cassette]:
    cassette = Cassette(BIFROST_CASSETTE)
    yield cassette
    cassette.save()


@pytest.fixture
async def geo_service(bifrost_cassette: Cassette) -> AsyncIterator[GeoService]:
    token = bifrost_token()
    http = make_http_client(transport=bifrost_cassette.transport())
    yield GeoService(BifrostClient(token, http=http, cache=MemoryCache(), limiter=RateLimiter(**FAST)))
    await http.aclose()


@pytest.fixture
async def dmi_service(dmi_cassette: Cassette) -> AsyncIterator[DmiService]:
    http = make_http_client(transport=dmi_cassette.transport())
    yield DmiService(DmiClient(http=http, cache=MemoryCache(), limiter=RateLimiter(**FAST)))
    await http.aclose()


@pytest.fixture
async def mcp_client(statbank_service: StatbankService, dmi_service: DmiService) -> AsyncIterator[Client]:
    """Serveren uden geografi (som når DATAFORSYNINGEN_TOKEN mangler)."""
    async with Client(create_server(statbank=statbank_service, dmi=dmi_service, use_env=False)) as client:
        yield client


@pytest.fixture
async def full_client(statbank_service: StatbankService, dmi_service: DmiService, geo_service: GeoService) -> AsyncIterator[Client]:
    """Serveren med alle kilder, også adresser."""
    dmi_service.geocoder = geo_service.geocode
    server = create_server(statbank=statbank_service, dmi=dmi_service, geo=geo_service, use_env=False)
    async with Client(server) as client:
        yield client


def text_of(result) -> str:  # noqa: ANN001
    return "\n".join(getattr(c, "text", "") for c in result.content)
