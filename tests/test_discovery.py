"""Tests for URL discovery (sub folders, frontend links, reverse proxies)."""

from __future__ import annotations

from datetime import UTC, datetime

import aiohttp
import pytest

from volkszaehler_api import (
    VolkszaehlerClient,
    VolkszaehlerConnectionError,
    middleware_candidates,
    parse_frontend_url,
)
from volkszaehler_api.testing import MockMiddleware

from .conftest import read_fixture

IOT_PATH = "/volkszaehler.org/htdocs/middleware.php"
IOT_FRONTEND = (
    "http://iot-box.example/volkszaehler.org/htdocs/frontend/?from=1797634800000"
    "&to=1797721200000&uuid[]=11111111-1111-4111-8111-000000000001"
    "&uuid[]=11111111-1111-4111-8111-000000000002"
)


def _strs(value: str) -> list[str]:
    return [str(u) for u in middleware_candidates(value)]


def test_middleware_url_is_used_as_is() -> None:
    assert _strs("http://iot-box.example/volkszaehler.org/htdocs/middleware.php/") == [
        "http://iot-box.example/volkszaehler.org/htdocs/middleware.php"
    ]


def test_middleware_url_with_context_is_cut() -> None:
    assert _strs("http://vz.example/middleware.php/data/abc.json?from=now") == [
        "http://vz.example/middleware.php"
    ]


def test_frontend_url_in_subfolder() -> None:
    assert _strs(IOT_FRONTEND)[0] == (
        "http://iot-box.example/volkszaehler.org/htdocs/middleware.php"
    )


def test_frontend_url_at_root() -> None:
    assert _strs("http://vz.example/frontend/?uuid[]=x")[:2] == [
        "http://vz.example/middleware.php",
        "http://vz.example/middleware",
    ]


def test_plain_host_tries_known_subfolders() -> None:
    candidates = _strs("iot-box.example")
    assert candidates[0] == "http://iot-box.example/middleware.php"
    assert "http://iot-box.example/volkszaehler.org/htdocs/middleware.php" in candidates
    assert candidates[-1] == "http://iot-box.example/"


def test_https_and_port_are_kept() -> None:
    assert _strs("https://vz.example:8443/vz")[0] == "https://vz.example:8443/vz/middleware.php"


def test_parse_frontend_url() -> None:
    link = parse_frontend_url(IOT_FRONTEND)
    assert link.uuids == (
        "11111111-1111-4111-8111-000000000001",
        "11111111-1111-4111-8111-000000000002",
    )
    assert link.start == datetime(2026, 12, 18, 23, 0, tzinfo=UTC)
    assert link.end is not None
    assert str(link.middleware_candidates[0]).endswith(IOT_PATH)


def test_parse_frontend_url_comma_separated_and_without_times() -> None:
    link = parse_frontend_url("vz.example/frontend/?uuid=a,b&uuid=a")
    assert link.uuids == ("a", "b")
    assert link.start is None


def test_from_host_with_base_path() -> None:
    client = VolkszaehlerClient.from_host("iot-box.example", base_path="/volkszaehler.org/htdocs/")
    assert str(client.base_url) == "http://iot-box.example/volkszaehler.org/htdocs/middleware.php"


def test_from_host_reverse_proxy_root() -> None:
    client = VolkszaehlerClient.from_host("vz.example", middleware_path="")
    assert str(client.base_url) == "http://vz.example"


# ------------------------------------------------------------------ discover()
async def test_discover_subfolder_from_frontend_url() -> None:
    async with MockMiddleware(mount=IOT_PATH) as server:
        server.add(
            "GET",
            "/capabilities/contexts.json",
            payload=read_fixture("real/capabilities_contexts.json"),
        )
        frontend = str(server.root_url.with_path("/volkszaehler.org/htdocs/frontend/"))
        async with await VolkszaehlerClient.discover(frontend, timeout=2) as client:
            assert client.base_url == server.url


async def test_discover_subfolder_from_plain_host() -> None:
    async with MockMiddleware(mount=IOT_PATH) as server:
        server.add(
            "GET",
            "/capabilities/contexts.json",
            payload=read_fixture("real/capabilities_contexts.json"),
        )
        async with aiohttp.ClientSession() as session:
            client = await VolkszaehlerClient.discover(str(server.root_url), session=session)
            assert client.base_url == server.url
            await client.close()
            assert not session.closed  # injected session stays open


async def test_discover_rejects_non_volkszaehler_json() -> None:
    async with MockMiddleware() as server:
        server.add("GET", "/capabilities/contexts.json", payload={"hello": "world"})
        with pytest.raises(VolkszaehlerConnectionError, match="not a volkszaehler"):
            await VolkszaehlerClient.discover(str(server.url), timeout=2)


async def test_discover_nothing_found() -> None:
    async with MockMiddleware() as server:  # no routes registered -> 404 everywhere
        with pytest.raises(VolkszaehlerConnectionError, match="Tried"):
            await VolkszaehlerClient.discover(str(server.root_url), timeout=2)
