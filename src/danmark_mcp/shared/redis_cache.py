"""Lille Redis-cache til den hostede version, uden ekstra afhængigheder.

Taler Redis' protokol (RESP) direkte over en socket og bruger kun GET, SET med EX og PING. Værdierne
er JSON. Fejler Redis, tæller det som et cache-miss, så serveren stadig svarer (bare langsommere).

    REDIS_URL=redis://localhost:6379/0
    REDIS_URL=redis://:adgangskode@redis.internal:6379/0
"""

from __future__ import annotations

import json
import logging
import socket
import threading
from typing import Any
from urllib.parse import urlparse

log = logging.getLogger(__name__)


class RedisError(Exception):
    pass


def _encode(*args: str | bytes) -> bytes:
    out = [f"*{len(args)}\r\n".encode()]
    for a in args:
        b = a.encode("utf-8") if isinstance(a, str) else a
        out.append(f"${len(b)}\r\n".encode() + b + b"\r\n")
    return b"".join(out)


class _Reader:
    def __init__(self, sock: socket.socket) -> None:
        self.file = sock.makefile("rb")

    def reply(self) -> Any:
        line = self.file.readline()
        if not line:
            raise RedisError("forbindelsen blev lukket")
        kind, rest = line[:1], line[1:-2]
        if kind == b"+":
            return rest.decode()
        if kind == b"-":
            raise RedisError(rest.decode())
        if kind == b":":
            return int(rest)
        if kind == b"$":
            n = int(rest)
            if n < 0:
                return None
            data = self.file.read(n + 2)
            return data[:-2]
        if kind == b"*":
            return [self.reply() for _ in range(int(rest))]
        raise RedisError(f"ukendt svar: {line!r}")


class RedisCache:
    def __init__(self, url: str, timeout: float = 2.0, prefix: str = "danmark-mcp:") -> None:
        u = urlparse(url)
        if u.scheme not in {"redis", ""}:
            raise ValueError("Kun redis:// understøttes (ikke TLS).")
        self.host = u.hostname or "localhost"
        self.port = u.port or 6379
        self.password = u.password
        self.db = int(u.path.lstrip("/") or 0)
        self.timeout = timeout
        self.prefix = prefix
        self._sock: socket.socket | None = None
        self._reader: _Reader | None = None
        self._lock = threading.Lock()

    def _connect(self) -> None:
        sock = socket.create_connection((self.host, self.port), timeout=self.timeout)
        self._sock, self._reader = sock, _Reader(sock)
        if self.password:
            self._command("AUTH", self.password)
        if self.db:
            self._command("SELECT", str(self.db))

    def _command(self, *args: str | bytes) -> Any:
        assert self._sock and self._reader
        self._sock.sendall(_encode(*args))
        return self._reader.reply()

    def _call(self, *args: str | bytes) -> Any:
        with self._lock:
            for attempt in (1, 2):
                try:
                    if self._sock is None:
                        self._connect()
                    return self._command(*args)
                except (OSError, RedisError) as e:
                    self.close()
                    if attempt == 2 or isinstance(e, RedisError):
                        raise
        return None

    def close(self) -> None:
        if self._sock is not None:
            try:
                self._sock.close()
            except OSError:
                pass
        self._sock, self._reader = None, None

    def ping(self) -> bool:
        try:
            return self._call("PING") == "PONG"
        except (OSError, RedisError):
            return False

    def get(self, key: str) -> Any | None:
        try:
            raw = self._call("GET", self.prefix + key)
        except (OSError, RedisError) as e:
            log.warning("Redis GET fejlede: %s", e)
            return None
        return None if raw is None else json.loads(raw)

    def set(self, key: str, value: Any, ttl: float) -> None:
        data = json.dumps(value, ensure_ascii=False, separators=(",", ":"))
        try:
            self._call("SET", self.prefix + key, data, "EX", str(max(1, int(ttl))))
        except (OSError, RedisError) as e:
            log.warning("Redis SET fejlede: %s", e)
