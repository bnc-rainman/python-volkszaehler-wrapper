"""Unit tests for the parsing logic - no HTTP involved."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import FrozenInstanceError
from datetime import UTC, datetime
from typing import Any

import pytest

from volkszaehler_api import Capabilities, ChannelData, DataPoint, Entity, Prognosis
from volkszaehler_api.exceptions import VolkszaehlerResponseError
from volkszaehler_api.models import datetime_to_ms, ms_to_datetime


def test_timestamp_roundtrip() -> None:
    dt = datetime(2026, 12, 19, 12, 0, tzinfo=UTC)
    assert ms_to_datetime(datetime_to_ms(dt)) == dt


def test_naive_datetime_is_treated_as_utc() -> None:
    assert datetime_to_ms(datetime(1970, 1, 1, 0, 0, 1)) == 1000


def test_datapoint_without_count() -> None:
    point = DataPoint.from_api([1000, "1.5"])
    assert point.value == 1.5
    assert point.count == 1


@pytest.mark.parametrize("raw", [[], [1], "nope", None])
def test_datapoint_invalid(raw: Any) -> None:
    with pytest.raises(VolkszaehlerResponseError):
        DataPoint.from_api(raw)


def test_datapoint_null_value() -> None:
    assert DataPoint.from_api([1000, None, 0]).value is None


def test_channel_data(load_fixture: Callable[[str], Any]) -> None:
    data = ChannelData.from_api(load_fixture("data_single.json")["data"])

    assert data.uuid == "11111111-2222-3333-4444-555555555555"
    assert data.rows == 9
    assert len(data.tuples) == 3
    assert data.last_value == 1250.0
    assert data.maximum is not None
    assert data.maximum.value == 1250.0
    assert data.minimum is not None
    assert data.minimum.value == 398.25
    assert data.average == pytest.approx(686.917)
    assert data.start == datetime(2025, 12, 19, 10, 39, tzinfo=UTC)


def test_channel_data_empty() -> None:
    data = ChannelData.from_api({"uuid": "x", "from": 0, "to": 0, "tuples": [], "rows": 0})
    assert data.last is None
    assert data.last_value is None
    assert data.start is None


def test_channel_data_requires_uuid() -> None:
    with pytest.raises(VolkszaehlerResponseError, match="uuid"):
        ChannelData.from_api({"tuples": []})


def test_models_are_immutable(load_fixture: Callable[[str], Any]) -> None:
    data = ChannelData.from_api(load_fixture("data_single.json")["data"])
    with pytest.raises(FrozenInstanceError):
        data.uuid = "other"  # type: ignore[misc]


def test_entity_channel(load_fixture: Callable[[str], Any]) -> None:
    entity = Entity.from_api(load_fixture("entity_channel.json")["entity"])
    assert entity.title == "Grid connection"
    assert entity.type == "power"
    assert entity.public is True
    assert entity.resolution == 1000.0
    assert entity.properties["color"] == "#0000ff"
    assert not entity.is_group


def test_entity_group(load_fixture: Callable[[str], Any]) -> None:
    entity = Entity.from_api(load_fixture("entity_group.json")["entity"])
    assert entity.is_group
    assert [c.title for c in entity.children] == ["Kitchen", "Basement"]
    assert entity.children[1].resolution == 75.0


def test_prognosis(load_fixture: Callable[[str], Any]) -> None:
    prognosis = Prognosis.from_api(load_fixture("prognosis.json"))
    assert prognosis.consumption == pytest.approx(312.4)
    assert prognosis.factor == pytest.approx(1.04)
    assert prognosis.reference_consumption == pytest.approx(300.4)
    assert prognosis.start == "01.12.2026"


def test_capabilities(load_fixture: Callable[[str], Any]) -> None:
    caps = Capabilities.from_api(load_fixture("capabilities.json"))
    assert caps.version == "0.3"
    assert "data" in caps.contexts
    assert "json" in caps.formats
    assert caps.entity_definitions == ()
