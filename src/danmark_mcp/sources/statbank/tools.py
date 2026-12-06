"""MCP-værktøjer for Statistikbanken: search_tables → describe_table → get_data, plus find_area_code.

Logikken ligger i `StatbankService`, så den kan testes og genbruges i eval (design A og B).
Værktøjsfunktionerne er tynde lag, der registreres på serveren.
"""

from __future__ import annotations

import asyncio
from typing import Annotated

from mcp.server.mcpserver import MCPServer
from mcp.types import ToolAnnotations
from pydantic import Field

from danmark_mcp.shared.areas import AreaRegistry, normalize, registry
from danmark_mcp.shared.errors import ToolError
from danmark_mcp.shared.formatting import (
    STATBANK_SOURCE,
    fmt_int,
    markdown_table,
    shorten,
    source_line,
)
from danmark_mcp.sources.statbank.client import StatbankApiError, StatbankClient, TableMeta, Variable
from danmark_mcp.sources.statbank.query import format_data, resolve_filters
from danmark_mcp.sources.statbank.search import TableIndex

READ_ONLY = ToolAnnotations(read_only_hint=True, destructive_hint=False, idempotent_hint=True, open_world_hint=True)
LOCAL_READ_ONLY = ToolAnnotations(read_only_hint=True, destructive_hint=False, idempotent_hint=True, open_world_hint=False)

FREQ = {"M": "månedlig", "K": "kvartalsvis", "U": "ugentlig", "H": "halvårlig", "D": "daglig"}


def _frequency(code: str) -> str:
    for letter, name in FREQ.items():
        if len(code) > 4 and code[4] == letter:
            return name
    return "årlig" if code.isdigit() and len(code) == 4 else "uregelmæssig"


