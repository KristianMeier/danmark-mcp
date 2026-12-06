"""Røgtest af serveropsætningen."""

from danmark_mcp.server import INSTRUCTIONS, create_server
from danmark_mcp.sources.statbank.tools import StatbankService


async def test_server_has_name_and_instructions(statbank_service: StatbankService) -> None:
    server = create_server(statbank=statbank_service)
    assert server.name == "danmark-mcp"
    assert "search_tables → describe_table → get_data" in INSTRUCTIONS
