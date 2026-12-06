"""DMI-parametre med enhed, dansk navn, hvordan de lægges sammen, og danske aliaser.

Kilde: DMI's dokumentation, "Parameters for 10x10km, 20x20km, Municipality and Country Values" og
"Meteorological Observations" (dmi.dk/friedata/dokumentation, læst 6. dec. 2026). Kun de mest
brugte parametre er med; andre parameter-id'er accepteres uændret.

`agg` siger, hvordan værdier lægges sammen over flere perioder:
- "sum": nedbør og antal dage (summen giver mening)
- "mean": temperatur, vind, fugtighed m.m. (gennemsnit, min og max)
- "max": vindstød og maksimum (kun max giver mening)
"""

from __future__ import annotations

from dataclasses import dataclass

from danmark_mcp.shared.areas import normalize


@dataclass(frozen=True)
class Param:
    id: str
    name: str
    unit: str
    agg: str  # "sum" | "mean" | "max"
    aliases: tuple[str, ...] = ()


# Klimadata (climateData): kvalitetskontrollerede værdier pr. dag, måned og år.
CLIMATE_PARAMS: dict[str, Param] = {
    p.id: p
    for p in [
        Param("acc_precip", "Nedbør", "mm", "sum", ("nedbør", "nedbor", "regn", "nedbørsmængde", "precipitation", "rain")),
        Param("mean_temp", "Middeltemperatur", "°C", "mean", ("temperatur", "middeltemperatur", "temp", "gennemsnitstemperatur", "temperature")),
        Param("max_temp_w_date", "Højeste temperatur", "°C", "max", ("maksimumtemperatur", "max temperatur", "højeste temperatur", "varmeste")),
        Param("min_temp", "Laveste temperatur", "°C", "min", ("minimumtemperatur", "min temperatur", "laveste temperatur", "koldeste")),
        Param("mean_daily_max_temp", "Gns. af døgnets højeste temperatur", "°C", "mean", ("middel maksimumtemperatur",)),
        Param("mean_daily_min_temp", "Gns. af døgnets laveste temperatur", "°C", "mean", ("middel minimumtemperatur",)),
        Param("bright_sunshine", "Solskinstimer", "timer", "sum", ("sol", "solskin", "solskinstimer", "sunshine")),
        Param("mean_wind_speed", "Middelvind", "m/s", "mean", ("vind", "vindhastighed", "middelvind", "wind")),
        Param("max_wind_speed_10min", "Højeste middelvind (10 min)", "m/s", "max", ("max vind", "storm")),
        Param("max_wind_speed_3sec", "Kraftigste vindstød (3 sek.)", "m/s", "max", ("vindstød", "vindstod", "stød")),
        Param("mean_relative_hum", "Relativ luftfugtighed", "%", "mean", ("luftfugtighed", "fugtighed", "humidity")),
        Param("mean_pressure", "Lufttryk", "hPa", "mean", ("lufttryk", "tryk", "pressure")),
        Param("mean_cloud_cover", "Skydække", "%", "mean", ("skydække", "skyer")),
        Param("mean_radiation", "Globalstråling", "MJ/m²", "mean", ("stråling", "solstråling")),
        Param("snow_depth", "Snedybde", "cm", "mean", ("sne", "snedybde", "snow")),
        Param("no_frost_days", "Frostdøgn", "dage", "sum", ("frostdøgn", "frostdage", "frost")),
        Param("no_ice_days", "Isdøgn", "dage", "sum", ("isdøgn", "isdage")),
        Param("no_summer_days", "Sommerdage (maks. > 25 °C)", "dage", "sum", ("sommerdage", "sommerdøgn")),
        Param("no_tropical_nights", "Tropenætter (min. > 20 °C)", "dage", "sum", ("tropenætter", "tropenat")),
        Param("no_days_acc_precip_1", "Dage med nedbør ≥ 1 mm", "dage", "sum", ("nedbørsdage", "regndage")),
        Param("no_days_acc_precip_10", "Dage med nedbør ≥ 10 mm", "dage", "sum", ("dage med kraftig regn",)),
        Param("max_precip_30m", "Største 30-min. nedbør", "mm", "max", ("skybrud", "regnintensitet")),
        Param("no_lightning_strikes", "Lynnedslag", "antal", "sum", ("lyn", "lynnedslag")),
        Param("acc_heating_degree_days_17", "Graddage (17 °C)", "graddage", "sum", ("graddage",)),
    ]
}

