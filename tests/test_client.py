"""Tests for the HTTP client against the in-process fake middleware."""

from __future__ import annotations

import socket
from datetime import UTC, datetime
from unittest.mock import AsyncMock

import aiohttp
import pytest

from volkszaehler_api import (
    ChannelData,
    DataOption,
    Group,
    VolkszaehlerApi,
    VolkszaehlerApiError,
    VolkszaehlerClient,
    VolkszaehlerConnectionError,
    VolkszaehlerNotFoundError,
    VolkszaehlerResponseError,
    VolkszaehlerTimeoutError,
)
from volkszaehler_api.testing import MockMiddleware

from .conftest import read_fixture

UUID = "11111111-2222-3333-4444-555555555555"
DATA_PATH = f"/data/{UUID}.json"
OK = {"version": "0.3"}


# ------------------------------------------------------------------ construction
def test_from_host_builds_url() -> None:
    client = VolkszaehlerClient.from_host("192.168.1.10", port=8080, tls=True)
    assert str(client.base_url) == "https://192.168.1.10:8080/middleware.php"


def test_from_host_without_middleware_path() -> None:
    client = VolkszaehlerClient.from_host("vz", middleware_path="")
    assert str(client.base_url) == "http://vz"


def test_trailing_slash_is_removed() -> None:
    assert str(VolkszaehlerClient("http://vz/middleware.php/").base_url) == (
        "http://vz/middleware.php"
    )


def test_client_satisfies_protocol() -> None:
    assert isinstance(VolkszaehlerClient("http://vz"), VolkszaehlerApi)


async def test_owned_session_is_created_and_closed(server: MockMiddleware) -> None:
    server.add("GET", DATA_PATH, payload=read_fixture("data_single.json"))
    async with VolkszaehlerClient(server.url) as vz:
        await vz.get_data(UUID)
        session = vz._session
        assert session is not None
    assert session.closed


async def test_injected_session_is_not_closed() -> None:
    async with aiohttp.ClientSession() as session:
        async with VolkszaehlerClient("http://vz", session=session):
            pass
        assert not session.closed


# ------------------------------------------------------------------ data
async def test_get_data(client: VolkszaehlerClient, server: MockMiddleware) -> None:
    server.add("GET", DATA_PATH, payload=read_fixture("data_single.json"))

    data = await client.get_data(
        UUID,
        start=datetime(2026, 1, 1, tzinfo=UTC),
        end="now",
        tuples=100,
        group=Group.HOUR,
        options=[DataOption.EXACT],
    )

    assert isinstance(data, ChannelData)
    assert data.last_value == 1250.0
    request = server.requests[0]
    assert request.method == "GET"
    assert request.params == [
        ("from", "1767225600000"),
        ("to", "now"),
        ("tuples", "100"),
        ("group", "hour"),
        ("options", "exact"),
    ]


async def test_multiple_options_use_array_syntax(
    client: VolkszaehlerClient, server: MockMiddleware
) -> None:
    server.add("GET", DATA_PATH, payload=read_fixture("data_single.json"))
    await client.get_data(UUID, options=["exact", "slow"])
    assert server.requests[0].params == [("options[]", "exact"), ("options[]", "slow")]


async def test_data_wrapped_in_list(client: VolkszaehlerClient, server: MockMiddleware) -> None:
    single = read_fixture("data_single.json")
    server.add("GET", DATA_PATH, payload={"version": "0.3", "data": [single["data"]]})
    assert (await client.get_data(UUID)).uuid == UUID


async def test_get_data_multiple(client: VolkszaehlerClient, server: MockMiddleware) -> None:
    server.add("GET", "/data.json", payload=read_fixture("data_multiple.json"))
    result = await client.get_data_multiple(["a", "b"], start="-1 hour")

    assert set(result) == {
        "aaaaaaaa-0000-0000-0000-000000000001",
        "aaaaaaaa-0000-0000-0000-000000000002",
    }
    assert result["aaaaaaaa-0000-0000-0000-000000000002"].last is None
    assert server.requests[0].params == [("uuid[]", "a"), ("uuid[]", "b"), ("from", "-1 hour")]


async def test_get_data_multiple_empty(client: VolkszaehlerClient) -> None:
    assert await client.get_data_multiple([]) == {}


async def test_get_last_value(client: VolkszaehlerClient, server: MockMiddleware) -> None:
    server.add("GET", DATA_PATH, payload=read_fixture("data_single.json"))
    assert await client.get_last_value(UUID) == 1250.0
    assert server.requests[0].params == [("from", "-1 hour"), ("to", "now")]


async def test_add_data(client: VolkszaehlerClient, server: MockMiddleware) -> None:
    server.add("POST", DATA_PATH, payload={**OK, "rows": 1})
    assert await client.add_data(UUID, 21.5, timestamp=1_700_000_000_000) == 1
    assert server.requests[0].method == "POST"
    assert server.requests[0].params == [("value", "21.5"), ("ts", "1700000000000")]


