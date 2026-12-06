"""MCP-værktøjer for DMI: find_weather_stations, get_weather_observations og get_climate_data.

- Klimadata (`get_climate_data`) er DMI's kvalitetskontrollerede værdier pr. dag, måned og år for en
  kommune, hele landet eller en station. Det er det rigtige værktøj til "hvor meget regnede det i
  juli 2025 i Aarhus".
- Observationer (`get_weather_observations`) er rå målinger fra én station, typisk hvert 10. minut.
  De lægges sammen pr. time eller døgn, så svaret forbliver lille.
"""

from __future__ import annotations

import calendar
import re
from collections.abc import Awaitable, Callable
from datetime import UTC, date, datetime, timedelta
from typing import Annotated, Any, Literal

from mcp.server.mcpserver import MCPServer
from mcp.types import ToolAnnotations
from pydantic import Field

from danmark_mcp.shared.areas import Area, AreaRegistry, normalize, registry
from danmark_mcp.shared.errors import ToolError
from danmark_mcp.shared.formatting import CC_BY_LINK, DMI_SOURCE, fmt_number, markdown_table, source_line
from danmark_mcp.shared.geo import distance_km, dk_midnight_utc, dk_offset, parse_latlon, to_dk
from danmark_mcp.sources.dmi.client import DmiClient, Station
from danmark_mcp.sources.dmi.params import CLIMATE_IDS, Param, param_overview, resolve_param

READ_ONLY = ToolAnnotations(read_only_hint=True, destructive_hint=False, idempotent_hint=True, open_world_hint=True)

# Et sted → (lat, lon, beskrivelse). Leveres af geografi-kilden, hvis den er sat op (kræver token).
Geocoder = Callable[[str], Awaitable[tuple[float, float, str] | None]]

COUNTRY_WORDS = {"danmark", "hele landet", "landet", "dk", "denmark", "hele danmark"}
RESOLUTIONS = {"day": "day", "dag": "day", "døgn": "day", "month": "month", "måned": "month", "year": "year", "år": "year"}
RES_NAME = {"day": "døgnværdier", "month": "månedsværdier", "year": "årsværdier"}
MAX_PERIODS = 400
MAX_OBS_DAYS = 92
STATION_TYPES = {"Synop": "vejrstation", "Pluvio": "nedbørsmåler", "GIWS": "vejstation (GIWS)"}
MEASURES = [  # (vises som, parameter) i stationslisten
    ("temperatur", "temp_dry"),
    ("nedbør", "precip_past1h"),
    ("vind", "wind_speed"),
    ("sol", "sun_last1h_glob"),
    ("fugtighed", "humidity"),
    ("tryk", "pressure_at_sea"),
    ("sne", "snow_depth_man"),
]
MONTHS = {
    name: i
    for i, names in enumerate(
        [
            ("januar", "jan"), ("februar", "feb"), ("marts", "mar"), ("april", "apr"), ("maj",), ("juni", "jun"),
            ("juli", "jul"), ("august", "aug"), ("september", "sep"), ("oktober", "okt"), ("november", "nov"),
            ("december", "dec"),
        ],
        start=1,
    )
    for name in names
}


# --- perioder -------------------------------------------------------------------------------------


def parse_period(text: str, *, end: bool = False) -> date:
    """'2025' / '2025-07' / '2025-07-15' / 'juli 2025' → første (eller sidste, hvis end) dag."""
    t = normalize(text).replace("/", "-")
    m = re.fullmatch(r"([a-zæøå]+)\.? (\d{4})", t)
    if m and m.group(1) in MONTHS:
        t = f"{m.group(2)}-{MONTHS[m.group(1)]:02d}"
    try:
        if re.fullmatch(r"\d{4}", t):
            y = int(t)
            return date(y, 12, 31) if end else date(y, 1, 1)
        if m2 := re.fullmatch(r"(\d{4})-(\d{1,2})", t):
            y, mo = int(m2.group(1)), int(m2.group(2))
            return date(y, mo, calendar.monthrange(y, mo)[1]) if end else date(y, mo, 1)
        return date.fromisoformat(t[:10])
    except ValueError:
        pass
    raise ToolError(
        f"Kan ikke læse perioden '{text}'. Brug '2025' (år), '2025-07' eller 'juli 2025' (måned) eller "
        "'2025-07-15' (dag)."
    )


