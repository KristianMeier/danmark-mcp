"""Opsætning af MCP-serveren og transports (stdio og streamable HTTP)."""

from __future__ import annotations

import argparse
import logging

from mcp.server.mcpserver import MCPServer

from danmark_mcp.shared.cache import default_cache
from danmark_mcp.sources.statbank.client import StatbankClient
from danmark_mcp.sources.statbank.tools import StatbankService
from danmark_mcp.sources.statbank.tools import register as register_statbank

INSTRUCTIONS = (
    "Danske offentlige data fra Danmarks Statistik (Statistikbanken). "
    "Arbejdsgang for statistik: search_tables → describe_table → get_data. "
    "Kommuner og regioner angives med koder; find_area_code oversætter navne. "
    "Alle værktøjer er skrivebeskyttede. Hvert svar slutter med en kildelinje, som skal gengives "
    "for brugeren. Findes data ikke, så sig det i stedet for at gætte."
)


def create_server(statbank: StatbankService | None = None) -> MCPServer:
    """Byg serveren. Tests og eval kan give egne services med (f.eks. med optagede svar)."""
    server = MCPServer(name="danmark-mcp", instructions=INSTRUCTIONS)
    if statbank is None:
        statbank = StatbankService(StatbankClient(cache=default_cache()))
    register_statbank(server, statbank)
    return server


def main() -> None:
    parser = argparse.ArgumentParser(prog="danmark-mcp")
    parser.add_argument("--transport", choices=["stdio", "streamable-http"], default="stdio")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    logging.getLogger("httpx").setLevel(logging.WARNING)

    server = create_server()
    if args.transport == "stdio":
        server.run("stdio")
    else:
        server.run("streamable-http", host=args.host, port=args.port, stateless_http=True)


if __name__ == "__main__":
    main()
