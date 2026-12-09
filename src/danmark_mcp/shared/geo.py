"""Koordinater og dansk tid uden eksterne afhængigheder.

- Afstande mellem lat/lon-punkter (WGS84) til at finde de nærmeste DMI-stationer.
- DMI's observationer har tidsstempler i UTC. Dansk tid følger EU's sommertidsregel, som vi regner
  selv, så serveren ikke kræver tidszone-databasen (`tzdata`) på Windows.
"""

from __future__ import annotations

import math
import re
from datetime import UTC, date, datetime, timedelta

# --- koordinater ----------------------------------------------------------------------------------


def distance_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Storcirkelafstand (haversine) i km."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * 6371.0 * math.asin(math.sqrt(h))


_LATLON = re.compile(r"^\s*(-?\d{1,2}(?:[.,]\d+)?)\s*[,; ]\s*(-?\d{1,3}(?:[.,]\d+)?)\s*$")


def parse_latlon(text: str) -> tuple[float, float] | None:
    """'55.68, 12.57' → (55.68, 12.57). Andet giver None."""
    m = _LATLON.match(text)
    if not m:
        return None
    lat, lon = (float(g.replace(",", ".")) for g in m.groups())
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        return None
    return lat, lon


# --- dansk tid ------------------------------------------------------------------------------------


def _last_sunday(year: int, month: int) -> date:
    d = date(year, month + 1, 1) - timedelta(days=1) if month < 12 else date(year, 12, 31)
    return d - timedelta(days=(d.weekday() + 1) % 7)


def dk_offset(moment: datetime) -> timedelta:
    """UTC-offset i Danmark: +2 timer fra sidste søndag i marts kl. 01 UTC til sidste søndag i oktober kl. 01 UTC."""
    utc = moment.astimezone(UTC)
    start = datetime.combine(_last_sunday(utc.year, 3), datetime.min.time(), UTC) + timedelta(hours=1)
    end = datetime.combine(_last_sunday(utc.year, 10), datetime.min.time(), UTC) + timedelta(hours=1)
    return timedelta(hours=2) if start <= utc < end else timedelta(hours=1)


def to_dk(moment: datetime) -> datetime:
    """UTC-tidspunkt → dansk lokaltid (naiv datetime)."""
    utc = moment.astimezone(UTC)
    return (utc + dk_offset(utc)).replace(tzinfo=None)


def dk_midnight_utc(day: date) -> datetime:
    """Midnat dansk tid den dag, udtrykt i UTC."""
    guess = datetime.combine(day, datetime.min.time(), UTC) - timedelta(hours=1)
    return datetime.combine(day, datetime.min.time(), UTC) - dk_offset(guess)


def parse_utc(text: str) -> datetime:
    """ISO-tidsstempel fra DMI ('2026-12-06T19:20:00Z') → aware datetime i UTC."""
    return datetime.fromisoformat(text.replace("Z", "+00:00")).astimezone(UTC)
