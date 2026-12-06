# Datakilder

Status pr. 6. december 2026. Hver kilde er testet med et rigtigt kald fra udviklingsmaskinen, ikke kun læst om. Kolonnen "Verificeret" siger, hvordan.

## Overblik

| Kilde | Adgang | Pris | Licens | Status | Med i v1? |
|---|---|---|---|---|---|
| Danmarks Statistik, Statistikbanken API | Åben, ingen nøgle | Gratis | CC BY 4.0 | Virker (testet) | Ja |
| DMI Open Data (metObs, climateData, forecastedr) | Åben, ingen nøgle siden 2. dec. 2025 | Gratis | CC BY 4.0 (se note) | Virker (testet) | Ja |
| Adresser og geografi (DAWA) | **Lukket 1. okt. 2026** | | | Svarer 401 | Nej |
| Adresser og geografi (Dataforsyningen: GSearch, DAGI m.m.) | **Kræver brugerlogin og token** | Gratis | CC BY 4.0 (de fleste datasæt) | Svarer 401 uden token | **Kræver din beslutning** |
| Datafordeleren (DAR, DAGI) | Kræver bruger og API-nøgle | Gratis (ikke bekræftet) | CC BY 4.0 | Svarer 401 uden nøgle | Alternativ til ovenstående |
| CVR via Datafordeleren (GraphQL) | Kræver bruger med MitID Erhverv | Gratis (ikke bekræftet) | Se note | Ikke testet | **Kræver din beslutning** |
| CVR via Erhvervsstyrelsen (system-til-system, Elasticsearch) | Kræver aftale | Gratis | | Udfases ifølge sekundær kilde ved udgangen af 2026 | Nej |
| cvrapi.dk (privat) | Åben med kvote | Gratis/betalt | Privat vilkår | Svarede `QUOTA_EXCEEDED` fra vores IP | Nej |

---

## 1. Danmarks Statistik, Statistikbanken API

- **Base-URL:** `https://api.statbank.dk/v1/`
- **Endpoints, vi bruger:**
  - `subjects`: emnetræet (13 hovedemner, f.eks. "Borgere", "Arbejde og indkomst")
  - `tables`: liste over alle tabeller. **2.316 tabeller** pr. 6. dec. 2026
  - `tableinfo`: metadata for én tabel: variabler, alle værdikoder og tekster, enhed, opdateringstidspunkt og link til dokumentation
  - `data`: udtræk i CSV, JSON-stat, PX, BULK m.fl.
- **Adgang:** åben. Ingen nøgle undtagen til `CATALOGUE`, som vi ikke bruger. Kræver TLS 1.2+.
- **Rate limits:** ingen kaldgrænse er dokumenteret. Grænsen er **1.000.000 celler pr. udtræk** for ikke-streamende formater. Vi lægger selv en grænse på (se `vaerktoejsdesign.md`).
- **Licens:** fri brug, kommercielt og ikke-kommercielt, "blot kilde angives". Svarer ifølge DST til CC BY 4.0.
- **Kildeangivelse i svar:** `Kilde: Danmarks Statistik, Statistikbanken, tabel AUP01 (opdateret 2026-11-30). CC BY 4.0.`
- **Datakvalitet og faldgruber (fundet ved test):**
  - `OMRÅDE` accepterer **koder, ikke navne**. `"Aarhus"` giver `400 EXTRACT-NOTFOUND: Kan ikke finde værdien: Aarhus (OMRÅDE)`. Koden er `751`.
  - Områdekoder blander niveauer i én variabel: `000` hele landet, `084` region, `01` landsdel, `101` kommune.
  - Variabelnavne indeholder æ/ø/å (`OMRÅDE`, `KØN`), så alt skal være UTF-8. CSV-svar starter med BOM.
  - Tal i CSV bruger decimalkomma (`3,9`).
  - Tidsformater varierer pr. tabel: `2025`, `2025K3`, `2025M10`, `2025U45` m.fl.
  - `elimination: true` betyder, at variablen kan udelades (så aggregeres der). Ellers skal der vælges værdier.
  - "Foreløbige" tabeller (f.eks. AUP01) revideres, så facit i eval skal hentes og fastfryses med dato.
  - Brud i serier: kommunalreformen i 2007 giver nye kommunekoder. Ældre tabeller bruger andre områdekoder.
- **Verificeret:** `tableinfo`, `tables`, `subjects` og `data` er kaldt. Svaret på eksempelspørgsmålet findes i AUP01: Aarhus 4,5 % (jan. 2020) → 3,3 % (okt. 2025), hele landet 3,9 % → 2,7 %.
- **Dokumentation:** https://www.dst.dk/da/Statistik/hjaelp-til-statistikbanken/api

## 2. DMI Open Data

- **Base-URL:** `https://opendataapi.dmi.dk/` (den gamle `dmigw.govcloud.dk` svarer ikke længere)
- **API'er (OGC API Features, GeoJSON):**
  - `v2/metObs`: observationer fra stationer (10-minutters og timeværdier) og `collections/station` med stationsliste, position og parametre
  - `v2/climateData`: kvalitetskontrollerede klimadata pr. station, 10 km-grid, 20 km-grid, **kommune** og hele landet. Opløsning time, dag, måned, år
  - `v1/forecastedr`: prognoser (EDR). Ikke en del af kravene, men kan bruges senere
