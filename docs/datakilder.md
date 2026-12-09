# Datakilder

Status pr. 6. december 2026. Hver kilde er testet med et rigtigt kald fra udviklingsmaskinen, ikke kun læst om. Kolonnen "Verificeret" siger, hvordan.

## Overblik

| Kilde | Adgang | Pris | Licens | Status | Med i v1? |
|---|---|---|---|---|---|
| Danmarks Statistik, Statistikbanken API | Åben, ingen nøgle | Gratis | CC BY 4.0 | Virker (testet) | Ja |
| DMI Open Data (metObs, climateData, forecastedr) | Åben, ingen nøgle siden 2. dec. 2025 | Gratis | CC BY 4.0 (se note) | Virker (testet) | Ja |
| Adresser og geografi (DAWA) | **Lukket 1. okt. 2026** | | | Svarer 401 | Nej |
| Adresser (Dataforsyningen: **Bifrost**) | Brugerkonto og API-nøgle (personlig nøgle: højst 14 dage) | Gratis | CC BY 4.0, kreditér Klimadatastyrelsen | Bygget, men ikke testet mod API | **Nej (fravalgt 9. dec. 2026)** |
| Datafordeleren (DAR, DAGI) | Kræver bruger og API-nøgle | Gratis (ikke bekræftet) | CC BY 4.0 | Svarer 401 uden nøgle | Alternativ til ovenstående |
| CVR via Datafordeleren (GraphQL) | Kræver bruger med MitID Erhverv | Gratis (ikke bekræftet) | Se note | Ikke testet | **Nej (fravalgt 9. dec. 2026)** |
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
- **Dokumentation:** https://www.dmi.dk/friedata/dokumentation (den gamle `opendatadocs.dmi.dk` giver DNS-fejl). Parametre og enheder i `src/danmark_mcp/sources/dmi/params.py` er taget derfra.
- **Rate limits:** ikke dokumenteret. Vi holder os til højst 5 kald/s samlet og cacher.
- **Licens:** CC BY 4.0, bekræftet på DMI's "Terms of Use" (dmi.dk/friedata/dokumentation/terms-of-use, 6. dec. 2026): kreditér DMI, link til licensen, og angiv, hvis data er ændret. Vores kildelinje har derfor licenslinket og siger, når danmark-mcp har lagt værdier sammen.
- **Kildeangivelse i svar:** `Kilde: DMI Open Data, climateData (municipalityValue). CC BY 4.0 (https://creativecommons.org/licenses/by/4.0/).`
- **Datakvalitet og faldgruber:**
  - `climateData` har `municipalityValue`, så "nedbør i juli 2025 i Københavns Kommune" kan besvares uden at finde en station. `municipalityId` er **4-cifret med foranstillet nul** (`0101`), hvor DST bruger `101`.
  - Månedsværdier har `from`/`to` i lokal tid. **`datetime`-filteret matcher periodens start i UTC.** Juli starter `2025-07-01T00:00:00.001+02:00` = 30. juni kl. 22 UTC, så filteret `2025-07-01/2025-07-31` rammer august i stedet for juli. Vi spørger med et vindue, der er en dag bredere i begge ender, og vælger perioderne på deres lokale startdato.
  - Stationslisten har flere versioner pr. station (`validFrom`/`validTo`); den gældende har `validTo = null`. Den indeholder også Grønland og Færøerne.
  - `precip_past1h` kan være `-0,1`, som betyder spor af nedbør (under 0,1 mm).
  - Christiansø har ingen kommuneværdi.
  - Klimadata har `qcStatus` (`manual`, ...). De seneste dage er ofte kun foreløbige.
  - Stationer har forskellige parametre. En nedbørsstation (`Pluvio`) har ingen temperatur.
- **Verificeret:** `metObs/collections/station/items` og `climateData/collections/municipalityValue/items` er kaldt uden nøgle.

## 3. Adresser og geografi

> **Fravalgt 9. dec. 2026.** Adresseopslaget er fjernet fra serveren. Afsnittet står som dokumentation af undersøgelsen.

**DAWA er lukket.** Dataforsyningen skrev 12.06.2026, at "DAWA lukker i sin helhed den 1. oktober 2026". `api.dataforsyningen.dk/adresser` og `/kommuner` svarer nu `401 Unauthorized`.

