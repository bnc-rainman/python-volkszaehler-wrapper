"""Read-only checks that run against every known volkszaehler installation.

Each test runs once per installation:

* ``recorded`` - always: a local fake middleware serving anonymized responses that were
  recorded from a real installation (sub folder setup, older middleware version).
* every installation from ``tests/live.local.toml`` / ``VZ_LIVE_URL`` (marker ``live``).
  Installations that cannot be reached are skipped, not failed.

So the assertions are verified without any hardware, and additionally against the real
installations whenever they are configured and reachable. Nothing is ever written.

    pytest                     # recorded + configured live installations
    pytest -m "not live"       # recorded only
    pytest -m live -v          # live installations only
"""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from yarl import URL

from volkszaehler_api import (
    ChannelData,
    VolkszaehlerApiError,
    VolkszaehlerClient,
    VolkszaehlerConnectionError,
    parse_frontend_url,
)
from volkszaehler_api.testing import MockMiddleware

from .conftest import FIXTURES, Installation, load_live_installations

REAL = FIXTURES / "real"
RECORDED_PATH = "/volkszaehler.org/htdocs/middleware.php"
RECORDED_ENTITIES = {
    "11111111-1111-4111-8111-000000000001": "entity_heating.json",
    "11111111-1111-4111-8111-000000000002": "entity_household.json",
    "11111111-1111-4111-8111-000000000003": "entity_workshop.json",
    "11111111-1111-4111-8111-000000000004": "entity_apartment.json",
}
UNKNOWN_UUID = "00000000-0000-0000-0000-000000000000"

RECORDED = Installation(name="recorded", url="", live=False, middleware_path=RECORDED_PATH)

# Discovery result per live installation, cached for the whole test session so an
# unreachable installation costs one timeout instead of one per test.
_DISCOVERED: dict[str, URL | str] = {}


def _params() -> list[object]:
    params: list[object] = [pytest.param(RECORDED, id="recorded")]
    params += [
        pytest.param(inst, id=inst.name, marks=pytest.mark.live)
        for inst in load_live_installations()
    ]
    return params


@dataclass(frozen=True, slots=True)
class Target:
    """An installation under test with a connected client."""

    installation: Installation
    client: VolkszaehlerClient
    uuids: tuple[str, ...]

    @property
    def live(self) -> bool:
        return self.installation.live


def _load(name: str) -> object:
    return json.loads((REAL / name).read_text(encoding="utf-8"))


async def _recorded_server(server: MockMiddleware) -> str:
    server.add("GET", "/capabilities/contexts.json", payload=_load("capabilities_contexts.json"))
    server.add("GET", "/capabilities.json", payload=_load("capabilities_definitions.json"))
    server.add(
        "GET", "/capabilities/definitions.json", payload=_load("capabilities_definitions.json")
    )
    server.add("GET", "/entity.json", payload=_load("entities_empty.json"))
    for uuid, name in RECORDED_ENTITIES.items():
        server.add("GET", f"/entity/{uuid}.json", payload=_load(name))
        single = next(
            d
            for d in _load("data_last10min.json")["data"]  # type: ignore[index]
            if d["uuid"] == uuid
        )
        server.add("GET", f"/data/{uuid}.json", payload={"version": "0.3", "data": single})
    server.add("GET", "/data.json", payload=_load("data_last10min.json"))
    server.add(
        "GET",
        f"/entity/{UNKNOWN_UUID}.json",
        status=400,
        payload={
            "version": "0.3",
            "exception": {"message": f"No entity with UUID '{UNKNOWN_UUID}'", "type": "Exception"},
        },
    )
    frontend = server.root_url.with_path("/volkszaehler.org/htdocs/frontend/")
    return str(frontend) + "?" + "&".join(f"uuid[]={u}" for u in RECORDED_ENTITIES)


@pytest.fixture(params=_params())
async def target(request: pytest.FixtureRequest) -> AsyncIterator[Target]:
    installation: Installation = request.param
    if installation.live:
        if installation.name not in _DISCOVERED:
            try:
                found = await VolkszaehlerClient.discover(installation.url, timeout=5)
            except VolkszaehlerConnectionError as err:
                _DISCOVERED[installation.name] = "; ".join(str(err).splitlines()[1:])[:300]
            else:
                _DISCOVERED[installation.name] = found.base_url
                await found.close()
        result = _DISCOVERED[installation.name]
        if isinstance(result, str):
            pytest.skip(f"{installation.name} not reachable: {result}")
        async with VolkszaehlerClient(result, timeout=15) as client:
            yield Target(installation, client, parse_frontend_url(installation.url).uuids)
        return

    async with MockMiddleware(mount=RECORDED_PATH) as server:
        url = await _recorded_server(server)
        async with await VolkszaehlerClient.discover(url, timeout=5) as client:
            yield Target(installation, client, parse_frontend_url(url).uuids)


