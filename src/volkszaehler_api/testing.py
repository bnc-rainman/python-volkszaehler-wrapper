"""Test helper: an in-process fake volkszaehler middleware.

Instead of patching aiohttp internals (fragile across aiohttp versions), the
fake starts a real local HTTP server with canned responses and records every
request it receives. The client under test talks real HTTP to it.

It is part of the package so that downstream projects (e.g. the Home Assistant
integration) can reuse it in their own tests::

    async with MockMiddleware() as vz_server:
        vz_server.add("GET", "/data/<uuid>.json", payload={...})
        client = VolkszaehlerClient(vz_server.url)
        ...
        assert vz_server.requests[0].params == [("from", "now")]
"""

from __future__ import annotations

import asyncio
import json
from collections import defaultdict, deque
from dataclasses import dataclass, field
from types import TracebackType
from typing import Any, Self

from aiohttp import web
from aiohttp.test_utils import TestServer
from yarl import URL

MIDDLEWARE_PATH = "/middleware.php"


@dataclass(frozen=True, slots=True)
class RecordedRequest:
    """A request as received by the fake server."""

    method: str
    path: str
    """Path relative to the middleware base URL, e.g. ``/data/<uuid>.json``."""
    params: list[tuple[str, str]]
    json: Any = None


@dataclass(slots=True)
class _CannedResponse:
    status: int = 200
    body: str = ""
    delay: float = 0.0
    content_type: str = "application/json"


@dataclass
class MockMiddleware:
    """In-process fake of the volkszaehler middleware.

    :param mount: Path the middleware is served under, e.g.
        ``/volkszaehler.org/htdocs/middleware.php`` to simulate an IoT box.
    """

    mount: str = MIDDLEWARE_PATH
    requests: list[RecordedRequest] = field(default_factory=list)
    _routes: dict[tuple[str, str], deque[_CannedResponse]] = field(
        default_factory=lambda: defaultdict(deque)
    )
    _server: TestServer | None = None

    # ------------------------------------------------------------------ setup
    def add(
        self,
        method: str,
        path: str,
        *,
        payload: Any = None,
        body: str | None = None,
        status: int = 200,
        delay: float = 0.0,
    ) -> None:
        """Register a response for ``method`` + ``path``.

        Several registrations for the same route are returned in order; the
        last one is repeated afterwards.

        :param payload: Object that is sent as JSON.
        :param body: Raw response body (use for invalid JSON / HTML errors).
        :param delay: Seconds to wait before answering (to provoke timeouts).
        """
        text = body if body is not None else json.dumps(payload if payload is not None else {})
        content_type = "application/json" if body is None else "text/plain"
        self._routes[(method.upper(), path)].append(
            _CannedResponse(status=status, body=text, delay=delay, content_type=content_type)
        )

    @property
    def url(self) -> URL:
        """Base URL to pass to :class:`~volkszaehler_api.VolkszaehlerClient`."""
        if self._server is None:
            raise RuntimeError("MockMiddleware is not started")
        return self._server.make_url(self.mount)

    @property
    def root_url(self) -> URL:
        """URL of the server root (as a user would type the host)."""
        if self._server is None:
            raise RuntimeError("MockMiddleware is not started")
        return self._server.make_url("/")

    # ------------------------------------------------------------------ lifecycle
    async def start(self) -> None:
        """Start the local HTTP server on a free port."""
        app = web.Application()
        app.router.add_route("*", self.mount.rstrip("/") + "/{tail:.*}", self._handle)
        self._server = TestServer(app)
        await self._server.start_server()

    async def close(self) -> None:
        """Stop the server."""
        if self._server is not None:
            await self._server.close()
            self._server = None

    async def __aenter__(self) -> Self:
        """Start the server when entering ``async with``."""
        await self.start()
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        """Stop the server when leaving ``async with``."""
        await self.close()

    # ------------------------------------------------------------------ handler
    async def _handle(self, request: web.Request) -> web.Response:
        path = "/" + request.match_info["tail"]
        raw = await request.text()
        body: Any = None
        if raw:
            try:
                body = json.loads(raw)
            except json.JSONDecodeError:
                body = raw
        self.requests.append(
            RecordedRequest(
                method=request.method,
                path=path,
                params=list(request.query.items()),
                json=body,
            )
        )

        queue = self._routes.get((request.method, path))
        if not queue:
            return web.json_response(
                {"version": "0.3", "exception": {"message": f"Unknown route: {path}"}},
                status=404,
            )
        canned = queue.popleft() if len(queue) > 1 else queue[0]
        if canned.delay:
            await asyncio.sleep(canned.delay)
        return web.Response(
            status=canned.status, text=canned.body, content_type=canned.content_type
        )
