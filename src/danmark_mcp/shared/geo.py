"""Koordinater og dansk tid uden eksterne afhængigheder.

- Bifrost (Dataforsyningen) svarer i EPSG:25832 (UTM zone 32N, meter). DMI og brugere taler lat/lon
  (WGS84). `utm32_to_wgs84` regner om med de almindelige Krüger-formler (fejl under 1 m i Danmark).
- DMI's observationer har tidsstempler i UTC. Dansk tid følger EU's sommertidsregel, som vi regner
  selv, så serveren ikke kræver tidszone-databasen (`tzdata`) på Windows.
"""

from __future__ import annotations

import math
import re
from datetime import UTC, date, datetime, timedelta

# --- koordinater ----------------------------------------------------------------------------------

_A = 6378137.0  # GRS80/WGS84 halvakse
_F = 1 / 298.257222101
_K0 = 0.9996
_E0 = 500000.0
_LON0 = math.radians(9.0)  # UTM zone 32


def utm32_to_wgs84(easting: float, northing: float) -> tuple[float, float]:
    """EPSG:25832 (easting, northing i meter) → (lat, lon) i grader."""
    n = _F / (2 - _F)
    a_hat = _A / (1 + n) * (1 + n**2 / 4 + n**4 / 64)
    xi = northing / (_K0 * a_hat)
    eta = (easting - _E0) / (_K0 * a_hat)
    beta = [
        n / 2 - 2 * n**2 / 3 + 37 * n**3 / 96,
        n**2 / 48 + n**3 / 15,
        17 * n**3 / 480,
    ]
    xi_p = xi - sum(b * math.sin(2 * (j + 1) * xi) * math.cosh(2 * (j + 1) * eta) for j, b in enumerate(beta))
    eta_p = eta - sum(b * math.cos(2 * (j + 1) * xi) * math.sinh(2 * (j + 1) * eta) for j, b in enumerate(beta))
    chi = math.asin(math.sin(xi_p) / math.cosh(eta_p))
    delta = [
        2 * n - 2 * n**2 / 3 - 2 * n**3,
        7 * n**2 / 3 - 8 * n**3 / 5,
        56 * n**3 / 15,
    ]
    lat = chi + sum(d * math.sin(2 * (j + 1) * chi) for j, d in enumerate(delta))
    lon = _LON0 + math.atan2(math.sinh(eta_p), math.cos(xi_p))
    return round(math.degrees(lat), 6), round(math.degrees(lon), 6)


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
