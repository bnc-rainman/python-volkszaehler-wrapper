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
    "11111111-1111-4111-8111-000000000001": "entity_heizung.json",
    "11111111-1111-4111-8111-000000000002": "entity_haushalt.json",
    "11111111-1111-4111-8111-000000000003": "entity_werkstatt.json",
    "11111111-1111-4111-8111-000000000004": "entity_wohnung.json",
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
            "S0_Heizung",
            "S0_Haushalt",
            "S0_Werkstatt",
            "V_Wohnung",
        ]

        # 5. one request for all live values
        readings = await vz.get_data_multiple(link.uuids, start="-10 min", end="now")
        assert set(readings) == set(UUIDS)


async def test_entity_attributes(iot_box: MockMiddleware) -> None:
    async with VolkszaehlerClient(iot_box.url) as vz:
        heizung = await vz.get_entity(UUIDS[0])
    assert heizung.type == "power"
    assert heizung.description == "Heizung"
    assert heizung.color == "#f9b400"
    assert heizung.resolution == 2000
    assert heizung.cost == pytest.approx(0.0003)
    assert heizung.active
    assert not heizung.public
    assert heizung.properties["style"] == "lines"


async def test_live_values(iot_box: MockMiddleware) -> None:
    async with VolkszaehlerClient(iot_box.url) as vz:
        readings = await vz.get_data_multiple(UUIDS, start="-10 min", end="now")
    werkstatt = readings["11111111-1111-4111-8111-000000000003"]
    assert werkstatt.last_value == 1680
    assert werkstatt.maximum is not None and werkstatt.maximum.value == 4320
    assert werkstatt.average == pytest.approx(2869.091)
    assert werkstatt.consumption == 526  # Wh within the interval
    assert werkstatt.rows == 23
    assert len(werkstatt.tuples) == 22  # first row only marks the interval start
    assert werkstatt.last_timestamp is not None


def test_day_values_with_aggregated_tuples() -> None:
    from volkszaehler_api import ChannelData

    raw = read_fixture("real/data_day_tuples6.json")["data"]
    day = {d.uuid: d for d in (ChannelData.from_api(x) for x in raw)}
    heizung = day["11111111-1111-4111-8111-000000000001"]
    assert heizung.consumption == 3710
    assert all(t.count == 351 for t in heizung.tuples)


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
