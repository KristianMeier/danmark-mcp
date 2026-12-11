"""Async-klient til DMI Open Data (https://opendataapi.dmi.dk/). Ingen nøgle siden 2. dec. 2025.

API'erne er OGC API Features (GeoJSON) med GET og query-parametre:
- `v2/metObs/collections/station/items` og `.../observation/items`: rå observationer
- `v2/climateData/collections/{stationValue,municipalityValue,countryValue}/items`: klimadata

Faldgrube: `datetime`-filteret i climateData matcher periodens *start* i UTC. Månedsværdien for juli
starter `2025-07-01T00:00:00.001+02:00` = 30. juni kl. 22 UTC. Vi spørger derfor med et vindue, der er
en dag bredere i begge ender, og vælger perioderne ud fra deres lokale startdato.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

import httpx

from danmark_mcp.shared import trace
from danmark_mcp.shared.cache import Cache, MemoryCache, make_key
from danmark_mcp.shared.errors import ToolError, source_unavailable
from danmark_mcp.shared.http import RateLimiter, make_http_client, request_with_retry

BASE_URL = "https://opendataapi.dmi.dk/v2/"
SOURCE_NAME = "DMI Open Data"
TTL_STATIONS = 24 * 3600
TTL_CLIMATE = 24 * 3600
TTL_OBS_RECENT = 10 * 60
TTL_OBS_OLD = 24 * 3600
MAX_ITEMS = 50_000


@dataclass(frozen=True)
class Station:
    id: str
    name: str
    type: str
    lat: float
    lon: float
    parameters: frozenset[str]
    owner: str
    operation_from: str | None = None


def _iso(moment: datetime) -> str:
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


class DmiClient:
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

    async def _get(self, path: str, params: dict[str, str], ttl: float) -> dict[str, Any]:
        key = make_key("dmi", path, params)
        what = path.split("/")[0]
        cached = self.cache.get(key)
        if cached is not None:
            trace.record(SOURCE_NAME, what, cached=True)
            return cached
        try:
            with trace.fetching(SOURCE_NAME, what):
                response = await request_with_retry(self.http, self.limiter, "GET", self.base_url + path, params=params)
        except httpx.TimeoutException:
            raise source_unavailable(SOURCE_NAME, "timeout") from None
        except httpx.TransportError as e:
            raise source_unavailable(SOURCE_NAME, f"netværksfejl: {type(e).__name__}") from None
        if response.status_code == 400:
            raise ToolError(f"DMI afviste kaldet: {response.text[:300]}")
        if response.status_code >= 400:
            raise source_unavailable(SOURCE_NAME, f"HTTP {response.status_code}")
        data = response.json()
        self.cache.set(key, data, ttl)
        return data

    async def stations(self, api: str = "metObs") -> list[Station]:
        """Aktive danske stationer i den nuværende version (én pr. station-id)."""
        data = await self._get(f"{api}/collections/station/items", {"status": "Active", "limit": "10000"}, TTL_STATIONS)
        best: dict[str, dict[str, Any]] = {}
        for f in data.get("features", []):
            p = f["properties"]
            if p.get("country") != "DNK" or p.get("status") != "Active" or not f.get("geometry"):
                continue
            current = best.get(p["stationId"])
            # Stationer har flere versioner (validFrom/validTo). Den gældende har validTo = null.
            if current is None or (p.get("validTo") is None, p.get("validFrom") or "") > (
                current["properties"].get("validTo") is None,
                current["properties"].get("validFrom") or "",
            ):
                best[p["stationId"]] = f
        out = []
        for f in best.values():
            p = f["properties"]
            lon, lat = f["geometry"]["coordinates"][:2]
            out.append(
                Station(
                    id=p["stationId"],
                    name=p.get("name") or p["stationId"],
                    type=p.get("type") or "ukendt",
                    lat=lat,
                    lon=lon,
                    parameters=frozenset(p.get("parameterId") or []),
                    owner=p.get("owner") or "",
                    operation_from=(p.get("operationFrom") or "")[:10] or None,
                )
            )
        return out

    async def observations(self, station_id: str, parameter: str, start: datetime, end: datetime) -> list[tuple[datetime, float]]:
        """Rå observationer (UTC-tid, værdi), ældste først."""
        params = {
            "stationId": station_id,
            "parameterId": parameter,
            "datetime": f"{_iso(start)}/{_iso(end)}",
            "limit": str(MAX_ITEMS),
        }
        recent = (datetime.now(UTC) - end).total_seconds() < 2 * 86400
        data = await self._get("metObs/collections/observation/items", params, TTL_OBS_RECENT if recent else TTL_OBS_OLD)
        out = []
        for f in data.get("features", []):
            p = f["properties"]
            if p.get("value") is None:
                continue
            out.append((datetime.fromisoformat(p["observed"].replace("Z", "+00:00")), float(p["value"])))
        return sorted(out)

    async def climate(
        self, collection: str, filters: dict[str, str], parameter: str, resolution: str, start: datetime, end: datetime
    ) -> list[dict[str, Any]]:
        """Klimadata. `collection` er stationValue, municipalityValue eller countryValue."""
        params = {
            **filters,
            "parameterId": parameter,
            "timeResolution": resolution,
            "datetime": f"{_iso(start)}/{_iso(end)}",
            "limit": "5000",
        }
        data = await self._get(f"climateData/collections/{collection}/items", params, TTL_CLIMATE)
        return [f["properties"] for f in data.get("features", [])]
