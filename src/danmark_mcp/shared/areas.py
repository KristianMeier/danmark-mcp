"""Kommuner, regioner og landsdele: navne og koder på tværs af kilder.

- DST (Statistikbanken) bruger 3 cifre for kommuner (`751`) og regioner (`082`), 2 for landsdele (`09`)
- DAGI og DMI bruger 4 cifre for kommuner (`0751`) og regioner (`1082`)

Kommuner har også et repræsentativt punkt (lat/lon) fra DMI's kommuneværdier.

Listen ligger som snapshot i `data/omraader.json` (bygget med `scripts/build_area_codes.py`), så
opslag virker uden netværk.
"""

from __future__ import annotations

import difflib
import json
import re
from dataclasses import dataclass
from functools import lru_cache
from importlib import resources

TYPE_ORDER = {"kommune": 0, "region": 1, "landsdel": 2, "land": 3, "andet": 4}
TYPE_WORDS = {"kommune": "kommune", "region": "region", "landsdel": "landsdel"}

ALIASES = {
    "kbh": "københavn",
    "cph": "københavn",
    "copenhagen": "københavn",
    "danmark": "hele landet",
    "hele danmark": "hele landet",
    "landet": "hele landet",
    "dk": "hele landet",
    "denmark": "hele landet",
    "odense kommune": "odense",
    "aalborg kommune": "aalborg",
}


@dataclass(frozen=True)
class Area:
    dst: str
    name: str
    type: str
    dagi: str | None = None
    region: str | None = None
    lat: float | None = None  # repræsentativt punkt (fra DMI's kommuneværdier), til nærmeste station
    lon: float | None = None

    @property
    def label(self) -> str:
        return self.name if self.type in {"region", "land"} else f"{self.name} ({self.type})"


def normalize(text: str) -> str:
    """Til sammenligning: små bogstaver, 'aa' -> 'å', uden ekstra mellemrum og tegn."""
    s = text.lower().strip()
    s = s.replace("aa", "å")
    s = re.sub(r"[^\wæøå\- ]", " ", s)
    return " ".join(s.split())


def _strip_type_words(s: str) -> tuple[str, str | None]:
    """'københavns kommune' -> ('københavns', 'kommune')."""
    wanted = None
    for word in ("kommune", "region", "landsdel"):
        if re.search(rf"\b{word}\b", s):
            wanted = word
            s = re.sub(rf"\b{word}\b", " ", s)
    return " ".join(s.split()), wanted


class AreaRegistry:
    def __init__(self, areas: list[Area]) -> None:
        self.areas = areas
        self._by_norm: dict[str, list[Area]] = {}
        for a in areas:
            base = normalize(a.name)
            keys = {base}
            if a.type == "region":
                keys.add(base.removeprefix("region "))
            for k in keys:
                self._by_norm.setdefault(k, []).append(a)
        self._by_dst = {(a.type, a.dst): a for a in areas}

    @classmethod
    def load(cls) -> AreaRegistry:
        raw = resources.files("danmark_mcp.data").joinpath("omraader.json").read_text(encoding="utf-8")
        return cls([Area(**e) for e in json.loads(raw)])

    def by_dst_code(self, code: str) -> list[Area]:
        return [a for a in self.areas if a.dst == code]

    def by_dagi_code(self, code: str) -> Area | None:
        code = code.strip()
        for a in self.areas:
            if a.dagi and (a.dagi == code or a.dagi == code.zfill(4)):
                return a
        return None

    def find(self, query: str, limit: int = 5) -> list[Area]:
        """Find områder ud fra navn eller kode. Eksakte navnematch først, derefter fuzzy."""
        q = normalize(query)
        if not q:
            return []
        q = ALIASES.get(q, q)
        if q.isdigit():
            hits = self.by_dst_code(q)
            dagi = self.by_dagi_code(q)
            if dagi and dagi not in hits:
                hits.append(dagi)
            return self._sorted(hits)[:limit]

        core, wanted_type = _strip_type_words(q)
        core = ALIASES.get(core, core)
        candidates = [core]
        if core.endswith("s"):  # genitiv: "københavns" -> "københavn"
            candidates.append(core[:-1])

        hits: list[Area] = []
        for c in candidates:
            hits.extend(self._by_norm.get(c, []))
        if not hits:
            # Præfiks og delstreng: "midtjylland", "frederiks"
            for key, areas in self._by_norm.items():
                if any(key.startswith(c) or (len(c) >= 4 and c in key) for c in candidates):
                    hits.extend(areas)
        if not hits:
            close = difflib.get_close_matches(core, list(self._by_norm), n=limit, cutoff=0.75)
            for key in close:
                hits.extend(self._by_norm[key])

        hits = list(dict.fromkeys(hits))
        if wanted_type:
            typed = [a for a in hits if a.type == wanted_type]
            hits = typed or hits
        return self._sorted(hits)[:limit]

    def exact(self, query: str) -> list[Area]:
        """Kun eksakte navnematch (inkl. alias, 'aa'/'å' og genitiv-s). Ingen fuzzy."""
        q = ALIASES.get(normalize(query), normalize(query))
        core, _ = _strip_type_words(q)
        core = ALIASES.get(core, core)
        hits = list(self._by_norm.get(core, []))
        if not hits and core.endswith("s"):
            hits = list(self._by_norm.get(core[:-1], []))
        return self._sorted(hits)

    def suggestions(self, query: str, n: int = 5) -> list[str]:
        q = normalize(query)
        return [self._by_norm[k][0].name for k in difflib.get_close_matches(q, list(self._by_norm), n=n, cutoff=0.5)]

    @staticmethod
    def _sorted(areas: list[Area]) -> list[Area]:
        return sorted(areas, key=lambda a: TYPE_ORDER.get(a.type, 9))


@lru_cache(maxsize=1)
def registry() -> AreaRegistry:
    return AreaRegistry.load()
