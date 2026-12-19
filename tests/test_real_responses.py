"""Replay of real (anonymized) responses recorded from an existing installation.

Scenario: IoT box with the middleware in a sub folder and an older middleware
version (no prognosis/iot context, entity context ignores ``uuid[]``).
"""

from __future__ import annotations

from collections.abc import AsyncIterator

import pytest

from volkszaehler_api import VolkszaehlerClient, parse_frontend_url
from volkszaehler_api.testing import MockMiddleware

from .conftest import read_fixture

IOT_PATH = "/volkszaehler.org/htdocs/middleware.php"
ENTITY_FILES = {
    "11111111-1111-4111-8111-000000000001": "entity_heating.json",
    "11111111-1111-4111-8111-000000000002": "entity_household.json",
    "11111111-1111-4111-8111-000000000003": "entity_workshop.json",
    "11111111-1111-4111-8111-000000000004": "entity_apartment.json",
}
UUIDS = list(ENTITY_FILES)


@pytest.fixture
async def iot_box() -> AsyncIterator[MockMiddleware]:
    async with MockMiddleware(mount=IOT_PATH) as server:
        server.add(
            "GET",
            "/capabilities/contexts.json",
            payload=read_fixture("real/capabilities_contexts.json"),
        )
        server.add(
            "GET",
            "/capabilities/definitions.json",
            payload=read_fixture("real/capabilities_definitions.json"),
        )
        server.add("GET", "/entity.json", payload=read_fixture("real/entities_empty.json"))
        server.add("GET", "/channel.json", payload={"version": "0.3", "channels": []})
        for uuid, name in ENTITY_FILES.items():
            server.add("GET", f"/entity/{uuid}.json", payload=read_fixture(f"real/{name}"))
        server.add("GET", "/data.json", payload=read_fixture("real/data_last10min.json"))
        yield server


async def test_full_setup_flow_like_home_assistant(iot_box: MockMiddleware) -> None:
    # 1. user pastes the frontend URL from the browser
    frontend = (
        str(iot_box.root_url.with_path("/volkszaehler.org/htdocs/frontend/"))
        + "?"
        + "&".join(f"uuid[]={u}" for u in UUIDS)
    )
    link = parse_frontend_url(frontend)
    assert list(link.uuids) == UUIDS

    async with await VolkszaehlerClient.discover(frontend, timeout=2) as vz:
        # 2. middleware found in the sub folder
        assert vz.base_url.path == IOT_PATH

        # 3. older version: no prognosis, channel list empty (nothing public)
        caps = await vz.get_capabilities("definitions")
        assert caps.definition("power") is not None
        assert await vz.get_channels() == []

        # 4. entities are read one by one -> works despite old version
        entities = await vz.get_entities(link.uuids)
        assert [e.title for e in entities] == [
            "S0_Heating",
            "S0_Household",
            "S0_Workshop",
            "V_Apartment",
        ]

        # 5. one request for all live values
        readings = await vz.get_data_multiple(link.uuids, start="-10 min", end="now")
        assert set(readings) == set(UUIDS)


async def test_entity_attributes(iot_box: MockMiddleware) -> None:
    async with VolkszaehlerClient(iot_box.url) as vz:
        heating = await vz.get_entity(UUIDS[0])
    assert heating.type == "power"
    assert heating.description == "Heating"
    assert heating.color == "#f9b400"
    assert heating.resolution == 2000
    assert heating.cost == pytest.approx(0.0003)
    assert heating.active
    assert not heating.public
    assert heating.properties["style"] == "lines"


async def test_live_values(iot_box: MockMiddleware) -> None:
    async with VolkszaehlerClient(iot_box.url) as vz:
        readings = await vz.get_data_multiple(UUIDS, start="-10 min", end="now")
    workshop = readings["11111111-1111-4111-8111-000000000003"]
    assert workshop.last_value == 1680
    assert workshop.maximum is not None and workshop.maximum.value == 4320
    assert workshop.average == pytest.approx(2869.091)
    assert workshop.consumption == 526  # Wh within the interval
    assert workshop.rows == 23
    assert len(workshop.tuples) == 22  # first row only marks the interval start
    assert workshop.last_timestamp is not None


def test_day_values_with_aggregated_tuples() -> None:
    from volkszaehler_api import ChannelData

    raw = read_fixture("real/data_day_tuples6.json")["data"]
    day = {d.uuid: d for d in (ChannelData.from_api(x) for x in raw)}
    heating = day["11111111-1111-4111-8111-000000000001"]
    assert heating.consumption == 3710
    assert all(t.count == 351 for t in heating.tuples)


def test_definitions_give_units() -> None:
    from volkszaehler_api import Capabilities

    caps = Capabilities.from_api(read_fixture("real/capabilities_definitions.json"))
    power = caps.definition("power")
    assert power is not None
    assert (power.unit, power.consumption_unit, power.has_consumption) == ("W", "Wh", True)
    assert power.interpreter == "MeterInterpreter"
    flow = caps.definition("flow")
    assert flow is not None and flow.consumption_unit == "m³"
    group = caps.definition("group")
    assert group is not None and group.is_group and group.consumption_unit is None
    assert caps.definition("unknown") is None
    assert not caps.supports("prognosis")
    assert caps.supports("data")
