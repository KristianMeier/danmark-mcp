"""Opsætning af MCP-serveren og transports (stdio og streamable HTTP)."""

from __future__ import annotations

import argparse
import logging

from mcp.server.mcpserver import MCPServer

from danmark_mcp import prompts, resources
from danmark_mcp.shared.cache import default_cache
from danmark_mcp.shared.config import load_dotenv
from danmark_mcp.sources.dmi.client import DmiClient
from danmark_mcp.sources.dmi.tools import DmiService
from danmark_mcp.sources.dmi.tools import register as register_dmi
from danmark_mcp.sources.statbank.client import StatbankClient
from danmark_mcp.sources.statbank.tools import StatbankService
from danmark_mcp.sources.statbank.tools import register as register_statbank

INSTRUCTIONS = (
    "Danske offentlige data: Danmarks Statistik (Statistikbanken) og DMI (vejr og klima). "
    "Statistik: search_tables → describe_table → get_data. "
    "Klima for en kommune eller hele landet: get_climate_data. Målinger fra en station: "
    "find_weather_stations → get_weather_observations. "
    "Kommuner kan angives med navn eller kode; find_area_code oversætter. DST bruger 3 cifre (101), "
    "DMI 4 cifre (0101). Serveren slår ikke adresser op: afgør selv, hvilken kommune en adresse "
    "ligger i, og sig det til brugeren. "
    "Alle værktøjer er skrivebeskyttede. Hvert svar slutter med en kildelinje, som skal gengives "
    "for brugeren. Findes data ikke, så sig det i stedet for at gætte. "
    "Resources: danmark://kommuner (alle koder), danmark://statbank/emner, danmark://dmi/parametre."
)


def create_server(statbank: StatbankService | None = None, dmi: DmiService | None = None) -> MCPServer:
    """Byg serveren. Tests og eval kan give egne services med (f.eks. med optagede svar)."""
    server = MCPServer(name="danmark-mcp", instructions=INSTRUCTIONS)
    if statbank is None or dmi is None:
        cache = default_cache()
        statbank = statbank or StatbankService(StatbankClient(cache=cache))
        dmi = dmi or DmiService(DmiClient(cache=cache))
    register_statbank(server, statbank)
    register_dmi(server, dmi)
    resources.register(server, statbank)
    prompts.register(server)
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