def _period_key(d: date, resolution: str) -> str:
    return {"day": d.isoformat(), "month": d.strftime("%Y-%m"), "year": str(d.year)}[resolution]


def _expected_periods(start: date, end: date, resolution: str) -> list[str]:
    keys: list[str] = []
    d = start if resolution == "day" else start.replace(day=1) if resolution == "month" else start.replace(month=1, day=1)
    while d <= end and len(keys) <= MAX_PERIODS:
        keys.append(_period_key(d, resolution))
        if resolution == "day":
            d += timedelta(days=1)
        elif resolution == "month":
            d = date(d.year + d.month // 12, d.month % 12 + 1, 1)
        else:
            d = date(d.year + 1, 1, 1)
    return keys


def _parse_local(text: str, *, end: bool) -> datetime:
    """Dansk lokaltid ('2025-07-01', '2025-07-01T14:00', '2025-07-01 14:00') → UTC."""
    t = text.strip().replace(" ", "T")
    try:
        if len(t) <= 10:
            d = parse_period(t, end=end)
            return dk_midnight_utc(d + timedelta(days=1)) if end else dk_midnight_utc(d)
        naive = datetime.fromisoformat(t)
    except (ValueError, ToolError):
        raise ToolError(
            f"Kan ikke læse tidspunktet '{text}'. Brug dansk tid som '2025-07-01' eller '2025-07-01T14:00'."
        ) from None
    if naive.tzinfo is not None:
        return naive.astimezone(UTC)
    as_utc = naive.replace(tzinfo=UTC)
    return as_utc - dk_offset(as_utc - timedelta(hours=1))


# --- service --------------------------------------------------------------------------------------


class DmiService:
    def __init__(self, client: DmiClient | None = None, areas: AreaRegistry | None = None, geocoder: Geocoder | None = None) -> None:
        self.client = client or DmiClient()
        self.areas = areas or registry()
        self.geocoder = geocoder

    # -- fælles opslag --

    def _kommune(self, text: str) -> Area | None:
        """Én kommune ud fra navn, DST-kode (751) eller DAGI-kode (0751). Tvetydigt giver ToolError."""
        hits = [a for a in self.areas.find(text, limit=10) if a.type == "kommune"]
        exact = [a for a in self.areas.exact(text) if a.type == "kommune"]
        hits = exact or hits
        if len(hits) > 1:
            names = ", ".join(f"{a.name} ({a.dagi})" for a in hits[:6])
            raise ToolError(f"'{text}' passer på flere kommuner: {names}. Angiv kommunekoden, f.eks. '{hits[0].dagi}'.")
        return hits[0] if hits else None

    async def _place(self, near: str) -> tuple[float, float, str]:
        latlon = parse_latlon(near)
        if latlon:
            return latlon[0], latlon[1], f"{latlon[0]:.4f}, {latlon[1]:.4f}"
        kommune = None
        if not re.search(r"\d", near) or near.strip().isdigit():
            kommune = self._kommune(near)
        if kommune and kommune.lat is not None and kommune.lon is not None:
            return kommune.lat, kommune.lon, f"{kommune.name} Kommune (midtpunkt)"
        if self.geocoder:
            found = await self.geocoder(near)
            if found:
                return found
        hint = (
            "Adresser kan ikke slås op, fordi geografi-kilden ikke er sat op (DATAFORSYNINGEN_TOKEN)."
            if self.geocoder is None
            else "Tjek stavningen, eller brug lookup_address først."
        )
        raise ToolError(
            f"Kan ikke finde stedet '{near}'. Brug et kommunenavn ('Aarhus'), en kommunekode ('0751') eller "
            f"koordinater ('56.15, 10.20'). {hint}"
        )

    async def _station(self, station_id: str) -> Station:
        sid = station_id.strip()
        stations = await self.client.stations()
        for s in stations:
            if s.id == sid or s.id == sid.zfill(5):
                return s
        lowered = normalize(sid)
        by_name = [s for s in stations if lowered and lowered in normalize(s.name)]
        if len(by_name) == 1:
            return by_name[0]
        hint = f" Mente du: {', '.join(f'{s.id} ({s.name})' for s in by_name[:5])}?" if by_name else ""
        raise ToolError(
            f"Stationen '{station_id}' findes ikke blandt DMI's aktive danske stationer.{hint} "
            "Brug find_weather_stations(near='<kommune eller koordinat>') for at finde et station-id."
        )

    # -- find_weather_stations --

    async def find_weather_stations(self, near: str, parameter: str | None, limit: int) -> str:
        lat, lon, label = await self._place(near)
        stations = await self.client.stations()
        param: Param | None = None
        if parameter:
            known = set().union(*(s.parameters for s in stations)) if stations else set()
            param = resolve_param(parameter, "obs", known)
            if param is None:
                raise ToolError(
                    f"Kender ikke parameteren '{parameter}'. Prøv f.eks. {param_overview('obs')}."
                )
            stations = [s for s in stations if param.id in s.parameters]
        else:
            # Uden parameter: spring manuelle snestationer over (de måler kun sne én gang i døgnet).
            stations = [s for s in stations if any(not p.endswith("_man") for p in s.parameters)]
        ranked = sorted(stations, key=lambda s: distance_km(lat, lon, s.lat, s.lon))[:limit]
        if not ranked:
            return f"Ingen aktive DMI-stationer måler {param.name if param else 'det'} i Danmark."
        rows = []
        for s in ranked:
            measures = [name for name, pid in MEASURES if pid in s.parameters]
            rows.append(
                [
                    s.id,
                    s.name,
                    STATION_TYPES.get(s.type, s.type),
                    fmt_number(round(distance_km(lat, lon, s.lat, s.lon), 1)) + " km",
                    ", ".join(measures) or "–",
                ]
            )
        title = f"Nærmeste aktive DMI-stationer ved {label}" + (f", der måler {param.name.lower()} ({param.id})" if param else "")
        return "\n\n".join(
            [
                f"**{title}**",
                markdown_table(["Station-id", "Navn", "Type", "Afstand", "Måler"], rows, {3}),
                "Hent målinger med get_weather_observations(station_id, parameter). Til kvalitetskontrollerede "
                "døgn-, måneds- og årsværdier for en kommune: get_climate_data.",
                source_line(DMI_SOURCE, "metObs, stationsliste", CC_BY_LINK),
            ]
        )

    # -- get_weather_observations --

    async def get_weather_observations(
        self, station_id: str, parameter: str, start: str | None, end: str | None, aggregate: str
    ) -> str:
        station = await self._station(station_id)
        param = resolve_param(parameter, "obs", set(station.parameters))
        if param is None:
            raise ToolError(f"Kender ikke parameteren '{parameter}'. Prøv f.eks. {param_overview('obs')}.")
        if param.id not in station.parameters:
            have = [f"{n} ({p})" for n, p in MEASURES if p in station.parameters]
            raise ToolError(
                f"Station {station.id} ({station.name}) måler ikke {param.name.lower()} ({param.id}). "
                f"Den måler: {', '.join(have) or ', '.join(sorted(station.parameters)[:8])}. Find en anden station med "
                f"find_weather_stations(near='{station.name}', parameter='{param.id}')."
            )

        now = datetime.now(UTC)
        t_end = _parse_local(end, end=True) if end else now
        t_start = _parse_local(start, end=False) if start else t_end - timedelta(hours=24)
        t_end = min(t_end, now)
        if t_start >= t_end:
            raise ToolError("Starttidspunktet skal ligge før sluttidspunktet (og ikke i fremtiden).")
        if t_end - t_start > timedelta(days=MAX_OBS_DAYS):
            raise ToolError(
                f"Perioden er for lang til rå observationer (højst {MAX_OBS_DAYS} dage). Brug get_climate_data "
                f"for døgn-, måneds- eller årsværdier, f.eks. get_climate_data(area='{station.id}', parameter='{param.id}', ...)."
            )
        if aggregate == "auto":
            aggregate = "hour" if t_end - t_start <= timedelta(hours=48) else "day"

        values = await self.client.observations(station.id, param.id, t_start, t_end)
        if not values:
            return (
                f"Station {station.id} ({station.name}) har ingen målinger af {param.name.lower()} mellem "
                f"{to_dk(t_start):%Y-%m-%d %H:%M} og {to_dk(t_end):%Y-%m-%d %H:%M} (dansk tid). Prøv en anden "
                "periode eller en station i nærheden (find_weather_stations).\n\n"
                + source_line(DMI_SOURCE, f"metObs, station {station.id}", CC_BY_LINK)
            )
        notes: list[str] = []
        if any(v < 0 for _, v in values) and param.id.startswith("precip"):
            notes.append("Værdien -0,1 betyder spor af nedbør (under 0,1 mm) og er regnet som 0.")
            values = [(t, max(v, 0.0)) for t, v in values]
        # Værdier for "seneste time/10 min." hører til perioden før tidsstemplet.
        shift = timedelta(minutes=1) if re.search(r"past|last", param.id) else timedelta(0)
        local = [(to_dk(t - shift), v) for t, v in values if t - shift >= t_start]
        if not local:
            local = [(to_dk(t - shift), v) for t, v in values]

        unit = f" ({param.unit})" if param.unit else ""
        if aggregate == "none":
            rows = [[f"{t + shift:%Y-%m-%d %H:%M}", fmt_number(v)] for t, v in local]
            if len(rows) > 150:
                notes.append(f"Viser de første 100 og sidste 50 af {len(rows)} målinger. Brug aggregate='hour' for et overblik.")
                rows = rows[:100] + [["…", "…"]] + rows[-50:]
            table = markdown_table(["Tid (dansk)", param.name + unit], rows, {1})
        else:
            fmt = "%Y-%m-%d %H:00" if aggregate == "hour" else "%Y-%m-%d"
            buckets: dict[str, list[float]] = {}
            for t, v in local:
                buckets.setdefault(t.strftime(fmt), []).append(v)
            table = self._bucket_table(buckets, param, unit, "Time (dansk)" if aggregate == "hour" else "Dato")
        summary = self._obs_summary(local, param, shift)
        notes.append(
            "Rå målinger fra stationen, ikke kvalitetskontrolleret. Officielle døgn- og månedsværdier: get_climate_data."
        )
        head = (
            f"**{param.name}** ({param.id}), station {station.id} {station.name}, "
            f"{to_dk(t_start):%Y-%m-%d %H:%M} til {to_dk(t_end):%Y-%m-%d %H:%M} (dansk tid). Enhed: {param.unit or 'se DMI'}."
        )
        detail = f"metObs, station {station.id} ({station.name})"
        if aggregate != "none":
            detail += f"; lagt sammen pr. {'time' if aggregate == 'hour' else 'døgn'} af danmark-mcp"
        return "\n\n".join([head, table, summary, "Note: " + " ".join(notes), source_line(DMI_SOURCE, detail, CC_BY_LINK)])

    @staticmethod
    def _bucket_table(buckets: dict[str, list[float]], param: Param, unit: str, label: str) -> str:
        if param.agg == "mean":
            rows = [[k, fmt_number(round(sum(v) / len(v), 1)), fmt_number(min(v)), fmt_number(max(v))] for k, v in buckets.items()]
            headers = [label, "Gns." + unit, "Min", "Maks"]
        else:
            fn = {"sum": sum, "max": max, "min": min}[param.agg]
            name = {"sum": "Sum", "max": "Maks", "min": "Min"}[param.agg]
            rows = [[k, fmt_number(round(fn(v), 1))] for k, v in buckets.items()]
            headers = [label, name + unit]
        if len(rows) > 120:
            rows = rows[:90] + [["…"] * len(headers)] + rows[-20:]
        return markdown_table(headers, rows, set(range(1, len(headers))))

    @staticmethod
    def _obs_summary(local: list[tuple[datetime, float]], param: Param, shift: timedelta) -> str:
        vals = [v for _, v in local]
        lo = min(local, key=lambda x: x[1])
        hi = max(local, key=lambda x: x[1])
        when = lambda t: f"{t + shift:%Y-%m-%d %H:%M}"  # noqa: E731
        parts = [f"Opsummering (beregnet af danmark-mcp ud fra {len(vals)} målinger):"]
        if param.agg == "sum":
            parts.append(f"I alt {fmt_number(round(sum(vals), 1))} {param.unit}; største enkeltværdi {fmt_number(hi[1])} ({when(hi[0])}).")
        else:
            parts.append(
                f"Gennemsnit {fmt_number(round(sum(vals) / len(vals), 1))} {param.unit}; laveste {fmt_number(lo[1])} "
                f"({when(lo[0])}); højeste {fmt_number(hi[1])} ({when(hi[0])})."
            )
        return " ".join(parts)

    # -- get_climate_data --

    async def _climate_target(self, area: str) -> tuple[str, dict[str, str], str]:
        a = area.strip()
        if normalize(a) in COUNTRY_WORDS or a == "000":
            return "countryValue", {}, "hele landet"
        if re.fullmatch(r"\d{5}", a):
            name = next((s.name for s in await self.client.stations() if s.id == a), None)
            return "stationValue", {"stationId": a}, f"station {a}" + (f" ({name})" if name else "")
        kommune = self._kommune(a)
        if kommune:
            if kommune.dagi == "0411":
                raise ToolError("DMI har ingen kommuneværdier for Christiansø. Brug Bornholm ('0400') eller en station.")
            return "municipalityValue", {"municipalityId": kommune.dagi or ""}, f"{kommune.name} Kommune"
        others = [x for x in self.areas.find(a, limit=3) if x.type in {"region", "landsdel"}]
        if others:
            raise ToolError(
                f"'{area}' er en {others[0].type}. DMI har klimadata for kommuner, hele landet og stationer, ikke "
                "regioner. Vælg en kommune, 'Danmark' eller et station-id."
            )
        looks_like_address = bool(re.search(r"\d", a)) and bool(re.search(r"[a-zæøå]", a.lower()))
        hint = (
            " Det ligner en adresse: find kommunen med lookup_address først."
            if looks_like_address
            else f" Mente du: {', '.join(self.areas.suggestions(a, 3))}?" if self.areas.suggestions(a, 3) else ""
        )
        raise ToolError(
            f"Kan ikke finde området '{area}'. Brug et kommunenavn ('Aarhus'), en kommunekode ('0751'), "
            f"'Danmark' eller et station-id på 5 cifre ('06180').{hint}"
        )

    async def get_climate_data(
        self, area: str, parameter: str, start: str | None, end: str | None, resolution: str
    ) -> str:
        res = RESOLUTIONS.get(normalize(resolution))
        if res is None:
            raise ToolError("resolution skal være 'day', 'month' eller 'year'.")
        param = resolve_param(parameter, "climate", set(CLIMATE_IDS))
        if param is None:
            raise ToolError(f"Kender ikke parameteren '{parameter}'. Prøv f.eks. {param_overview('climate')}.")
        collection, filters, label = await self._climate_target(area)

        today = datetime.now(UTC).date()
        if start:
            d_start = parse_period(start)
            d_end = parse_period(end, end=True) if end else parse_period(start, end=True)
        else:
            d_end = parse_period(end, end=True) if end else today
            span = {"day": timedelta(days=30), "month": timedelta(days=365), "year": timedelta(days=3650)}[res]
            d_start = (d_end - span).replace(day=1) if res != "day" else d_end - span
            if res == "year":
                d_start = d_start.replace(month=1)
        d_end = min(d_end, today)
        if d_start > d_end:
            raise ToolError("Perioden starter efter, at den slutter (eller ligger i fremtiden).")
        expected = _expected_periods(d_start, d_end, res)
        if len(expected) > MAX_PERIODS:
            raise ToolError(
                f"For mange perioder ({len(expected)}+, grænsen er {MAX_PERIODS}). Vælg en kortere periode eller "
                "resolution='month' eller 'year'."
            )

        # Filteret matcher periodens start i UTC; se client.py. Vinduet udvides en dag i hver ende.
        rows = await self.client.climate(
            collection,
            filters,
            param.id,
            res,
            dk_midnight_utc(d_start) - timedelta(days=1),
            dk_midnight_utc(d_end + timedelta(days=1)),
        )
        by_period: dict[str, dict[str, Any]] = {}
        for r in sorted(rows, key=lambda r: r.get("created") or ""):
            k = _period_key(date.fromisoformat(r["from"][:10]), res)
            if k in expected and r.get("value") is not None:
                by_period[k] = r

        unit = f" ({param.unit})" if param.unit else ""
        head = f"**{param.name}** ({param.id}) for {label}, {RES_NAME[res]}. Enhed: {param.unit or 'se DMI'}."
        src = source_line(DMI_SOURCE, f"climateData ({collection})", CC_BY_LINK)
        if not by_period:
            return "\n\n".join(
                [
                    head,
                    f"DMI har ingen værdier for perioden {expected[0]} til {expected[-1]}. Data for den seneste "
                    "periode kommer typisk først dagen efter. Prøv en tidligere periode eller en anden opløsning.",
                    src,
                ]
            )
        keys = [k for k in expected if k in by_period]
        table_rows = [[k, fmt_number(by_period[k]["value"])] for k in keys]
        if len(table_rows) > 120:
            table_rows = table_rows[:90] + [["…", "…"]] + table_rows[-20:]
        out = [head, markdown_table(["Periode", param.name + unit], table_rows, {1})]

        values = [(k, float(by_period[k]["value"])) for k in keys]
        if len(values) > 1:
            lo, hi = min(values, key=lambda x: x[1]), max(values, key=lambda x: x[1])
            total = sum(v for _, v in values)
            line = "Opsummering (beregnet af danmark-mcp): "
            if param.agg == "sum":
                line += f"i alt {fmt_number(round(total, 1))} {param.unit} over {len(values)} perioder; "
            else:
                line += f"gennemsnit af perioderne {fmt_number(round(total / len(values), 1))} {param.unit}; "
            line += f"laveste {fmt_number(lo[1])} ({lo[0]}), højeste {fmt_number(hi[1])} ({hi[0]})."
            out.append(line)

        notes = []
        missing = [k for k in expected if k not in by_period]
        if missing:
            shown = ", ".join(missing[:6]) + (" …" if len(missing) > 6 else "")
            notes.append(f"Ingen værdi for {len(missing)} periode(r): {shown}.")
        if any(by_period[k].get("qcStatus") != "manual" for k in keys):
            notes.append("Nogle værdier er endnu ikke kvalitetskontrolleret af DMI's klimatologer og kan blive rettet.")
        if collection == "municipalityValue":
            notes.append("Kommuneværdien er DMI's beregnede værdi for hele kommunen, ikke målingen fra én station.")
        if notes:
            out.append("Note: " + " ".join(notes))
        out.append(src)
        return "\n\n".join(out)


def register(server: MCPServer, service: DmiService) -> None:
    @server.tool(annotations=READ_ONLY, structured_output=False, title="Find DMI-vejrstationer i nærheden")
    async def find_weather_stations(
        near: Annotated[
            str,
            Field(description="Kommunenavn eller -kode ('Aarhus', '0751'), koordinater ('55.68, 12.57') eller en adresse (kræver geografi-kilden)."),
        ],
        parameter: Annotated[str | None, Field(description="Kun stationer, der måler dette, f.eks. 'nedbør', 'temperatur', 'vind' eller 'temp_dry'.")] = None,
        limit: Annotated[int, Field(ge=1, le=20, description="Antal stationer (1-20).")] = 5,
    ) -> str:
        """Find de nærmeste aktive DMI-vejrstationer med afstand og hvad de måler.

        Brug det, før du henter rå målinger med get_weather_observations, så du har et station-id.
        Til spørgsmål om en hel kommune eller hele landet (f.eks. "nedbør i juli i Aarhus") skal du
        ikke finde en station: brug get_climate_data direkte med kommunen.

        Eksempel: find_weather_stations('Odense', parameter='nedbør') → 06120 Odense Lufthavn, ...
        """
        return await service.find_weather_stations(near, parameter, limit)

    @server.tool(annotations=READ_ONLY, structured_output=False, title="Hent målinger fra en DMI-station")
    async def get_weather_observations(
        station_id: Annotated[str, Field(description="DMI's station-id på 5 cifre, f.eks. '06180' (Københavns Lufthavn).")],
        parameter: Annotated[str, Field(description="Hvad der skal måles: 'temperatur', 'nedbør', 'vind', 'vindstød', 'sol', 'fugtighed', 'lufttryk' eller et DMI-id som 'temp_dry'.")],
        start: Annotated[str | None, Field(description="Start i dansk tid: '2025-07-01' eller '2025-07-01T14:00'. Standard: 24 timer før slut.")] = None,
        end: Annotated[str | None, Field(description="Slut i dansk tid (en dato tæller hele dagen med). Standard: nu.")] = None,
        aggregate: Annotated[
            Literal["auto", "hour", "day", "none"],
            Field(description="'hour' eller 'day' lægger målingerne sammen; 'none' giver rå målinger. 'auto': time op til 48 timer, ellers døgn."),
        ] = "auto",
    ) -> str:
        """Hent rå vejrmålinger fra én DMI-station (typisk hvert 10. minut) for op til 92 dage.

        Brug det til "hvordan er vejret lige nu" eller forløbet over timer og dage ét bestemt sted.
        Svaret er lagt sammen pr. time eller døgn (sum for nedbør, gennemsnit/min/max for
        temperatur) med en opsummering. Målingerne er ikke kvalitetskontrolleret. Til officielle
        døgn-, måneds- og årsværdier eller lange perioder: brug get_climate_data.

        Eksempel: get_weather_observations('06180', 'temperatur') → seneste 24 timer pr. time
        """
        return await service.get_weather_observations(station_id, parameter, start, end, aggregate)

    @server.tool(annotations=READ_ONLY, structured_output=False, title="Hent klimadata fra DMI")
    async def get_climate_data(
        area: Annotated[
            str,
            Field(description="Kommune ('Aarhus', 'Københavns Kommune' eller kode '0751'), 'Danmark' for hele landet, eller et station-id ('06180')."),
        ],
        parameter: Annotated[
            str,
            Field(description="F.eks. 'nedbør', 'temperatur', 'højeste temperatur', 'solskin', 'vind', 'frostdøgn', 'sommerdage' eller et DMI-id som 'acc_precip'."),
        ],
        start: Annotated[str | None, Field(description="Første periode: '2025', '2025-07', 'juli 2025' eller '2025-07-15'. Standard: seneste år (måned), 30 dage (dag) eller 10 år (år).")] = None,
        end: Annotated[str | None, Field(description="Sidste periode (med). Standard: samme som start, eller i dag hvis start mangler.")] = None,
        resolution: Annotated[Literal["day", "month", "year"], Field(description="Opløsning: 'day', 'month' eller 'year'.")] = "month",
    ) -> str:
        """Hent DMI's kvalitetskontrollerede klimadata for en kommune, hele landet eller en station.

        Brug det til spørgsmål om nedbør, temperatur, solskin, vind m.m. over dage, måneder eller
        år, f.eks. "hvor meget regnede det i juli 2025 i Aarhus?". Kommuneværdier dækker hele
        kommunen, så du behøver ikke finde en station. Kender du kun en adresse, så find kommunen
        med lookup_address først. Til de seneste timers målinger: get_weather_observations.

        Eksempler:
        - get_climate_data('Aarhus', 'nedbør', start='2025-07') → juli 2025 i mm
        - get_climate_data('Danmark', 'temperatur', start='2015', end='2025', resolution='year')
        """
        return await service.get_climate_data(area, parameter, start, end, resolution)
