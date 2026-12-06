"""Røgtest af serverskelettet. Kalder ingen rigtige API'er."""

from danmark_mcp.server import create_server


def test_server_has_name() -> None:
    server = create_server()
    assert server.name == "danmark-mcp"
