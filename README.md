# danmark-mcp

En MCP-server, der giver AI-agenter adgang til danske offentlige data (Danmarks Statistik, DMI, adresser og CVR) og svarer med kompakte tabeller og kilde.

> **Status: fase 2 af 7 er færdig.** Statistikbanken virker med fire værktøjer. DMI, geografi og CVR kommer i fase 3. Design og kilder: [docs/datakilder.md](docs/datakilder.md) og [docs/vaerktoejsdesign.md](docs/vaerktoejsdesign.md).

## Faser

| Fase | Indhold | Status |
|---|---|---|
| 1 | Undersøgelse og design | Færdig |
| 2 | Statistikbanken | Færdig |
| 3 | DMI, geografi og CVR | Afventer beslutning om adgang til adresser og CVR |
| 4 | Resources og prompts | |
| 5 | Evaluering og designeksperiment | |
| 6 | Hostet remote-server | |
| 7 | Udgivelse | |

## Værktøjer

Alle værktøjer er skrivebeskyttede (`readOnlyHint: true`), og hvert svar slutter med en kildelinje.

| Værktøj | Hvad det gør | Eksempel |
|---|---|---|
| `search_tables` | Finder tabeller blandt Statistikbankens ca. 2.300 ud fra emneord. Kender områdenavne og prioriterer tabeller med en områdevariabel | `search_tables("ledighed Aarhus")` → AUF01, AUP01, … |
| `describe_table` | Viser variabler, koder og periode. Kan søge i en variabels værdier | `describe_table("AUP01", variable="OMRÅDE", search="aarhus")` → `751 = Aarhus` |
| `get_data` | Henter tal. Filtrene valideres før kaldet, og svaret er en kompakt tabel med opsummering | `get_data("AUP01", {"OMRÅDE": ["000","751"], "Tid": ["2020M01:latest"]})` |
| `find_area_code` | Oversætter kommune-, regions- og landsdelsnavne til DST- og DAGI/DMI-koder. Uden netværk | `find_area_code("Århus")` → DST 751, DAGI 0751 |

### Eksempel: "Hvordan har ledigheden i Aarhus udviklet sig siden 2020 sammenlignet med hele landet?"

Fire kald i MCP Inspector: `search_tables` → `find_area_code` → `describe_table` → `get_data`. Det sidste svar (afkortet):

```
**Fuldtidsledige i pct. af arbejdsstyrken (foreløbig opgørelse)** (AUP01). Enhed: Pct.

| Tid | Hele landet | Aarhus |
|---|---:|---:|
| 2020M01 | 3,9 | 4,5 |
| …       |  …  |  …  |
| 2026M10 | 2,9 | 3,5 |

Opsummering (beregnet af danmark-mcp ud fra alle tal i udtrækket):
- Hele landet: 2020M01 = 3,9, 2026M10 = 2,9; min 2,3 (2021M12), max 5,1 (2020M05).
  Årsgennemsnit: 2020: 4,48 · 2021: 3,52 · 2022: 2,46 · 2023: 2,7 · 2024: 2,81 · 2025: 2,81 · 2026: 3,02*
- Aarhus: 2020M01 = 4,5, 2026M10 = 3,5; min 2,6 (2022M05), max 6,6 (2020M07).
  Årsgennemsnit: 2020: 5,43 · 2021: 4,31 · 2022: 3,02 · 2023: 3,44 · 2024: 3,6 · 2025: 3,49 · 2026: 3,67*

Kilde: Danmarks Statistik, Statistikbanken, tabel AUP01 (opdateret 2026-11-30). CC BY 4.0.
```

Fejl er skrevet, så modellen kan handle på dem:

```
Værdien 'Aarhuus' findes ikke i variablen OMRÅDE i tabel AUP01. Variablen accepterer koder, ikke navne.
Mente du: 751=Aarhus? Brug find_area_code('Aarhuus') for at finde koden.
```

## Installation og brug lokalt

