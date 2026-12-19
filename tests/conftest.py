"""Shared pytest fixtures (comparable to JUnit @BeforeEach / test helpers)."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator, Callable
from pathlib import Path
from typing import Any

import aiohttp
import pytest

from volkszaehler_api import VolkszaehlerClient
from volkszaehler_api.testing import MockMiddleware

FIXTURES = Path(__file__).parent / "fixtures"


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
