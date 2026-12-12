# danmark-mcp

<!-- mcp-name: io.github.KristianMeier/danmark-mcp -->

En MCP-server, der giver AI-agenter adgang til danske offentlige data (Danmarks Statistik og DMI) og svarer med kompakte tabeller med enhed og kildeangivelse.

> **Næste trin og start på en ny computer:** se [HANDOVER.md](HANDOVER.md).
>
> **Status:** fase 1–6 er færdige, og pakken er klar til PyPI og MCP-registret, men ikke udgivet endnu. Statistikbanken og DMI virker uden nøgler. Adresseopslag og CVR er valgt fra, fordi begge kræver registrering (se "Hvad gik galt"). Design og kilder: [docs/datakilder.md](docs/datakilder.md) og [docs/vaerktoejsdesign.md](docs/vaerktoejsdesign.md).

## Quickstart

Ingen nøgler eller konti er nødvendige.

### Med Docker (anbefalet)

Kræver kun [Docker](https://www.docker.com/).

```powershell
git clone https://github.com/KristianMeier/danmark-mcp
cd danmark-mcp
docker compose up --build -d
```

Åbn **http://localhost:8770** for at se projektet i brug: hjemmesiden følger et spørgsmål trin for trin fra Claude til kilden og hjem igen og viser historikken.

Serveren svarer på `http://localhost:8000/mcp`, og `http://localhost:8000/health` viser, om den kører. Alt kan kun nås fra din egen computer. Stop det hele med `docker compose down`.

Claude Desktop (`claude_desktop_config.json`) bruger serveren i den kørende container:

```json
{
  "mcpServers": {
    "danmark": { "command": "docker", "args": ["exec", "-i", "danmark-mcp-server-1", "danmark-mcp"] }
  }
}
```

Claude Code:

```powershell
claude mcp add --transport http danmark http://localhost:8000/mcp
```

### Hjemmesiden

Tre filer uden byggetrin i [`web/public/`](web/public/): `index.html`, `style.css` og `app.js`. Ret en fil, og genindlæs siden. Siden kalder `/mcp` ligesom Claude og læser historikken fra `/api/opslag`. Valget af værktøj er lagt fast på forhånd, så siden bruger ingen sprogmodel og kræver ingen nøgle. nginx viser filerne og sender kaldene videre til serveren ([`web/nginx.conf`](web/nginx.conf)).

### Historik i SQLite

Hvert værktøjskald gemmes i tabellen `opslag` i filen `data/historik.sqlite`: tidspunkt, kanal (`http` eller `stdio`), værktøj, parametre, status, svar, varighed og hvilke kilder serveren spurgte. Tabellen er beskrevet i [`history.py`](src/danmark_mcp/history.py), som også opretter filen, hvis den mangler. Se de seneste opslag på hjemmesiden, eller åbn filen i f.eks. [DB Browser for SQLite](https://sqlitebrowser.org/).

Filen ligger i projektmappen og ikke i Docker. Den overlever derfor, at alt i Docker bliver slettet, og den følger med i git:

```powershell
git pull                                             # før du går i gang på en computer
git add data; git commit -m "Gem historik"; git push   # når du er færdig
```

- **Brug én computer ad gangen.** Git kan ikke flette to udgaver af en databasefil. Er der nye opslag på begge computere, må du vælge den ene.
- **Repoet er offentligt**, så de opslag, du pusher, kan læses af alle. Fjern `data/historik.sqlite` fra git med `git rm --cached`, hvis du ikke vil have det.

Kan filen ikke bruges, svarer serveren stadig, men opslaget bliver ikke gemt. Uden Docker er historikken slået fra, medmindre `DANMARK_MCP_HISTORY` peger på en fil.

### Installation med uvx (når pakken er på PyPI)

Claude Desktop (`claude_desktop_config.json`) og andre MCP-klienter:

```json
{
  "mcpServers": {
    "danmark": { "command": "uvx", "args": ["danmark-mcp"] }
  }
}
```

Claude Code:

```powershell
claude mcp add danmark -- uvx danmark-mcp
```

### Fra kildekoden uden Docker

Kræver [uv](https://docs.astral.sh/uv/).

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

Cachen ligger i `%LOCALAPPDATA%\danmark-mcp`; `DANMARK_MCP_CACHE_DIR` flytter den, og `DANMARK_MCP_CACHE=off` slår den fra.

### Hostet (HTTP)

Med `--transport streamable-http` kører serveren stateless og svarer på `POST /mcp`, `GET /health` og `GET /metrics` (Prometheus). Den har rate limiting pr. klient-IP, JSON-logs pr. kald og valgfri Redis-cache (`REDIS_URL`) med levetid pr. kilde. Projektet er ikke deployet nogen steder; [`deploy/README.md`](deploy/README.md) beskriver Docker, docker-compose med Redis og miljøvariablerne. Som custom connector i Claude bruger man `https://<din-vært>/mcp`.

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
| Hvad var nedbøren i juli 2025 i den kommune, hvor Rådhuspladsen 1 ligger? | Besvaret: København, 63,1 mm (DMI's kommuneværdi). Modellen afgør selv kommunen ud fra adressen; serveren slår ikke adresser op | 1 |

### Evaluering og designeksperiment (fase 5, målt 9. dec. 2026)

40 opgaver i [`eval/tasks.jsonl`](eval/tasks.jsonl): 12 med én kilde, 12 med flere trin, 8 med flere kilder og 8, hvor data ikke findes, og agenten skal sige det. Facit er hentet direkte fra API'erne med [`eval/build_facit.py`](eval/build_facit.py), ikke fra en sprogmodel. Agenterne er Claude Sonnet 5.5-subagenter, der kun må bruge serveren gennem [`eval/mcp_call.py`](eval/mcp_call.py). Den logger hvert kald og hele svaret, der kommer tilbage. Et svar er korrekt, når alle tal i facit står i svaret inden for afrundingen, eller når agenten siger "ingen data" på en opgave uden data.

**Hele suiten med design B (serveren, som den er): 40 af 40 korrekte** med 1,6 værktøjskald pr. opgave i snit. Fordelt på typer: én kilde 12/12 (1,4 kald), flere trin 12/12 (1,5), flere kilder 8/8 (2,8) og "data findes ikke" 8/8 (1,0). 34 af 40 svar nævner kilden.

**Eksperimentet** kører de tre designs på de samme 24 opgaver, der bruger Statistikbanken. DMI-værktøjerne er ens i alle tre. Designene står i [`eval/variants.py`](eval/variants.py).

| Design | Korrekte svar | Værktøjskald pr. opgave | Tegn i værktøjssvar pr. opgave (median / største) | Tokens pr. opgave, skøn* | Agentens samlede forbrug pr. opgave** |
|---|---:|---:|---:|---:|---:|
| A: ét `query_statbank` med fri parametre (rå API-svar) | 24/24 | 3,5 | 38.151 (626 / 272.126) | 11.080 | 18.188 |
| B: search → describe → get | 24/24 | 2,0 | 1.453 (1.164 / 4.793) | 2.842 | 15.243 |
| B uden kompakt formatering (samme værktøjer, rå JSON/CSV) | 24/24 | 2,0 | 3.145 (1.556 / 19.250) | 3.265 | 16.210 |

\* (tegn i værktøjsbeskrivelser + argumenter + svar) / 4. Beskrivelserne fylder 6.169 tegn i A og 9.914 i B.
\*\* Subagentens tokens fra Claude Code, delt ud på opgaverne i dens pakke. Tallet omfatter også agentens systemprompt og egen tekst, og det er for lavt for A, fordi A-agenterne flere gange filtrerede de store svar med egne Python-kommandoer i stedet for at læse dem.

**Konklusion.** Opgaverne skilte ikke designene ad på korrekthed: alle tre fik 24/24. Forskellen ligger i, hvad det koster at nå frem. Med ét generisk værktøj brugte agenten 75 % flere kald og fik 26 gange så mange tegn tilbage som med B. Det skyldes især opgaver, hvor tabellen skulle findes (t02, t04, t13, t15, t17: 7-12 kald og 74.000-272.000 tegn hver). Ti af A's 84 kald ramte grænsen på 50.000 tegn. Kender modellen tabel-id'et i forvejen (FOLK1A, AUP01), er A lige så billig som B, og rå CSV er endda kortere end en formateret tabel, når svaret er ét tal. Formateringen alene (B mod B uden) halverer svarenes størrelse og fjerner de store udsving (største opgave 4.793 mod 19.250 tegn), fordi metadata fra `describe_table` er det, der fylder. Med en svagere model, ukendte tabeller eller et mindre kontekstvindue vil forskellen formentlig også vise sig i korrektheden. Det er ikke målt.

**Forbehold:** én kørsel pr. design og én model. Agenterne løste 4-6 opgaver hver og kunne genbruge, hvad de havde lært i en tidligere opgave i samme pakke; pakkerne var ens på tværs af designs. Svarene kom fra de rigtige API'er med cache. Rådata ligger i [`eval/runs/`](eval/runs/) og den rettede opgørelse i [`eval/resultater.json`](eval/resultater.json).

**Tests:** 91 består. Alle tests afspiller optagede API-svar og kalder ingen rigtige API'er.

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

## Resources og prompts

I Claude Desktop vælges de under "+" (resources) og "/" (prompts). Andre klienter viser dem tilsvarende.

| Resource | Indhold |
|---|---|
| `danmark://kommuner` | Alle 98 kommuner og 5 regioner med DST-kode (Statistikbanken) og DMI/DAGI-kode |
| `danmark://statbank/emner` | Statistikbankens emner og underemner med antal tabeller og eksempler (2.318 aktive tabeller) |
| `danmark://dmi/parametre` | DMI's klima- og observationsparametre med enhed og de danske ord, værktøjerne forstår |
| `danmark://kilder/statistikbanken`, `danmark://kilder/dmi` | Hvad kilden er, værktøjer, faldgruber, licens og kildeangivelse |

| Prompt | Argumenter | Hvad den gør |
|---|---|---|
| `kommuneprofil` | `kommune` | Befolkning, ledighed, disponibel indkomst og klima for kommunen og hele landet. Kommunen slås op først, så prompten indeholder de rigtige koder og konkrete kald (FOLK1A, AUP01, INDKP101, DMI) |
| `sammenlign_kommuner` | `kommune_a`, `kommune_b`, `emne` | Finder en tabel med kommunetal om emnet (eller DMI's klimadata) og viser kommunerne side om side |

Ukendte kommuner giver en fejl med forslag, før prompten sendes. Kaldene i `kommuneprofil` er kørt mod de rigtige API'er 9. dec. 2026 (Aarhus: 381.363 indbyggere i 2026K4, 610,5 mm nedbør i 2025).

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
| 3 | DMI (adresser og CVR valgt fra) | Færdig |
| 4 | Resources og prompts | Færdig |
| 5 | Evaluering og designeksperiment | Færdig |
| 6 | Hostet remote-server (Dockerfile, ikke deployet) | Færdig |
| 7 | Udgivelse (PyPI, MCP-registry) | Pakken bygger og kører med `uvx`; ikke udgivet |

## Udvikling og tests

```powershell
docker compose run --rm test                                     # afspiller optagede API-svar
docker compose run --rm -e VCR_RECORD=1 test                     # optager manglende kald fra de rigtige API'er
docker compose run --rm test python scripts/build_area_codes.py  # kør et hjælpescript
```

Alt kører i Docker, så der skal ikke installeres Python, og der bliver ikke efterladt filer i mappen. Er `pyproject.toml` eller `uv.lock` ændret, så byg først igen med `docker compose build test`.

- `tests/cassettes/` indeholder optagede svar. De er beskåret: Statistikbankens emnetræ til to hovedemner, DST-medarbejderes kontaktoplysninger er fjernet, og DMI's stationslister er skåret ned til aktive danske stationer.
- `scripts/build_area_codes.py` genbygger kommunelisten (`src/danmark_mcp/data/omraader.json`) fra Statistikbanken og DMI.
- Uden Docker: `uv run pytest`. Peger `UV_INDEX_URL` på en mirror, der ikke kan nås, så kør først `$env:UV_INDEX_URL="https://pypi.org/simple"; uv sync`.

## Hvad jeg har lært om værktøjsdesign

- **Koder og navne er den største faldgrube.** `OMRÅDE` accepterer `751`, ikke `Aarhus`, og DMI bruger `0751`. Entydige navne oversættes og skrives i svaret; tvetydige giver en fejl med forslag.
- **Søgning i danske titler kræver delord.** "ledighed" skal finde "Fuldtidsledige", men ikke "Ledige stillinger".
- **Lange serier skal opsummeres.** Tid som rækker, serier som kolonner og et årsgennemsnit giver modellen svaret direkte.
- **Den største gevinst ligger i metadata og rå målinger**, ikke i selve tallene (se resultattabellen): 87–91 % mindre, mens et lille dataudtræk kun bliver 28 % mindre.
- **Opdelte værktøjer betaler sig i opdagelsen, ikke i hentningen.** I eksperimentet var ét generisk værktøj lige så godt som tre trin, når modellen kendte tabellen. Når den skulle finde tabellen, kostede det 7-12 kald og op til 272.000 tegn mod 2-3 kald og under 5.000 tegn.
- **Fejlbeskeder bærer "data findes ikke".** Alle 8 opgaver uden data blev besvaret korrekt, de fleste med ét kald, fordi fejlen sagde, hvilke perioder eller områder der findes.
- **Mål med rigtige agenter.** Opgaverne var for lette til at skille designene ad på korrekthed med en stærk model. Næste skridt er sværere opgaver og en mindre model.

## Hvad gik galt

- **DAWA lukkede 1. okt. 2026.** Afløseren Bifrost kræver brugerkonto og API-nøgle, og en personlig nøgle gælder kun 14 dage. Det spænder ben for en hostet server (fase 6).
- **Bifrost har intet omvendt opslag** (koordinat → kommune), så det planlagte `locate_point` udgik.
- **Adresseopslaget blev bygget og så fjernet igen.** Uden en nøgle kunne det ikke testes mod det rigtige API, og en nøgle, der udløber efter 14 dage, passer dårligt til en server, andre skal kunne køre. Nu afgør modellen selv kommunen ud fra en adresse, og værktøjerne siger det, hvis de får en adresse.
- **CVR kræver ansøgning om system-til-system-adgang** hos Erhvervsstyrelsen og blev derfor valgt fra.
- **DMI's tidsfilter matcher periodens start i UTC.** Et filter på juli gav august-tallet, fordi juli starter 30. juni kl. 22 UTC. Løst ved at spørge bredere og vælge perioder på lokal startdato.
- **Tidszonedata (`tzdata`) kunne ikke installeres** i udviklingsmiljøet, og Windows har ingen indbygget. Dansk sommertid regnes derfor i koden efter EU-reglen og er testet ved begge skift.
- **MCP-SDK 2.x laver struktureret output af `str`-svar som standard**, så teksten sendes to gange. Slået fra med `structured_output=False`.
- **pytest-asyncio og MCP-klienten (anyio) virker ikke sammen i fixtures** ("cancel scope in a different task"). Skiftet til anyios pytest-plugin.
- **De optagede API-svar indeholdt navne og telefonnumre på DST-medarbejdere.** Fjernet før commit; optagelserne beskæres nu automatisk.
- **Lange stier på Windows:** i en dyb projektmappe kunne en fil i `jsonschema_specifications` ikke pakkes ud i `.venv`. Flyt projektet til en kort sti, hvis du ser `FileNotFoundError` fra `jsonschema`.
- **Historikken lå først i PostgreSQL i et Docker-volume** og forsvandt, da alt i Docker blev slettet. Nu er den en SQLite-fil i projektmappen: én container og én pakke mindre, og den følger med mellem computere.

## Kendte begrænsninger

- Søgeindekset dækker titler, variabelnavne og emnesti, ikke værditekster.
- Kernetabel-listen, synonymerne og DMI-parametrenes danske aliaser er håndplukkede.
- Foreløbige tal (f.eks. AUP01) revideres, så tal i testene kan afvige fra API'et efter en ny optagelse.
- DMI-observationer er rå og ikke kvalitetskontrolleret; værktøjet siger det i svaret.
- Ingen adresseopslag og ingen CVR. Adresser skal oversættes til en kommune af modellen eller brugeren.

## Datakilder og licenser

- Danmarks Statistik, Statistikbanken: CC BY 4.0 ("blot kilde angives")
- DMI Open Data: CC BY 4.0. Kreditér DMI, link til licensen, og angiv ændringer

Tak til udbyderne for at gøre data frit tilgængelige. Se [docs/datakilder.md](docs/datakilder.md).
