"""Husker, hvilke kilder et opslag brugte, og om svaret lå i cachen.

`HistoryMiddleware` starter en liste før hvert værktøjskald, og kilde-klienterne skriver i den.
Uden for et værktøjskald (tests, scripts) sker der ingenting.
"""

from __future__ import annotations

import time
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any

_calls: ContextVar[list[dict[str, Any]] | None] = ContextVar("kildekald", default=None)


def start() -> list[dict[str, Any]]:
    calls: list[dict[str, Any]] = []
    _calls.set(calls)
    return calls


def record(source: str, what: str, *, cached: bool, ms: int = 0) -> None:
    calls = _calls.get()
    if calls is not None:
        calls.append({"kilde": source, "hvad": what, "fra_cache": cached, "ms": ms})


@contextmanager
def fetching(source: str, what: str) -> Iterator[None]:
    """Tag tid på et rigtigt kald til kilden. Kaldet noteres også, hvis det fejler."""
    t0 = time.perf_counter()
    try:
        yield
    finally:
        record(source, what, cached=False, ms=round((time.perf_counter() - t0) * 1000))
