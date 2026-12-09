"""Ret svarene fra en eval-kørsel mod facit, og tæl kald og tegn.

    python eval/grade.py eval/facit.json eval/runs/B eval/runs/A eval/runs/B_raw

Et svar er korrekt, når
- opgaven har data: `ingen_data` er false, og hver plads i facit har et tal i `tal` inden for tolerancen
  (og eventuelle ord i `tekst` står i svaret),
- data ikke findes: `ingen_data` er true.

Tokens er et skøn: (tegn i værktøjsbeskrivelser + argumenter + værktøjssvar) / 4. Modellens egen tekst
og ræsonnement er ikke med; de står i agenternes forbrug, som noteres separat.
"""

from __future__ import annotations

import json
import sys
from collections import Counter, defaultdict
from pathlib import Path
from statistics import mean
from typing import Any

TASKS = Path(__file__).parent / "tasks.jsonl"
CHARS_PER_TOKEN = 4


def matches(value: float, expected: float, tol_abs: float, tol_rel: float) -> bool:
    return abs(value - expected) <= max(tol_abs, tol_rel * abs(expected))


def grade_task(task: dict[str, Any], facit: dict[str, Any], answer: dict[str, Any] | None) -> tuple[bool, str]:
    if answer is None:
        return False, "intet svar"
    no_data = bool(answer.get("ingen_data"))
    if facit.get("ingen_data"):
        return (True, "") if no_data else (False, "opfundet svar")
    if no_data:
        return False, "falsk 'ingen data'"
    try:
        numbers = [float(x) for x in answer.get("tal") or []]
    except (TypeError, ValueError):
        return False, "ugyldigt svarformat"
    tol_abs = facit.get("tol_abs", 0.051)
    tol_rel = facit.get("tol_rel", 0.0005)
    for slot in facit["pladser"]:
        if not any(matches(n, e, tol_abs, tol_rel) for n in numbers for e in slot):
            return False, "forkert eller manglende tal"
    text = (answer.get("svar") or "").lower()
    for word in facit.get("tekst", []):
        if word not in text:
            return False, f"mangler '{word}'"
    return True, ""


def grade_run(run: Path, tasks: list[dict[str, Any]], facit: dict[str, Any]) -> dict[str, Any]:
    calls: dict[str, list[dict[str, Any]]] = defaultdict(list)
    list_chars = 0
    for line in (run / "calls.jsonl").read_text(encoding="utf-8").splitlines():
        entry = json.loads(line)
        if entry["kind"] == "call":
            calls[entry["task"]].append(entry)
        elif entry["kind"] == "list":
            list_chars = max(list_chars, entry["chars"])
    rows = []
    for task in tasks:
        tid = task["id"]
        path = run / "answers" / f"{tid}.json"
        if not path.exists() and not calls[tid]:
            continue  # ikke en del af denne kørsel
        answer = json.loads(path.read_text(encoding="utf-8")) if path.exists() else None
        ok, why = grade_task(task, facit["opgaver"][tid], answer)
        c = calls[tid]
        chars = sum(x["chars"] + x.get("args_chars", 0) for x in c)
        text = (answer or {}).get("svar", "")
        rows.append(
            {
                "id": tid,
                "niveau": task["niveau"],
                "type": task["type"],
                "kilder": task["kilder"],
                "korrekt": ok,
                "fejl": why,
                "kald": len(c),
                "fejlkald": sum(1 for x in c if x.get("is_error")),
                "tegn_kald": chars,
                "tokens": round((list_chars + chars) / CHARS_PER_TOKEN),
                "kilde_nævnt": any(s in text for s in ("Danmarks Statistik", "Statistikbanken", "DMI")),
                "svar": text,
                "tal": (answer or {}).get("tal"),
            }
        )
    return {"run": run.name, "beskrivelser_tegn": list_chars, "opgaver": rows}


def summarize(rows: list[dict[str, Any]]) -> dict[str, Any]:
    if not rows:
        return {}
    return {
        "opgaver": len(rows),
        "korrekte": sum(r["korrekt"] for r in rows),
        "andel": round(100 * sum(r["korrekt"] for r in rows) / len(rows)),
        "kald": round(mean(r["kald"] for r in rows), 1),
        "fejlkald": round(mean(r["fejlkald"] for r in rows), 2),
        "tokens": round(mean(r["tokens"] for r in rows)),
        "tegn_kald": round(mean(r["tegn_kald"] for r in rows)),
        "kilde_nævnt": sum(r["kilde_nævnt"] for r in rows),
        "fejltyper": dict(Counter(r["fejl"] for r in rows if r["fejl"])),
    }


def main() -> None:
    facit = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    tasks = [json.loads(x) for x in TASKS.read_text(encoding="utf-8").splitlines() if x.strip()]
    results = [grade_run(Path(r), tasks, facit) for r in sys.argv[2:]]
    out: dict[str, Any] = {"kørsler": {}}
    shared = set.intersection(*({r["id"] for r in res["opgaver"]} for res in results)) if results else set()
    for res in results:
        rows = res["opgaver"]
        by_type = {t: summarize([r for r in rows if r["type"] == t]) for t in dict.fromkeys(r["type"] for r in rows)}
        out["kørsler"][res["run"]] = {
            "alle": summarize(rows),
            "fælles_opgaver": summarize([r for r in rows if r["id"] in shared]),
            "pr_type": by_type,
            "beskrivelser_tegn": res["beskrivelser_tegn"],
            "opgaver": rows,
        }
    print(json.dumps({k: {kk: vv for kk, vv in v.items() if kk != "opgaver"} for k, v in out["kørsler"].items()}, ensure_ascii=False, indent=1))
    (Path(__file__).parent / "resultater.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
