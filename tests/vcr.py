"""Minimal VCR for httpx: optag rigtige API-svar én gang, afspil dem i tests.

- Standard: kun afspilning. Et kald, der ikke er optaget, fejler med en besked om at optage.
- `docker compose run --rm -e VCR_RECORD=1 test`: kald, der mangler, sendes til det rigtige API og gemmes.

Kald matches på metode, URL og JSON-body (normaliseret), så rækkefølgen er ligegyldig.
Store svar kan beskæres ved optagelse med en `transform`, f.eks. emnetræet.
"""

from __future__ import annotations

import json
import os
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx

Transform = Callable[[httpx.Request, str], str]


def _canonical_body(request: httpx.Request) -> str | None:
    raw = request.content
    if not raw:
        return None
    try:
        return json.dumps(json.loads(raw), sort_keys=True, ensure_ascii=False)
    except ValueError:
        return raw.decode("utf-8", errors="replace")


def request_key(request: httpx.Request) -> str:
    return f"{request.method} {request.url} {_canonical_body(request) or ''}"


class Cassette:
    def __init__(self, path: Path, record: bool | None = None, transform: Transform | None = None) -> None:
        self.path = path
        self.record = record if record is not None else os.environ.get("VCR_RECORD") == "1"
        self.transform = transform
        self.dirty = False
        self.interactions: dict[str, dict[str, Any]] = {}
        if path.exists():
            for item in json.loads(path.read_text(encoding="utf-8"))["interactions"]:
                self.interactions[item["key"]] = item

    def save(self) -> None:
        if not self.dirty:
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        items = sorted(self.interactions.values(), key=lambda x: x["key"])
        self.path.write_text(json.dumps({"interactions": items}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        self.dirty = False

    def transport(self) -> httpx.AsyncBaseTransport:
        return _CassetteTransport(self)


class _CassetteTransport(httpx.AsyncBaseTransport):
    def __init__(self, cassette: Cassette) -> None:
        self.cassette = cassette
        self._real: httpx.AsyncHTTPTransport | None = None

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        key = request_key(request)
        hit = self.cassette.interactions.get(key)
        if hit is None:
            if not self.cassette.record:
                raise AssertionError(
                    f"Kaldet er ikke optaget: {key[:200]}. Optag det med: docker compose run --rm -e VCR_RECORD=1 test"
                )
            if self._real is None:
                self._real = httpx.AsyncHTTPTransport()
            real = await self._real.handle_async_request(request)
            await real.aread()
            text = real.text
            if self.cassette.transform:
                text = self.cassette.transform(request, text)
            hit = {
                "key": key,
                "method": request.method,
                "url": str(request.url),
                "body": _canonical_body(request),
                "status": real.status_code,
                "content_type": real.headers.get("content-type", ""),
                "text": text,
            }
            self.cassette.interactions[key] = hit
            self.cassette.dirty = True
        return httpx.Response(
            hit["status"],
            headers={"content-type": hit["content_type"]},
            content=hit["text"].encode("utf-8"),
            request=request,
        )

    async def aclose(self) -> None:
        if self._real is not None:
            await self._real.aclose()
