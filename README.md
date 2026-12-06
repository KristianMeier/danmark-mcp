# danmark-mcp

En MCP-server, der giver AI-agenter adgang til danske offentlige data (Danmarks Statistik, DMI, adresser og CVR) og svarer med kompakte tabeller og kilde.

> **Status: fase 1 af 7 (undersøgelse og design).** Der er endnu ingen værktøjer. Se [docs/datakilder.md](docs/datakilder.md) og [docs/vaerktoejsdesign.md](docs/vaerktoejsdesign.md).

## Faser

| Fase | Indhold | Status |
|---|---|---|
| 1 | Undersøgelse og design | Afventer godkendelse af værktøjslisten |
| 2 | Statistikbanken | |
| 3 | DMI, geografi og CVR | |
| 4 | Resources og prompts | |
| 5 | Evaluering og designeksperiment | |
| 6 | Hostet remote-server | |
| 7 | Udgivelse | |

## Hvad fase 1 fandt

- **Statistikbanken** (2.316 tabeller) og **DMI Open Data** er åbne uden nøgle. Begge er testet med rigtige kald.
- **DAWA lukkede 1. oktober 2026.** Adresseopslag kræver nu bruger og token hos Dataforsyningen eller Datafordeleren. Personlige tokens lever kun 14 dage.
- **CVR** kræver en Datafordeler-bruger med MitID Erhverv. cvrapi.dk er ikke brugbar (kvoten var opbrugt ved første kald).
- **MCP Python-SDK 2.3.0** er aktuel. `FastMCP` hedder nu `MCPServer`. Protokolversion 2026-07-28.

## Åbne beslutninger

1. Godkendelse af værktøjslisten i [docs/vaerktoejsdesign.md](docs/vaerktoejsdesign.md).
2. Adresser og geografi: opret gratis bruger hos Dataforsyningen (eller Datafordeleren), eller undlad adresseopslag i v1.
3. CVR: Datafordeler-adgang med MitID Erhverv, eller udskyd CVR.

## Udvikling

```powershell
uv sync
uv run pytest
uv run danmark-mcp            # stdio
uv run danmark-mcp --transport streamable-http --port 8000
```

Hvis `UV_INDEX_URL` peger på en intern mirror, der ikke kan nås, kan offentlig PyPI bruges for én kommando: `$env:UV_INDEX_URL="https://pypi.org/simple"; uv sync`.

## Datakilder og licenser

- Danmarks Statistik, Statistikbanken: CC BY 4.0
- DMI Open Data: CC BY 4.0
- Dataforsyningen / Datafordeleren: CC BY 4.0 (de fleste datasæt)

Tak til udbyderne for at gøre data frit tilgængelige. Se [docs/datakilder.md](docs/datakilder.md).