Kræver [uv](https://docs.astral.sh/uv/). PyPI-pakken kommer i fase 7. Indtil da køres den fra repoet:

```powershell
uv sync
uv run danmark-mcp                                          # stdio
uv run danmark-mcp --transport streamable-http --port 8000  # HTTP
```

Claude Desktop eller Claude Code (stdio):

```json
{
  "mcpServers": {
    "danmark": { "command": "uv", "args": ["--directory", "C:/sti/til/danmark-mcp", "run", "danmark-mcp"] }
  }
}
```

Test med MCP Inspector:

```powershell
npx @modelcontextprotocol/inspector uv --directory . run danmark-mcp
```

Cachen ligger i brugerens cache-mappe (`%LOCALAPPDATA%\danmark-mcp`). `DANMARK_MCP_CACHE_DIR` flytter den, og `DANMARK_MCP_CACHE=off` slår den fra.

## Udvikling og tests

```powershell
uv run pytest                    # afspiller optagede API-svar, kalder ingen rigtige API'er
$env:VCR_RECORD="1"; uv run pytest   # optager kald, der mangler, fra de rigtige API'er
```

- `tests/cassettes/statbank.json` indeholder de optagede svar. Emnetræet er beskåret til to hovedemner, og DST-medarbejderes kontaktoplysninger er fjernet.
- `scripts/build_area_codes.py` genbygger kommunelisten (`src/danmark_mcp/data/omraader.json`) fra Statistikbanken.
- Hvis `UV_INDEX_URL` peger på en intern mirror, der ikke kan nås: `$env:UV_INDEX_URL="https://pypi.org/simple"; uv sync`.

## Hvad jeg har lært om værktøjsdesign (indtil videre)

- **Statistikbankens største faldgrube er koder og navne.** `OMRÅDE` accepterer `751`, ikke `Aarhus`. Ved at oversætte entydige navne og skrive det i svaret undgår modellen et ekstra kald. Tvetydige navne giver en fejl med forslag.
- **Søgning i danske titler kræver delord.** "ledighed" skal finde "Fuldtidsledige", men ikke "Ledige stillinger". En simpel term-match med stemming, synonymer, en liste over falske venner og et løft til ca. 25 kernetabeller slog ren nøgleordssøgning tydeligt.
- **Lange tidsserier skal opsummeres.** 82 måneder × 2 områder er for meget at læse. Tid som rækker, serier som kolonner og et årsgennemsnit giver modellen svaret direkte.
- **Tal måles først i fase 5.** Ovenstående er observationer fra udviklingen, ikke målinger.

## Hvad gik galt

- **DAWA lukkede 1. okt. 2026**, så adresseopslag kræver nu token (se fase 3).
- **MCP-SDK 2.x laver struktureret output af `str`-svar som standard.** Det sender teksten to gange. Slået fra med `structured_output=False`.
- **pytest-asyncio og MCP-klienten (anyio) virker ikke sammen i fixtures** ("cancel scope in a different task"). Skiftet til anyios pytest-plugin.
- **Lange stier på Windows:** i en meget dyb projektmappe kunne en fil i `jsonschema_specifications` ikke pakkes ud i `.venv`. Det rammer ikke serveren nu, men flyt projektet til en kort sti, hvis du ser `FileNotFoundError` fra `jsonschema`.

## Kendte begrænsninger

- Søgeindekset dækker titler, variabelnavne og emnesti, ikke værditekster (det ville kræve ét kald pr. tabel).
- Kernetabel-listen og synonymerne er håndplukkede.
- Foreløbige tal (f.eks. AUP01) bliver revideret, så tal i testene kan afvige fra API'et efter en genoptagelse.

## Datakilder og licenser

- Danmarks Statistik, Statistikbanken: CC BY 4.0
- DMI Open Data: CC BY 4.0 (fase 3)
- Dataforsyningen / Datafordeleren: CC BY 4.0 for de fleste datasæt (fase 3)

Tak til udbyderne for at gøre data frit tilgængelige. Se [docs/datakilder.md](docs/datakilder.md).