- **Adgang:** ingen nøgle. DMI fjernede autentificeringen 2. december 2025. Ældre guides, der beder om en nøgle, er forældede. Bekræftet ved kald uden nøgle (HTTP 200).
- **Rate limits:** ikke dokumenteret i de kilder, jeg kunne nå (`opendatadocs.dmi.dk` gav DNS-fejl under undersøgelsen). Vi holder os til højst 5 kald/s samlet og cacher.
- **Licens:** DMI's frie data udgives under CC BY 4.0 med kravet om at angive DMI som kilde. *Dette er ikke genbekræftet på DMI's egen side i denne session og tjekkes igen før udgivelse (fase 7).*
- **Kildeangivelse i svar:** `Kilde: DMI Open Data (climateData, kommuneværdier). CC BY 4.0.`
- **Datakvalitet og faldgruber:**
  - `climateData` har `municipalityValue`, så "nedbør i juli 2025 i Københavns Kommune" kan besvares uden at finde en station. `municipalityId` er **4-cifret med foranstillet nul** (`0101`), hvor DST bruger `101`.
  - Månedsværdier har `from`/`to` i lokal tid. Et `datetime`-filter på `2025-07-01/2025-07-31` returnerede **august**-rækken (fordi den starter `2025-08-01T00:00:00.001+02:00` og overlapper i UTC). Perioder skal derfor matches på `from`, ikke kun filtreres.
  - Klimadata har `qcStatus` (`manual`, ...). De seneste dage er ofte kun foreløbige.
  - Stationer har forskellige parametre. En nedbørsstation (`Pluvio`) har ingen temperatur.
- **Verificeret:** `metObs/collections/station/items` og `climateData/collections/municipalityValue/items` er kaldt uden nøgle.

## 3. Adresser og geografi

**DAWA er lukket.** Dataforsyningen skrev 12.06.2026, at "DAWA lukker i sin helhed den 1. oktober 2026". `api.dataforsyningen.dk/adresser` og `/kommuner` svarer nu `401 Unauthorized`.

Officielle afløsere:

| Mulighed | Hvad den kan | Adgang |
|---|---|---|
| Dataforsyningen **Adressevælger** og **GSearch** | Adresse- og vejnavnesøgning, stednavne, kommuner | Fra nov. 2026 kræver *alle* Dataforsyningens tjenester brugerlogin og token. Gratis |
| **Datafordeleren** (DAR, DAGI) | Det autoritative adresse- og geografiregister (GraphQL/REST) | Bruger og API-nøgle via Datafordelerens administrationsportal |

**Vigtig detalje om tokens (Dataforsyningen, nyhed 2026):** fra 30. november 2026 har API-nøgler fast levetid. En nøgle oprettet under en **personlig brugerkonto lever 14 dage**. En nøgle under en **organisation lever op til 2 år**. En personlig nøgle duer altså ikke til en hostet server (fase 6).

**Licens:** CC BY 4.0 for de fleste datasæt. Kildeangivelse ifølge vilkårene: dataejer, "CC BY" og link til licensen, f.eks. `Kilde: Dataforsyningen.dk, dataejer: Klimadatastyrelsen. CC BY 4.0.`

**Hvad vi kan uden geografi-nøgle:** kommune- og regionsnavne ↔ koder kan bygges fra Statistikbanken (variablen `OMRÅDE`) og en lille statisk tabel med de 98 kommuner og 5 regioner. Det dækker `find_area_code` uden nogen nøgle. Adresseopslag og "hvilken kommune ligger dette koordinat i" kræver derimod Dataforsyningen eller Datafordeleren.

**Fravalgt:**
- Private DAWA-erstatninger (danskadresseapi.dk, danadresse.dk, DAWA Kit m.fl.): kræver nøgle og er kommercielle. Vi foretrækker den officielle kilde.
- OpenStreetMap Nominatim: ODbL-licens og en brugspolitik på højst 1 kald/s, som ikke passer til en offentlig hostet server.

**→ Spørgsmål til dig:** se README, afsnittet "Åbne beslutninger".

## 4. CVR

- **Datafordeleren, CVR GraphQL:** den officielle vej fremover. Kræver bruger oprettet med **MitID Erhverv** og API-nøgle eller OAuth i Datafordelerens portal.
- **Erhvervsstyrelsens system-til-system-adgang (Elasticsearch):** kræver en aftale via cvrselvbetjening@erst.dk. Ifølge en sekundær kilde er den en legacy-løsning, der udfases ved udgangen af 2026. Ikke bekræftet officielt.
- **cvrapi.dk:** privat, gratis med kvote. Svarede `QUOTA_EXCEEDED` fra vores IP allerede ved første kald, så den er ikke realistisk til en offentlig server.
- **Licens:** CVR-data er frie grunddata, men CVR indeholder personoplysninger (ejere, ledelse, enkeltmandsvirksomheder med privatadresse). Hvis CVR kommer med, returnerer vi kun virksomhedsstamdata (navn, CVR-nr., adresse, branche, status, ansatte-interval) og ingen personnavne.
- **Vurdering:** realistisk, *hvis* du har eller kan få MitID Erhverv. Ellers udskydes CVR.

## Fælles regler for alle kilder

- Nøgler læses fra `.env` (se `.env.example`) og committes aldrig.
- Hvert værktøjssvar slutter med en kildelinje i det format, kilden kræver.
- Cache før kald. Rate limits pr. kilde. Se `vaerktoejsdesign.md`.
