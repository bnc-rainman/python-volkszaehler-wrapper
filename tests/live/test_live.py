"""Read-only tests against a REAL installation.

Skipped unless the environment variable ``VZ_LIVE_URL`` is set. It may contain
several URLs separated by ``;`` - typically the frontend URLs from the browser,
which also carry the channel UUIDs. Example (Windows / Anaconda Prompt)::

    set VZ_LIVE_URL=http://vz.example/frontend/?uuid[]=...;http://iot-box.example/volkszaehler.org/htdocs/frontend/?uuid[]=...
    pytest -m live -v

These tests never write to the middleware.
"""

from __future__ import annotations

import os
from collections.abc import AsyncIterator

import pytest

from volkszaehler_api import VolkszaehlerClient, parse_frontend_url

URLS = [u for u in os.environ.get("VZ_LIVE_URL", "").split(";") if u.strip()]

pytestmark = [
    pytest.mark.live,
    pytest.mark.skipif(not URLS, reason="VZ_LIVE_URL not set"),
]


@pytest.fixture(params=URLS or ["unused"])
async def live(
    request: pytest.FixtureRequest,
) -> AsyncIterator[tuple[VolkszaehlerClient, list[str]]]:
    url: str = request.param
    client = await VolkszaehlerClient.discover(url, timeout=15)
    async with client:
        yield client, list(parse_frontend_url(url).uuids)


async def test_capabilities(live: tuple[VolkszaehlerClient, list[str]]) -> None:
    client, _ = live
    caps = await client.get_capabilities()
    assert caps.version
    assert caps.supports("data")


async def test_definitions_contain_units(live: tuple[VolkszaehlerClient, list[str]]) -> None:
    client, _ = live
    caps = await client.get_capabilities("definitions")
    assert caps.definition("power") is not None


async def test_entities(live: tuple[VolkszaehlerClient, list[str]]) -> None:
    client, uuids = live
    if not uuids:
        pytest.skip("URL contains no uuid[] parameters")
    entities = await client.get_entities(uuids)
    assert [e.uuid for e in entities] == uuids
    assert all(e.type for e in entities)


async def test_live_values(live: tuple[VolkszaehlerClient, list[str]]) -> None:
    client, uuids = live
    if not uuids:
        pytest.skip("URL contains no uuid[] parameters")
    readings = await client.get_data_multiple(uuids, start="-15 min", end="now")
    assert set(readings) == set(uuids)
    assert any(r.last_value is not None for r in readings.values())


async def test_today_consumption(live: tuple[VolkszaehlerClient, list[str]]) -> None:
    client, uuids = live
    if not uuids:
        pytest.skip("URL contains no uuid[] parameters")
    data = await client.get_data(uuids[0], start="today", end="now", tuples=1)
    assert data.consumption is None or data.consumption >= 0


async def test_unknown_uuid_raises_not_found(live: tuple[VolkszaehlerClient, list[str]]) -> None:
    from volkszaehler_api import VolkszaehlerApiError

    client, _ = live
    with pytest.raises(VolkszaehlerApiError):
        await client.get_entity("00000000-0000-0000-0000-000000000000")
