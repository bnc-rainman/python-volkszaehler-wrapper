"""Asynchronous client for the volkszaehler.org middleware API.

Design notes (relevant for Home Assistant):

* The client never creates global state. An :class:`aiohttp.ClientSession` can be
  injected (Home Assistant passes its shared session via
  ``async_get_clientsession(hass)``). If none is given, the client creates and
  owns one and closes it in :meth:`VolkszaehlerClient.close`.
* All network I/O goes through a single method, :meth:`VolkszaehlerClient._request`.
  Tests therefore only need to mock HTTP (``aioresponses``) or replace that
  one method.
* All responses are converted into immutable dataclasses (see :mod:`.models`).
"""

from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import Iterable, Mapping, Sequence
from datetime import datetime
from types import TracebackType
from typing import Any, Self

import aiohttp
from yarl import URL

from .const import (
    DEFAULT_MIDDLEWARE_PATH,
    DEFAULT_TIMEOUT,
    USER_AGENT,
    DataOption,
    Group,
    PrognosisPeriod,
)
from .discovery import middleware_candidates
from .exceptions import (
    VolkszaehlerApiError,
    VolkszaehlerConnectionError,
    VolkszaehlerError,
    VolkszaehlerNotFoundError,
    VolkszaehlerResponseError,
    VolkszaehlerTimeoutError,
)
from .models import Capabilities, ChannelData, Entity, Prognosis, datetime_to_ms

_LOGGER = logging.getLogger(__name__)

TimeSpec = datetime | int | float | str
"""A point in time accepted by the middleware.

* :class:`datetime` - converted to milliseconds since epoch (naive = UTC)
* ``int`` / ``float`` - already milliseconds since epoch
* ``str`` - passed through, the middleware understands PHP ``strtotime``
  expressions such as ``"now"``, ``"today"`` or ``"-1 hour"``
"""

Params = list[tuple[str, str]]


def _format_time(value: TimeSpec) -> str:
    if isinstance(value, datetime):
        return str(datetime_to_ms(value))
    if isinstance(value, int | float):
        return str(int(value))
    return value


def _format_value(value: Any) -> str:
    if isinstance(value, bool):
        return "1" if value else "0"
    return str(value)


def _add_list_param(params: Params, name: str, values: Sequence[str]) -> None:
    """Add a parameter that may hold several values (PHP ``name[]=`` syntax)."""
    if len(values) == 1:
        params.append((name, values[0]))
    else:
        params.extend((f"{name}[]", v) for v in values)