**Afløseren er Bifrost** (https://bifrost.dataforsyningen.dk, dokumentation på docs.dataforsyningen.dk/bifrost, opdateret 1. dec. 2026):

- Fire POST-endpoints: `/resolve` (adresse i fritekst), `/search` (navn eller kode i ét register: kommune, postnummer, stednavn m.m.), `/project` (f.eks. adresserne på en vej) og `/compose`.
- Bygger på DAR, DAGI, Matriklen, EBR og Danske Stednavne fra Datafordeleren. Opdateres dagligt.
- Et match har kommune (`kommunekode` 4 cifre), region, postnummer, punkt og en sikkerhed (A, B eller C).
- **Koordinater kun i EPSG:25832** (UTM 32N, meter). Vi regner selv om til lat/lon (`shared/geo.py`), testet mod Dataforsyningens eget eksempel.
- **Intet omvendt opslag** (koordinat → kommune). Værktøjet `locate_point` udgår derfor i v1.
- OpenAPI-specifikationen ligger på `/openapi.json` (kræver ingen nøgle).

**Adgang:** fra 30. november 2026 kræver alle Dataforsyningens tjenester login. Brugerkonto oprettes på dataforsyningen.dk (navn, e-mail, telefon, adgangskode). API-nøglen sendes som `Authorization: Bearer <nøgle>`.

- Nøgle på en **personlig konto: højst 14 dage**, men kan fornyes ("Forny udløbsdato").
- Nøgle under en **organisation: op til 2 år**. Klimadatastyrelsen godkender kun organisationer, der er en rigtig organisation.
- For den hostede server (fase 6) betyder det, at nøglen skal fornyes hver 14. dag, eller at der skal bruges en organisationsnøgle.

**Licens og kildeangivelse:** frie data under CC BY 4.0. Dataforsyningen beder om at kreditere Klimadatastyrelsen, f.eks. "Adressedata: Klimadatastyrelsen, CC BY 4.0". Vores kildelinje: `Kilde: Dataforsyningen (Bifrost), adressedata: Klimadatastyrelsen. CC BY 4.0 (https://creativecommons.org/licenses/by/4.0/).`

**Uden nøgle:** `lookup_address` registreres ikke. `find_area_code` (navne og koder) og DMI's kommuneværdier virker stadig. `find_weather_stations` tager kommuner og koordinater, men ikke adresser.

**Fravalgt:**
- Private DAWA-erstatninger (danskadresseapi.dk, danadresse.dk, DAWA Kit m.fl.): kræver nøgle og er kommercielle. Vi foretrækker den officielle kilde.
- OpenStreetMap Nominatim: ODbL-licens og en brugspolitik på højst 1 kald/s, som ikke passer til en offentlig hostet server.

## 4. CVR

> **Fravalgt 9. dec. 2026.** Alle veje kræver registrering eller aftale.

- **Datafordeleren, CVR GraphQL:** den officielle vej fremover. Kræver bruger oprettet med **MitID Erhverv** og API-nøgle eller OAuth i Datafordelerens portal.
- **Erhvervsstyrelsens system-til-system-adgang (Elasticsearch):** kræver en aftale via cvrselvbetjening@erst.dk. Ifølge en sekundær kilde er den en legacy-løsning, der udfases ved udgangen af 2026. Ikke bekræftet officielt.
- **cvrapi.dk:** privat, gratis med kvote. Svarede `QUOTA_EXCEEDED` fra vores IP allerede ved første kald, så den er ikke realistisk til en offentlig server.
- **Licens:** CVR-data er frie grunddata, men CVR indeholder personoplysninger (ejere, ledelse, enkeltmandsvirksomheder med privatadresse). Hvis CVR kommer med, returnerer vi kun virksomhedsstamdata (navn, CVR-nr., adresse, branche, status, ansatte-interval) og ingen personnavne.
- **Vurdering:** realistisk, *hvis* du har eller kan få MitID Erhverv. Ellers udskydes CVR.

## Fælles regler for alle kilder

- Nøgler læses fra `.env` (se `.env.example`) og committes aldrig.
- Hvert værktøjssvar slutter med en kildelinje i det format, kilden kræver.
- Cache før kald. Rate limits pr. kilde. Se `vaerktoejsdesign.md`.
