# Værktøjsdesign

Dette dokument beskriver de planlagte værktøjer, hvorfor de ser sådan ud, og hvad der skal måles. Det skal godkendes, før fase 2 starter.

## Teknisk grundlag (tjekket 6. dec. 2026)

- **MCP Python-SDK `mcp` 2.3.0** (PyPI, okt. 2026). 2.x er den stabile linje og taler protokolversion **2026-07-28**, men kan også betjene ældre klienter.
- I 2.x hedder `FastMCP` nu **`MCPServer`** (`from mcp.server.mcpserver import MCPServer`). Ældre eksempler på nettet virker ikke uden ændringer.
- Transports: `stdio` (lokalt, `uvx danmark-mcp`) og `streamable-http` (hostet). `stateless_http=True` giver en server uden sessioner, der kan skaleres vandret.
- Værktøjer markeres med `ToolAnnotations(read_only_hint=True, destructive_hint=False, idempotent_hint=True, open_world_hint=True)`.
- Python 3.12 via `uv`, `httpx` (async), `polars`, `diskcache` lokalt og Redis i hostet version.

## Principper

1. **Opdag → forstå → hent.** Statistikbanken har 2.316 tabeller med op til flere hundrede værdier pr. variabel. Modellen må aldrig få hele kataloget eller alle metadata på én gang.
2. **Kompakte svar.** Hvert svar er en lille markdown-tabel plus noter og en kildelinje. Det er designet til at være under ca. 1.500 tokens. Er resultatet større, returneres et udsnit, en opsummering (antal rækker, min/max, første/sidste periode) og et konkret forslag til et snævrere filter.
3. **Fejl, modellen kan handle på.** Hver fejl siger, hvad der var galt, hvad gyldige værdier ligner, og hvilket værktøj der løser problemet. Eksempel:
   > `Variablen 'OMRÅDE' accepterer koder, ikke navne. 'Aarhus' svarer til koden '751'. Kald get_data igen med {"OMRÅDE": ["751"]}, eller brug find_area_code('Aarhus').`
4. **Navne og koder på tværs af kilder.** Én funktion oversætter mellem DST-kode (`751`), DAGI/DMI-kode (`0751`) og navn.
5. **Kildelinje i hvert svar.** Følger kildens licenskrav (se `datakilder.md`).
6. **Kun læsning.** Ingen værktøjer ændrer noget. Alle er annoteret `read_only_hint=True`.
7. **Beskrivelser.** Hver værktøjsbeskrivelse siger, *hvornår* det skal bruges, *hvornår ikke*, og har ét konkret eksempel.

## Værktøjsliste (forslag til godkendelse)

### Statistikbanken (design B: opdag → forstå → hent)

| # | Værktøj | Parametre | Returnerer | Begrundelse |
|---|---|---|---|---|
| 1 | `search_tables` | `query: str`, `subject: str \| None`, `limit: int = 8` | Op til 8 tabeller: id, titel, enhed, periode (første–sidste), variabelnavne og opdateringsdato | Lokal søgning (BM25 over titel, beskrivelse, variabelnavne og værditekster) i et indeks, der bygges én gang og caches i 24 timer. Emnetræet bruges til filtrering og som fallback. Søgning med synonymer ("ledighed" → "ledige", "arbejdsløshed") |
| 2 | `describe_table` | `table_id: str`, `variable: str \| None`, `search: str \| None` | Uden `variable`: alle variabler med antal værdier, de første 5 værdier, tidsinterval og om variablen kan udelades. Med `variable` (og evt. `search`): de matchende værdier med kode og tekst | Store variabler (f.eks. 120 områder) vises kun på forespørgsel. Så forbliver svaret lille, og modellen kan alligevel finde den kode, den skal bruge |
| 3 | `get_data` | `table_id: str`, `filters: dict[str, list[str] \| str]`, `max_rows: int = 60` | Pivoteret tabel (tid som kolonner, hvis det giver færre rækker), enhed, noter og kildelinje | Filtre valideres mod metadata *før* API-kaldet. Understøtter `"latest"`, intervaller (`"2020M01:2025M10"`) og `"*"`. Entydige navne oversættes automatisk til koder (og det står i svaret). Tvetydige navne giver en fejl med forslag. Variabler, der ikke kan udelades og mangler, giver en fejl med de mulige værdier |
| 4 | `find_area_code` | `name: str` | Matchende kommuner, regioner og landsdele med DST-kode, DAGI/DMI-kode og type | Fuzzy match ("Århus", "aarhus kommune", "Kbh"). Virker uden nøgle (bygget fra Statistikbanken og en statisk liste). Bruges af alle kilder |

