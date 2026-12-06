"""Koordinater, dansk tid og perioder (ren logik, ingen kald)."""

from __future__ import annotations

from datetime import UTC, date, datetime

import pytest

from danmark_mcp.shared.errors import ToolError
from danmark_mcp.shared.geo import distance_km, dk_midnight_utc, parse_latlon, to_dk, utm32_to_wgs84
from danmark_mcp.sources.dmi.params import resolve_param
from danmark_mcp.sources.dmi.tools import parse_period


def test_utm32_matches_dataforsyningens_example() -> None:
    # Dataforsyningens dokumentation: (724434.93, 6175755.61) → lon 12.569578, lat 55.675627
    assert utm32_to_wgs84(724434.93, 6175755.61) == (55.675627, 12.569578)


def test_distance_copenhagen_aarhus() -> None:
    assert 155 < distance_km(55.6761, 12.5683, 56.1572, 10.2107) < 160


def test_parse_latlon() -> None:
    assert parse_latlon("55.68, 12.57") == (55.68, 12.57)
    assert parse_latlon("55,68; 12,57") == (55.68, 12.57)
    assert parse_latlon("Aarhus") is None


def test_danish_time_and_dst() -> None:
    assert dk_midnight_utc(date(2025, 7, 1)) == datetime(2025, 6, 30, 22, tzinfo=UTC)
    assert dk_midnight_utc(date(2025, 1, 1)) == datetime(2024, 12, 31, 23, tzinfo=UTC)
    # Sommertid slutter 26. okt. 2025 kl. 01 UTC
    assert to_dk(datetime(2025, 10, 26, 0, 30, tzinfo=UTC)) == datetime(2025, 10, 26, 2, 30)
    assert to_dk(datetime(2025, 10, 26, 1, 30, tzinfo=UTC)) == datetime(2025, 10, 26, 2, 30)
    assert to_dk(datetime(2025, 3, 30, 1, 30, tzinfo=UTC)) == datetime(2025, 3, 30, 3, 30)


def test_parse_period_variants() -> None:
    assert parse_period("2025") == date(2025, 1, 1)
    assert parse_period("2025", end=True) == date(2025, 12, 31)
    assert parse_period("2024-02", end=True) == date(2024, 2, 29)
    assert parse_period("juli 2025") == date(2025, 7, 1)
    assert parse_period("2025-07-15", end=True) == date(2025, 7, 15)
    with pytest.raises(ToolError, match="2025-07"):
        parse_period("sidste sommer")


def test_param_aliases() -> None:
    assert resolve_param("Nedbør", "climate").id == "acc_precip"
    assert resolve_param("nedbør", "obs").id == "precip_past1h"
    assert resolve_param("solskinstimer", "climate").id == "bright_sunshine"
    assert resolve_param("xyz", "climate") is None
