"""Konfiguration fra miljøvariabler og en eventuel `.env`-fil (som aldrig committes)."""

from __future__ import annotations

import os
from pathlib import Path


def load_dotenv(path: Path | None = None) -> None:
    """Læs KEY=VALUE-linjer fra `.env` i arbejdsmappen. Allerede satte miljøvariabler vinder."""
    path = path or Path.cwd() / ".env"
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key, value = key.strip(), value.strip().strip('"').strip("'")
        if key and value and key not in os.environ:
            os.environ[key] = value


def dataforsyningen_token() -> str | None:
    return os.environ.get("DATAFORSYNINGEN_TOKEN") or None
