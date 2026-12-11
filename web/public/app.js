// Hjemmesiden taler med serveren to steder:
//   /mcp          samme dør, som Claude bruger. Her laves opslagene.
//   /api/opslag   historikken fra databasen.

const $ = (selector) => document.querySelector(selector);
const tal = (v) => Number(v).toLocaleString("da-DK", { maximumFractionDigits: 1 });
const sidsteAar = String(new Date().getFullYear() - 1);
const KOMMUNENAVN = { København: "Københavns", Bornholm: "Bornholms" };
const kommuneTekst = (k) => `${KOMMUNENAVN[k] ?? k} Kommune`;

// --- Spørgsmålene. "opslag" er det valg, Claude ellers selv ville træffe. ---------------------------

const statbank = (tabel, kommune, tid) => ({ tool: "get_data", args: { table_id: tabel, filters: { OMRÅDE: kommune, Tid: tid } } });
const vaerdi = (svar) => svar.match(/Værdi: \*\*([\d.,-]+)\*\*/)?.[1].replace(",", ".");

const EMNER = [
  {
    tekst: "Hvor mange mennesker bor der i",
    kilde: ["Danmarks", "Statistik"],
    opslag: (k) => statbank("FOLK1A", k, "latest"),
    saetning: (svar, k) => vaerdi(svar) && `Der bor ${tal(vaerdi(svar))} mennesker i ${kommuneTekst(k)} (${periode(svar)}).`,
  },
  {
    tekst: "Hvor stor er ledigheden i",
    kilde: ["Danmarks", "Statistik"],
    opslag: (k) => statbank("AUP01", k, "latest"),
    saetning: (svar, k) => vaerdi(svar) && `${tal(vaerdi(svar))} % af arbejdsstyrken i ${kommuneTekst(k)} var fuldtidsledige i ${periode(svar)}. Tallet er foreløbigt.`,
  },
  {
    tekst: `Hvor meget nedbør faldt der i ${sidsteAar} i`,
    kilde: ["", "DMI"],
    opslag: (k) => ({ tool: "get_climate_data", args: { area: k, parameter: "nedbør", start: sidsteAar, end: sidsteAar, resolution: "year" } }),
    saetning: (svar, k) => {
      const mm = svar.match(/\| \d{4} \| ([\d.,]+) \|/)?.[1];
      return mm && `Der faldt ${mm} mm nedbør i ${kommuneTekst(k)} i ${sidsteAar}.`;
    },
  },
  {
    tekst: "Hvor stor bliver ledigheden i januar 2030 i",
    kilde: ["Danmarks", "Statistik"],
    opslag: (k) => statbank("AUP01", k, "2030M01"),
    saetning: () => null,
  },
];

function periode(svar) {
  const [, aar, type, nr] = svar.match(/periode: (\d{4})([KM])(\d+)/) ?? [];
  if (!aar) return "seneste tal";
  const maaned = type === "K" ? (nr - 1) * 3 : nr - 1;
  const navn = new Date(aar, maaned, 1).toLocaleDateString("da-DK", { month: "long", year: "numeric" });
  return type === "K" ? `1. ${navn}` : navn;
}

// --- Små hjælpere til at bygge indhold. Tekst sættes altid som tekst, aldrig som HTML. ---------------

function el(tag, indhold = "", klasse = "") {
  const e = document.createElement(tag);
  if (klasse) e.className = klasse;
  e.append(...[indhold].flat());
  return e;
}
const fold = (titel, tekst) => el("details", [el("summary", titel), el("pre", tekst)]);
const trin = (navn, ...indhold) => $(`[data-trin="${navn}"] .live`).replaceChildren(...indhold);

const FELTNAVNE = { table_id: "Tabel", filters: "Filtre", area: "Område", parameter: "Måling", start: "Fra", end: "Til", resolution: "Opdeling", name: "Navn", query: "Søgning", station_id: "Station" };
const feltVaerdi = (v) => (v && typeof v === "object" && !Array.isArray(v) ? Object.entries(v).map(([k, x]) => `${k} = ${x}`).join(", ") : String(v));

