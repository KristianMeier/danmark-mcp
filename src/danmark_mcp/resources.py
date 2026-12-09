"""MCP-resources: opslagslister og dokumentation, som en klient kan vedhæfte i stedet for at kalde værktøjer.

- `danmark://kommuner`: alle kommuner og regioner med DST- og DMI-koder (uden netværk)
- `danmark://statbank/emner`: Statistikbankens emner med antal tabeller og eksempler
- `danmark://dmi/parametre`: DMI-parametre med enhed, aggregering og danske navne (uden netværk)
- `danmark://kilder/statistikbanken` og `danmark://kilder/dmi`: hvad kilden er, værktøjer, faldgruber og licens
"""

from __future__ import annotations

from collections import Counter, defaultdict

from mcp.server.mcpserver import MCPServer

from danmark_mcp.shared.areas import AreaRegistry, registry
from danmark_mcp.shared.formatting import CC_BY_LINK, DMI_SOURCE, STATBANK_SOURCE, markdown_table, source_line
from danmark_mcp.sources.dmi.params import CLIMATE_PARAMS, OBS_PARAMS, Param
from danmark_mcp.sources.statbank.search import CORE_TABLES
from danmark_mcp.sources.statbank.tools import StatbankService

MD = "text/markdown"
AGG_NAME = {"sum": "sum", "mean": "gennemsnit", "max": "maksimum", "min": "minimum"}


def kommuner_text(areas: AreaRegistry | None = None) -> str:
    areas = areas or registry()
    regions = sorted((a for a in areas.areas if a.type == "region"), key=lambda a: a.dst)
    kommuner = sorted((a for a in areas.areas if a.type == "kommune"), key=lambda a: a.name)
    rows = [[a.name, a.dst, a.dagi or "", (a.region or "ingen").removeprefix("Region ")] for a in kommuner]
    n = sum(1 for a in kommuner if a.dst != "411")
    return "\n\n".join(
        [
            f"# Danske kommuner ({n}) og regioner ({len(regions)})",
            "Christiansø (411) står med, fordi Statistikbanken har tal for øen, men den er ikke en "
            "kommune og hører ikke til en region.",
            "DST-koden (3 cifre) bruges i Statistikbanken (variablen OMRÅDE eller KOMK). DMI-koden "
            "(4 cifre, samme som DAGI) bruges i get_climate_data. Hele landet har DST-koden 000.",
            markdown_table(["Kommune", "DST", "DMI/DAGI", "Region"], rows),
            "## Regioner\n\n" + markdown_table(["Region", "DST", "DAGI"], [[a.name, a.dst, a.dagi or ""] for a in regions]),
            "DMI har ingen klimaværdier for regioner og ingen kommuneværdi for Christiansø (0411).",
            "Kilde: Danmarks Statistik (områdekoder) og DMI (kommunekoder), hentet dec. 2026. CC BY 4.0.",
        ]
    )


async def statbank_subjects_text(service: StatbankService) -> str:
    index = await service.index()
    counts: dict[str, Counter[str]] = defaultdict(Counter)
    examples: dict[tuple[str, str], list[str]] = defaultdict(list)
    for e in index.entries:
        top = e.subject_path[0] if e.subject_path else "Andet"
        sub = e.subject_path[1] if len(e.subject_path) > 1 else top
        counts[top][sub] += 1
        examples[(top, sub)].append(e.id)
    out = [
        f"# Statistikbankens emner ({len(index)} aktive tabeller)",
        "Find tabeller med search_tables(query, subject=...), hvor subject er et emne herunder. "
        "Eksemplerne starter med de mest brugte tabeller.",
    ]
    for _, top in index.top_subjects:
        if top not in counts:
            continue
        lines = [f"## {top} ({sum(counts[top].values())} tabeller)"]
        for sub, n in counts[top].most_common():
            ids = examples[(top, sub)]
            picked = ([i for i in ids if i in CORE_TABLES] + [i for i in ids if i not in CORE_TABLES])[:3]
            lines.append(f"- {sub.strip()}: {n} tabeller, f.eks. {', '.join(picked)}")
        out.append("\n".join(lines))
    out.append(source_line(STATBANK_SOURCE, "emnetræet"))
    return "\n\n".join(out)


def _param_rows(params: dict[str, Param]) -> list[list[str]]:
    return [[p.id, p.name, p.unit, AGG_NAME.get(p.agg, p.agg), ", ".join(p.aliases[:4])] for p in params.values()]


def dmi_params_text() -> str:
    headers = ["Id", "Navn", "Enhed", "Over flere perioder", "Danske ord, der virker"]
    return "\n\n".join(
        [
            "# DMI-parametre",
            "Værktøjerne accepterer både id'et og de danske ord. Andre DMI-id'er virker også, men uden dansk navn og enhed.",
            "## Klimadata (get_climate_data)\n\nKvalitetskontrollerede værdier pr. dag, måned og år for kommuner, hele landet og stationer.\n\n"
            + markdown_table(headers, _param_rows(CLIMATE_PARAMS)),
            "## Observationer (get_weather_observations)\n\nRå målinger fra én station, typisk hvert 10. minut.\n\n"
            + markdown_table(headers, _param_rows(OBS_PARAMS)),
            f"Kilde: {DMI_SOURCE}, parameterdokumentation på dmi.dk/friedata/dokumentation. {CC_BY_LINK}.",
        ]
    )