async def test_add_data_bulk(client: VolkszaehlerClient, server: MockMiddleware) -> None:
    server.add("POST", DATA_PATH, payload={**OK, "rows": 2})
    rows = await client.add_data_bulk(
        UUID,
        [(1000, 1.0), (datetime(1970, 1, 1, 0, 0, 2, tzinfo=UTC), 2.0)],
        skip_duplicates=True,
    )
    assert rows == 2
    assert server.requests[0].json == [[1000, 1.0], [2000, 2.0]]
    assert server.requests[0].params == [("options", "skipduplicates")]


async def test_add_data_bulk_empty(client: VolkszaehlerClient) -> None:
    assert await client.add_data_bulk(UUID, []) == 0


async def test_delete_data(client: VolkszaehlerClient, server: MockMiddleware) -> None:
    server.add("POST", DATA_PATH, payload={**OK, "rows": 5})
    assert await client.delete_data(UUID, start=1000, end=2000) == 5
    assert server.requests[0].params == [("operation", "delete"), ("from", "1000"), ("to", "2000")]


# ------------------------------------------------------------------ entities
async def test_get_entity(client: VolkszaehlerClient, server: MockMiddleware) -> None:
    server.add("GET", f"/entity/{UUID}.json", payload=read_fixture("entity_channel.json"))
    assert (await client.get_entity(UUID)).title == "Grid connection"


async def test_get_entity_without_entity_block(
    client: VolkszaehlerClient, server: MockMiddleware
) -> None:
    server.add("GET", f"/entity/{UUID}.json", payload=OK)
    with pytest.raises(VolkszaehlerResponseError, match="entity"):
        await client.get_entity(UUID)


async def test_get_entities_by_uuid_requests_each_entity(
    client: VolkszaehlerClient, server: MockMiddleware
) -> None:
    for uuid in ("a", "b"):
        server.add(
            "GET", f"/entity/{uuid}.json", payload={**OK, "entity": {"uuid": uuid, "type": "power"}}
        )
    entities = await client.get_entities(["a", "b"])
    assert [e.uuid for e in entities] == ["a", "b"]
    assert sorted(r.path for r in server.requests) == ["/entity/a.json", "/entity/b.json"]


async def test_get_public_entities(client: VolkszaehlerClient, server: MockMiddleware) -> None:
    server.add("GET", "/entity.json", payload={**OK, "entities": [{"uuid": "a", "type": "power"}]})
    assert [e.uuid for e in await client.get_entities()] == ["a"]


async def test_get_channels(client: VolkszaehlerClient, server: MockMiddleware) -> None:
    server.add("GET", "/channel.json", payload=read_fixture("channels.json"))
    assert [c.type for c in await client.get_channels()] == ["power", "gas"]


async def test_get_groups_accepts_channels_key(
    client: VolkszaehlerClient, server: MockMiddleware
) -> None:
    server.add("GET", "/group.json", payload={**OK, "channels": [{"uuid": "g", "type": "group"}]})
    assert (await client.get_groups())[0].is_group


async def test_create_channel(client: VolkszaehlerClient, server: MockMiddleware) -> None:
    server.add(
        "POST",
        "/channel.json",
        payload={**OK, "entity": {"uuid": "new", "type": "power", "title": "Test"}},
    )
    entity = await client.create_channel("power", "Test", resolution=1000, public=True)
    assert entity.uuid == "new"
    assert server.requests[0].params == [
        ("type", "power"),
        ("title", "Test"),
        ("resolution", "1000"),
        ("public", "1"),
    ]


async def test_create_group(client: VolkszaehlerClient, server: MockMiddleware) -> None:
    server.add(
        "POST",
        "/group.json",
        payload={**OK, "entity": {"uuid": "g", "type": "group", "title": "House"}},
    )
    assert (await client.create_group("House")).title == "House"


async def test_group_membership(client: VolkszaehlerClient, server: MockMiddleware) -> None:
    server.add("POST", "/group/g.json", payload={**OK, "entity": {"uuid": "g", "type": "group"}})
    server.add("POST", "/group/g.json", payload=OK)

    await client.add_to_group("g", ["a"])
    await client.remove_from_group("g", ["a"])

    assert server.requests[0].params == [("uuid[]", "a")]
    assert server.requests[1].params == [("operation", "delete"), ("uuid[]", "a")]


async def test_edit_and_delete_entity(client: VolkszaehlerClient, server: MockMiddleware) -> None:
    path = f"/entity/{UUID}.json"
    server.add(
        "POST", path, payload={**OK, "entity": {"uuid": UUID, "type": "power", "title": "New"}}
    )
    server.add("POST", path, payload=OK)

    assert (await client.edit_entity(UUID, title="New")).title == "New"
    await client.delete_entity(UUID)

    assert server.requests[0].params == [("operation", "edit"), ("title", "New")]
    assert server.requests[1].params == [("operation", "delete")]


