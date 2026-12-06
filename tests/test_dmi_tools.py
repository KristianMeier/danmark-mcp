"""DMI-værktøjerne kaldt gennem MCP (in-process) med optagede API-svar. Alle perioder er faste."""

from __future__ import annotations

from mcp import Client

from tests.conftest import text_of

# --- get_climate_data -----------------------------------------------------------------------------


async def test_climate_precip_july_copenhagen(mcp_client: Client) -> None:
    result = await mcp_client.call_tool(
        "get_climate_data", {"area": "Københavns Kommune", "parameter": "nedbør", "start": "2025-07"}
    )
    text = text_of(result)
    assert not result.is_error, text
    assert "| 2025-07 | 63,1 |" in text
    assert "København Kommune" in text and "Enhed: mm" in text
    assert "2025-08" not in text  # tidszone-fælden: august-rækken må ikke snige sig med
    assert "Kilde: DMI Open Data" in text and "creativecommons.org/licenses/by/4.0" in text


async def test_climate_accepts_dagi_code_and_danish_month(mcp_client: Client) -> None:
    text = text_of(await mcp_client.call_tool("get_climate_data", {"area": "0751", "parameter": "nedbør", "start": "juli 2025"}))
    assert "Aarhus Kommune" in text
    assert "| 2025-07 |" in text


async def test_climate_country_yearly_with_summary(mcp_client: Client) -> None:
    text = text_of(
        await mcp_client.call_tool(
            "get_climate_data",
            {"area": "Danmark", "parameter": "temperatur", "start": "2016", "end": "2025", "resolution": "year"},
        )
    )
    assert "hele landet, årsværdier" in text
    assert "| 2025 | 9,7 |" in text
    assert "gennemsnit af perioderne" in text


async def test_climate_daily_sum(mcp_client: Client) -> None:
    text = text_of(
        await mcp_client.call_tool(
            "get_climate_data",
            {"area": "0101", "parameter": "acc_precip", "start": "2025-07-01", "end": "2025-07-07", "resolution": "day"},
        )
    )
    assert "| 2025-07-07 | 8,2 |" in text
    assert "i alt 18,9 mm over 7 perioder" in text


async def test_climate_region_is_actionable_error(mcp_client: Client) -> None:
    result = await mcp_client.call_tool("get_climate_data", {"area": "Region Midtjylland", "parameter": "nedbør", "start": "2025"})
    assert result.is_error
    assert "er en region" in text_of(result) and "kommune" in text_of(result)


async def test_climate_address_points_to_lookup_address(mcp_client: Client) -> None:
    result = await mcp_client.call_tool("get_climate_data", {"area": "Rådhuspladsen 1", "parameter": "nedbør", "start": "2025-07"})
    assert result.is_error
    assert "lookup_address" in text_of(result)


async def test_climate_unknown_parameter_lists_options(mcp_client: Client) -> None:
    result = await mcp_client.call_tool("get_climate_data", {"area": "Aarhus", "parameter": "bogus", "start": "2025"})
    assert result.is_error
    assert "acc_precip" in text_of(result)


async def test_climate_too_many_periods(mcp_client: Client) -> None:
    result = await mcp_client.call_tool(
        "get_climate_data", {"area": "Aarhus", "parameter": "nedbør", "start": "2000", "end": "2025", "resolution": "day"}
    )
    assert result.is_error
    assert "resolution='month'" in text_of(result)


# --- find_weather_stations ------------------------------------------------------------------------


async def test_find_stations_near_kommune_with_parameter(mcp_client: Client) -> None:
    text = text_of(await mcp_client.call_tool("find_weather_stations", {"near": "Odense", "parameter": "nedbør"}))
    assert "Odense Kommune" in text
    assert "| 06120 | H. C. Andersen Airport | vejrstation |" in text
    assert "get_weather_observations" in text


async def test_find_stations_near_coordinates_skips_snow_posts(mcp_client: Client) -> None:
    text = text_of(await mcp_client.call_tool("find_weather_stations", {"near": "55.6761, 12.5683", "limit": 3}))
    assert "05735" in text  # Botanisk Have
    assert "| sne |" not in text


async def test_find_stations_address_without_geo_source(mcp_client: Client) -> None:
    result = await mcp_client.call_tool("find_weather_stations", {"near": "Rådhuspladsen 1, København"})
    assert result.is_error
    assert "DATAFORSYNINGEN_TOKEN" in text_of(result)


# --- get_weather_observations ---------------------------------------------------------------------


async def test_observations_daily_precip_sum(mcp_client: Client) -> None:
    result = await mcp_client.call_tool(
        "get_weather_observations",
        {"station_id": "06180", "parameter": "nedbør", "start": "2025-07-01", "end": "2025-07-07"},
    )
    text = text_of(result)
    assert not result.is_error, text
    assert "| 2025-07-07 | 5 |" in text
    assert "2025-06-30" not in text  # målingen kl. 00 hører til dagen før og ligger uden for perioden
    assert "I alt 15,9 mm" in text
    assert "ikke kvalitetskontrolleret" in text


async def test_observations_hourly_temperature(mcp_client: Client) -> None:
    text = text_of(
        await mcp_client.call_tool(
            "get_weather_observations",
            {"station_id": "06180", "parameter": "temperatur", "start": "2025-07-01T12:00", "end": "2025-07-01T18:00"},
        )
    )
    assert "| Time (dansk) | Gns. (°C) | Min | Maks |" in text
    assert "2025-07-01 12:00" in text
    assert "Gennemsnit" in text


async def test_observations_station_without_parameter(mcp_client: Client) -> None:
    result = await mcp_client.call_tool("get_weather_observations", {"station_id": "05408", "parameter": "temperatur", "start": "2025-07-01"})
    assert result.is_error
    assert "måler ikke" in text_of(result) and "find_weather_stations" in text_of(result)


async def test_observations_unknown_station(mcp_client: Client) -> None:
    result = await mcp_client.call_tool("get_weather_observations", {"station_id": "99999", "parameter": "temperatur"})
    assert result.is_error
    assert "find_weather_stations" in text_of(result)


async def test_observations_period_too_long(mcp_client: Client) -> None:
    result = await mcp_client.call_tool(
        "get_weather_observations", {"station_id": "06180", "parameter": "temperatur", "start": "2025-01-01", "end": "2025-12-31"}
    )
    assert result.is_error
    assert "get_climate_data" in text_of(result)
