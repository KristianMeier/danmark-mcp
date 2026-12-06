"""De fire Statistikbank-værktøjer kaldt gennem MCP (in-process) med optagede API-svar."""

from __future__ import annotations

from mcp import Client

from tests.conftest import text_of

# --- search_tables --------------------------------------------------------------------------------


async def test_search_finds_unemployment_tables_and_area(mcp_client: Client) -> None:
    result = await mcp_client.call_tool("search_tables", {"query": "ledighed Aarhus"})
    text = text_of(result)
    assert not result.is_error
    top3 = [line for line in text.splitlines() if line[:2] in {"1.", "2.", "3."}]
    assert any("AUP01" in line for line in top3), text
    assert "Aarhus (kode 751)" in text
    assert "describe_table(" in text


async def test_search_population_prefers_core_table(mcp_client: Client) -> None:
    text = text_of(await mcp_client.call_tool("search_tables", {"query": "befolkning kommune"}))
    top3 = [line for line in text.splitlines() if line[:2] in {"1.", "2.", "3."}]
    assert any("FOLK1A" in line for line in top3), text


async def test_search_by_table_id(mcp_client: Client) -> None:
    text = text_of(await mcp_client.call_tool("search_tables", {"query": "aup01"}))
    assert text.splitlines()[1].startswith("1. **AUP01**")


async def test_search_without_hits_is_actionable(mcp_client: Client) -> None:
    result = await mcp_client.call_tool("search_tables", {"query": "xyzzyqq"})
    text = text_of(result)
    assert not result.is_error
    assert "Ingen tabeller matcher" in text
    assert "Arbejde og indkomst" in text  # forslag til hovedemner


async def test_search_subject_filter(mcp_client: Client) -> None:
    text = text_of(await mcp_client.call_tool("search_tables", {"query": "befolkning", "subject": "Arbejde og indkomst"}))
    assert "FOLK1A" not in text


# --- describe_table -------------------------------------------------------------------------------


async def test_describe_table_overview(mcp_client: Client) -> None:
    result = await mcp_client.call_tool("describe_table", {"table_id": "AUP01"})
    text = text_of(result)
    assert not result.is_error
    for expected in ("OMRÅDE", "ALDER", "KØN", "Tid", "månedlig", "000=Hele landet", "find_area_code"):
        assert expected in text
    assert "Kilde: Danmarks Statistik" in text


async def test_describe_variable_search(mcp_client: Client) -> None:
    text = text_of(
        await mcp_client.call_tool("describe_table", {"table_id": "AUP01", "variable": "OMRÅDE", "search": "Århus"})
    )
    assert "| 751 | Aarhus |" in text


async def test_describe_unknown_table_points_to_search(mcp_client: Client) -> None:
    result = await mcp_client.call_tool("describe_table", {"table_id": "XYZ99"})
    assert result.is_error
    assert "findes ikke" in text_of(result)
    assert "search_tables" in text_of(result)


# --- get_data -------------------------------------------------------------------------------------


async def test_get_data_answers_aarhus_question(mcp_client: Client) -> None:
    """Eksempelspørgsmålet: ledighed i Aarhus siden 2020 sammenlignet med hele landet."""
    result = await mcp_client.call_tool(
        "get_data", {"table_id": "AUP01", "filters": {"OMRÅDE": ["000", "751"], "Tid": ["2020M01:2025M12"]}}
    )
    text = text_of(result)
    assert not result.is_error
    assert "| Tid | Hele landet | Aarhus |" in text
    assert "| 2020M01 | 3,9 | 4,5 |" in text
    assert "Årsgennemsnit: 2020: 4,48" in text
    assert "Kilde: Danmarks Statistik, Statistikbanken, tabel AUP01" in text
    assert "CC BY 4.0" in text


async def test_get_data_translates_names_and_says_so(mcp_client: Client) -> None:
    result = await mcp_client.call_tool(
        "get_data", {"table_id": "AUP01", "filters": {"OMRÅDE": ["Hele landet", "Århus Kommune"], "Tid": ["2024M01"]}}
    )
    text = text_of(result)
    assert not result.is_error
    assert "'Århus Kommune' er oversat til koden 751" in text
    assert "| Hele landet |" in text and "| Aarhus |" in text


async def test_get_data_unknown_value_suggests_code(mcp_client: Client) -> None:
    result = await mcp_client.call_tool("get_data", {"table_id": "AUP01", "filters": {"OMRÅDE": ["Aarhuus"]}})
    text = text_of(result)
    assert result.is_error
    assert "accepterer koder, ikke navne" in text
    assert "751=Aarhus" in text
    assert "find_area_code" in text


async def test_get_data_period_outside_table(mcp_client: Client) -> None:
    result = await mcp_client.call_tool("get_data", {"table_id": "AUP01", "filters": {"OMRÅDE": ["751"], "Tid": ["2015M01"]}})
    assert result.is_error
    assert "2017M07" in text_of(result)  # tabellens første periode
    assert "latest" in text_of(result)


async def test_get_data_unknown_variable_lists_valid(mcp_client: Client) -> None:
    result = await mcp_client.call_tool("get_data", {"table_id": "AUP01", "filters": {"BOGUS": ["1"]}})
    assert result.is_error
    assert "OMRÅDE (område)" in text_of(result)


async def test_get_data_cell_limit_checked_before_api(mcp_client: Client) -> None:
    result = await mcp_client.call_tool(
        "get_data", {"table_id": "FOLK1A", "filters": {"OMRÅDE": ["*"], "ALDER": ["*"], "Tid": ["*"]}}
    )
    assert result.is_error
    assert "grænsen er 5.000" in text_of(result)


async def test_get_data_defaults_to_latest_period(mcp_client: Client) -> None:
    result = await mcp_client.call_tool("get_data", {"table_id": "AUP01", "filters": {"OMRÅDE": ["751"]}})
    text = text_of(result)
    assert not result.is_error
    assert "Ingen periode angivet" in text
    assert "Værdi: **" in text


# --- find_area_code -------------------------------------------------------------------------------


async def test_find_area_code(mcp_client: Client) -> None:
    text = text_of(await mcp_client.call_tool("find_area_code", {"name": "Århus"}))
    assert "| Aarhus | kommune | 751 | 0751 | Region Midtjylland |" in text


async def test_find_area_code_unknown(mcp_client: Client) -> None:
    result = await mcp_client.call_tool("find_area_code", {"name": "Vesterbro"})
    assert result.is_error
    assert "ikke kommuner" in text_of(result)


# --- værktøjernes metadata ------------------------------------------------------------------------


async def test_tools_are_read_only_and_documented(mcp_client: Client) -> None:
    tools = (await mcp_client.list_tools()).tools
    assert {t.name for t in tools} >= {"search_tables", "describe_table", "get_data", "find_area_code"}
    for tool in tools:
        assert tool.annotations is not None and tool.annotations.read_only_hint is True
        assert tool.annotations.destructive_hint is False
        assert "Eksempel" in (tool.description or "").replace("Eksempler", "Eksempel")
        assert tool.output_schema is None  # kun tekst, så tokens ikke tælles dobbelt
