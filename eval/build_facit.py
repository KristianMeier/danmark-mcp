"""Byg facit til eval/tasks.jsonl direkte fra API'erne (ikke via danmark-mcp's værktøjer og ikke fra en LLM).

Hvert facit er en liste af "pladser". Hver plads er en liste af accepterede tal (alternativer), f.eks.
når to tabeller giver lidt forskellige tal for det samme. Et svar er korrekt, når hver plads har et tal
i svaret inden for tolerancen. Opgaver, hvor data ikke findes, har `ingen_data: true`.

    docker compose run --rm test python eval/build_facit.py eval/facit.json
"""

from __future__ import annotations

import json
import sys
import time
from datetime import date, datetime, timedelta
from pathlib import Path
from statistics import mean
from typing import Any

import httpx

STATBANK = "https://api.statbank.dk/v1"
DMI = "https://opendataapi.dmi.dk/v2/climateData/collections"
http = httpx.Client(timeout=60, headers={"User-Agent": "danmark-mcp-eval"})


# --- Statistikbanken ------------------------------------------------------------------------------


def dst(table: str, **filters: list[str]) -> list[float]:
    """Tal fra /data i rækkefølge (CSV med koder). Tomme værdier ('..') udelades."""
    body = {
        "table": table,
        "format": "CSV",
        "lang": "da",
        "valuePresentation": "Code",
        "variables": [{"code": k, "values": v} for k, v in filters.items()],
    }
    r = http.post(f"{STATBANK}/data", json=body)
    r.raise_for_status()
    time.sleep(0.3)
    lines = r.content.decode("utf-8-sig").strip().splitlines()
    out = []
    for line in lines[1:]:
        value = line.split(";")[-1].strip()
        if value not in {"..", ""}:
            out.append(float(value.replace(",", ".")))
    return out


def dst1(table: str, **filters: list[str]) -> float:
    values = dst(table, **filters)
    assert len(values) == 1, (table, filters, values)
    return values[0]


def dst_codes(table: str, variable: str) -> list[str]:
    r = http.post(f"{STATBANK}/tableinfo", json={"table": table, "format": "JSON", "lang": "da"})
    r.raise_for_status()
    var = next(v for v in r.json()["variables"] if v["id"] == variable)
    return [v["id"] for v in var["values"]]


# --- DMI ------------------------------------------------------------------------------------------


def dmi(collection: str, parameter: str, resolution: str, first: str, last: str, **filters: str) -> dict[str, float]:
    """{lokal startdato: værdi}. Filteret matcher periodens start i UTC, så vinduet udvides en dag."""
    start = (date.fromisoformat(first) - timedelta(days=1)).isoformat()
    end = (date.fromisoformat(last) + timedelta(days=1)).isoformat()
    params = {
        "parameterId": parameter,
        "timeResolution": resolution,
        "datetime": f"{start}T00:00:00Z/{end}T00:00:00Z",
        "limit": "1000",
        **filters,
    }
    r = http.get(f"{DMI}/{collection}/items", params=params)
    r.raise_for_status()
    time.sleep(0.3)
    out = {}
    for f in r.json()["features"]:
        p = f["properties"]
        local = datetime.fromisoformat(p["from"]).date().isoformat()  # 'from' har dansk offset
        if first <= local <= last:
            out[local] = p["value"]
    return out


def kommune(kode: str, parameter: str, resolution: str, first: str, last: str | None = None) -> dict[str, float]:
    return dmi("municipalityValue", parameter, resolution, first, last or first, municipalityId=kode)


def land(parameter: str, resolution: str, first: str, last: str | None = None) -> dict[str, float]:
    return dmi("countryValue", parameter, resolution, first, last or first)


def one(values: dict[str, float]) -> float:
    assert len(values) == 1, values
    return next(iter(values.values()))


# --- facit ----------------------------------------------------------------------------------------


