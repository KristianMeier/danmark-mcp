"""Hostet version: streamable HTTP med health check, metrics, rate limiting pr. klient og JSON-logs.

    danmark-mcp --transport streamable-http --host 0.0.0.0 --port 8000

Endpoints:
- `POST /mcp`: MCP (streamable HTTP, stateless, så flere instanser kan stå bag en load balancer)
- `GET /health`: 200 med status og cache-type (til load balancer og Docker HEALTHCHECK)
- `GET /api/...`: det, hjemmesiden i `web/` bruger (se `web_api.py`)
- `GET /metrics`: Prometheus-tekst: kald pr. værktøj, fejl, latency, cache-hits og rate limit-afvisninger

Miljøvariabler:
- `DANMARK_MCP_HISTORY`: gem hvert værktøjskald i denne SQLite-fil (ellers ingen historik)
- `REDIS_URL`: delt cache i Redis (ellers disk-cache i `DANMARK_MCP_CACHE_DIR`)
- `RATE_LIMIT_PER_MINUTE` (standard 60) og `RATE_LIMIT_BURST` (standard 20) pr. klient-IP
- `TRUST_PROXY=1`: brug første IP i `X-Forwarded-For` (kun bag en proxy, du stoler på)
- `ALLOWED_HOSTS`: kommasepareret liste af værtsnavne, serveren svarer på (beskytter mod DNS rebinding)
"""

from __future__ import annotations

import json
import logging
import os
import sys
import time
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any

from mcp.server.context import CallNext, HandlerResult, ServerMiddleware, ServerRequestContext
from mcp.server.transport_security import TransportSecuritySettings
from mcp.types import CallToolResult
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse, PlainTextResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from danmark_mcp import __version__
from danmark_mcp.history import history_middleware, make_history
from danmark_mcp.shared.cache import Cache, DiskCache, default_cache_dir, source_of_key
from danmark_mcp.shared.redis_cache import RedisCache

log = logging.getLogger("danmark_mcp")
LATENCY_BUCKETS = (0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10)


# --- metrics --------------------------------------------------------------------------------------


@dataclass
class Metrics:
    started: float = field(default_factory=time.time)
    requests: dict[tuple[str, str, str], int] = field(default_factory=lambda: defaultdict(int))  # (metode, navn, status)
    latency_sum: dict[tuple[str, str], float] = field(default_factory=lambda: defaultdict(float))
    latency_buckets: dict[tuple[str, str, float], int] = field(default_factory=lambda: defaultdict(int))
    latency_count: dict[tuple[str, str], int] = field(default_factory=lambda: defaultdict(int))
    cache: dict[tuple[str, str], int] = field(default_factory=lambda: defaultdict(int))  # (kilde, hit|miss)
    rate_limited: int = 0

    def observe(self, method: str, name: str, status: str, seconds: float) -> None:
        self.requests[(method, name, status)] += 1
        self.latency_sum[(method, name)] += seconds
        self.latency_count[(method, name)] += 1
        for b in LATENCY_BUCKETS:
            if seconds <= b:
                self.latency_buckets[(method, name, b)] += 1

    def render(self) -> str:
        lines = [
            "# HELP danmark_mcp_requests_total MCP-kald pr. metode, værktøj og status.",
            "# TYPE danmark_mcp_requests_total counter",
        ]
        for (m, n, s), v in sorted(self.requests.items()):
            lines.append(f'danmark_mcp_requests_total{{method="{m}",name="{n}",status="{s}"}} {v}')
        lines += ["# HELP danmark_mcp_request_seconds Svartid pr. metode og værktøj.", "# TYPE danmark_mcp_request_seconds histogram"]
        for (m, n), count in sorted(self.latency_count.items()):
            labels = f'method="{m}",name="{n}"'
            for b in LATENCY_BUCKETS:
                lines.append(f'danmark_mcp_request_seconds_bucket{{{labels},le="{b}"}} {self.latency_buckets[(m, n, b)]}')
            lines.append(f'danmark_mcp_request_seconds_bucket{{{labels},le="+Inf"}} {count}')
            lines.append(f"danmark_mcp_request_seconds_sum{{{labels}}} {self.latency_sum[(m, n)]:.4f}")
            lines.append(f"danmark_mcp_request_seconds_count{{{labels}}} {count}")
        lines += ["# HELP danmark_mcp_cache_total Cache-opslag pr. kilde.", "# TYPE danmark_mcp_cache_total counter"]
        for (src, result), v in sorted(self.cache.items()):
            lines.append(f'danmark_mcp_cache_total{{source="{src}",result="{result}"}} {v}')
        lines += [
            "# HELP danmark_mcp_rate_limited_total Afviste HTTP-kald (429).",
            "# TYPE danmark_mcp_rate_limited_total counter",
            f"danmark_mcp_rate_limited_total {self.rate_limited}",
            "# TYPE danmark_mcp_uptime_seconds gauge",
            f"danmark_mcp_uptime_seconds {time.time() - self.started:.0f}",
        ]
        return "\n".join(lines) + "\n"


