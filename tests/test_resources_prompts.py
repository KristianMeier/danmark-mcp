"""Resources og prompts (fase 4), kaldt gennem MCP-klienten som fra Claude Desktop."""

from __future__ import annotations

import pytest
from mcp import Client

URIS = [
    "danmark://kommuner",
    "danmark://statbank/emner",
    "danmark://dmi/parametre",
    "danmark://kilder/statistikbanken",
    "danmark://kilder/dmi",
]


async def _read(client: Client, uri: str) -> str:
    result = await client.read_resource(uri)
    return "\n".join(getattr(c, "text", "") for c in result.contents)


async def test_resources_are_listed_as_markdown(mcp_client: Client) -> None:
    listed = {str(r.uri): r for r in (await mcp_client.list_resources()).resources}
    assert set(URIS) <= set(listed)
    for uri in URIS:
        assert listed[uri].mime_type == "text/markdown"
        assert listed[uri].description


async def test_kommuner_has_all_98_with_both_codes(mcp_client: Client) -> None:
    text = await _read(mcp_client, "danmark://kommuner")
    assert "Danske kommuner (98) og regioner (5)" in text
    assert "| Aarhus | 751 | 0751 | Midtjylland |" in text
    assert "| København | 101 | 0101 | Hovedstaden |" in text
    assert "Kilde:" in text


async def test_statbank_subjects_from_recorded_tree(mcp_client: Client) -> None:
    text = await _read(mcp_client, "danmark://statbank/emner")
    assert "aktive tabeller" in text
    assert "## " in text and "tabeller, f.eks." in text
    assert "Kilde: Danmarks Statistik, Statistikbanken, emnetræet. CC BY 4.0." in text


async def test_dmi_parameters_and_source_docs(mcp_client: Client) -> None:
    params = await _read(mcp_client, "danmark://dmi/parametre")
    assert "| acc_precip | Nedbør | mm | sum |" in params
    assert "temp_dry" in params
    dmi = await _read(mcp_client, "danmark://kilder/dmi")
    assert "CC BY 4.0" in dmi and "creativecommons.org" in dmi
    statbank = await _read(mcp_client, "danmark://kilder/statistikbanken")
    assert "search_tables" in statbank and "751" in statbank


async def test_prompts_are_listed_with_arguments(mcp_client: Client) -> None:
    prompts = {p.name: p for p in (await mcp_client.list_prompts()).prompts}
    assert {"kommuneprofil", "sammenlign_kommuner"} <= set(prompts)
    assert [a.name for a in prompts["kommuneprofil"].arguments or []] == ["kommune"]
    args = {a.name: a.required for a in prompts["sammenlign_kommuner"].arguments or []}
    assert args == {"kommune_a": True, "kommune_b": True, "emne": True}


async def test_kommuneprofil_resolves_codes(mcp_client: Client) -> None:
    result = await mcp_client.get_prompt("kommuneprofil", {"kommune": "Århus"})
    text = result.messages[0].content.text
    assert "Aarhus (DST-kode 751, DMI-kode 0751)" in text
    assert '"OMRÅDE": ["751", "000"]' in text
    assert "get_climate_data('0751', 'nedbør'" in text
    assert "kildelinjerne" in text


async def test_sammenlign_kommuner(mcp_client: Client) -> None:
    result = await mcp_client.get_prompt("sammenlign_kommuner", {"kommune_a": "Odense", "kommune_b": "Aalborg", "emne": "ledighed"})
    text = result.messages[0].content.text
    assert '"OMRÅDE": ["461", "851", "000"]' in text
    assert "search_tables('ledighed kommune')" in text


async def test_prompt_unknown_kommune_is_an_error(mcp_client: Client) -> None:
    with pytest.raises(Exception, match="Kan ikke finde kommunen"):
        await mcp_client.get_prompt("kommuneprofil", {"kommune": "Xyzby"})