# Observationer (metObs): rå målinger fra stationer, hvert 10. minut eller hver time.
OBS_PARAMS: dict[str, Param] = {
    p.id: p
    for p in [
        Param("temp_dry", "Lufttemperatur (2 m)", "°C", "mean", ("temperatur", "temp", "lufttemperatur", "temperature")),
        Param("temp_max_past1h", "Højeste temperatur seneste time", "°C", "max", ("max temperatur",)),
        Param("temp_min_past1h", "Laveste temperatur seneste time", "°C", "min", ("min temperatur",)),
        Param("temp_dew", "Dugpunkt", "°C", "mean", ("dugpunkt",)),
        Param("precip_past1h", "Nedbør seneste time", "mm", "sum", ("nedbør", "nedbor", "regn", "precipitation", "rain")),
        Param("precip_past10min", "Nedbør seneste 10 min.", "mm", "sum", ("nedbør 10 min",)),
        Param("humidity", "Relativ luftfugtighed", "%", "mean", ("luftfugtighed", "fugtighed", "humidity")),
        Param("pressure_at_sea", "Lufttryk ved havniveau", "hPa", "mean", ("lufttryk", "tryk", "pressure")),
        Param("wind_speed", "Middelvind (10 min.)", "m/s", "mean", ("vind", "vindhastighed", "wind")),
        Param("wind_max", "Kraftigste vindstød (10 min.)", "m/s", "max", ("vindstød", "vindstod", "stød", "gust")),
        Param("wind_dir", "Vindretning", "grader", "mean", ("vindretning",)),
        Param("sun_last1h_glob", "Solskin seneste time", "minutter", "sum", ("sol", "solskin", "sunshine")),
        Param("radia_glob", "Globalstråling", "W/m²", "mean", ("stråling", "solstråling")),
        Param("cloud_cover", "Skydække", "%", "mean", ("skydække", "skyer")),
        Param("visibility", "Sigtbarhed", "m", "mean", ("sigtbarhed", "sigt")),
        Param("snow_depth_man", "Snedybde (manuel)", "cm", "mean", ("sne", "snedybde", "snow")),
    ]
}


# Alle parameter-id'er i climateData for kommune- og landsværdier (DMI's dokumentation, dec. 2026).
CLIMATE_IDS = frozenset(
    """mean_temp mean_daily_max_temp max_temp_w_date no_ice_days no_summer_days mean_daily_min_temp min_temp
    no_cold_days no_frost_days no_tropical_nights no_lightning_strikes acc_heating_degree_days_17 mean_relative_hum
    drought_index pot_evaporation_makkink mean_wind_speed max_wind_speed_10min max_wind_speed_3sec mean_wind_dir
    mean_pressure bright_sunshine mean_radiation acc_precip no_days_acc_precip_01 no_days_acc_precip_1
    no_days_acc_precip_10 max_precip_30m mean_cloud_cover snow_depth temp_grass temp_soil_10 temp_soil_30
    leaf_moisture vapour_pressure_deficit_mean max_precip_24h no_days_snow_cover snow_cover""".split()
)


def _alias_map(params: dict[str, Param]) -> dict[str, str]:
    out: dict[str, str] = {}
    for p in params.values():
        out[normalize(p.id)] = p.id
        out[normalize(p.name)] = p.id
        for a in p.aliases:
            out.setdefault(normalize(a), p.id)
    return out


_CLIMATE_ALIASES = _alias_map(CLIMATE_PARAMS)
_OBS_ALIASES = _alias_map(OBS_PARAMS)


def resolve_param(text: str, kind: str, known_ids: set[str] | None = None) -> Param | None:
    """Dansk navn, alias eller parameter-id → Param. `kind` er 'climate' eller 'obs'.

    Ukendte, men gyldige id'er (fra `known_ids`) får en generisk Param, så alle DMI's parametre kan bruges.
    """
    params, aliases = (CLIMATE_PARAMS, _CLIMATE_ALIASES) if kind == "climate" else (OBS_PARAMS, _OBS_ALIASES)
    raw = text.strip()
    if raw in params:
        return params[raw]
    pid = aliases.get(normalize(raw))
    if pid:
        return params[pid]
    if known_ids and raw in known_ids:
        agg = "sum" if raw.startswith(("acc_", "no_", "precip")) else "max" if raw.startswith(("max_", "wind_gust")) else "mean"
        return Param(raw, raw, "", agg)
    return None


def param_overview(kind: str) -> str:
    params = CLIMATE_PARAMS if kind == "climate" else OBS_PARAMS
    return ", ".join(f"{p.aliases[0] if p.aliases else p.id} ({p.id})" for p in list(params.values())[:10])