// Databasen gemmer ikke rækkefølgen af felterne, så de sættes i samme rækkefølge som i FELTNAVNE
function parametreTekst(p) {
  const navne = Object.keys(FELTNAVNE);
  const felter = Object.keys(p).sort((a, b) => navne.indexOf(a) - navne.indexOf(b)).map((k) => feltVaerdi(p[k])).filter(Boolean);
  return [...new Set(felter)].join(", ") || "ingen felter";
}

function talFra(r) {
  if (r.status === "fejl") return "Intet svar";
  if (r.kildekald.length) return r.kildekald.every((k) => k.fra_cache) ? "Cachen" : "Kilden";
  return r.vaerktoej === "find_area_code" ? "Serveren selv" : "Ikke noteret"; // rækker fra før db/002
}

const KALD = { tableinfo: "Beskrivelsen af tabellen", data: "Tallene fra", subjects: "Listen over tabeller", climateData: "Klimadata", metObs: "Vejrmålinger" };
function kaldTekst(kald) {
  const [type, tabel = ""] = kald.hvad.split(" ");
  const navn = `${KALD[type] ?? type} ${tabel}`.trim();
  return kald.fra_cache ? `${navn}: lå allerede i cachen` : `${navn}: hentet på ${tal(kald.ms)} ms`;
}

// --- Serveren ---------------------------------------------------------------------------------------

async function kaldVaerktoej(besked) {
  const r = await fetch("/mcp", {
    method: "POST",
    headers: { "Content-Type": "application/json", Accept: "application/json, text/event-stream" },
    body: JSON.stringify(besked),
  });
  if (r.status === 429) throw new Error("Du har sendt mange spørgsmål på kort tid. Vent et halvt minut, og prøv igen.");
  if (!r.ok) throw new Error("Serveren svarer ikke. Start den med: docker compose up -d");
  const { result, error } = await r.json();
  if (error) throw new Error(`Serveren afviste beskeden: ${error.message}`);
  return { ok: !result.isError, tekst: result.content.map((c) => c.text ?? "").join("\n") };
}

async function hentHistorik(antal) {
  const r = await fetch(`/api/opslag?antal=${antal}`);
  if (!r.ok) throw new Error(r.status === 503 ? (await r.json()).fejl : "Serveren svarer ikke.");
  return r.json();
}

// --- Toget på kortet --------------------------------------------------------------------------------

const roligt = matchMedia("(prefers-reduced-motion: reduce)");
const stop = (navn) => $(`[data-stop="${navn}"]`);
const X = { dig: 70, claude: 250, server: 430, kilde: 610 };

/** Kør toget langs en sti. fra/til er andele af stiens længde (0 = start, 1 = slut). */
function koer(sti, fra = 0, til = 1, ms = 700) {
  const path = $(sti), tog = $("#tog"), laengde = path.getTotalLength();
  const saet = (t) => {
    const p = path.getPointAtLength((fra + (til - fra) * t) * laengde);
    tog.setAttribute("cx", p.x);
    tog.setAttribute("cy", p.y);
  };
  if (roligt.matches || document.hidden) return saet(1);
  return new Promise((faerdig) => {
    const start = performance.now();
    const slut = setTimeout(() => { saet(1); faerdig(); }, ms + 400); // hvis fanen skjules undervejs
    const tik = (nu) => {
      const t = Math.min(1, Math.max(0, (nu - start) / ms));
      saet(t < 0.5 ? 2 * t * t : 1 - 2 * (1 - t) ** 2);
      if (t < 1) requestAnimationFrame(tik);
      else { clearTimeout(slut); faerdig(); }
    };
    requestAnimationFrame(tik);
  });
}
const paaUd = (x) => (x - X.dig) / (X.kilde - X.dig);
const paaHjem = (x) => (X.kilde - x) / (X.kilde - X.dig);

// --- Hele turen -------------------------------------------------------------------------------------

