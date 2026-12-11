"""Det lille API, som hjemmesiden i `web/` bruger ud over `/mcp`. Det kan kun læse.

- `GET /api/opslag?antal=20`: de seneste opslag fra databasen
- `GET /api/kommuner`: navnene på de 98 kommuner
"""

from __future__ import annotations

import json
import logging

from mcp.server.mcpserver import MCPServer
from starlette.requests import Request
from starlette.responses import JSONResponse

from danmark_mcp.history import HistoryStore
from danmark_mcp.shared.areas import AreaRegistry

log = logging.getLogger("danmark_mcp")
MAX_ROWS = 100
CHRISTIANSOE = "411"  # ikke en kommune, og DMI har ingen kommuneværdi for øen


def register(server: MCPServer, store: HistoryStore | None, areas: AreaRegistry | None = None) -> None:
    names = sorted(a.name for a in (areas or AreaRegistry.load()).areas if a.type == "kommune" and a.dst != CHRISTIANSOE)

    @server.custom_route("/api/kommuner", methods=["GET"], include_in_schema=False)
    async def kommuner(request: Request) -> JSONResponse:
        return JSONResponse(names)

    @server.custom_route("/api/opslag", methods=["GET"], include_in_schema=False)
    async def opslag(request: Request) -> JSONResponse:
        if store is None:
            return JSONResponse({"fejl": "Serveren kører uden database."}, status_code=503)
        try:
            limit = int(request.query_params.get("antal", 20))
        except ValueError:
            return JSONResponse({"fejl": "antal skal være et helt tal."}, status_code=400)
        try:
            rows = await store.latest(max(1, min(limit, MAX_ROWS)))
        except Exception as e:
            log.warning(json.dumps({"event": "history_error", "error": type(e).__name__}))
            return JSONResponse({"fejl": "Databasen svarer ikke."}, status_code=503)
        return JSONResponse(rows, headers={"Cache-Control": "no-store"})
