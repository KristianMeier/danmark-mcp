"""Opsætning af MCP-serveren og transports (stdio og streamable HTTP)."""

from __future__ import annotations

import argparse
import logging

from mcp.server.mcpserver import MCPServer

from danmark_mcp.shared.cache import default_cache
from danmark_mcp.shared.config import dataforsyningen_token, load_dotenv
from danmark_mcp.sources.dmi.client import DmiClient
from danmark_mcp.sources.dmi.tools import DmiService
from danmark_mcp.sources.dmi.tools import register as register_dmi
from danmark_mcp.sources.geo.client import BifrostClient
from danmark_mcp.sources.geo.tools import GeoService
from danmark_mcp.sources.geo.tools import register as register_geo
from danmark_mcp.sources.statbank.client import StatbankClient
from danmark_mcp.sources.statbank.tools import StatbankService
from danmark_mcp.sources.statbank.tools import register as register_statbank

INSTRUCTIONS = (
    "Danske offentlige data: Danmarks Statistik (Statistikbanken), DMI (vejr og klima) og "
    "adresser (Dataforsyningen, hvis sat op). "
    "Statistik: search_tables → describe_table → get_data. "
    "Klima for en kommune eller hele landet: get_climate_data. Målinger fra en station: "
    "find_weather_stations → get_weather_observations. "
    "Kommuner angives med koder; find_area_code oversætter navne, og lookup_address finder kommunen "
    "for en adresse. DST bruger 3 cifre (101), DMI og DAGI 4 cifre (0101). "
    "Alle værktøjer er skrivebeskyttede. Hvert svar slutter med en kildelinje, som skal gengives "
    "for brugeren. Findes data ikke, så sig det i stedet for at gætte."
)


def create_server(
    statbank: StatbankService | None = None,
    dmi: DmiService | None = None,
    geo: GeoService | None = None,
    *,
    use_env: bool = True,
) -> MCPServer:
    """Byg serveren. Tests og eval kan give egne services med (f.eks. med optagede svar).

    Med `use_env=False` bygges kun de services, der er givet med (eller kræver ingen nøgle), så tests
    ikke afhænger af brugerens miljø.
    """
    server = MCPServer(name="danmark-mcp", instructions=INSTRUCTIONS)
    cache = None
    if statbank is None:
        cache = cache or default_cache()
        statbank = StatbankService(StatbankClient(cache=cache))
    if geo is None and use_env:
        token = dataforsyningen_token()
        if token:
            cache = cache or default_cache()
            geo = GeoService(BifrostClient(token, cache=cache))
    if dmi is None:
        cache = cache or default_cache()
        dmi = DmiService(DmiClient(cache=cache), geocoder=geo.geocode if geo else None)
    register_statbank(server, statbank)
    register_dmi(server, dmi)
    if geo is not None:
        register_geo(server, geo)
    return server


def main() -> None:
    parser = argparse.ArgumentParser(prog="danmark-mcp")
    parser.add_argument("--transport", choices=["stdio", "streamable-http"], default="stdio")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    logging.getLogger("httpx").setLevel(logging.WARNING)
    load_dotenv()

    server = create_server()
    if args.transport == "stdio":
        server.run("stdio")
    else:
        server.run("streamable-http", host=args.host, port=args.port, stateless_http=True)


if __name__ == "__main__":
    main()
