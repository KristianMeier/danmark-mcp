"""Adresseopslag (Bifrost) og spørgsmålet på tværs af kilder.

Springes over, indtil Bifrost-svarene er optaget (kræver DATAFORSYNINGEN_TOKEN i .env og VCR_RECORD=1).
Nøglen indgår ikke i optagelsen: kald matches kun på metode, URL og body.
"""

from __future__ import annotations

import re

from mcp import Client

from tests.conftest import text_of


async def test_lookup_address_gives_kommune_codes_and_coordinates(full_client: Client) -> None:
    result = await full_client.call_tool("lookup_address", {"query": "Rådhuspladsen 1, København"})
    text = text_of(result)
    assert not result.is_error, text
    assert "Rådhuspladsen 1, 1550 København V" in text
    assert "| København | 0101 | 101 | Region Hovedstaden |" in text
    assert "55.6756" in text and "12.5695" in text
    assert "get_climate_data(area='0101'" in text
    assert "Klimadatastyrelsen" in text and "CC BY 4.0" in text


async def test_lookup_address_no_match(full_client: Client) -> None:
    text = text_of(await full_client.call_tool("lookup_address", {"query": "Xyzzyvej 999, 9999 Ingenby"}))
    assert "Ingen adresse matcher" in text or "usikkert" in text


async def test_cross_source_precip_at_address(full_client: Client) -> None:
    """Fase 3: "Hvad var nedbøren i juli 2025 i den kommune, hvor Rådhuspladsen 1 ligger?" """
    address = text_of(await full_client.call_tool("lookup_address", {"query": "Rådhuspladsen 1, København"}))
    code = re.search(r"get_climate_data\(area='(\d{4})'", address).group(1)
    assert code == "0101"
    climate = text_of(
        await full_client.call_tool("get_climate_data", {"area": code, "parameter": "nedbør", "start": "2025-07"})
    )
    assert "| 2025-07 | 63,1 |" in climate
    assert "København Kommune" in climate


async def test_stations_near_address_uses_geocoder(full_client: Client) -> None:
    text = text_of(await full_client.call_tool("find_weather_stations", {"near": "Rådhuspladsen 1, København", "limit": 3}))
    assert "Rådhuspladsen 1, 1550 København V" in text
    assert "05735" in text  # Botanisk Have, ca. 1 km væk


async def test_lookup_address_is_listed_with_examples(full_client: Client) -> None:
    tools = {t.name: t for t in (await full_client.list_tools()).tools}
    assert "lookup_address" in tools
    assert tools["lookup_address"].annotations.read_only_hint is True
    assert "Eksempel" in (tools["lookup_address"].description or "")