async function sendSpoergsmaal(emne, kommune) {
  document.querySelectorAll(".stop").forEach((s) => s.classList.remove("naaet", "sprunget", "fejl"));
  document.querySelectorAll(".trin .live").forEach((l) => l.replaceChildren());
  visBesked("");

  // 1. Dig
  await koer("#ud", 0, 0, 0);
  stop("dig").classList.add("naaet");
  trin("dig", el("p", `${emne.tekst} ${kommuneTekst(kommune)}?`, "stort"));

  // 2. Claude vælger værktøj. Beskeden sendes allerede nu, mens toget kører.
  const { tool, args } = emne.opslag(kommune);
  const besked = { jsonrpc: "2.0", id: 1, method: "tools/call", params: { name: tool, arguments: args } };
  const svarPaaVej = kaldVaerktoej(besked);
  svarPaaVej.catch(() => {}); // fejlen vises nedenfor, når toget når serveren
  await koer("#ud", 0, paaUd(X.claude));
  stop("claude").classList.add("naaet");
  const felter = el("dl", Object.entries(args).flatMap(([k, v]) => [el("dt", FELTNAVNE[k] ?? k), el("dd", feltVaerdi(v))]), "felter");
  trin("claude", el("p", ["Værktøj: ", el("code", tool)]), felter, fold("Se beskeden, der blev sendt", JSON.stringify(besked, null, 2)));

  // 3. Serveren
  await koer("#ud", paaUd(X.claude), paaUd(X.server));
  let svar;
  try {
    svar = await svarPaaVej;
  } catch (e) {
    stop("server").classList.add("fejl");
    throw e;
  }
  const raekke = await findRaekke(tool, args);
  const noter = [...svar.tekst.matchAll(/^- (.+)$/gm)].map((m) => m[1]);
  stop("server").classList.add(svar.ok ? "naaet" : "fejl");
  if (svar.ok) trin("server", noter.length ? el("ul", noter.map((n) => el("li", n))) : el("p", `Serveren fandt ${kommuneTekst(kommune)} i sin liste over områder.`));
  else trin("server", el("p", "Serveren stoppede opslaget, fordi tallet ikke findes.", "fejl"));

  // 4. Kilden, eller genvejen, hvis alt lå i cachen
  const kald = raekke?.kildekald ?? [];
  const hentet = kald.some((k) => !k.fra_cache);
  if (hentet) {
    await koer("#ud", paaUd(X.server), 1);
    stop("kilde").classList.add("naaet");
    await koer("#vend", 0, 1, 350);
    await koer("#hjem", 0, paaHjem(X.server));
  } else {
    if (raekke) stop("kilde").classList.add("sprunget");
    await koer("#genvej", 0, 1, 600);
  }
  if (!raekke) trin("kilde", el("p", "Det kan siden ikke vise, fordi opslaget ikke blev gemt i databasen."));
  else trin("kilde",
    el("p", hentet ? `Serveren spurgte ${kald.find((k) => !k.fra_cache).kilde}.`
      : svar.ok ? "Serveren tog genvejen og brugte sin egen kopi."
      : "Serveren kunne se i sin egen kopi, hvilke måneder tabellen dækker, og behøvede ikke spørge kilden."),
    el("ul", kald.map((k) => el("li", kaldTekst(k)))));

  // 5. Databasen
  if (raekke) {
    await koer("#sidespor", 0, 1, 400);
    stop("db").classList.add("naaet");
    trin("db", el("p", `Gemt som række nummer ${raekke.id}.`));
    await koer("#sidespor", 1, 0, 400);
  } else trin("db", el("p", "Opslaget blev ikke gemt. Databasen svarer ikke.", "fejl"));

  // 6. Hjem
  await koer("#hjem", paaHjem(X.server), 1, 1000);
  const fejltekst = svar.tekst.replace(/^Error executing tool \w+: /, "");
  const saetning = svar.ok ? emne.saetning(svar.tekst, kommune) : "Det tal findes ikke, så Claude kan sige det ærligt i stedet for at gætte.";
  trin("svar",
    el("p", saetning ?? "Serveren sendte et svar. Læs det herunder.", "stort"),
    fold("Se teksten, Claude får", svar.ok ? svar.tekst : fejltekst));

  const tid = raekke ? `Toget kører i slowmotion. I virkeligheden brugte serveren ${tal(raekke.varighed_ms)} ms.` : "";
  const tip = !raekke || !svar.ok ? "" : hentet ? "Send det samme spørgsmål igen, så tager det genvejen." : "Vælg en anden kommune for at se serveren spørge kilden.";
  visBesked(`${saetning ?? ""} ${tid} ${tip}`.trim());
  await opdaterHistorik(raekke?.id);
}