STATBANK_DOC = f"""# Danmarks Statistik, Statistikbanken

**Hvad:** officiel statistik om befolkning, arbejdsmarked, indkomst, priser, boliger, transport,
uddannelse m.m. Ca. 2.300 aktive tabeller, de fleste med kommunetal.

**API:** https://api.statbank.dk/v1 (subjects, tables, tableinfo, data). Ingen nøgle.

**Værktøjer:**
1. `search_tables(query)` finder tabeller ud fra emneord, f.eks. "ledighed kommune".
2. `describe_table(table_id)` viser variabler og koder. `variable` og `search` slår én værdi op.
3. `get_data(table_id, filters)` henter tallene som en lille tabel med opsummering.
4. `find_area_code(name)` oversætter kommune- og regionsnavne til koder (uden netværk).

**Faldgruber:**
- Filtre bruger koder, ikke navne: Aarhus er `751` i OMRÅDE. Kommuner hedder OMRÅDE i de fleste
  tabeller, men KOMK i nogle (f.eks. BY2).
- Udelades en variabel, giver tabellen totalen, hvis den har en; ellers skal den angives.
- Tal markeret foreløbige (f.eks. AUP01) bliver revideret.
- Tid accepterer `latest`, `latest:12`, et årstal eller et interval som `2020M01:latest`.

**Licens og kildeangivelse:** CC BY 4.0. Danmarks Statistik beder kun om, at kilden angives. Hvert svar
slutter med en kildelinje som `Kilde: {STATBANK_SOURCE}, tabel AUP01 (opdateret …). CC BY 4.0.`

**Cache:** tabeloversigt og metadata i 24 timer, data i 6 timer. Højst 5.000 celler pr. kald.
"""

DMI_DOC = f"""# DMI Open Data

**Hvad:** Danmarks Meteorologiske Instituts frie data. Klimadata (kvalitetskontrollerede værdier
pr. dag, måned og år for kommuner, hele landet og stationer) og rå observationer fra stationer i hele landet.

**API:** https://opendataapi.dmi.dk/v2 (climateData og metObs). Ingen nøgle.

**Værktøjer:**
1. `get_climate_data(area, parameter, start, end, resolution)` er det rigtige værktøj til "nedbør i
   juli 2025 i Aarhus". `area` er en kommune, "Danmark" eller et station-id.
2. `find_weather_stations(near, parameter)` finder de nærmeste stationer til en kommune eller et koordinat.
3. `get_weather_observations(station_id, parameter, start, end)` henter rå målinger, lagt sammen pr.
   time eller døgn, for op til 92 dage.

**Faldgruber:**
- DMI's tidsfilter matcher periodens start i UTC (juli starter 30. juni kl. 22 UTC). Værktøjerne
  håndterer det; periodenavne i svarene er dansk tid.
- Kommuneværdier er DMI's beregnede værdi for hele kommunen, ikke målingen fra én station.
- Nyere værdier kan mangle kvalitetskontrol og blive rettet; svaret siger det.
- Observationer er rå og ikke kvalitetskontrolleret.
- Ingen klimaværdier for regioner, og ingen kommuneværdi for Christiansø.

**Licens og kildeangivelse:** CC BY 4.0. DMI kræver, at DMI krediteres, at der linkes til licensen,
og at det angives, hvis data er ændret. Kildelinjen gør alle tre, f.eks.
`Kilde: {DMI_SOURCE}, … {CC_BY_LINK}. Værdierne er lagt sammen af danmark-mcp.`

**Cache:** klimadata i 24 timer, stationslisten i 24 timer, nye observationer i 10 minutter.
"""


def register(server: MCPServer, statbank: StatbankService, areas: AreaRegistry | None = None) -> None:
    areas = areas or registry()

    @server.resource("danmark://kommuner", name="kommuner", title="Kommuner og regioner med koder", mime_type=MD)
    def kommuner() -> str:
        """Alle 98 kommuner og 5 regioner med DST-kode (Statistikbanken) og DMI/DAGI-kode."""
        return kommuner_text(areas)

    @server.resource("danmark://statbank/emner", name="statbank-emner", title="Statistikbankens emner", mime_type=MD)
    async def statbank_emner() -> str:
        """Statistikbankens emner og underemner med antal tabeller og eksempler på tabel-id'er."""
        return await statbank_subjects_text(statbank)

    @server.resource("danmark://dmi/parametre", name="dmi-parametre", title="DMI-parametre", mime_type=MD)
    def dmi_parametre() -> str:
        """DMI's klima- og observationsparametre med enhed, aggregering og danske navne."""
        return dmi_params_text()

    @server.resource("danmark://kilder/statistikbanken", name="kilde-statistikbanken", title="Kilde: Statistikbanken", mime_type=MD)
    def kilde_statbank() -> str:
        """Om Statistikbanken: værktøjer, faldgruber, licens og kildeangivelse."""
        return STATBANK_DOC

    @server.resource("danmark://kilder/dmi", name="kilde-dmi", title="Kilde: DMI Open Data", mime_type=MD)
    def kilde_dmi() -> str:
        """Om DMI Open Data: værktøjer, faldgruber, licens og kildeangivelse."""
        return DMI_DOC
