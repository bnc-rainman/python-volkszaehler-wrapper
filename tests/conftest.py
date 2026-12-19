"""Shared pytest fixtures."""

from __future__ import annotations

import json
import os
import tomllib
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path
from typing import Any

import aiohttp
import pytest

from volkszaehler_api import VolkszaehlerClient
from volkszaehler_api.testing import MockMiddleware

FIXTURES = Path(__file__).parent / "fixtures"
LIVE_CONFIG = Path(__file__).parent / "live.local.toml"


def read_fixture(name: str) -> Any:
    """Load a JSON file from tests/fixtures."""
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


@pytest.fixture
def load_fixture() -> Callable[[str], Any]:
    """Fixture variant of :func:`read_fixture`."""
    return read_fixture


@pytest.fixture
async def server() -> AsyncIterator[MockMiddleware]:
    """A fake volkszaehler middleware running on localhost."""
    async with MockMiddleware() as fake:
        yield fake


@pytest.fixture
async def client(server: MockMiddleware) -> AsyncIterator[VolkszaehlerClient]:
    """Client with an injected session, exactly like Home Assistant would do it."""
    async with aiohttp.ClientSession() as session:
        yield VolkszaehlerClient(server.url, session=session, timeout=2)


# ---------------------------------------------------------------- live installations
@dataclass(frozen=True, slots=True)
class Installation:
    """A middleware the installation tests run against."""

    name: str
    url: str
    live: bool = True
    middleware_path: str | None = None
    max_age: timedelta | None = None


def load_live_installations() -> list[Installation]:
    """Read real installations from ``tests/live.local.toml`` and ``VZ_LIVE_URL``.

    * ``tests/live.local.toml`` (git-ignored, see ``tests/live.example.toml``)
    * ``VZ_LIVE_CONFIG``: path to another TOML file in the same format
    * ``VZ_LIVE_URL``: one or more frontend URLs separated by ``;``
    """
    result: list[Installation] = []
    config_path = Path(os.environ.get("VZ_LIVE_CONFIG", LIVE_CONFIG))
    if config_path.is_file():
        config = tomllib.loads(config_path.read_text(encoding="utf-8"))
        for index, item in enumerate(config.get("installation", []), start=1):
            minutes = item.get("max_age_minutes")
            result.append(
                Installation(
                    name=str(item.get("name", f"live{index}")),
                    url=str(item["url"]),
                    middleware_path=item.get("middleware_path"),
                    max_age=timedelta(minutes=minutes) if minutes else None,
                )
            )
    for index, url in enumerate(os.environ.get("VZ_LIVE_URL", "").split(";"), start=1):
        if url.strip():
            result.append(Installation(name=f"env{index}", url=url.strip()))
    return result
