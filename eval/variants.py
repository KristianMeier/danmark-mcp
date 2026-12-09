"""De tre serverdesigns i eksperimentet. DMI-værktøjerne er ens i alle tre; kun Statistikbanken varierer.

- B: serveren, som den er (search_tables → describe_table → get_data, kompakte svar).
- B_raw: samme værktøjer, navne, beskrivelser, validering og fejlbeskeder, men svarene er API'ets rå
  JSON/CSV i stedet for formaterede tabeller. Isolerer effekten af formateringen.
- A: ét værktøj, query_statbank, der sender frie parametre videre til API'et og returnerer det rå svar.
  Sammen med B_raw isolerer det effekten af at dele værktøjet op i trin med validering.

Rå svar afkortes ved 50.000 tegn (ca. 12-15.000 tokens), som MCP-klienter også gør.
"""

from __future__ import annotations

import json
from typing import Annotated, Any, Literal

from mcp.server.mcpserver import MCPServer
from mcp.types import ToolAnnotations
from pydantic import Field

from danmark_mcp.server import INSTRUCTIONS, create_server
from danmark_mcp.shared.cache import default_cache
from danmark_mcp.shared.errors import ToolError
from danmark_mcp.sources.dmi.client import DmiClient
from danmark_mcp.sources.dmi.tools import DmiService
from danmark_mcp.sources.dmi.tools import register as register_dmi
from danmark_mcp.sources.statbank.client import TTL_DATA, TTL_META, StatbankApiError, StatbankClient
from danmark_mcp.sources.statbank.query import resolve_filters
from danmark_mcp.sources.statbank.tools import StatbankService
from danmark_mcp.sources.statbank.tools import register as register_statbank

RAW_LIMIT = 50_000
READ_ONLY = ToolAnnotations(read_only_hint=True, destructive_hint=False, idempotent_hint=True, open_world_hint=True)


def cap(text: str) -> str:
    if len(text) <= RAW_LIMIT:
        return text
    return text[:RAW_LIMIT] + f"\n[afkortet: {len(text):,} tegn, viser de første {RAW_LIMIT:,}]"


class RawStatbankService(StatbankService):
    """Samme opslag og validering som B, men API'ets rå svar."""

    async def search_tables(self, query: str, subject: str | None = None, limit: int = 8) -> str:
        index = await self.index()
        result = index.search(query, subject=subject, limit=max(1, min(limit, 20)), areas=self.areas)
        rows = [
            {
                "id": e.id,
                "text": e.text,
                "unit": e.unit,
                "updated": e.updated,
                "firstPeriod": e.first_period,
                "latestPeriod": e.latest_period,
                "variables": e.variables,
            }
            for e, _ in result.entries
        ]
        return json.dumps(rows, ensure_ascii=False)

    async def describe_table(self, table_id: str, variable: str | None = None, search: str | None = None) -> str:
        meta = await self.table(table_id)  # samme fejlbesked som B, hvis tabellen ikke findes
        raw = await self.client._post("tableinfo", {"table": meta.id, "format": "JSON", "lang": "da"}, TTL_META)
        return cap(json.dumps(raw, ensure_ascii=False))

    async def get_data(self, table_id: str, filters: dict[str, list[str] | str] | None = None, max_rows: int = 60) -> str:
        meta = await self.table(table_id)
        rq = resolve_filters(meta, filters, self.areas)
        try:
            return cap(await self.client.data_csv(meta.id, rq.api_variables))
        except StatbankApiError as e:
            raise ToolError(f"Statistikbanken afviste udtrækket fra {meta.id}: {e.api_message}.") from None


INSTRUCTIONS_A = (
    "Danske offentlige data: Danmarks Statistik (Statistikbanken) og DMI (vejr og klima). "
    "Statistik: query_statbank sender et kald til Statistikbankens API (api.statbank.dk/v1). "
    "Klima for en kommune eller hele landet: get_climate_data. Målinger fra en station: "
    "find_weather_stations → get_weather_observations. Alle værktøjer er skrivebeskyttede."
)


def register_query_statbank(server: MCPServer, client: StatbankClient) -> None:
    @server.tool(annotations=READ_ONLY, structured_output=False, title="Kald Statistikbankens API")
    async def query_statbank(
        endpoint: Annotated[Literal["subjects", "tables", "tableinfo", "data"], Field(description="API-endpoint.")],
        params: Annotated[dict[str, Any] | None, Field(description="Parametre til endpointet som i API'ets dokumentation.")] = None,
    ) -> str:
        """Kald Statistikbankens API (api.statbank.dk/v1) med frie parametre og få API'ets svar.

        Endpoints:
        - subjects: emnetræet. F.eks. {"subjects": ["1"], "recursive": true, "includeTables": true}
        - tables: liste over tabeller. F.eks. {"subjects": ["02"]} eller {"pastdays": 30}
        - tableinfo: en tabels variabler og koder. F.eks. {"table": "FOLK1A"}
        - data: tal. F.eks. {"table": "FOLK1A", "variables": [{"code": "OMRÅDE", "values": ["101"]}, {"code": "Tid", "values": ["2025K1"]}]}

        "lang": "da" og "format" ("JSON" for metadata, "CSV" for data) sættes automatisk, hvis de mangler.
        Brug koder, ikke tekster, i variables. "*" vælger alle værdier, og "(1)" den seneste periode.
        """
        body = dict(params or {})
        body.setdefault("lang", "da")
        body.setdefault("format", "CSV" if endpoint == "data" else "JSON")
        as_text = body["format"].upper() not in {"JSON"}
        try:
            result = await client._post(endpoint, body, TTL_DATA if endpoint == "data" else TTL_META, as_text=as_text)
        except StatbankApiError as e:
            raise ToolError(f"Statistikbanken svarede med fejl: {e.api_message}") from None
        return cap(result if isinstance(result, str) else json.dumps(result, ensure_ascii=False))


def build(variant: str) -> MCPServer:
    cache = default_cache()
    if variant == "B":
        return create_server()
    dmi = DmiService(DmiClient(cache=cache))
    if variant == "B_raw":
        server = MCPServer(name="danmark-mcp", instructions=INSTRUCTIONS)
        register_statbank(server, RawStatbankService(StatbankClient(cache=cache)))
        register_dmi(server, dmi)
        return server
    if variant == "A":
        server = MCPServer(name="danmark-mcp", instructions=INSTRUCTIONS_A)
        register_query_statbank(server, StatbankClient(cache=cache))
        register_dmi(server, dmi)
        return server
    raise ValueError(f"Ukendt variant: {variant}")
