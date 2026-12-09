"""Cache med TTL pr. kald.

Lokalt bruges en disk-cache (diskcache). Den hostede version kan bruge Redis (`shared/redis_cache.py`)
med samme interface. Tests bruger `MemoryCache`.

Styres med miljøvariabler:
- `DANMARK_MCP_CACHE=off` slår cachen fra
- `DANMARK_MCP_CACHE_DIR` sætter mappen (standard: brugerens cache-mappe)
"""

from __future__ import annotations

import hashlib
import json
import os
import time
from pathlib import Path
from typing import Any, Protocol


class Cache(Protocol):
    def get(self, key: str) -> Any | None: ...

    def set(self, key: str, value: Any, ttl: float) -> None: ...


def make_key(*parts: Any) -> str:
    """Stabil nøgle ud fra vilkårlige JSON-serialiserbare dele. Første del (kilden) står i klartekst,
    så metrics kan tælle cache-hits pr. kilde: 'dmi:3f2a…'."""
    raw = json.dumps(parts, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()
    return f"{parts[0]}:{digest}" if parts and isinstance(parts[0], str) else digest


def source_of_key(key: str) -> str:
    return key.split(":", 1)[0] if ":" in key else "ukendt"


class NullCache:
    def get(self, key: str) -> Any | None:
        return None

    def set(self, key: str, value: Any, ttl: float) -> None:
        return None


class MemoryCache:
    def __init__(self) -> None:
        self._data: dict[str, tuple[float, Any]] = {}

    def get(self, key: str) -> Any | None:
        hit = self._data.get(key)
        if hit is None:
            return None
        expires, value = hit
        if expires < time.monotonic():
            del self._data[key]
            return None
        return value

    def set(self, key: str, value: Any, ttl: float) -> None:
        self._data[key] = (time.monotonic() + ttl, value)


class DiskCache:
    def __init__(self, directory: Path) -> None:
        import diskcache

        directory.mkdir(parents=True, exist_ok=True)
        self._cache = diskcache.Cache(str(directory), size_limit=512 * 1024 * 1024)

    def get(self, key: str) -> Any | None:
        return self._cache.get(key)

    def set(self, key: str, value: Any, ttl: float) -> None:
        self._cache.set(key, value, expire=ttl)


def default_cache_dir() -> Path:
    if env := os.environ.get("DANMARK_MCP_CACHE_DIR"):
        return Path(env)
    base = os.environ.get("LOCALAPPDATA") or os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache"
    return Path(base) / "danmark-mcp"


def default_cache() -> Cache:
    if os.environ.get("DANMARK_MCP_CACHE", "").lower() in {"off", "0", "false", "no"}:
        return NullCache()
    return DiskCache(default_cache_dir())