class StatbankService:
    def __init__(self, client: StatbankClient | None = None, areas: AreaRegistry | None = None) -> None:
        self.client = client or StatbankClient()
        self.areas = areas or registry()
        self._index: TableIndex | None = None
        self._index_lock = asyncio.Lock()

    async def index(self) -> TableIndex:
        async with self._index_lock:
            if self._index is None:
                self._index = TableIndex.from_subject_tree(await self.client.subject_tree())
            return self._index

    async def table(self, table_id: str) -> TableMeta:
        tid = table_id.strip().upper()
        try:
            return await self.client.tableinfo(tid)
        except StatbankApiError as e:
            if "findes ikke" in e.api_message.lower() or e.code == "EXTRACT-NOTFOUND":
                index = await self.index()
                result = index.search(tid, limit=3, areas=self.areas)
                similar = ", ".join(f"{x.id} ({shorten(x.text, 40)})" for x, _ in result.entries)
                raise ToolError(
                    f"Tabellen '{table_id}' findes ikke i Statistikbanken."
                    + (f" Lignende: {similar}." if similar else "")
                    + " Brug search_tables(query) for at finde det rigtige tabel-id."
                ) from None
            raise

    # --- search_tables -------------------------------------------------------------------------

    async def search_tables(self, query: str, subject: str | None = None, limit: int = 8) -> str:
        index = await self.index()
        limit = max(1, min(limit, 20))
        result = index.search(query, subject=subject, limit=limit, areas=self.areas)
        if not result.entries:
            subjects = ", ".join(f"{sid}={name}" for sid, name in index.top_subjects)
            return (
                f"Ingen tabeller matcher '{query}'"
                + (f" under emnet '{subject}'" if subject else "")
                + f" (søgt i {fmt_int(len(index))} tabeller). Prøv bredere eller andre ord, f.eks. "
                "'ledige' i stedet for 'arbejdsløshedsprocent', eller filtrér på et hovedemne: "
                f"{subjects}. Statistikbanken har kun danske officielle statistikker; findes emnet "
                "ikke her, så sig det til brugeren."
            )
        lines = [f"{len(result.entries)} tabeller for '{query}' (søgt i {fmt_int(len(index))}):"]
        for i, (e, _) in enumerate(result.entries, 1):
            subject_path = " › ".join(e.subject_path[1:]) if len(e.subject_path) > 1 else e.subject_path[0]
            lines.append(
                f"{i}. **{e.id}**: {shorten(e.text, 90)} [{e.unit}] {e.first_period}–{e.latest_period}. "
                f"Variabler: {', '.join(e.variables)}. Emne: {subject_path}."
            )
        if result.areas:
            area_txt = ", ".join(f"{a.name} (kode {a.dst})" for a in result.areas)
            lines.append(f"\nOmråde fundet i søgningen: {area_txt}. Tabeller med en områdevariabel er prioriteret.")
        lines.append(f"\nNæste trin: describe_table('{result.entries[0][0].id}') for variabler og koder.")
        return "\n".join(lines)

    # --- describe_table ------------------------------------------------------------------------

    async def describe_table(self, table_id: str, variable: str | None = None, search: str | None = None) -> str:
        meta = await self.table(table_id)
        if variable:
            return self._describe_variable(meta, variable, search)

        out = [f"**{meta.id}**: {meta.text}", f"Enhed: {(meta.unit or 'ikke angivet').rstrip('.')}. Opdateret {meta.updated_date}."]
        if meta.description and meta.description != meta.text:
            out.append(shorten(meta.description, 200))
        rows = []
        for v in meta.variables:
            if v.time:
                info = f"{v.values[0][0]} … {v.values[-1][0]} ({_frequency(v.values[-1][0])})"
            else:
                shown = ", ".join(f"{c}={shorten(t, 30)}" for c, t in v.values[:5])
                info = shown + (", …" if len(v.values) > 5 else "")
            can_omit = "ja (giver total)" if v.elimination else ("nej (default: seneste)" if v.time else "**nej**")
            rows.append([v.id, v.text, str(len(v.values)), can_omit, info])
        out.append(markdown_table(["Variabel", "Navn", "Antal", "Kan udelades", "Værdier (kode=tekst)"], rows, {2}))
        hints = [
            "Filtre bruger koderne (venstre side af '='), ikke teksterne.",
        ]
        big = [v for v in meta.variables if len(v.values) > 5 and not v.time]
        if big:
            v = big[0]
            hints.append(f"Søg i en variabel: describe_table('{meta.id}', variable='{v.id}', search='...').")
        if any(v.map or "område" in v.text.lower() for v in meta.variables):
            hints.append("Kommuner og regioner: find_area_code('Aarhus') giver koden (751).")
        example = {}
        for v in meta.variables:
            if v.time:
                example[v.id] = ["latest:3"]
            elif not v.elimination:
                example[v.id] = [v.values[0][0]]
        hints.append(f"Eksempel: get_data('{meta.id}', filters={example or {'Tid': ['latest']}}).")
        if meta.footnote:
            hints.append("Fodnote: " + shorten(meta.footnote, 200))
        if meta.documentation_url:
            hints.append(f"Dokumentation: {meta.documentation_url}")
        out.append("\n".join(f"- {h}" for h in hints))
        out.append(source_line(STATBANK_SOURCE, f"tabel {meta.id}"))
        return "\n\n".join(out)

    def _describe_variable(self, meta: TableMeta, variable: str, search: str | None) -> str:
        from danmark_mcp.sources.statbank.query import find_variable

        var: Variable | None = find_variable(meta, variable)
        if var is None:
            names = ", ".join(f"{v.id} ({v.text})" for v in meta.variables)
            raise ToolError(f"Tabel {meta.id} har ingen variabel '{variable}'. Gyldige variabler: {names}.")
        values = var.values
        if search:
            q = normalize(search)
            area_codes = {a.dst for a in self.areas.find(search, limit=5)} if var.map or "område" in var.text.lower() else set()
            values = [(c, t) for c, t in values if q in normalize(t) or q in c.lower() or c in area_codes]
        limit = 40
        shown = values[:limit] if not var.time else values[-limit:]
        head = f"**{meta.id}**, variabel **{var.id}** ({var.text}): {len(var.values)} værdier"
        if search:
            head += f", {len(values)} matcher '{search}'"
        out = [head + "."]
        if not values:
            out.append(
                f"Ingen værdier matcher '{search}'. Prøv et kortere søgeord, eller kald uden search for at se de første {limit}."
            )
        else:
            out.append(markdown_table(["Kode", "Tekst"], [[c, t] for c, t in shown]))
            if len(values) > limit:
                where = "de seneste" if var.time else "de første"
                out.append(f"Viser {where} {limit} af {len(values)}. Brug search='...' for at finde en bestemt værdi.")
        out.append(f"Kan udelades: {'ja (giver total)' if var.elimination else 'nej'}. Brug koderne i get_data.")
        return "\n\n".join(out)

    # --- get_data ------------------------------------------------------------------------------

    async def get_data(self, table_id: str, filters: dict[str, list[str] | str] | None = None, max_rows: int = 60) -> str:
        meta = await self.table(table_id)
        rq = resolve_filters(meta, filters, self.areas)
        try:
            csv_text = await self.client.data_csv(meta.id, rq.api_variables)
        except StatbankApiError as e:
            raise ToolError(
                f"Statistikbanken afviste udtrækket fra {meta.id}: {e.api_message}. "
                f"Tjek koderne med describe_table('{meta.id}')."
            ) from None
        return format_data(rq, csv_text, max_rows=max(5, min(max_rows, 200))).text

    # --- find_area_code ------------------------------------------------------------------------

    def find_area_code(self, name: str) -> str:
        hits = self.areas.find(name, limit=6)
        if not hits:
            sugg = self.areas.suggestions(name)
            raise ToolError(
                f"Intet område hedder '{name}'."
                + (f" Mente du: {', '.join(sugg)}?" if sugg else "")
                + " Der findes 98 kommuner, 5 regioner og 11 landsdele (plus 'Hele landet'). "
                "Bydele og byer (f.eks. 'Vesterbro', 'Hellerup') er ikke kommuner; brug den kommune, de ligger i."
            )
        rows = [[a.name, a.type, a.dst, a.dagi or "–", a.region or "–"] for a in hits]
        out = [
            markdown_table(["Navn", "Type", "DST-kode", "DAGI/DMI-kode", "Region"], rows),
            "Brug DST-koden i Statistikbanken (f.eks. filters={'OMRÅDE': ['" + hits[0].dst + "']}) "
            "og DAGI/DMI-koden hos DMI (municipalityId).",
        ]
        if len({a.name for a in hits}) < len(hits):
            out.append("Samme navn findes på flere niveauer; vælg den type, der passer til spørgsmålet.")
        out.append(source_line("Danmarks Statistik", "områdekoder fra Statistikbanken"))
        return "\n\n".join(out)


