"""MCP-værktøj for adresser: lookup_address (Bifrost, Dataforsyningen).

Registreres kun, når DATAFORSYNINGEN_TOKEN er sat. Svaret giver kommunens koder i både DAGI/DMI-form
(0101) og DST-form (101), så modellen kan gå direkte videre til get_climate_data og get_data.
"""

from __future__ import annotations

from typing import Annotated, Any

from mcp.server.mcpserver import MCPServer
from mcp.types import ToolAnnotations
from pydantic import Field

from danmark_mcp.shared.areas import AreaRegistry, registry
from danmark_mcp.shared.errors import ToolError
from danmark_mcp.shared.formatting import CC_BY_LINK, markdown_table, source_line
from danmark_mcp.shared.geo import utm32_to_wgs84
from danmark_mcp.sources.geo.client import BifrostClient

READ_ONLY = ToolAnnotations(read_only_hint=True, destructive_hint=False, idempotent_hint=True, open_world_hint=True)
GEO_SOURCE = "Dataforsyningen (Bifrost), adressedata: Klimadatastyrelsen"
CONFIDENCE = {"A": "sikker", "B": "sandsynlig", "C": "usikker"}


def _first(items: Any, key: str) -> str | None:
    return items[0].get(key) if isinstance(items, list) and items else None


class GeoService:
    def __init__(self, client: BifrostClient, areas: AreaRegistry | None = None) -> None:
        self.client = client
        self.areas = areas or registry()

    def _row(self, match: dict[str, Any]) -> dict[str, str]:
        comp = match.get("components") or {}
        dagi = _first(comp.get("kommuner"), "kommunekode")
        kommune_name = _first(comp.get("kommuner"), "kommune")
        area = self.areas.by_dagi_code(dagi) if dagi else None
        point = (match.get("point") or {}).get("coordinates")
        lat, lon = utm32_to_wgs84(point[0], point[1]) if point else (None, None)
        return {
            "result": match.get("result") or "",
            "kommune": kommune_name or (area.name if area else "–"),
            "dagi": dagi or "–",
            "dst": area.dst if area else "–",
            "region": _first(comp.get("regioner"), "region") or (area.region if area and area.region else "–"),
            "latlon": f"{lat:.5f}, {lon:.5f}" if lat is not None else "–",
            "lat": "" if lat is None else str(lat),
            "lon": "" if lon is None else str(lon),
            "confidence": (match.get("meta") or {}).get("confidence", ""),
            "lifecycle": match.get("lifecycle") or "",
        }

    async def lookup_address(self, query: str, limit: int) -> str:
        if not query.strip():
            raise ToolError("Skriv en adresse, f.eks. 'Rådhuspladsen 1, København'.")
        data = await self.client.resolve(query, limit)
        matches = data.get("matches") or []
        if not matches:
            reason = f" ({data['error']})" if data.get("error") else ""
            return (
                f"Ingen adresse matcher '{query}'{reason}. Tjek stavningen, og tilføj postnummer eller by, "
                "f.eks. 'Vestergade 1, 8000 Aarhus C'.\n\n" + source_line(GEO_SOURCE, "", CC_BY_LINK)
            )
        rows = [self._row(m) for m in matches]
        table = markdown_table(
            ["#", "Adresse", "Kommune", "Kommunekode (DAGI/DMI)", "DST-kode", "Region", "Lat, lon", "Match"],
            [
                [str(i), r["result"], r["kommune"], r["dagi"], r["dst"], r["region"], r["latlon"],
                 CONFIDENCE.get(r["confidence"], r["confidence"])]
                for i, r in enumerate(rows, 1)
            ],
        )
        first = rows[0]
        out = [f"**Adresser, der matcher '{query}'**", table]
        if first["confidence"] == "C":
            out.append("Matchet er usikkert eller tvetydigt. Spørg brugeren, hvilken adresse der menes, før du bruger koderne.")
        if first["lifecycle"] and first["lifecycle"] != "current":
            out.append(f"Bemærk: adressen har status '{first['lifecycle']}' i adresseregistret.")
        if first["dagi"] != "–":
            out.append(
                f"Brug kommunekoden videre: get_climate_data(area='{first['dagi']}', ...) hos DMI, "
                f"get_data(..., filters={{'OMRÅDE': ['{first['dst']}']}}) i Statistikbanken og "
                f"find_weather_stations(near='{first['latlon']}') for stationer i nærheden."
            )
        out.append(source_line(GEO_SOURCE, "", CC_BY_LINK))
        return "\n\n".join(out)

    async def geocode(self, text: str) -> tuple[float, float, str] | None:
        """Til find_weather_stations: adresse → (lat, lon, adressetekst). Kun sikre match."""
        data = await self.client.resolve(text, 1)
        matches = data.get("matches") or []
        if not matches or (matches[0].get("meta") or {}).get("confidence") == "C":
            return None
        row = self._row(matches[0])
        if not row["lat"]:
            return None
        return float(row["lat"]), float(row["lon"]), row["result"]


def register(server: MCPServer, service: GeoService) -> None:
    @server.tool(annotations=READ_ONLY, structured_output=False, title="Slå en dansk adresse op")
    async def lookup_address(
        query: Annotated[str, Field(description="Adresse i fritekst, f.eks. 'Rådhuspladsen 1, København' eller 'Vestergade 1, 8000 Aarhus C'.")],
        limit: Annotated[int, Field(ge=1, le=10, description="Antal forslag (1-10).")] = 3,
    ) -> str:
        """Find en dansk adresse og dens kommune, region og koordinater i det officielle adresseregister.

        Brug det, når brugeren nævner en adresse, og du skal vide, hvilken kommune den ligger i (for
        at hente klimadata eller statistik), eller hvor den ligger (for at finde en vejrstation).
        Svaret giver kommunekoden i begge former: DAGI/DMI (0101) og DST (101). Brug det ikke til
        kommune- eller regionsnavne alene: brug find_area_code.

        Eksempel: lookup_address('Rådhuspladsen 1, København') → København, 0101 / 101, 55.67563, 12.56958
        """
        return await service.lookup_address(query, limit)
