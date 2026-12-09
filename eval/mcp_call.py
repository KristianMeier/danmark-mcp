"""Kommandolinje-bro mellem en agent og én servervariant. Hvert kald går gennem en rigtig MCP-klient
(in-process) og logges, så antal kald og svarstørrelser kan tælles bagefter.

    python eval/mcp_call.py --run DIR --variant B --task t01 list
    python eval/mcp_call.py --run DIR --variant B --task t01 call get_data <<'JSON'
    {"table_id": "AUP01", "filters": {"OMRÅDE": ["751"]}}
    JSON
    python eval/mcp_call.py --run DIR --variant B --task t01 answer <<'JSON'
    {"svar": "...", "tal": [3.5], "ingen_data": false}
    JSON

Argumenter (JSON) kan også gives som sidste argument i stedet for på stdin.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import sys
import time
from pathlib import Path

from mcp import Client

sys.path.insert(0, str(Path(__file__).parent))
from variants import build  # noqa: E402


def read_json(arg: str | None) -> dict:
    raw = arg if arg is not None else sys.stdin.read()
    raw = raw.strip()
    if not raw:
        return {}
    try:
        value = json.loads(raw)
    except json.JSONDecodeError as e:
        sys.exit(f"Ugyldig JSON: {e}")
    if not isinstance(value, dict):
        sys.exit("Argumenterne skal være et JSON-objekt.")
    return value


def log(run: Path, entry: dict) -> None:
    run.mkdir(parents=True, exist_ok=True)
    with (run / "calls.jsonl").open("a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--run", required=True, type=Path)
    parser.add_argument("--variant", required=True, choices=["A", "B", "B_raw"])
    parser.add_argument("--task", required=True)
    parser.add_argument("command", choices=["list", "call", "answer"])
    parser.add_argument("rest", nargs="*")
    args = parser.parse_args()
    logging.disable(logging.WARNING)
    base = {"variant": args.variant, "task": args.task, "ts": time.time()}

    if args.command == "answer":
        answer = read_json(args.rest[0] if args.rest else None)
        out = args.run / "answers"
        out.mkdir(parents=True, exist_ok=True)
        (out / f"{args.task}.json").write_text(json.dumps(answer, ensure_ascii=False, indent=1), encoding="utf-8")
        log(args.run, {**base, "kind": "answer"})
        print("Svar gemt.")
        return

    async with Client(build(args.variant)) as client:
        if args.command == "list":
            tools = (await client.list_tools()).tools
            parts = [f"Serverens instruktioner: {client.instructions or ''}"]
            for t in tools:
                schema = json.dumps(t.input_schema, ensure_ascii=False)
                parts.append(f"## {t.name}\n{t.description}\nInput (JSON Schema): {schema}")
            text = "\n\n".join(parts)
            log(args.run, {**base, "kind": "list", "chars": len(text)})
            print(text)
            return

        if not args.rest:
            sys.exit("Angiv værktøjets navn: call <tool> [JSON]")
        tool = args.rest[0]
        arguments = read_json(args.rest[1] if len(args.rest) > 1 else None)
        t0 = time.perf_counter()
        try:
            result = await client.call_tool(tool, arguments)
        except Exception as e:  # ukendt værktøj o.l. kommer som protokolfejl
            log(args.run, {**base, "kind": "call", "tool": tool, "args": arguments, "chars": len(str(e)), "is_error": True, "ms": 0})
            print(f"FEJL: {e}")
            return
        text = "\n".join(getattr(c, "text", "") for c in result.content)
        log(
            args.run,
            {
                **base,
                "kind": "call",
                "tool": tool,
                "args": arguments,
                "chars": len(text),
                "args_chars": len(json.dumps(arguments, ensure_ascii=False)),
                "is_error": bool(result.is_error),
                "ms": round((time.perf_counter() - t0) * 1000),
            },
        )
        print(("FEJL fra værktøjet:\n" if result.is_error else "") + text)


if __name__ == "__main__":
    asyncio.run(main())
