# Deploy

Serveren kører som én container med streamable HTTP på port 8000. Den er stateless, så flere instanser kan stå bag en load balancer og dele cache i Redis. Der er ingen login, fordi alle data er offentlige.

## Lokalt med Docker

```powershell
docker build -t danmark-mcp .
docker run --rm -p 8000:8000 danmark-mcp
```

Med Redis som delt cache:

```powershell
docker compose -f deploy/docker-compose.yml up --build
```

| Endpoint | Bruges til |
|---|---|
| `POST /mcp` | MCP (streamable HTTP). Forbind som custom connector med `https://<vært>/mcp` |
| `GET /health` | Health check til load balancer og Docker (`HEALTHCHECK` er sat i Dockerfile) |
| `GET /metrics` | Prometheus: kald pr. værktøj og status, svartider, cache-hits pr. kilde, 429-afvisninger |

Logs er én JSON-linje pr. MCP-kald på stdout, f.eks.
`{"event": "mcp_request", "method": "tools/call", "name": "get_data", "status": "ok", "ms": 412}`.

## Miljøvariabler

| Variabel | Standard | Betydning |
|---|---|---|
| `DANMARK_MCP_HISTORY` | (ingen) | Gem hvert værktøjskald i denne SQLite-fil. Kun til én instans |
| `REDIS_URL` | (ingen) | `redis://[:adgangskode@]vært:6379/0`. Uden den bruges disk-cache i `/data/cache` |
| `RATE_LIMIT_PER_MINUTE` | 60 | Kald pr. minut pr. klient-IP på `/mcp` |
| `RATE_LIMIT_BURST` | 20 | Hvor mange kald en klient må lave i træk |
| `TRUST_PROXY` | (fra) | `1`: brug første IP i `X-Forwarded-For`. Kun bag en proxy, du stoler på |
| `ALLOWED_HOSTS` | (alle) | Kommasepareret liste af værtsnavne (beskytter mod DNS rebinding) |

Cachens levetid følger kilden: Statistikbankens metadata 24 timer og data 6 timer, DMI's klimadata 24 timer og nye observationer 10 minutter. Rate limiten mod kilderne (Statistikbanken 5 kald/s, DMI tilsvarende) gælder pr. instans oven i grænsen pr. klient.

## Hosting

**Afprøvet 9. dec. 2026:** HTTP-serveren er kørt lokalt med `danmark-mcp --transport streamable-http`: health, initialize, et rigtigt `get_data`-kald, cache-hits pr. kilde i `/metrics` og JSON-logs virker. Rate limiting, Redis-cachen (mod en falsk Redis) og health er dækket af `tests/test_hosting.py`. Docker-imaget er bygget og kørt med `compose.yaml` i roden 12. dec. 2026, både over HTTP og via `docker exec`. `deploy/docker-compose.yml` (med Redis) er ikke kørt endnu.

Projektet er ikke deployet. Fly.io og Render kan begge bygge direkte fra `Dockerfile`:

- **Fly.io:** `fly launch` (vælg intern port 8000, health check `/health`), `fly redis create` og `fly secrets set REDIS_URL=...`. Kræver konto med betalingskort.
- **Render:** ny Web Service fra repoet med Docker som runtime, health check `/health`. Den gratis plan sover efter 15 minutter uden trafik.

Sæt `TRUST_PROXY=1` og `ALLOWED_HOSTS` til det offentlige domæne, når serveren står bag platformens proxy.