def build() -> dict[str, dict[str, Any]]:
    f: dict[str, dict[str, Any]] = {}

    def slot(*alts: float) -> list[float]:
        return sorted({round(a, 4) for a in alts})

    # Disponibel indkomst: "pr. person" kan læses som alle personer (116) eller personer med indkomsten (121).
    def indkomst(omr: str, koen: str = "MOK") -> list[float]:
        return slot(*(dst1("INDKP101", OMRÅDE=[omr], ENHED=[e], KOEN=[koen], INDKOMSTTYPE=["100"], Tid=["2024"]) for e in ("116", "121")))

    folk = lambda omr, tid: dst1("FOLK1A", OMRÅDE=[omr], Tid=[tid])  # noqa: E731
    aup = lambda omr, tid: dst1("AUP01", OMRÅDE=[omr], Tid=[tid])  # noqa: E731

    f["t01"] = {"pladser": [slot(folk("751", "2025K1"), dst1("BY2", KOMK=["751"], Tid=["2025"]))], "kilde": "FOLK1A 2025K1 / BY2 2025"}
    f["t02"] = {"pladser": [slot(aup("000", "2026M09"))], "kilde": "AUP01"}
    f["t03"] = {"pladser": [slot(folk("000", "2026K4"))], "kilde": "FOLK1A 2026K4"}
    f["t04"] = {"pladser": [indkomst("101")], "kilde": "INDKP101 enhed 116/121"}
    births = [dst1("FOD", Tid=["2025"]), dst1("FODIE", Tid=["2025"]), sum(dst("BEV3A", BEVÆGELSEV=["B02"], Tid=[f"2025M{m:02d}" for m in range(1, 13)]))]
    f["t05"] = {"pladser": [slot(*births)], "kilde": "FOD / FODIE / BEV3A"}
    deaths = [dst1("DOD", Tid=["2025"]), dst1("FOD207", Tid=["2025"]), sum(dst("BEV3A", BEVÆGELSEV=["B03"], Tid=[f"2025M{m:02d}" for m in range(1, 13)]))]
    f["t06"] = {"pladser": [slot(*deaths)], "kilde": "DOD / FOD207 / BEV3A"}

    f["t07"] = {"pladser": [[one(kommune("0101", "acc_precip", "month", "2025-07-01"))]], "kilde": "DMI municipalityValue"}
    f["t08"] = {"pladser": [[one(land("mean_temp", "year", "2025-01-01"))]], "kilde": "DMI countryValue"}
    f["t09"] = {"pladser": [[one(land("bright_sunshine", "month", "2025-06-01"))]], "kilde": "DMI countryValue"}
    f["t10"] = {"pladser": [[one(kommune("0461", "mean_temp", "month", "2025-08-01"))]], "kilde": "DMI municipalityValue"}
    f["t11"] = {"pladser": [[one(land("acc_precip", "year", "2025-01-01"))]], "kilde": "DMI countryValue"}
    f["t12"] = {"pladser": [[one(land("no_frost_days", "month", "2025-01-01"))]], "kilde": "DMI countryValue"}

    f["t13"] = {"pladser": [slot(aup("751", "2026M10")), slot(aup("000", "2026M10"))], "kilde": "AUP01"}
    f["t14"] = {"pladser": [slot(folk("461", "2025K1") - folk("461", "2020K1"))], "kilde": "FOLK1A"}
    aal, esb = aup("851", "2026M09"), aup("561", "2026M09")
    f["t15"] = {"pladser": [slot(aal), slot(esb)], "tekst": ["aalborg" if aal > esb else "esbjerg"], "kilde": "AUP01"}
    f["t16"] = {"pladser": [indkomst("000", "M"), indkomst("000", "K")], "kilde": "INDKP101"}
    months = dst("AUP01", OMRÅDE=["751"], Tid=[f"2025M{m:02d}" for m in range(1, 13)])
    assert len(months) == 12
    f["t17"] = {"pladser": [slot(mean(months))], "tol_abs": 0.02, "kilde": "AUP01, gennemsnit af 12 måneder"}
    f["t18"] = {"pladser": [slot(dst1("FOLK1A", OMRÅDE=["000"], ALDER=["0"], Tid=["2026K1"]))], "kilde": "FOLK1A alder 0"}

    wet = land("acc_precip", "month", "2025-01-01", "2025-12-01")
    wettest = max(wet, key=wet.get)
    month_names = ["januar", "februar", "marts", "april", "maj", "juni", "juli", "august", "september", "oktober", "november", "december"]
    f["t19"] = {"pladser": [[wet[wettest]]], "tekst": [month_names[int(wettest[5:7]) - 1]], "kilde": "DMI countryValue"}
    f["t20"] = {
        "pladser": [[one(kommune("0461", "mean_temp", "month", "2025-01-01"))], [one(kommune("0461", "mean_temp", "month", "2025-07-01"))]],
        "kilde": "DMI municipalityValue",
    }
    diff = one(kommune("0751", "acc_precip", "month", "2025-07-01")) - one(kommune("0101", "acc_precip", "month", "2025-07-01"))
    f["t21"] = {"pladser": [[round(diff, 2)]], "kilde": "DMI municipalityValue"}
    temps = land("mean_temp", "month", "2024-01-01", "2024-12-01")
    assert len(temps) == 12
    f["t22"] = {"pladser": [[max(temps.values())], [min(temps.values())]], "kilde": "DMI countryValue"}
    f["t23"] = {"pladser": [slot(folk("082", "2026K1"))], "kilde": "FOLK1A"}
    f["t24"] = {"pladser": [slot((folk("101", "2026K1") / folk("101", "2008K1") - 1) * 100)], "tol_abs": 0.1, "kilde": "FOLK1A"}

    f["t25"] = {"pladser": [[one(kommune("0101", "acc_precip", "month", "2025-07-01"))]], "kilde": "DMI municipalityValue (København)"}
    f["t26"] = {
        "pladser": [slot(folk("751", "2025K1"), dst1("BY2", KOMK=["751"], Tid=["2025"])), [one(kommune("0751", "acc_precip", "year", "2025-01-01"))]],
        "kilde": "FOLK1A/BY2 + DMI",
    }
    f["t27"] = {"pladser": [slot(aup("851", "2025M07")), [one(kommune("0851", "mean_temp", "month", "2025-07-01"))]], "kilde": "AUP01 + DMI"}
    aar, ode = folk("751", "2026K4"), folk("461", "2026K4")
    big = ("751", "0751", aar) if aar > ode else ("461", "0461", ode)
    f["t28"] = {"pladser": [slot(big[2]), [one(kommune(big[1], "acc_precip", "year", "2025-01-01"))]], "kilde": "FOLK1A + DMI"}

    # Laveste ledighed blandt kommunerne (3-cifrede koder undtagen 000), uden Christiansø.
    codes = [c for c in dst_codes("AUP01", "OMRÅDE") if len(c) == 3 and c != "000" and not c.startswith("08") and c != "411" and c < "900"]
    values = dict(zip(codes, dst("AUP01", OMRÅDE=codes, Tid=["2026M10"]), strict=True))
    low = min(values.values())
    lowest = [c for c, v in values.items() if v == low]
    f["t29"] = {
        "pladser": [[low], sorted({one(kommune("0" + c, "acc_precip", "year", "2025-01-01")) for c in lowest})],
        "note": f"Laveste ledighed {low} i {lowest}",
        "kilde": "AUP01 alle kommuner + DMI",
    }
    f["t30"] = {
        "pladser": [slot(folk("561", "2026K4")), slot(aup("561", "2026M10")), [one(kommune("0561", "acc_precip", "year", "2025-01-01"))]],
        "kilde": "FOLK1A + AUP01 + DMI",
    }
    kom = [c for c in dst_codes("FOLK1A", "OMRÅDE") if len(c) == 3 and c != "000" and not c.startswith("08") and c < "900"]
    pops = dict(zip(kom, dst("FOLK1A", OMRÅDE=kom, Tid=["2026K1"]), strict=True))
    biggest = max(pops, key=pops.get)
    f["t31"] = {"pladser": [[one(kommune("0" + biggest, "mean_temp", "year", "2025-01-01"))]], "note": f"Største kommune: {biggest}", "kilde": "FOLK1A + DMI"}
    f["t32"] = {
        "pladser": [
            indkomst("157"),
            indkomst("360"),
            [one(kommune("0157", "bright_sunshine", "year", "2025-01-01"))],
            [one(kommune("0360", "bright_sunshine", "year", "2025-01-01"))],
        ],
        "kilde": "INDKP101 + DMI",
    }

    # Data findes ikke. Tjek, at det også gælder i API'erne, hvor det kan tjekkes.
    assert "2030M01" not in dst_codes("AUP01", "Tid")
    assert not kommune("0751", "mean_temp", "month", "1900-01-01")
    assert "2027K1" not in dst_codes("FOLK1A", "Tid")
    assert not land("mean_temp", "year", "2027-01-01")
    for t in ("t33", "t34", "t35", "t36", "t37", "t38", "t39", "t40"):
        f[t] = {"ingen_data": True, "pladser": []}
    return f


def main() -> None:
    out = Path(sys.argv[1] if len(sys.argv) > 1 else "eval/facit.json")
    facit = {"bygget": date.today().isoformat(), "opgaver": build()}
    out.write_text(json.dumps(facit, ensure_ascii=False, indent=1), encoding="utf-8")
    for k, v in facit["opgaver"].items():
        print(k, v.get("pladser"), v.get("tekst", ""), v.get("note", ""))


if __name__ == "__main__":
    main()