### DMI

| # | Værktøj | Parametre | Returnerer | Begrundelse |
|---|---|---|---|---|
| 5 | `find_weather_stations` | `near: str` (kommune, adresse eller "lat,lon"), `parameter: str \| None`, `limit: int = 5` | Nærmeste aktive stationer med afstand, type og om de måler parameteren | Stationsliste caches i 24 timer, afstand beregnes lokalt. Adresse kræver geografi-kilden. Kommune og koordinat virker uden |
| 6 | `get_weather_observations` | `station_id`, `parameter`, `start`, `end`, `aggregate: "hour" \| "day" \| "none" = "day"` | Opsummering (gennemsnit, min, max, sum, antal målinger, manglende) og en kompakt serie | Rå 10-minutters data bliver hurtigt til tusindvis af rækker, så der aggregeres som standard |
| 7 | `get_climate_data` | `area` (kommunenavn eller -kode, station-id eller `"Danmark"`), `parameter`, `start`, `end`, `resolution: "day" \| "month" \| "year" = "month"` | Kvalitetskontrollerede værdier og opsummering | Besvarer "nedbør i juli 2025 i kommunen" direkte via kommuneværdier. Håndterer tidszone-fælden (matcher perioder på `from`) |

Parameternavne (`acc_precip`, `mean_temp`, …) beskrives i en resource, og værktøjerne accepterer danske aliaser ("nedbør", "temperatur").

### Geografi (kræver Dataforsyningen- eller Datafordeler-token, se åbne beslutninger)

| # | Værktøj | Parametre | Returnerer |
|---|---|---|---|
| 8 | `lookup_address` | `query: str`, `limit: int = 5` | Adresse, postnummer og by, kommune (navn og koder), koordinater |
| 9 | `locate_point` | `lat: float`, `lon: float` | Kommune, region, postnummer og nærmeste adresse |

Uden token udelades værktøj 8–9, og `find_area_code` dækker navne og koder.

### CVR (kun hvis adgang er på plads)

| # | Værktøj | Parametre | Returnerer |
|---|---|---|---|
| 10 | `search_companies` | `query: str` (navn eller CVR-nr.), `municipality: str \| None`, `limit: int = 10` | CVR-nr., navn, by, branche og status |
| 11 | `get_company` | `cvr: str` | Stamdata: navn, adresse, kommune, branche, virksomhedsform, startdato, status og ansatte-interval. Ingen personnavne |

**I alt:** 7 værktøjer, der virker uden nøgler, plus 2 med geografi-token og 2 med CVR-adgang.

### Resources (fase 4)

- `danmark://kommuner`: alle 98 kommuner med DST-, DAGI- og DMI-koder og region
- `danmark://statbank/emner`: emnetræet
- `danmark://dmi/parametre`: DMI-parametre med enhed og dansk navn
- `danmark://kilder/{kilde}`: dokumentation, licens og kildeangivelse for hver kilde

### Prompts (fase 4)

- `kommuneprofil(kommune)`: befolkning, ledighed, indkomst, klima (og virksomheder, hvis CVR er med)
- `sammenlign_kommuner(kommune_a, kommune_b, emne)`

## Svarformat (eksempel)

```
Fuldtidsledige i pct. af arbejdsstyrken (AUP01), alder i alt, køn i alt. Enhed: pct.

| Område      | 2020M01 | 2025M10 |
|-------------|--------:|--------:|
| Hele landet |     3,9 |     2,7 |
| Aarhus      |     4,5 |     3,3 |

Note: 'Aarhus' blev oversat til koden 751. Tallene er foreløbige og kan blive revideret.
Kilde: Danmarks Statistik, Statistikbanken, tabel AUP01 (opdateret 2026-11-30). CC BY 4.0.
```

Kun tekst (ikke også `structuredContent`), så tokens ikke tælles dobbelt. Det vurderes igen i fase 5.

## Cache og rate limits

