# danmark-mcp

En MCP-server, der giver AI-agenter adgang til danske offentlige data (Danmarks Statistik, DMI og adresser) og svarer med kompakte tabeller med enhed og kildeangivelse.

> **Status:** fase 1–2 er færdige, fase 3 er i gang. Statistikbanken og DMI virker. Adresseopslag er bygget, men kræver en API-nøgle fra Dataforsyningen og er endnu ikke testet mod det rigtige API. CVR er udskudt (kræver MitID Erhverv). Design og kilder: [docs/datakilder.md](docs/datakilder.md) og [docs/vaerktoejsdesign.md](docs/vaerktoejsdesign.md).

## Quickstart

Kræver [uv](https://docs.astral.sh/uv/). Ingen nøgler er nødvendige for Statistikbanken og DMI.

```powershell
git clone https://github.com/KristianMeier/danmark-mcp
cd danmark-mcp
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

Adresseopslag (`lookup_address`): kopiér `.env.example` til `.env`, og indsæt en API-nøgle fra dataforsyningen.dk (gratis brugerkonto, vælg Bifrost under Adgang). Uden nøgle bliver værktøjet ikke registreret. Cachen ligger i `%LOCALAPPDATA%\danmark-mcp`; `DANMARK_MCP_CACHE_DIR` flytter den, og `DANMARK_MCP_CACHE=off` slår den fra.

## Resultater

**Svarstørrelse, målt 9. dec. 2026.** Rå API-svar sammenlignet med værktøjets svar for de samme data, i tegn. Det rå svar er det, en agent ville få ved at kalde API'et direkte.

| Kald | Råt API-svar | danmark-mcp | Reduktion |
|---|---:|---:|---:|
| `describe_table('AUP01')` (tabellens metadata) | 8.799 | 1.152 | 87 % |
| `get_data` AUP01, 2 områder × 72 måneder (inkl. årsgennemsnit) | 3.261 | 2.334 | 28 % |
| `get_climate_data('Danmark', 'temperatur', 2016–2025, år)` | 4.797 | 490 | 90 % |
| `get_weather_observations('06180', 'temperatur', 6 timer)` | 10.583 | 910 | 91 % |
| **I alt** | **27.440** | **4.886** | **82 %** |

**Eksempelspørgsmål, kørt via MCP Inspector:**

| Spørgsmål | Resultat | Kald |
|---|---|---:|
| Hvordan har ledigheden i Aarhus udviklet sig siden 2020 sammenlignet med hele landet? | Besvaret: Aarhus 5,43 % (2020) → 3,49 % (2025), hele landet 4,48 % → 2,81 % (AUP01, foreløbige tal) | 4 |
| Hvad var nedbøren i juli 2025 i den kommune, hvor Rådhuspladsen 1 ligger? | DMI-delen virker (København: 63,1 mm). Adresseopslaget venter på API-nøgle | – |

**Designeksperiment (fase 5): ikke målt endnu.** Tabellen nedenfor viser kun, hvad der skal måles. Der er ingen tal, før eval-suiten med 40 opgaver er kørt.

| Design | Korrekte svar | Værktøjskald pr. opgave | Tokens pr. opgave |
|---|---:|---:|---:|
| A: ét stort `query_statbank` | ikke målt | ikke målt | ikke målt |
| B: search → describe → get | ikke målt | ikke målt | ikke målt |
| B uden kompakt formatering | ikke målt | ikke målt | ikke målt |

**Tests:** 69 består, 5 springes over (adressetestene, indtil Bifrost-svarene er optaget). Alle tests afspiller optagede API-svar og kalder ingen rigtige API'er.

## Værktøjer

Alle værktøjer er skrivebeskyttede (`readOnlyHint: true`), og hvert svar slutter med en kildelinje.

| Værktøj | Hvad det gør | Eksempel |
|---|---|---|
| `search_tables` | Finder tabeller blandt Statistikbankens ca. 2.300 ud fra emneord | `search_tables("ledighed Aarhus")` → AUF01, AUP01, … |
| `describe_table` | Viser variabler, koder og periode. Kan søge i en variabels værdier | `describe_table("AUP01", variable="OMRÅDE", search="aarhus")` → `751 = Aarhus` |
| `get_data` | Henter tal. Filtrene valideres før kaldet; svaret er en kompakt tabel med opsummering | `get_data("AUP01", {"OMRÅDE": ["000","751"], "Tid": ["2020M01:latest"]})` |
| `find_area_code` | Kommune-, regions- og landsdelsnavne → DST- og DAGI/DMI-koder. Uden netværk | `find_area_code("Århus")` → DST 751, DAGI 0751 |
| `get_climate_data` | DMI's kvalitetskontrollerede klimadata for kommune, hele landet eller station | `get_climate_data("Aarhus", "nedbør", start="2025-07")` → 90,1 mm |
| `find_weather_stations` | Nærmeste aktive DMI-stationer og hvad de måler | `find_weather_stations("Odense", parameter="nedbør")` → 05408, 06120, … |
| `get_weather_observations` | Rå målinger fra én station, lagt sammen pr. time eller døgn | `get_weather_observations("06180", "temperatur")` → seneste 24 timer |
| `lookup_address` | Adresse → kommune (begge koder), region og koordinater. Kræver nøgle | `lookup_address("Rådhuspladsen 1, København")` → København, 0101 / 101 |

Eksempel på et svar (afkortet):

```
**Fuldtidsledige i pct. af arbejdsstyrken (foreløbig opgørelse)** (AUP01). Enhed: Pct.

| Tid | Hele landet | Aarhus |
|---|---:|---:|
| 2020M01 | 3,9 | 4,5 |
| …       |  …  |  …  |

Opsummering (beregnet af danmark-mcp ud fra alle tal i udtrækket):
- Aarhus: 2020M01 = 4,5, …; min 2,6 (2022M05), max 6,6 (2020M07).
  Årsgennemsnit: 2020: 5,43 · 2021: 4,31 · 2022: 3,02 · 2023: 3,44 · 2024: 3,6 · 2025: 3,49

Kilde: Danmarks Statistik, Statistikbanken, tabel AUP01 (opdateret 2026-11-30). CC BY 4.0.
```

Fejl er skrevet, så modellen kan handle på dem:

```
Værdien 'Aarhuus' findes ikke i variablen OMRÅDE i tabel AUP01. Variablen accepterer koder, ikke navne.
Mente du: 751=Aarhus? Brug find_area_code('Aarhuus') for at finde koden.
```

## Faser

| Fase | Indhold | Status |
|---|---|---|
| 1 | Undersøgelse og design | Færdig |
| 2 | Statistikbanken | Færdig |
| 3 | DMI, adresser og CVR | DMI færdig; adresser venter på nøgle; CVR udskudt |
| 4 | Resources og prompts | |
| 5 | Evaluering og designeksperiment | |
| 6 | Hostet remote-server | |
| 7 | Udgivelse (PyPI, MCP-registry) | |

## Udvikling og tests

```powershell
uv run pytest                        # afspiller optagede API-svar
$env:VCR_RECORD="1"; uv run pytest   # optager manglende kald fra de rigtige API'er
```

- `tests/cassettes/` indeholder optagede svar. De er beskåret: Statistikbankens emnetræ til to hovedemner, DST-medarbejderes kontaktoplysninger er fjernet, og DMI's stationslister er skåret ned til aktive danske stationer. API-nøgler indgår aldrig i optagelserne.
- `scripts/build_area_codes.py` genbygger kommunelisten (`src/danmark_mcp/data/omraader.json`) fra Statistikbanken og DMI.
- Hvis `UV_INDEX_URL` peger på en mirror, der ikke kan nås: `$env:UV_INDEX_URL="https://pypi.org/simple"; uv sync`.

## Hvad jeg har lært om værktøjsdesign (indtil videre)

- **Koder og navne er den største faldgrube.** `OMRÅDE` accepterer `751`, ikke `Aarhus`, og DMI bruger `0751`. Entydige navne oversættes og skrives i svaret; tvetydige giver en fejl med forslag.
- **Søgning i danske titler kræver delord.** "ledighed" skal finde "Fuldtidsledige", men ikke "Ledige stillinger".
- **Lange serier skal opsummeres.** Tid som rækker, serier som kolonner og et årsgennemsnit giver modellen svaret direkte.
- **Den største gevinst ligger i metadata og rå målinger**, ikke i selve tallene (se resultattabellen): 87–91 % mindre, mens et lille dataudtræk kun bliver 28 % mindre.

## Hvad gik galt

- **DAWA lukkede 1. okt. 2026.** Afløseren Bifrost kræver brugerkonto og API-nøgle, og en personlig nøgle gælder kun 14 dage. Det spænder ben for en hostet server (fase 6).
- **Bifrost har intet omvendt opslag** (koordinat → kommune), så det planlagte `locate_point` udgik.
- **DMI's tidsfilter matcher periodens start i UTC.** Et filter på juli gav august-tallet, fordi juli starter 30. juni kl. 22 UTC. Løst ved at spørge bredere og vælge perioder på lokal startdato.
- **Tidszonedata (`tzdata`) kunne ikke installeres** i udviklingsmiljøet, og Windows har ingen indbygget. Dansk sommertid regnes derfor i koden efter EU-reglen og er testet ved begge skift.
- **MCP-SDK 2.x laver struktureret output af `str`-svar som standard**, så teksten sendes to gange. Slået fra med `structured_output=False`.
- **pytest-asyncio og MCP-klienten (anyio) virker ikke sammen i fixtures** ("cancel scope in a different task"). Skiftet til anyios pytest-plugin.
- **De optagede API-svar indeholdt navne og telefonnumre på DST-medarbejdere.** Fjernet før commit; optagelserne beskæres nu automatisk.
- **Lange stier på Windows:** i en dyb projektmappe kunne en fil i `jsonschema_specifications` ikke pakkes ud i `.venv`. Flyt projektet til en kort sti, hvis du ser `FileNotFoundError` fra `jsonschema`.

## Kendte begrænsninger

- Søgeindekset dækker titler, variabelnavne og emnesti, ikke værditekster.
- Kernetabel-listen, synonymerne og DMI-parametrenes danske aliaser er håndplukkede.
- Foreløbige tal (f.eks. AUP01) revideres, så tal i testene kan afvige fra API'et efter en ny optagelse.
- DMI-observationer er rå og ikke kvalitetskontrolleret; værktøjet siger det i svaret.
- CVR er ikke med.

## Datakilder og licenser

- Danmarks Statistik, Statistikbanken: CC BY 4.0 ("blot kilde angives")
- DMI Open Data: CC BY 4.0. Kreditér DMI, link til licensen, og angiv ændringer
- Dataforsyningen (Bifrost), adressedata fra Klimadatastyrelsen: CC BY 4.0

Tak til udbyderne for at gøre data frit tilgængelige. Se [docs/datakilder.md](docs/datakilder.md).
