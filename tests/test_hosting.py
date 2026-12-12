"""Den hostede version (fase 6): health, metrics, rate limiting og Redis-cachen. Ingen rigtige API-kald."""

from __future__ import annotations

import socket
import threading

import pytest
from starlette.testclient import TestClient

from danmark_mcp.hosting import CountingCache, Metrics, RateLimitMiddleware, build_app
from danmark_mcp.shared.cache import MemoryCache, make_key, source_of_key
from danmark_mcp.shared.redis_cache import RedisCache

INIT = {
    "jsonrpc": "2.0",
    "id": 1,
    "method": "initialize",
    "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "test", "version": "0"}},
}
HEADERS = {"Accept": "application/json, text/event-stream", "Content-Type": "application/json"}


@pytest.fixture
def app(monkeypatch: pytest.MonkeyPatch, tmp_path):  # noqa: ANN001, ANN201
    monkeypatch.delenv("REDIS_URL", raising=False)
    monkeypatch.setenv("DANMARK_MCP_CACHE_DIR", str(tmp_path))
    monkeypatch.setenv("RATE_LIMIT_PER_MINUTE", "60")
    monkeypatch.setenv("RATE_LIMIT_BURST", "3")
    return build_app(host="127.0.0.1")


def test_health_and_metrics(app) -> None:  # noqa: ANN001
    with TestClient(app, base_url="http://127.0.0.1:8000") as client:
        health = client.get("/health").json()
        assert health["status"] == "ok" and health["cache"] == "disk"
        r = client.post("/mcp", json=INIT, headers=HEADERS)
        assert r.status_code == 200
        assert r.json()["result"]["serverInfo"]["name"] == "danmark-mcp"
        tools = client.post("/mcp", json={"jsonrpc": "2.0", "id": 2, "method": "tools/list"}, headers=HEADERS)
        assert tools.status_code == 200
        metrics = client.get("/metrics").text
        assert 'danmark_mcp_requests_total{method="initialize",name="",status="ok"} 1' in metrics
        assert "danmark_mcp_request_seconds_bucket" in metrics


def test_rate_limit_returns_429(app) -> None:  # noqa: ANN001
    with TestClient(app, base_url="http://127.0.0.1:8000") as client:
        codes = [client.post("/mcp", json=INIT, headers=HEADERS).status_code for _ in range(5)]
        assert codes[:3] == [200, 200, 200]
        assert codes[3] == 429
        assert client.get("/health").status_code == 200  # health er ikke begrænset
        assert "danmark_mcp_rate_limited_total 2" in client.get("/metrics").text


def test_token_bucket_refills() -> None:
    rl = RateLimitMiddleware(app=None, metrics=Metrics(), per_minute=60, burst=2, trust_proxy=False)  # type: ignore[arg-type]
    assert rl.allow("a", 0.0)[0] and rl.allow("a", 0.0)[0]
    ok, wait = rl.allow("a", 0.0)
    assert not ok and wait == pytest.approx(1.0)
    assert rl.allow("a", 1.0)[0]  # én token pr. sekund
    assert rl.allow("b", 0.0)[0]  # andre klienter har egen spand


def test_forwarded_for_only_when_trusted() -> None:
    scope = {"headers": [(b"x-forwarded-for", b"203.0.113.9, 10.0.0.1")], "client": ("10.0.0.1", 1234)}
    trusting = RateLimitMiddleware(app=None, metrics=Metrics(), per_minute=60, burst=2, trust_proxy=True)  # type: ignore[arg-type]
    plain = RateLimitMiddleware(app=None, metrics=Metrics(), per_minute=60, burst=2, trust_proxy=False)  # type: ignore[arg-type]
    assert trusting.client_key(scope) == "203.0.113.9"
    assert plain.client_key(scope) == "10.0.0.1"


def test_counting_cache_by_source() -> None:
    metrics = Metrics()
    cache = CountingCache(MemoryCache(), metrics)
    key = make_key("dmi", "climate", {"x": 1})
    assert source_of_key(key) == "dmi"
    assert cache.get(key) is None
    cache.set(key, {"v": 1}, 60)
    assert cache.get(key) == {"v": 1}
    assert metrics.cache == {("dmi", "miss"): 1, ("dmi", "hit"): 1}


class FakeRedis:
    """Minimal RESP-server i en tråd, nok til GET/SET/PING."""

    def __init__(self) -> None:
        self.data: dict[bytes, bytes] = {}
        self.sock = socket.socket()
        self.sock.bind(("127.0.0.1", 0))
        self.sock.listen()
        self.port = self.sock.getsockname()[1]
        threading.Thread(target=self.serve, daemon=True).start()

    def serve(self) -> None:
        while True:
            try:
                conn, _ = self.sock.accept()
            except OSError:
                return
            threading.Thread(target=self.handle, args=(conn,), daemon=True).start()

    def handle(self, conn: socket.socket) -> None:
        f = conn.makefile("rb")
        while line := f.readline():
            n = int(line[1:-2])
            args = []
            for _ in range(n):
                size = int(f.readline()[1:-2])
                args.append(f.read(size + 2)[:-2])
            cmd = args[0].upper()
            if cmd == b"PING":
                conn.sendall(b"+PONG\r\n")
            elif cmd == b"SET":
                self.data[args[1]] = args[2]
                conn.sendall(b"+OK\r\n")
            elif cmd == b"GET":
                v = self.data.get(args[1])
                conn.sendall(b"$-1\r\n" if v is None else b"$%d\r\n%s\r\n" % (len(v), v))
            else:
                conn.sendall(b"-ERR unknown\r\n")


def test_redis_cache_roundtrip() -> None:
    server = FakeRedis()
    cache = RedisCache(f"redis://127.0.0.1:{server.port}/0")
    assert cache.ping()
    assert cache.get("k") is None
    cache.set("k", {"tal": [1.5, "æøå"]}, 3600)
    assert cache.get("k") == {"tal": [1.5, "æøå"]}
    assert b"danmark-mcp:k" in server.data
    server.sock.close()


def test_redis_down_is_a_miss() -> None:
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()  # ingen lytter på porten
    cache = RedisCache(f"redis://127.0.0.1:{port}/0", timeout=0.5)
    assert not cache.ping()
    assert cache.get("k") is None
    cache.set("k", 1, 10)  # må ikke kaste


def test_web_api_and_allowed_hosts(monkeypatch: pytest.MonkeyPatch, tmp_path) -> None:  # noqa: ANN001
    monkeypatch.delenv("DANMARK_MCP_HISTORY", raising=False)
    monkeypatch.setenv("DANMARK_MCP_CACHE_DIR", str(tmp_path))
    monkeypatch.setenv("ALLOWED_HOSTS", "localhost")
    with TestClient(build_app(), base_url="http://localhost:8770") as client:
        kommuner = client.get("/api/kommuner").json()
        assert len(kommuner) == 98 and "Aarhus" in kommuner and "Christiansø" not in kommuner
        assert client.get("/api/opslag").status_code == 503  # ingen database
        # Hjemmesiden på localhost må kalde /mcp; andre sider må ikke
        assert client.post("/mcp", json=INIT, headers=HEADERS | {"Origin": "http://localhost:8770"}).status_code == 200
        assert client.post("/mcp", json=INIT, headers=HEADERS | {"Origin": "https://ond.example"}).status_code == 403
        assert client.get("/api/kommuner", headers={"Host": "ond.example"}).status_code == 400