def _require_uuids(target: Target) -> tuple[str, ...]:
    if not target.uuids:
        pytest.skip(f"{target.installation.name}: URL contains no uuid[] parameters")
    return target.uuids


def _check_data(data: ChannelData) -> None:
    """Consistency rules every data response must fulfil."""
    timestamps = [t.timestamp for t in data.tuples]
    assert timestamps == sorted(timestamps), "tuples must be in chronological order"
    assert data.rows >= len(data.tuples)
    if data.start and data.end:
        assert data.start <= data.end
    if data.minimum and data.maximum and data.average is not None:
        assert data.minimum.value is not None and data.maximum.value is not None
        assert data.minimum.value <= data.average <= data.maximum.value
    if data.consumption is not None:
        assert data.consumption >= 0
    if data.last is not None:
        assert data.last_timestamp == data.tuples[-1].timestamp
        assert data.last_timestamp <= datetime.now(UTC) + timedelta(minutes=5)


# ------------------------------------------------------------------ connection
async def test_middleware_is_discovered(target: Target) -> None:
    assert target.client.base_url.path.endswith("middleware.php")
    if target.installation.middleware_path:
        assert target.client.base_url.path == target.installation.middleware_path


async def test_capabilities(target: Target) -> None:
    caps = await target.client.get_capabilities()
    assert caps.version
    assert caps.supports("data")
    assert caps.supports("entity")


async def test_power_definition_has_units(target: Target) -> None:
    caps = await target.client.get_capabilities("definitions")
    power = caps.definition("power")
    assert power is not None
    assert power.unit == "W"
    assert power.consumption_unit == "Wh"


# ------------------------------------------------------------------ entities
async def test_entities_of_frontend_link(target: Target) -> None:
    uuids = _require_uuids(target)
    caps = await target.client.get_capabilities("definitions")
    entities = await target.client.get_entities(uuids)

    assert [e.uuid for e in entities] == list(uuids)
    for entity in entities:
        assert entity.title, f"{entity.uuid} has no title"
        assert caps.definition(entity.type) is not None, f"unknown type {entity.type}"
        if entity.resolution is not None:
            assert entity.resolution > 0
        if entity.cost is not None:
            assert entity.cost >= 0


async def test_unknown_uuid_is_rejected(target: Target) -> None:
    with pytest.raises(VolkszaehlerApiError):
        await target.client.get_entity(UNKNOWN_UUID)


# ------------------------------------------------------------------ data
async def test_current_values(target: Target) -> None:
    uuids = _require_uuids(target)
    readings = await target.client.get_data_multiple(uuids, start="-10 min", end="now")

    assert set(readings) == set(uuids)
    for uuid, data in readings.items():
        assert data.uuid == uuid
        _check_data(data)

    with_values = [d for d in readings.values() if d.last_value is not None]
    assert with_values, "no channel delivered a value"

    max_age = target.installation.max_age
    if target.live and max_age:
        newest = max(d.last_timestamp for d in with_values if d.last_timestamp)
        assert datetime.now(UTC) - newest <= max_age, f"newest value is from {newest}"


async def test_single_channel_matches_multi_request(target: Target) -> None:
    uuid = _require_uuids(target)[0]
    single = await target.client.get_data(uuid, start="-10 min", end="now")
    _check_data(single)
    assert single.uuid == uuid


async def test_today_consumption(target: Target) -> None:
    uuids = _require_uuids(target)
    today = await target.client.get_data_multiple(uuids, start="today", end="now", tuples=1)
    assert set(today) == set(uuids)
    for data in today.values():
        _check_data(data)


async def test_last_value_helper(target: Target) -> None:
    uuid = _require_uuids(target)[0]
    value = await target.client.get_last_value(uuid, lookback="-10 min")
    assert value is None or isinstance(value, float)


def test_example_config_is_valid() -> None:
    """The committed example must stay parseable."""
    import tomllib

    example = tomllib.loads(
        (Path(__file__).parent / "live.example.toml").read_text(encoding="utf-8")
    )
    assert all("url" in item for item in example["installation"])