class VolkszaehlerClient:
    """Client for one volkszaehler middleware instance.

    Example::

        async with VolkszaehlerClient("http://192.168.1.10/middleware.php") as vz:
            data = await vz.get_data("6f2a...", start="-1 hour")
            print(data.last_value)
    """

    def __init__(
        self,
        url: str | URL,
        *,
        session: aiohttp.ClientSession | None = None,
        timeout: float = DEFAULT_TIMEOUT,
    ) -> None:
        """Create a client.

        :param url: Base URL of the middleware, e.g. ``http://host/middleware.php``
            (or ``http://host:8080`` for a standalone middleware without the
            ``middleware.php`` path).
        :param session: Optional shared aiohttp session. Strongly recommended
            inside Home Assistant.
        :param timeout: Total timeout per request in seconds.
        """
        self._base_url = URL(str(url).rstrip("/"))
        self._session = session
        self._owns_session = session is None
        self._timeout = aiohttp.ClientTimeout(total=timeout)

    # ------------------------------------------------------------------ factory
    @classmethod
    def from_host(
        cls,
        host: str,
        *,
        port: int | None = None,
        tls: bool = False,
        base_path: str = "",
        middleware_path: str = DEFAULT_MIDDLEWARE_PATH,
        session: aiohttp.ClientSession | None = None,
        timeout: float = DEFAULT_TIMEOUT,
    ) -> Self:
        """Build the base URL from its parts.

        :param base_path: Sub folder of the installation, e.g.
            ``/volkszaehler.org/htdocs`` on an IoT box.
        :param middleware_path: Path of the middleware below ``base_path``
            (``""`` for a reverse proxy that serves the middleware at the root).
        """
        path = "/" + "/".join(
            part.strip("/") for part in (base_path, middleware_path) if part.strip("/")
        )
        url = URL.build(
            scheme="https" if tls else "http",
            host=host,
            port=port,
            path=path if path != "/" else "",
        )
        return cls(url, session=session, timeout=timeout)

    @classmethod
    async def discover(
        cls,
        url: str | URL,
        *,
        session: aiohttp.ClientSession | None = None,
        timeout: float = DEFAULT_TIMEOUT,  # noqa: ASYNC109 - per-request timeout of the client
    ) -> Self:
        """Find the middleware for any user input and return a ready client.

        ``url`` may be a host name, the installation's base URL, a sub folder,
        the frontend URL from the browser or the middleware URL itself. Every
        candidate from :func:`~volkszaehler_api.discovery.middleware_candidates`
        is probed with ``capabilities/contexts.json``; the first one answering
        with a valid volkszaehler document wins.

        :raises VolkszaehlerConnectionError: if no candidate answers.
        """
        own_session = session is None
        shared = session or aiohttp.ClientSession(headers={"User-Agent": USER_AGENT})
        errors: list[str] = []
        for candidate in middleware_candidates(url):
            client = cls(candidate, session=shared, timeout=timeout)
            try:
                capabilities = await client.get_capabilities("contexts")
            except VolkszaehlerError as err:
                errors.append(f"{candidate}: {err}")
                continue
            if capabilities.version is None or "data" not in capabilities.contexts:
                errors.append(f"{candidate}: not a volkszaehler middleware")
                continue
            client._owns_session = own_session
            _LOGGER.debug("Discovered middleware at %s", candidate)
            return client

        if own_session:
            await shared.close()
        raise VolkszaehlerConnectionError(
            "No volkszaehler middleware found. Tried:\n" + "\n".join(errors)
        )

    @property
    def base_url(self) -> URL:
        """Base URL all requests are relative to."""
        return self._base_url

    # ------------------------------------------------------------------ lifecycle
    async def close(self) -> None:
        """Close the HTTP session if this client created it."""
        if self._session is not None and self._owns_session:
            await self._session.close()
            self._session = None

    async def __aenter__(self) -> Self:
        """Enter ``async with`` block."""
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        """Close the owned session when leaving the ``async with`` block."""
        await self.close()

    def _get_session(self) -> aiohttp.ClientSession:
        if self._session is None:
            self._session = aiohttp.ClientSession(headers={"User-Agent": USER_AGENT})
            self._owns_session = True
        return self._session

    # ------------------------------------------------------------------ transport
    def _url(self, context: str, uuid: str | None = None) -> URL:
        path = f"{context}/{uuid}.json" if uuid else f"{context}.json"
        return self._base_url / path

    async def _request(
        self,
        method: str,
        context: str,
        uuid: str | None = None,
        *,
        params: Params | None = None,
        json_body: Any = None,
    ) -> Mapping[str, Any]:
        """Perform one HTTP request and return the decoded JSON document.

        This is the only place that touches the network.
        """
        url = self._url(context, uuid)
        _LOGGER.debug("%s %s params=%s", method, url, params)
        try:
            async with self._get_session().request(
                method,
                url,
                params=params,
                json=json_body,
                timeout=self._timeout,
            ) as response:
                status = response.status
                text = await response.text()
        except TimeoutError as err:
            raise VolkszaehlerTimeoutError(f"Timeout while requesting {url}") from err
        except aiohttp.ClientError as err:
            raise VolkszaehlerConnectionError(f"Error requesting {url}: {err}") from err

        try:
            document = json.loads(text) if text else {}
        except json.JSONDecodeError as err:
            raise VolkszaehlerResponseError(
                f"Invalid JSON from {url} (HTTP {status})", status=status
            ) from err

        if not isinstance(document, Mapping):
            raise VolkszaehlerResponseError(f"Unexpected JSON document from {url}", status=status)

        if "exception" in document:
            raise self._api_error(document["exception"], status)

        if status >= 400:
            raise VolkszaehlerResponseError(f"HTTP {status} from {url}", status=status)

        return document

    @staticmethod
    def _api_error(exc: Any, status: int) -> VolkszaehlerApiError:
        info: Mapping[str, Any] = exc if isinstance(exc, Mapping) else {"message": str(exc)}
        message = str(info.get("message", "Unknown middleware error"))
        error_cls = (
            VolkszaehlerNotFoundError
            if message.startswith(("No entity with UUID", "Invalid UUID"))
            else VolkszaehlerApiError
        )
        return error_cls(
            message,
            exception_type=info.get("type"),
            code=info.get("code"),
            status=status,
        )

    # ------------------------------------------------------------------ data
    @staticmethod
    def _data_params(
        start: TimeSpec | None,
        end: TimeSpec | None,
        tuples: int | None,
        group: Group | str | None,
        options: Iterable[DataOption | str] | None,
    ) -> Params:
        params: Params = []
        if start is not None:
            params.append(("from", _format_time(start)))
        if end is not None:
            params.append(("to", _format_time(end)))
        if tuples is not None:
            params.append(("tuples", str(tuples)))
        if group is not None:
            params.append(("group", str(group)))
        if options:
            _add_list_param(params, "options", [str(o) for o in options])
        return params

    async def get_data(
        self,
        uuid: str,
        *,
        start: TimeSpec | None = None,
        end: TimeSpec | None = None,
        tuples: int | None = None,
        group: Group | str | None = None,
        options: Iterable[DataOption | str] | None = None,
    ) -> ChannelData:
        """Read data of one channel or group.

        :param start: Begin of the interval (``from`` parameter).
        :param end: End of the interval (``to`` parameter).
        :param tuples: Maximum number of tuples the server should return.
        :param group: Server-side aggregation (hour, day, ...).
        :param options: Additional interpreter options.
        """
        params = self._data_params(start, end, tuples, group, options)
        document = await self._request("GET", "data", uuid, params=params)
        data = document.get("data")
        if isinstance(data, list):  # defensive: some servers always wrap in a list
            data = data[0] if data else None
        if not isinstance(data, Mapping):
            raise VolkszaehlerResponseError("Response contains no 'data' block")
        return ChannelData.from_api(data)

    async def get_data_multiple(
        self,
        uuids: Sequence[str],
        *,
        start: TimeSpec | None = None,
        end: TimeSpec | None = None,
        tuples: int | None = None,
        group: Group | str | None = None,
        options: Iterable[DataOption | str] | None = None,
    ) -> dict[str, ChannelData]:
        """Read several channels with a single request. Returns ``{uuid: data}``."""
        if not uuids:
            return {}
        params: Params = [("uuid[]", u) for u in uuids]
        params += self._data_params(start, end, tuples, group, options)
        document = await self._request("GET", "data", params=params)
        raw = document.get("data", [])
        items = raw if isinstance(raw, list) else [raw]
        result = [ChannelData.from_api(item) for item in items]
        return {item.uuid: item for item in result}

    async def get_last_value(self, uuid: str, *, lookback: TimeSpec = "-1 hour") -> float | None:
        """Return the newest value of a channel within ``lookback`` (``None`` if no data)."""
        data = await self.get_data(uuid, start=lookback, end="now")
        return data.last_value

    async def add_data(
        self,
        uuid: str,
        value: float,
        *,
        timestamp: TimeSpec | None = None,
    ) -> int:
        """Store one value. Without ``timestamp`` the server uses its current time.

        :returns: number of rows written.
        """
        params: Params = [("value", _format_value(value))]
        if timestamp is not None:
            params.append(("ts", _format_time(timestamp)))
        document = await self._request("POST", "data", uuid, params=params)
        return int(document.get("rows", 0))

    async def add_data_bulk(
        self,
        uuid: str,
        points: Iterable[tuple[TimeSpec, float]],
        *,
        skip_duplicates: bool = False,
    ) -> int:
        """Store several ``(timestamp, value)`` pairs with one request (JSON body).

        :returns: number of rows written.
        """
        body = [[int(_format_time(ts)), value] for ts, value in points]
        if not body:
            return 0
        params: Params = []
        if skip_duplicates:
            params.append(("options", str(DataOption.SKIP_DUPLICATES)))
        document = await self._request("POST", "data", uuid, params=params, json_body=body)
        return int(document.get("rows", 0))

    async def delete_data(
        self,
        uuid: str,
        *,
        start: TimeSpec,
        end: TimeSpec | None = None,
    ) -> int:
        """Delete stored tuples of a channel in the given interval.

        :returns: number of deleted rows.
        """
        params: Params = [("operation", "delete"), ("from", _format_time(start))]
        if end is not None:
            params.append(("to", _format_time(end)))
        document = await self._request("POST", "data", uuid, params=params)
        return int(document.get("rows", 0))

    # ------------------------------------------------------------------ entities
    async def get_entity(self, uuid: str) -> Entity:
        """Read one channel or group including its properties."""
        document = await self._request("GET", "entity", uuid)
        return Entity.from_api(self._require_mapping(document, "entity"))

    async def get_entities(self, uuids: Sequence[str] | None = None) -> list[Entity]:
        """Read several entities, or all *public* entities when ``uuids`` is ``None``.

        Older middleware versions ignore ``uuid[]`` in the entity context and only
        return public entities. Therefore explicit UUIDs are requested one by one
        (concurrently), which works with every version.
        """
        if uuids:
            return list(await asyncio.gather(*(self.get_entity(u) for u in uuids)))
        document = await self._request("GET", "entity")
        return [Entity.from_api(e) for e in document.get("entities", [])]

    async def get_channels(self) -> list[Entity]:
        """Read all public channels."""
        document = await self._request("GET", "channel")
        return [Entity.from_api(e) for e in document.get("channels", [])]

    async def get_groups(self) -> list[Entity]:
        """Read all public groups (aggregators).

        Note: the middleware returns groups under the key ``channels``; both keys
        are accepted for forward compatibility.
        """
        document = await self._request("GET", "group")
        raw = document.get("groups", document.get("channels", []))
        return [Entity.from_api(e) for e in raw]

    async def create_channel(self, entity_type: str, title: str, **properties: Any) -> Entity:
        """Create a new channel, e.g. ``create_channel("power", "Kitchen", resolution=1000)``."""
        params: Params = [("type", entity_type), ("title", title)]
        params += [(k, _format_value(v)) for k, v in properties.items()]
        document = await self._request("POST", "channel", params=params)
        return Entity.from_api(self._require_mapping(document, "entity"))

    async def create_group(self, title: str, **properties: Any) -> Entity:
        """Create a new group (aggregator)."""
        params: Params = [("title", title)]
        params += [(k, _format_value(v)) for k, v in properties.items()]
        document = await self._request("POST", "group", params=params)
        return Entity.from_api(self._require_mapping(document, "entity"))

    async def add_to_group(self, group_uuid: str, child_uuids: Sequence[str]) -> Entity:
        """Add channels or groups to a group."""
        params: Params = [("uuid[]", u) for u in child_uuids]
        document = await self._request("POST", "group", group_uuid, params=params)
        return Entity.from_api(self._require_mapping(document, "entity"))

    async def remove_from_group(self, group_uuid: str, child_uuids: Sequence[str]) -> None:
        """Remove channels or groups from a group (the children are not deleted)."""
        params: Params = [("operation", "delete")] + [("uuid[]", u) for u in child_uuids]
        await self._request("POST", "group", group_uuid, params=params)

    async def edit_entity(self, uuid: str, **properties: Any) -> Entity:
        """Change properties of an entity. An empty string removes a property."""
        params: Params = [("operation", "edit")]
        params += [(k, _format_value(v)) for k, v in properties.items()]
        document = await self._request("POST", "entity", uuid, params=params)
        return Entity.from_api(self._require_mapping(document, "entity"))

    async def delete_entity(self, uuid: str) -> None:
        """Delete an entity.

        **Warning:** for channels this also deletes all stored data.
        """
        await self._request("POST", "entity", uuid, params=[("operation", "delete")])

    # ------------------------------------------------------------------ misc
    async def get_prognosis(
        self,
        uuid: str,
        period: PrognosisPeriod | str = PrognosisPeriod.DAY,
    ) -> Prognosis:
        """Forecast the consumption of the current day/month/year."""
        document = await self._request("GET", "prognosis", uuid, params=[("period", str(period))])
        return Prognosis.from_api(document)

    async def get_capabilities(self, section: str | None = None) -> Capabilities:
        """Read server capabilities (``configuration``, ``definitions``, ``database``, ...)."""
        document = await self._request("GET", "capabilities", section)
        return Capabilities.from_api(document)

    async def get_iot_entities(self, secret: str) -> list[Entity]:
        """Read all entities whose ``owner`` property equals ``secret`` (IoT context)."""
        document = await self._request("GET", "iot", secret)
        return [Entity.from_api(e) for e in document.get("entities", [])]

    async def test_connection(self) -> str | None:
        """Check reachability; returns the API version. Raises on failure.

        Useful for the Home Assistant config flow.
        """
        return (await self.get_capabilities("contexts")).version

    @staticmethod
    def _require_mapping(document: Mapping[str, Any], key: str) -> Mapping[str, Any]:
        value = document.get(key)
        if not isinstance(value, Mapping):
            raise VolkszaehlerResponseError(f"Response contains no '{key}' block")
        return value
