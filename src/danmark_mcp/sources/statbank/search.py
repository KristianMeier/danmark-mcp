"""Lokal søgning i Statistikbankens tabeller.

Indekset bygges én gang ud fra emnetræet (`subjects` med `includeTables`), som giver alle aktive
tabeller med titel, enhed, periode, variabelnavne og emnesti. Søgningen er en simpel vægtet
term-match med IDF, let stemming og synonymer. Det er nok til danske titler med mange
sammensatte ord ("Fuldtidsledige", "Befolkningsfremskrivning"), fordi termer også matcher inde i
ord.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from danmark_mcp.shared.areas import Area, AreaRegistry

SUFFIXES = ("erne", "ene", "hed", "er", "en", "et", "e", "s")
STOPWORDS = {
    "i", "og", "af", "på", "for", "til", "med", "fra", "den", "det", "de", "en", "et", "om", "efter",
    "hvor", "hvad", "hvordan", "mange", "er", "har", "der", "som", "siden", "alle", "ved", "pr",
    "antal", "tal", "data", "statistik", "tabel", "udvikling", "kommune", "kommuner", "region",
    "regioner", "the", "of", "in",
}

# Nøgler og værdier stemmes ved indlæsning.
SYNONYMS: dict[str, list[str]] = {
    "ledighed": ["ledige", "arbejdsløse", "arbejdsløshed"],
    "arbejdsløshed": ["ledige", "ledighed", "arbejdsløse"],
    "arbejdsløse": ["ledige"],
    "befolkning": ["folketal", "indbyggere"],
    "indbyggere": ["befolkningen", "folketal"],
    "folketal": ["befolkningen"],
    "indkomst": ["indkomster", "løn"],
    "løn": ["indkomst", "lønninger"],
    "huspriser": ["ejendomssalg", "ejendomspriser", "boligpriser"],
    "boligpriser": ["ejendomssalg", "ejendomspriser"],
    "kriminalitet": ["anmeldte", "forbrydelser", "straffelov", "lovovertrædelser"],
    "fødsler": ["levendefødte", "fødte", "fertilitet"],
    "dødsfald": ["døde", "dødelighed"],
    "indvandrere": ["indvandrere", "efterkommere", "herkomst"],
    "inflation": ["forbrugerprisindeks", "prisindeks"],
    "bnp": ["bruttonationalprodukt", "nationalregnskab"],
    "biler": ["personbiler", "motorkøretøjer", "bestand"],
    "turisme": ["overnatninger", "turister"],
    "konkurser": ["erklærede", "konkurser"],
    "uddannelse": ["uddannelse", "elever", "studerende", "fuldført"],
    "beskæftigelse": ["beskæftigede", "lønmodtagere"],
    "elbiler": ["personbiler", "drivmiddel"],
}

# Ord, der ligner søgeordet, men betyder noget andet: "ledighed" er ikke "ledige stillinger".
FALSE_FRIENDS: dict[str, set[str]] = {"ledig": {"stilling"}}

# Ord, der betyder "jeg vil have data pr. område", uden at nævne et bestemt område.
AREA_WORDS = {"kommune", "kommuner", "kommunerne", "kommunalt", "region", "regioner", "regionerne", "landsdel", "landsdele", "geografisk", "område", "områder"}

# Kernetabeller, som de fleste spørgsmål ender i. Får et lille løft ved lige score. Listen er
# håndplukket og tjekket mod API'et 6. dec. 2026; id'er, der ikke findes, ignoreres.
CORE_TABLES = {
    "FOLK1A", "FOLK1AM", "BY2", "BEV107", "BEV22", "FODIE", "DOD", "AUP01", "AUF01", "RAS200",
    "INDKP101", "INDKF101", "EJ56", "EJEN77", "PRIS01", "NAN1", "NKN1", "STRAF11", "BIL10", "BIL51",
    "BIL707", "KONK3", "TURIST", "VAN1KVT", "HFUDD11",
}
CORE_BOOST = 1.5

FIELD_WEIGHTS = {"id": 4.0, "title": 3.0, "subject": 1.5, "variables": 1.0}


def stem(token: str) -> str:
    for suffix in SUFFIXES:
        if token.endswith(suffix) and len(token) - len(suffix) >= 4:
            return token[: -len(suffix)]
    return token


def tokenize(text: str) -> list[str]:
    return [stem(t) for t in re.findall(r"[a-zæøå0-9]+", text.lower()) if t not in STOPWORDS]


_STEMMED_SYNONYMS = {stem(k): [stem(v) for v in vs] for k, vs in SYNONYMS.items()}


@dataclass
class TableEntry:
    id: str
    text: str
    unit: str
    updated: str
    first_period: str
    latest_period: str
    variables: list[str]
    subject_path: list[str]
    subject_ids: list[str]
    fields: dict[str, set[str]] = field(default_factory=dict, repr=False)

    @property
    def has_area(self) -> bool:
        return any(w in v.lower() for v in self.variables for w in ("område", "kommune", "region"))

    @property
    def latest_year(self) -> int:
        m = re.match(r"(\d{4})", self.latest_period or "")
        return int(m.group(1)) if m else 0


@dataclass
class SearchResult:
    entries: list[tuple[TableEntry, float]]
    areas: list[Area]
    terms: list[str]


class TableIndex:
    def __init__(self, entries: list[TableEntry], top_subjects: list[tuple[str, str]]) -> None:
        self.entries = entries
        self.by_id = {e.id: e for e in entries}
        self.top_subjects = top_subjects
        for e in entries:
            e.fields = {
                "id": {e.id.lower()},
                "title": set(tokenize(e.text)),
                "subject": set(tokenize(" ".join(e.subject_path))),
                "variables": set(tokenize(" ".join(e.variables))),
            }
        self._all_tokens = [set().union(*e.fields.values()) for e in entries]

    @classmethod
    def from_subject_tree(cls, tree: list[dict[str, Any]]) -> TableIndex:
        entries: dict[str, TableEntry] = {}

        def walk(node: dict[str, Any], path: list[str], ids: list[str]) -> None:
            path = [*path, node["description"]]
            ids = [*ids, str(node["id"])]
            for t in node.get("tables", []):
                if not t.get("active", True) or t["id"] in entries:
                    continue
                entries[t["id"]] = TableEntry(
                    id=t["id"],
                    text=t.get("text", ""),
                    unit=t.get("unit", ""),
                    updated=t.get("updated", ""),
                    first_period=t.get("firstPeriod", ""),
                    latest_period=t.get("latestPeriod", ""),
                    variables=list(t.get("variables", [])),
                    subject_path=path,
                    subject_ids=ids,
                )
            for child in node.get("subjects", []):
                walk(child, path, ids)

        for top in tree:
            walk(top, [], [])
        return cls(list(entries.values()), [(str(t["id"]), t["description"]) for t in tree])

    def __len__(self) -> int:
        return len(self.entries)

    @staticmethod
    def _extract_areas(query: str, areas: AreaRegistry | None) -> tuple[list[Area], list[str]]:
        """Find eksakte områdenavne (også på to ord, f.eks. 'Region Midtjylland') i forespørgslen."""
        words = re.findall(r"[\wæøåÆØÅ\-]+", query)
        if not areas:
            return [], words
        found: list[Area] = []
        rest: list[str] = []
        i = 0
        while i < len(words):
            w = words[i]
            if i + 1 < len(words):
                pair = areas.exact(f"{w} {words[i + 1]}")
                if pair and w.lower() not in STOPWORDS - {"region", "kommune"}:
                    found.append(pair[0])
                    i += 2
                    continue
            hit = (
                areas.exact(w)
                if len(w) >= 3 and not w.isdigit() and w.lower() not in STOPWORDS and stem(w.lower()) not in _STEMMED_SYNONYMS
                else []
            )
            if hit:
                found.append(hit[0])
            else:
                rest.append(w)
            i += 1
        return found, rest

    def _match_strength(self, term: str, tokens: set[str]) -> float:
        if term in tokens:
            return 1.0
        if len(term) >= 4 and any(term in tok for tok in tokens):
            return 0.7
        return 0.0

    def search(
        self, query: str, subject: str | None = None, limit: int = 8, areas: AreaRegistry | None = None
    ) -> SearchResult:
        raw_q = query.strip()
        # Tabel-id direkte, f.eks. "AUP01"
        if raw_q.upper() in self.by_id:
            return SearchResult([(self.by_id[raw_q.upper()], 1000.0)], [], [raw_q.upper()])

        # Områdenavne i forespørgslen ("ledighed aarhus") fjernes fra søgetermerne og giver i stedet
        # et løft til tabeller med en områdevariabel.
        found_areas, rest = self._extract_areas(raw_q, areas)
        wants_area = bool(found_areas) or any(w.lower() in AREA_WORDS for w in rest)
        terms = [t for t in tokenize(" ".join(rest)) if not t.isdigit()]

        candidates = self.entries
        if subject:
            s = subject.strip().lower()
            candidates = [
                e for e in candidates if s in e.subject_ids or any(s in p.lower() for p in e.subject_path)
            ]
        if not terms and not found_areas:
            return SearchResult([], found_areas, [])

        # IDF pr. term beregnes over termen og dens synonymer samlet, så et sjældent synonym ikke
        # vejer tungere end det ord, brugeren faktisk skrev.
        n = len(self.entries)
        idf: dict[str, float] = {}
        expansions: dict[str, list[tuple[str, float]]] = {}
        for t in terms:
            exp = [(t, 1.0)] + [(syn, 0.8) for syn in _STEMMED_SYNONYMS.get(t, []) if syn != t]
            expansions[t] = exp
            df = sum(1 for toks in self._all_tokens if any(self._match_strength(w, toks) > 0 for w, _ in exp))
            idf[t] = math.log(1 + n / (1 + df))
        all_words = {w for exp in expansions.values() for w, _ in exp}
        penalized = {
            bad for w in all_words for bad in FALSE_FRIENDS.get(w, set()) if not any(bad in q for q in terms)
        }

        this_year = date.today().year
        scored: list[tuple[TableEntry, float]] = []
        for e in candidates:
            total = 0.0
            matched = 0
            title_hits: set[str] = set()
            for t in terms:
                best = 0.0
                for word, w_syn in expansions[t]:
                    for fname, weight in FIELD_WEIGHTS.items():
                        m = self._match_strength(word, e.fields[fname])
                        if m:
                            best = max(best, idf[t] * weight * m * w_syn)
                            if fname == "title":
                                title_hits.update(tok for tok in e.fields["title"] if word in tok)
                if best:
                    matched += 1
                    total += best
            if terms and (not matched or (len(terms) >= 2 and matched / len(terms) < 0.5)):
                continue
            score = total * (matched / len(terms)) ** 2 if terms else 1.0
            # Korte, præcise titler foran lange: "Befolkningen den 1. i kvartalet" før
            # "Brug af internet til private formål - procent af befolkningen".
            if title_hits and e.fields["title"]:
                score *= 1 + 0.6 * len(title_hits) / len(e.fields["title"])
            if penalized and any(bad in tok for bad in penalized for tok in e.fields["title"]):
                score *= 0.3
            if wants_area:
                score *= 1.4 if e.has_area else 0.6
            if e.id in CORE_TABLES:
                score *= CORE_BOOST
            if e.latest_year >= this_year - 1:
                score *= 1.1
            elif e.latest_year and e.latest_year < this_year - 5:
                score *= 0.7
            scored.append((e, score))

        scored.sort(key=lambda x: (-x[1], -x[0].latest_year, x[0].id))
        return SearchResult(scored[:limit], found_areas, terms)