def register(server: MCPServer, service: StatbankService) -> None:
    @server.tool(annotations=READ_ONLY, structured_output=False, title="Søg i Statistikbankens tabeller")
    async def search_tables(
        query: Annotated[str, Field(description="Hvad du leder efter, på dansk. F.eks. 'ledighed kommune' eller 'befolkning'.")],
        subject: Annotated[str | None, Field(description="Valgfrit emne-id eller emnenavn, f.eks. '2' eller 'Arbejde og indkomst'.")] = None,
        limit: Annotated[int, Field(ge=1, le=20, description="Antal tabeller (1-20).")] = 8,
    ) -> str:
        """Find tabeller i Danmarks Statistiks Statistikbank (ca. 2.300 tabeller) ud fra emneord.

        Brug det som første trin, når du skal finde officielle danske tal (befolkning, ledighed,
        indkomst, priser, boliger, kriminalitet, uddannelse, transport m.m.) og ikke kender
        tabel-id'et. Brug det ikke, hvis du allerede kender tabel-id'et: gå direkte til
        describe_table.

        Svaret viser tabel-id, titel, enhed, periode og variabler. Nævner du et område (f.eks.
        'ledighed Aarhus'), prioriteres tabeller med en områdevariabel.

        Eksempel: search_tables('ledighed kommune') → AUP01, AUF01, ...
        """
        return await service.search_tables(query, subject, limit)

    @server.tool(annotations=READ_ONLY, structured_output=False, title="Beskriv en tabel i Statistikbanken")
    async def describe_table(
        table_id: Annotated[str, Field(description="Tabel-id, f.eks. 'AUP01'.")],
        variable: Annotated[str | None, Field(description="Vis værdierne for én variabel, f.eks. 'OMRÅDE'.")] = None,
        search: Annotated[str | None, Field(description="Filtrér værdierne for variablen, f.eks. 'aarhus'.")] = None,
    ) -> str:
        """Vis en tabels variabler, deres koder og tidsperiode, så du kan bygge filtre til get_data.

        Brug det efter search_tables og før get_data. Uden `variable` får du et overblik med de
        første værdier for hver variabel. Med `variable` (og evt. `search`) får du kode og tekst
        for de værdier, der matcher. Brug det til at finde koden for f.eks. en aldersgruppe.

        Eksempler:
        - describe_table('AUP01')
        - describe_table('AUP01', variable='ALDER')
        - describe_table('FOLK1A', variable='OMRÅDE', search='aarhus')
        """
        return await service.describe_table(table_id, variable, search)

    @server.tool(annotations=READ_ONLY, structured_output=False, title="Hent data fra Statistikbanken")
    async def get_data(
        table_id: Annotated[str, Field(description="Tabel-id, f.eks. 'AUP01'.")],
        filters: Annotated[
            dict[str, list[str] | str] | None,
            Field(
                description=(
                    "Variabel-id → liste af koder. Tid accepterer også 'latest', 'latest:12', et årstal "
                    "('2024') og intervaller ('2020M01:2025M10'). '*' betyder alle værdier. Udeladte "
                    "variabler giver totalen, hvis de kan udelades; udeladt tid giver seneste periode."
                )
            ),
        ] = None,
        max_rows: Annotated[int, Field(ge=5, le=200, description="Maks. antal rækker i svaret.")] = 60,
    ) -> str:
        """Hent tal fra en tabel i Statistikbanken som en kompakt tabel med enhed og kilde.

        Brug det, når du kender tabel-id og variabelkoder (fra describe_table). Filtrene tjekkes
        mod tabellens metadata før kaldet. Entydige navne som 'Aarhus' oversættes til koder, og
        det står i svaret. Ved fejl får du at vide, hvilke koder der er gyldige.

        Gengiv altid kildelinjen i dit svar til brugeren.

        Eksempel (ledighed i Aarhus og hele landet, jan. 2020 til seneste):
        get_data('AUP01', filters={'OMRÅDE': ['000', '751'], 'Tid': ['2020M01:latest']})
        """
        return await service.get_data(table_id, filters, max_rows)

    @server.tool(annotations=LOCAL_READ_ONLY, structured_output=False, title="Find koden for en kommune eller region")
    def find_area_code(
        name: Annotated[str, Field(description="Navn på kommune, region eller landsdel, f.eks. 'Århus' eller 'Region Midtjylland'.")],
    ) -> str:
        """Oversæt et kommune-, regions- eller landsdelsnavn til koder på tværs af kilder.

        Brug det, før du filtrerer på område i get_data, eller når du skal bruge en kommunekode hos
        DMI. Tåler stavevarianter ('Århus', 'Københavns Kommune', 'Kbh'). Giver både DST-koden
        (Statistikbanken, f.eks. 751) og DAGI/DMI-koden (f.eks. 0751). Kalder ikke noget API.

        Eksempel: find_area_code('Aarhus') → Aarhus, kommune, DST 751, DAGI 0751, Region Midtjylland
        """
        return service.find_area_code(name)
