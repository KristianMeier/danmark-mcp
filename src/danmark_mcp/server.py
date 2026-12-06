"""Opsætning af MCP-serveren og transports (stdio og streamable HTTP).

Fase 1: kun skelet. Værktøjer registreres fra fase 2, når værktøjslisten er godkendt.
"""

from __future__ import annotations

import argparse

from mcp.server.mcpserver import MCPServer

INSTRUCTIONS = (
    "Danske offentlige data: Danmarks Statistik (Statistikbanken) og DMI. "
    "Alle værktøjer er skrivebeskyttede, og hvert svar slutter med en kildelinje, der skal gengives."
)


def create_server() -> MCPServer:
    """Byg serveren. Holdes som en funktion, så tests og eval kan lave varianter."""
    return MCPServer(name="danmark-mcp", instructions=INSTRUCTIONS)


def main() -> None:
    parser = argparse.ArgumentParser(prog="danmark-mcp")
    parser.add_argument("--transport", choices=["stdio", "streamable-http"], default="stdio")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()

    server = create_server()
    if args.transport == "stdio":
        server.run("stdio")
    else:
        server.run("streamable-http", host=args.host, port=args.port, stateless_http=True)


if __name__ == "__main__":
    main()