| Kilde | Hvad | TTL |
|---|---|---|
| Statistikbanken | tabeloversigt, emner, `tableinfo` | 24 t (invalideres, når `updated` ændrer sig) |
| Statistikbanken | dataudtræk | 6 t |
| DMI | stationsliste | 24 t |
| DMI | observationer | 10 min (data ældre end 2 døgn: 24 t) |
| DMI | klimadata | 24 t |
| Geografi | adresser og punktopslag | 30 dage |
| CVR | stamdata | 24 t |

Udgående kald pr. kilde: token bucket med højst 5 kald/s og 3 samtidige. Hostet version: derudover en grænse pr. klient (fase 6).

## Eksperimentet (fase 5)

- **A: `query_statbank`** — ét værktøj med frie parametre (`query`, `table_id`, `variables`, `values`, `time`), som selv søger, slår op og henter i ét kald og returnerer rå JSON-stat fra API'et.
- **B: værktøj 1–4** ovenfor.
- **B uden kompakt formatering:** samme værktøjer, men rå API-svar (fuld `tableinfo`, CSV uden pivotering og afkortning).

Målinger pr. opgave: korrekt svar (check-funktion mod facit hentet direkte fra API'et og fastfrosset med dato), antal værktøjskald, input- og output-tokens samt fejltype (forkert tabel, forkert kode, forkert periode, hallucineret tal, opgav). Mindst 3 kørsler pr. opgave pr. design, så variansen kan rapporteres.

**Hypotese:** B giver flere korrekte svar end A på flertrinsopgaver og færre tokens end "B uden formatering". A kan bruge færre kald på simple opgaver.

## Fravalg

- **Ét værktøj pr. tabel eller pr. emne:** 2.316 tabeller ville sprænge værktøjslisten.
- **Generisk "kald hvilket som helst endpoint":** dårlige fejl, ingen validering, rå svar.
- **Auto-oversættelse af alle navne uden at sige det:** skjuler fejl. Vi oversætter kun entydige navne og skriver det altid i svaret.

## Ændringer under implementeringen (fase 2)

- **Søgeindeks:** bygges fra ét kald til `subjects` med `recursive` og `includeTables`. Det giver alle aktive tabeller med emnesti i ét svar (1,5 MB, caches i 24 timer). Værditekster indekseres ikke.
- **Rangering:** vægtet term-match med IDF pr. term (inkl. synonymer), delordsmatch (0,7), "falske venner" ("ledig" ≠ "ledige stillinger"), løft for korte titler, ×1,5 for ca. 25 kernetabeller og ×1,4 for tabeller med områdevariabel, når forespørgslen nævner et område eller ordet "kommune".
- **get_data:** grænse på 5.000 celler, tjekket før kaldet. Tid accepterer også `latest:N` og årstal (udvides til alle perioder i året). 4-cifrede DAGI-koder (`0751`) accepteres og oversættes. Lange serier (>12 perioder, ≤6 serier) vises med tid som rækker plus opsummering med årsgennemsnit.
- **Kun tekst:** `structured_output=False` på alle værktøjer (SDK 2.x laver ellers struktureret output af `str`).
- **find_area_code** er annoteret `open_world_hint=False`, fordi den ikke kalder noget API.

## Ændringer under implementeringen (fase 3)

- **`locate_point` udgår.** Bifrost, der afløste DAWA, har intet omvendt opslag (koordinat → kommune). `find_weather_stations` tager stadig koordinater.
- **`lookup_address`** bruger Bifrost `/resolve` og registreres kun, når `DATAFORSYNINGEN_TOKEN` er sat. Svaret giver kommunekoden i begge former (DAGI 0101 og DST 101) og et konkret næste kald.
- **`get_weather_observations`** har `aggregate="auto"`: pr. time op til 48 timer, ellers pr. døgn. Højst 92 dage; længere perioder henvises til `get_climate_data`.
- **`get_climate_data`** tager ikke regioner (DMI har kun kommuner, land og stationer) og giver en fejl med forklaring.
- **Kildelinjen for DMI** har link til licensen og siger, når danmark-mcp har lagt værdier sammen, fordi deres CC BY-vilkår kræver det.
- **Adresseopslag og CVR valgt fra (9. dec. 2026).** `lookup_address` blev bygget mod Bifrost, men fjernet igen, fordi Bifrost kræver konto og en nøgle, der udløber efter 14 dage, og fordi det ikke kunne testes mod det rigtige API. CVR kræver ansøgning hos Erhvervsstyrelsen. Serveren har nu 7 værktøjer. Får et værktøj en adresse, siger det, at modellen selv skal bruge kommunen.
