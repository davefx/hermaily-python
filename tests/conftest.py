"""Test helpers: a recording httpx.MockTransport and a local socket server for real network failures."""

from __future__ import annotations

import json
import socket
import threading
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import httpx
import pytest

FIXTURES = Path(__file__).parent / "fixtures"

KEY = "hm_test_0123456789"

ACCEPTED: dict[str, Any] = {
    "id": "0b5e0bd8-61c8-4c4c-9f8f-2d1f1d8e9d11",
    "to": ["lucia@example.com"],
    "submitted_at": "2026-11-21T10:42:01.000Z",
    "status": "queued",
}


def fixture_bytes(name: str) -> bytes:
    """The raw bytes of a fixture, exactly as stored (the same file as hermaily-node and hermaily-php)."""
    return (FIXTURES / name).read_bytes()


@dataclass
class Answer:
    status: int
    body: Any = None
    headers: dict[str, str] = field(default_factory=dict)


@dataclass
class Recorded:
    method: str
    url: str
    path: str
    headers: httpx.Headers
    content: bytes

    @property
    def json(self) -> Any:
        return json.loads(self.content) if self.content else None


class FakeApi:
    """Answers queued responses in order (the last one repeats) and records every request."""

    def __init__(self, *answers: Answer) -> None:
        self.answers = list(answers)
        self.requests: list[Recorded] = []

    def _answer(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(
            Recorded(
                method=request.method,
                url=str(request.url),
                path=request.url.raw_path.decode("ascii"),
                headers=request.headers,
                content=request.read(),
            )
        )
        a = self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]
        if isinstance(a.body, str):
            content = a.body.encode("utf-8")
            ctype = "text/plain; charset=utf-8"
        elif a.body is None:
            content = b""
            ctype = "text/plain"
        else:
            content = json.dumps(a.body).encode("utf-8")
            ctype = "application/json"
        return httpx.Response(a.status, content=content, headers={"content-type": ctype, **a.headers})

    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self._answer)

    def async_transport(self) -> httpx.MockTransport:
        async def handler(request: httpx.Request) -> httpx.Response:
            await request.aread()
            return self._answer(request)

        return httpx.MockTransport(handler)

    @property
    def last(self) -> Recorded:
        return self.requests[-1]


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture
def silent_server() -> Iterator[str]:
    """A local server that accepts connections and never answers (to exercise real timeouts)."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.bind(("127.0.0.1", 0))
    sock.listen(8)
    port = sock.getsockname()[1]
    accepted: list[socket.socket] = []
    stop = threading.Event()

    def loop() -> None:
        sock.settimeout(0.05)
        while not stop.is_set():
            try:
                conn, _ = sock.accept()
                accepted.append(conn)
            except OSError:
                continue

    t = threading.Thread(target=loop, daemon=True)
    t.start()
    try:
        yield f"http://127.0.0.1:{port}"
    finally:
        stop.set()
        t.join()
        for c in accepted:
            c.close()
        sock.close()


@pytest.fixture
def closed_port() -> str:
    """A base URL where nothing listens (connection refused)."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    return f"http://127.0.0.1:{port}"