class CountingCache:
    """Tæller hits og misses pr. kilde (nøglens præfiks) og sender videre til den rigtige cache."""

    def __init__(self, inner: Cache, metrics: Metrics) -> None:
        self.inner, self.metrics = inner, metrics

    def get(self, key: str) -> Any | None:
        value = self.inner.get(key)
        self.metrics.cache[(source_of_key(key), "hit" if value is not None else "miss")] += 1
        return value

    def set(self, key: str, value: Any, ttl: float) -> None:
        self.inner.set(key, value, ttl)


# --- MCP-middleware: logs og metrics pr. kald -----------------------------------------------------


class ObservabilityMiddleware(ServerMiddleware[Any]):
    WATCHED = {"tools/call", "resources/read", "prompts/get", "tools/list", "initialize"}

    def __init__(self, metrics: Metrics) -> None:
        self.metrics = metrics

    async def __call__(self, ctx: ServerRequestContext[Any, Any], call_next: CallNext) -> HandlerResult:
        if ctx.method not in self.WATCHED:
            return await call_next(ctx)
        params = ctx.params or {}
        name = str(params.get("name") or params.get("uri") or "")
        t0 = time.perf_counter()
        status = "ok"
        try:
            result = await call_next(ctx)
            if (isinstance(result, CallToolResult) and result.is_error) or (isinstance(result, dict) and result.get("isError") is True):
                status = "tool_error"
            return result
        except Exception as e:
            status = "error"
            log.info(json.dumps({"event": "mcp_error", "method": ctx.method, "name": name, "error": type(e).__name__}))
            raise
        finally:
            seconds = time.perf_counter() - t0
            self.metrics.observe(ctx.method, name, status, seconds)
            log.info(json.dumps({"event": "mcp_request", "method": ctx.method, "name": name, "status": status, "ms": round(seconds * 1000)}))


# --- rate limiting pr. klient ---------------------------------------------------------------------


