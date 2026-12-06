"""Byg src/danmark_mcp/data/omraader.json fra Statistikbanken.

Kør: uv run python scripts/build_area_codes.py
Listen er en snapshot, så find_area_code virker uden netværk og i tests.
"""

from __future__ import annotations

import json
from pathlib import Path

import httpx

OUT = Path(__file__).resolve().parents[1] / "src" / "danmark_mcp" / "data" / "omraader.json"


def area_type(code: str, text: str) -> str:
    if code == "000":
        return "land"
    if text.startswith("Region "):
        return "region"
    if text.startswith("Landsdel "):
        return "landsdel"
    if code in ("997", "998"):  # Udlandet, Uoplyst kommune
        return "andet"
    return "kommune"


def main() -> None:
    areas: dict[str, dict] = {}
    with httpx.Client(base_url="https://api.statbank.dk/v1/", timeout=60) as c:
        for table in ("AUP01", "FOLK1A"):
            info = c.post("tableinfo", json={"table": table, "format": "JSON", "lang": "da"}).json()
            var = next(v for v in info["variables"] if v["id"] == "OMRÅDE")
            for v in var["values"]:
                code, text = v["id"], v["text"]
                t = area_type(code, text)
                entry = {"dst": code, "name": text.removeprefix("Landsdel "), "type": t}
                if t == "kommune":
                    entry["dagi"] = code.zfill(4)  # DAGI og DMI bruger 4 cifre: 0751
                elif t == "region":
                    entry["dagi"] = "1" + code  # 084 -> 1084
                areas.setdefault(code, entry)
    # Regionstilhørsforhold: rækkefølgen i FOLK1A er region, kommuner, region, kommuner ...
    region = None
    for code, entry in areas.items():
        if entry["type"] == "region":
            region = entry["name"]
        elif entry["type"] == "kommune" and region:
            entry["region"] = region
    data = sorted(areas.values(), key=lambda e: (["land", "region", "landsdel", "kommune", "andet"].index(e["type"]), e["dst"]))
    OUT.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    counts = {t: sum(1 for e in data if e["type"] == t) for t in ("land", "region", "landsdel", "kommune", "andet")}
    print(f"Skrev {len(data)} områder til {OUT.name}: {counts}")


if __name__ == "__main__":
    main()
