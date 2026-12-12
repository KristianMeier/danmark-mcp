# Handover

Skrevet 12. december 2026. Filen fortæller, hvor projektet står, hvordan du starter det på en ny computer, og hvad de næste trin er. Arbejder du videre med Claude, så bed den læse denne fil og [README.md](README.md) først.

## Hvor projektet står

Projektet giver Claude syv værktøjer til at slå rigtige tal op hos Danmarks Statistik og DMI.

| Del | Status |
|---|---|
| MCP-server med syv værktøjer | Færdig |
| Docker: `web` (hjemmeside) og `server` | Færdig |
| Hjemmeside, der viser et opslag trin for trin | Færdig |
| Historik i SQLite (`data/historik.sqlite`) | Færdig |
| Tests | 91 består, kører i Docker |
| Claude-appen | Forbindelsen er testet, men ikke inde fra selve appen |
| Frit spørgsmålsfelt med OpenRouter | Ikke begyndt |
| Udgivelse på PyPI og i MCP-registret | Klargjort, ikke udgivet |

## Start på en ny computer

1. Installér [Docker Desktop](https://www.docker.com/) og [Git](https://git-scm.com/), og start Docker.
2. Hent og start projektet:

   ```powershell
   git clone https://github.com/KristianMeier/danmark-mcp
   cd danmark-mcp
   docker compose up --build -d
   ```

3. Åbn http://localhost:8770, og send et spørgsmål. Historikken nederst på siden viser også de gamle opslag.
4. Kør testene, hvis du vil ændre i koden: `docker compose run --rm test`.

`.env` er ikke på GitHub, fordi den er til hemmelige nøgler. Projektet virker uden. Den skal først bruges til trin 2 nedenfor.

## Næste trin

### 1. Prøv projektet i Claude-appen

Find først Dockers placering, for den er ikke den samme på alle computere:

```powershell
(Get-Command docker.exe).Source
```

Åbn **Settings → Developer → Edit Config** i Claude-appen, og tilføj `danmark`. Behold det, der står i filen i forvejen, og skriv `\\` i stedet for `\` i stien:

```json
{
  "mcpServers": {
    "danmark": {
      "command": "C:\\stien\\til\\docker.exe",
      "args": ["exec", "-i", "danmark-mcp-server-1", "danmark-mcp"]
    }
  }
}
```

Luk appen helt (højreklik på ikonet ved uret, og vælg Quit), og åbn den igen. Containerne skal køre først. Skriv så: "Brug danmark-værktøjerne: Hvor mange mennesker bor der i Svendborg Kommune?"

**Færdig, når** opslaget står i historikken på hjemmesiden med "Claude-appen" i kolonnen "Kom fra".

### 2. Frit spørgsmålsfelt på hjemmesiden

I dag har siden fire faste spørgsmål. Målet er et felt, hvor man skriver frit, og en AI-model selv vælger værktøjet.

- Brug OpenRouter. Opret `.env` ud fra `.env.example`, og sæt `OPENROUTER_API_KEY`.
- Nøglen må kun bruges på serveren og aldrig sendes til browseren. `compose.yaml` giver den ikke videre til serveren endnu.
- Sæt et loft over antal kald pr. spørgsmål og pr. dag, så en fejl ikke bruger hele beløbet.
- Test modellerne på de 40 spørgsmål i `eval/`, før du vælger. Forslaget er at begynde med Claude Haiku 5.5 og sammenligne med DeepSeek V4 Flash og Qwen4 35B.

Skøn over prisen, ud fra OpenRouters priser 12. december 2026 og cirka 12.000 tokens ind og 800 ud pr. spørgsmål. Det er ikke målt endnu:

| Model | 1.000 spørgsmål |
|---|---|
| Claude Haiku 5.5 | ca. 1,60 dollars |
| DeepSeek V4 Flash | ca. 0,90 dollars |
| Qwen4 35B | ca. 0,40 dollars |

At teste alle tre på de 40 spørgsmål koster efter samme skøn cirka 12 cent.

**Færdig, når** et frit spørgsmål giver et rigtigt svar på siden, og trinnene viser, hvad modellen valgte.

### 3. Vælg, om historikken må være offentlig

Repoet er offentligt, så alle kan læse de opslag, der bliver pushet. Vælg én af disse, før trin 2 er færdigt, for derefter kan historikken også indeholde spørgsmål i fri tekst:

- gør repoet privat på GitHub, eller
- hold filen ude af git: `git rm --cached data/historik.sqlite`, og tilføj den til `.gitignore`. Så følger den ikke længere med mellem computere.

### 4. Kun hvis andre skal bruge projektet

- **Automatiske tests på GitHub:** kør `docker compose run --rm test` i en GitHub Action ved hvert push.
- **Udgivelse på PyPI og i MCP-registret:** følg [docs/udgivelse.md](docs/udgivelse.md). Det kræver dine egne konti. En OpenRouter-nøgle kan ikke bruges til det.
- **Opsætning til en rigtig server:** `deploy/docker-compose.yml` (med Redis) er aldrig kørt og skal prøves først.
- **Demo-GIF** til README.

## Godt at vide

- **Brug én computer ad gangen.** Kør `git pull`, før du begynder, og push, når du er færdig. Git kan ikke flette to udgaver af databasefilen.
- **Spørg først** om betalte services, ændret arkitektur og kilder, der kræver registrering. Det er aftalen for projektet.
- **Tests kalder aldrig de rigtige API'er.** De afspiller optagede svar fra `tests/cassettes/`.
- **Fravalgt:** adresseopslag og CVR, fordi begge kræver registrering. Se "Hvad gik galt" i README.
- **Porte:** hjemmesiden bruger 8770 og serveren 8000. Er en port optaget, så ret tallet til venstre i `compose.yaml`.