class RateLimitMiddleware:
    """Token bucket pr. klient-IP på /mcp. Beskytter de offentlige API'er bag serveren."""

    def __init__(self, app: ASGIApp, metrics: Metrics, per_minute: float, burst: int, trust_proxy: bool) -> None:
        self.app, self.metrics = app, metrics
        self.rate = per_minute / 60.0
        self.burst = burst
        self.trust_proxy = trust_proxy
        self.buckets: dict[str, tuple[float, float]] = {}

    def client_key(self, scope: Scope) -> str:
        if self.trust_proxy:
            for k, v in scope.get("headers", []):
                if k == b"x-forwarded-for":
                    return v.decode().split(",")[0].strip()
        client = scope.get("client")
        return client[0] if client else "ukendt"

    def allow(self, key: str, now: float) -> tuple[bool, float]:
        tokens, last = self.buckets.get(key, (float(self.burst), now))
        tokens = min(self.burst, tokens + (now - last) * self.rate)
        if tokens >= 1:
            self.buckets[key] = (tokens - 1, now)
            return True, 0.0
        self.buckets[key] = (tokens, now)
        return False, (1 - tokens) / self.rate
        # Gamle spande ryddes ikke; med få tusinde klienter er det et par hundrede KB.

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or not scope.get("path", "").startswith("/mcp"):
            await self.app(scope, receive, send)
            return
        ok, wait = self.allow(self.client_key(scope), time.monotonic())
        if ok:
            await self.app(scope, receive, send)
            return
        self.metrics.rate_limited += 1
        body = {
            "jsonrpc": "2.0",
            "id": None,
            "error": {"code": -32000, "message": f"For mange kald. Prøv igen om {wait:.0f} sekunder."},
        }
        response = JSONResponse(body, status_code=429, headers={"Retry-After": str(max(1, round(wait)))})
        await response(scope, receive, send)


# --- app ------------------------------------------------------------------------------------------


def make_cache(metrics: Metrics) -> tuple[Cache, str]:
    if url := os.environ.get("REDIS_URL"):
        redis = RedisCache(url)
        if not redis.ping():
            log.warning(json.dumps({"event": "redis_unavailable", "detail": "REDIS_URL er sat, men Redis svarer ikke; bruger den alligevel og tæller fejl som misses"}))
        return CountingCache(redis, metrics), "redis"
    return CountingCache(DiskCache(default_cache_dir()), metrics), "disk"


def build_app(host: str = "0.0.0.0"):  # noqa: ANN201 (Starlette-app)
    from danmark_mcp import web_api
    from danmark_mcp.server import create_server

    metrics = Metrics()
    cache, cache_kind = make_cache(metrics)
    history = make_history()
    server = create_server(cache=cache, middleware=[ObservabilityMiddleware(metrics), *history_middleware(history, "http")])

    @server.custom_route("/health", methods=["GET"], include_in_schema=False)
    async def health(request: Request) -> JSONResponse:
        return JSONResponse({"status": "ok", "version": __version__, "cache": cache_kind, "uptime_s": round(time.time() - metrics.started)})

    @server.custom_route("/metrics", methods=["GET"], include_in_schema=False)
    async def metrics_endpoint(request: Request) -> PlainTextResponse:
        return PlainTextResponse(metrics.render(), media_type="text/plain; version=0.0.4")

    web_api.register(server, history)

    allowed = [h.strip() for h in os.environ.get("ALLOWED_HOSTS", "").split(",") if h.strip()]
    security = (
        TransportSecuritySettings(
            enable_dns_rebinding_protection=True,
            allowed_hosts=allowed + [f"{h}:*" for h in allowed],
            allowed_origins=[f"{scheme}://{h}{port}" for h in allowed for scheme in ("http", "https") for port in ("", ":*")],
        )
        if allowed
        else None
    )
    app = server.streamable_http_app(stateless_http=True, json_response=True, host=host, transport_security=security)
    app.add_middleware(
        RateLimitMiddleware,
        metrics=metrics,
        per_minute=float(os.environ.get("RATE_LIMIT_PER_MINUTE", 60)),
        burst=int(os.environ.get("RATE_LIMIT_BURST", 20)),
        trust_proxy=os.environ.get("TRUST_PROXY", "") in {"1", "true", "yes"},
    )
    if allowed:  # MCP-SDK'et tjekker kun /mcp; her beskyttes også /api og /metrics
        app.add_middleware(TrustedHostMiddleware, allowed_hosts=allowed)
    return app


def run_http(host: str, port: int) -> None:
    import uvicorn

    logging.basicConfig(stream=sys.stdout, level=logging.INFO, format="%(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    uvicorn.run(build_app(host), host=host, port=port, log_level="warning", proxy_headers=True)