/** Find rækken for opslaget, vi lige har lavet: den nyeste med samme værktøj og parametre. */
async function findRaekke(tool, args) {
  const ens = (a, b) => JSON.stringify(sorteret(a)) === JSON.stringify(sorteret(b));
  const raekker = await hentHistorik(5).catch(() => []);
  return raekker.find((r) => r.vaerktoej === tool && ens(r.parametre, args) && Date.now() - new Date(r.tidspunkt) < 60_000);
}
const sorteret = (v) => (v && typeof v === "object" ? Object.fromEntries(Object.entries(v).sort().map(([k, x]) => [k, sorteret(x)])) : v);

function visBesked(tekst, fejl = false) {
  $("#besked").textContent = tekst;
  $("#besked").classList.toggle("fejl", fejl);
}

// --- Historik og status -----------------------------------------------------------------------------

let senesteId = null;

function saetStatus(navn, ok) {
  const s = $(`#status-${navn}`);
  s.dataset.ok = ok;
  s.textContent = ok ? "kører" : "svarer ikke";
}

async function opdaterHistorik(fremhaev) {
  let raekker;
  try {
    raekker = await hentHistorik(15);
    saetStatus("db", true);
    $("#historik-besked").textContent = raekker.length ? "" : "Her er tomt endnu. Send et spørgsmål øverst på siden.";
  } catch (e) {
    saetStatus("db", false);
    $("#historik-besked").textContent = `${e.message} Tjek med: docker compose ps`;
    return;
  }
  const nyeste = raekker[0]?.id ?? null;
  if (nyeste === senesteId && !fremhaev) return;
  const foer = senesteId;
  senesteId = nyeste;
  $("#raekker").replaceChildren(...raekker.map((r) => {
    const tr = el("tr", [
      el("td", String(r.id)),
      el("td", new Date(r.tidspunkt).toLocaleString("da-DK", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit", second: "2-digit" })),
      el("td", r.kanal === "stdio" ? "Claude-appen" : "Web"),
      el("td", el("code", r.vaerktoej)),
      el("td", parametreTekst(r.parametre)),
      el("td", talFra(r)),
      el("td", `${tal(r.varighed_ms)} ms`, "tal"),
    ]);
    if (r.id === fremhaev || (foer !== null && r.id > foer)) tr.className = "ny";
    return tr;
  }));
}

async function tjekServer() {
  saetStatus("server", await fetch("/health").then((r) => r.ok, () => false));
}

// --- Start ------------------------------------------------------------------------------------------

$("#emne").append(...EMNER.map((e, i) => new Option(e.tekst, i)));
$("#emne").addEventListener("change", (e) => {
  const [a, b] = EMNER[e.target.value].kilde;
  $("#kilde-1").textContent = a;
  $("#kilde-2").textContent = b;
});

const kommuner = await fetch("/api/kommuner").then((r) => (r.ok ? r.json() : Promise.reject()), () => Promise.reject()).catch(() => {
  visBesked("Serveren svarer ikke. Start den med: docker compose up -d, og genindlæs siden.", true);
  return ["Aarhus"];
});
$("#kommune").append(...kommuner.map((k) => new Option(KOMMUNENAVN[k] ?? k, k, k === "Aarhus", k === "Aarhus")));

$("#form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const knap = $("#send");
  knap.disabled = true;
  try {
    await sendSpoergsmaal(EMNER[$("#emne").value], $("#kommune").value);
  } catch (fejl) {
    visBesked(fejl.message, true);
  } finally {
    knap.disabled = false;
  }
});

tjekServer();
opdaterHistorik();
setInterval(() => { if (!document.hidden && !$("#send").disabled) { tjekServer(); opdaterHistorik(); } }, 5000);
