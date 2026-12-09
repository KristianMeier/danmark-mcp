"""MCP-prompts: skabeloner, som brugeren vælger i klienten (f.eks. "/" eller "+" i Claude Desktop).

Kommunen slås op, før prompten sendes, så modellen får de rigtige koder og sparer et kald.
Tabellerne er tjekket mod Statistikbanken 9. dec. 2026.
"""

from __future__ import annotations

from datetime import date
from typing import Annotated

from mcp.server.mcpserver import MCPServer
from mcp.shared.exceptions import MCPError
from mcp.types import INVALID_PARAMS
from pydantic import Field

from danmark_mcp.shared.areas import Area, AreaRegistry, registry

ANSWER_RULES = """Regler for svaret:
- Brug kun tal fra værktøjerne. Mangler et tal, så skriv det i stedet for at gætte.
- Skriv periode og enhed ved hvert tal, og sig, når tal er foreløbige.
- Gengiv kildelinjerne fra værktøjerne samlet til sidst."""


def resolve_kommune(text: str, areas: AreaRegistry) -> Area:
    exact = [a for a in areas.exact(text) if a.type == "kommune"]
    hits = exact or [a for a in areas.find(text, limit=5) if a.type == "kommune"]
    if len(hits) == 1 or (hits and exact):
        return hits[0]
    if hits:
        names = ", ".join(a.name for a in hits[:5])
        raise MCPError(INVALID_PARAMS, f"'{text}' passer på flere kommuner: {names}. Skriv det fulde navn.")
    suggestions = areas.suggestions(text, 3)
    hint = f" Mente du: {', '.join(suggestions)}?" if suggestions else ""
    raise MCPError(INVALID_PARAMS, f"Kan ikke finde kommunen '{text}'.{hint}")


def _codes(a: Area) -> str:
    return f"{a.name} (DST-kode {a.dst}, DMI-kode {a.dagi})"


def kommuneprofil_text(kommune: Area, year: int | None = None) -> str:
    year = year or date.today().year - 1
    dst, dmi = kommune.dst, kommune.dagi
    return f"""Lav en kort profil af {_codes(kommune)} med danmark-mcp's værktøjer. Sammenlign med hele landet (DST-kode 000), hvor det giver mening.

1. Befolkning: get_data('FOLK1A', {{"OMRÅDE": ["{dst}", "000"], "Tid": ["latest"]}}). Udviklingen: get_data('FOLK1A', {{"OMRÅDE": ["{dst}"], "Tid": ["latest:41"]}}) (ti år, kvartaler).
2. Ledighed: get_data('AUP01', {{"OMRÅDE": ["{dst}", "000"], "Tid": ["latest:12"]}}). Tallene er foreløbige.
3. Indkomst: get_data('INDKP101', {{"OMRÅDE": ["{dst}", "000"], "ENHED": ["116"], "INDKOMSTTYPE": ["100"], "Tid": ["latest:5"]}}) (gennemsnitlig disponibel indkomst for alle personer).
4. Klima i {year}: get_climate_data('{dmi}', 'temperatur', start='{year}', resolution='year') og get_climate_data('{dmi}', 'nedbør', start='{year}', resolution='year'). Samme for 'Danmark' til sammenligning.

Fejler et kald, så læs fejlbeskeden og ret kaldet (den foreslår koder og tabeller). Brug search_tables, hvis en tabel ikke passer.

Skriv profilen med en overskrift pr. emne og 1-3 sætninger med de vigtigste tal under hver. Slut med en kort opsummering af, hvordan {kommune.name} adskiller sig fra hele landet.

{ANSWER_RULES}"""


def sammenlign_text(a: Area, b: Area, emne: str) -> str:
    return f"""Sammenlign {_codes(a)} og {_codes(b)} på emnet "{emne}" med danmark-mcp's værktøjer.

1. Handler emnet om vejr eller klima (nedbør, temperatur, sol, vind): brug get_climate_data for begge kommuner med deres DMI-koder ('{a.dagi}' og '{b.dagi}') og samme periode, f.eks. de seneste 10 år med resolution='year'.
2. Ellers: search_tables('{emne} kommune') og vælg en tabel med kommunetal (variablen OMRÅDE eller KOMK). describe_table viser koderne. Hent derefter begge kommuner og hele landet i ét kald, f.eks. get_data(tabel, {{"OMRÅDE": ["{a.dst}", "{b.dst}", "000"], "Tid": ["latest:5"]}}).
3. Er tallene absolutte (antal personer, kr. i alt), så sig, at kommunerne har forskellig størrelse, og find gerne et tal pr. indbygger eller en procent, hvis tabellen har det.

Vis resultatet som en lille tabel med kommunerne side om side, og skriv bagefter 2-3 sætninger om de vigtigste forskelle. Findes der ikke data om emnet på kommuneniveau, så sig det.

{ANSWER_RULES}"""


def register(server: MCPServer, areas: AreaRegistry | None = None) -> None:
    areas = areas or registry()

    @server.prompt(name="kommuneprofil", title="Lav en kommuneprofil")
    def kommuneprofil(kommune: Annotated[str, Field(description="Kommunens navn eller kode, f.eks. 'Aarhus' eller '751'.")]) -> str:
        """Profil af en kommune: befolkning, ledighed, indkomst og klima, sammenlignet med hele landet."""
        return kommuneprofil_text(resolve_kommune(kommune, areas))

    @server.prompt(name="sammenlign_kommuner", title="Sammenlign to kommuner")
    def sammenlign_kommuner(
        kommune_a: Annotated[str, Field(description="Første kommune, f.eks. 'Aarhus'.")],
        kommune_b: Annotated[str, Field(description="Anden kommune, f.eks. 'Odense'.")],
        emne: Annotated[str, Field(description="Hvad der skal sammenlignes, f.eks. 'ledighed', 'befolkning' eller 'nedbør'.")],
    ) -> str:
        """Sammenlign to kommuner på et emne med tal fra Statistikbanken eller DMI."""
        return sammenlign_text(resolve_kommune(kommune_a, areas), resolve_kommune(kommune_b, areas), emne)