# ------------------------------------------------------------------ misc contexts
async def test_get_prognosis(client: VolkszaehlerClient, server: MockMiddleware) -> None:
    server.add("GET", f"/prognosis/{UUID}.json", payload=read_fixture("prognosis.json"))
    prognosis = await client.get_prognosis(UUID, "month")
    assert prognosis.consumption == pytest.approx(312.4)
    assert server.requests[0].params == [("period", "month")]


async def test_test_connection(client: VolkszaehlerClient, server: MockMiddleware) -> None:
    server.add("GET", "/capabilities/contexts.json", payload=read_fixture("capabilities.json"))
    assert await client.test_connection() == "0.3"


async def test_get_iot_entities(client: VolkszaehlerClient, server: MockMiddleware) -> None:
    server.add(
        "GET", "/iot/secret.json", payload={**OK, "entities": [{"uuid": "x", "type": "power"}]}
    )
    assert len(await client.get_iot_entities("secret")) == 1


# ------------------------------------------------------------------ error handling
async def test_api_error_not_found(client: VolkszaehlerClient, server: MockMiddleware) -> None:
    server.add("GET", DATA_PATH, status=400, payload=read_fixture("error_invalid_uuid.json"))
    with pytest.raises(VolkszaehlerNotFoundError) as exc_info:
        await client.get_data(UUID)
    assert exc_info.value.status == 400
    assert exc_info.value.exception_type == "Exception"


async def test_api_error_generic(client: VolkszaehlerClient, server: MockMiddleware) -> None:
    server.add(
        "GET",
        DATA_PATH,
        status=400,
        payload={**OK, "exception": {"message": "From is larger than to"}},
    )
    with pytest.raises(VolkszaehlerApiError, match="larger") as exc_info:
        await client.get_data(UUID)
    assert not isinstance(exc_info.value, VolkszaehlerNotFoundError)


async def test_api_error_as_plain_string(
    client: VolkszaehlerClient, server: MockMiddleware
) -> None:
    server.add("GET", DATA_PATH, status=500, payload={**OK, "exception": "boom"})
    with pytest.raises(VolkszaehlerApiError, match="boom"):
        await client.get_data(UUID)


async def test_invalid_json(client: VolkszaehlerClient, server: MockMiddleware) -> None:
    server.add("GET", DATA_PATH, status=500, body="<html>Fatal error</html>")
    with pytest.raises(VolkszaehlerResponseError) as exc_info:
        await client.get_data(UUID)
    assert exc_info.value.status == 500


async def test_http_error_without_exception_block(
    client: VolkszaehlerClient, server: MockMiddleware
) -> None:
    server.add("GET", DATA_PATH, status=503, payload=OK)
    with pytest.raises(VolkszaehlerResponseError, match="503"):
        await client.get_data(UUID)


async def test_missing_data_block(client: VolkszaehlerClient, server: MockMiddleware) -> None:
    server.add("GET", DATA_PATH, payload=OK)
    with pytest.raises(VolkszaehlerResponseError, match="data"):
        await client.get_data(UUID)


async def test_non_object_json(client: VolkszaehlerClient, server: MockMiddleware) -> None:
    server.add("GET", DATA_PATH, body="[1, 2]")
    with pytest.raises(VolkszaehlerResponseError):
        await client.get_data(UUID)


async def test_timeout(server: MockMiddleware) -> None:
    server.add("GET", DATA_PATH, payload=OK, delay=0.5)
    async with VolkszaehlerClient(server.url, timeout=0.1) as vz:
        with pytest.raises(VolkszaehlerTimeoutError):
            await vz.get_data(UUID)


async def test_connection_error() -> None:
    with socket.socket() as sock:  # find a free port with nothing listening on it
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    async with VolkszaehlerClient(f"http://127.0.0.1:{port}") as vz:
        with pytest.raises(VolkszaehlerConnectionError):
            await vz.get_data(UUID)


async def test_mock_server_unknown_route(client: VolkszaehlerClient) -> None:
    with pytest.raises(VolkszaehlerApiError, match="Unknown route"):
        await client.get_channels()


# ------------------------------------------------------------------ mocking pattern
async def test_consumer_code_can_use_a_mock() -> None:
    """Shows how a Home Assistant integration can mock the whole client."""
    api = AsyncMock(spec=VolkszaehlerClient)
    api.get_last_value.return_value = 42.0

    async def consumer(vz: VolkszaehlerApi | VolkszaehlerClient) -> float | None:
        assert isinstance(vz, VolkszaehlerClient)
        return await vz.get_last_value("x")

    assert await consumer(api) == 42.0
    api.get_last_value.assert_awaited_once_with("x")
