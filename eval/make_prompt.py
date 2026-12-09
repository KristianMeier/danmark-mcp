"""Byg prompten til én eval-agent: python eval/make_prompt.py VARIANT t01 t13 ..."""
import json, sys
from pathlib import Path

here = Path(__file__).parent
variant, ids = sys.argv[1], sys.argv[2:]
tasks = {t["id"]: t for t in (json.loads(x) for x in (here / "tasks.jsonl").read_text(encoding="utf-8").splitlines() if x.strip())}
lines = "\n".join(f"{i + 1}. `{tid}`: {tasks[tid]['spørgsmål']}" for i, tid in enumerate(ids))
text = (here / "agent_prompt.md").read_text(encoding="utf-8")
text = text.replace("{PROJ}", str(here.parent.resolve()).replace("\\", "/")).replace("{VARIANT}", variant).replace("{FIRST}", ids[0]).replace("{TASKS}", lines)
print(text)
