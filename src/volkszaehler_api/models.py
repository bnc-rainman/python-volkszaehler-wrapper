"""Immutable, typed data models for middleware responses.

The middleware returns loosely structured JSON. Instead of handing raw ``dict``
objects to callers, every response is converted into a frozen dataclass:

* attribute access is type-checked by mypy / your IDE,
* objects are immutable (safe to share between Home Assistant entities),
* parsing lives in one place (``from_api``) and is unit tested on its own,
* unknown fields are kept in ``extra`` / ``properties`` so nothing gets lost
  when the server adds new fields.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Self

from .exceptions import VolkszaehlerResponseError

JsonDict = Mapping[str, Any]


# --------------------------------------------------------------------- helpers
def ms_to_datetime(value: float | int) -> datetime:
    """Convert a middleware timestamp (milliseconds since epoch) to aware UTC."""
    return datetime.fromtimestamp(float(value) / 1000.0, tz=UTC)


def datetime_to_ms(value: datetime) -> int:
    """Convert a datetime to milliseconds since epoch.

    Naive datetimes are interpreted as UTC to avoid silent local-time surprises.
    """
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return round(value.timestamp() * 1000)


def _opt_float(value: Any) -> float | None:
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError) as err:
        raise VolkszaehlerResponseError(f"Expected a number, got {value!r}") from err


def _require(data: JsonDict, key: str, context: str) -> Any:
    try:
        return data[key]
    except (KeyError, TypeError) as err:
        raise VolkszaehlerResponseError(f"Missing field '{key}' in {context}") from err


# --------------------------------------------------------------------- data
@dataclass(frozen=True, slots=True)
class DataPoint:
    """One tuple of a data response: ``[timestamp, value, count]``."""

    timestamp: datetime
    value: float | None
    count: int = 1

    @classmethod
    def from_api(cls, raw: Sequence[Any]) -> Self:
        """Parse ``[ts_ms, value, count]`` (count is optional)."""
        if isinstance(raw, str | bytes) or not isinstance(raw, Sequence) or len(raw) < 2:
            raise VolkszaehlerResponseError(f"Invalid tuple: {raw!r}")
        try:
            timestamp = ms_to_datetime(raw[0])
            count = int(raw[2]) if len(raw) > 2 and raw[2] is not None else 1
        except (TypeError, ValueError, OverflowError) as err:
            raise VolkszaehlerResponseError(f"Invalid tuple: {raw!r}") from err
        return cls(timestamp=timestamp, value=_opt_float(raw[1]), count=count)


@dataclass(frozen=True, slots=True)
class ChannelData:
    """Result of a ``/data/<uuid>.json`` request for one channel or group."""

    uuid: str
    start: datetime | None
    end: datetime | None
    rows: int
    tuples: tuple[DataPoint, ...] = ()
    minimum: DataPoint | None = None
    maximum: DataPoint | None = None
    average: float | None = None
    consumption: float | None = None

    @property
    def last(self) -> DataPoint | None:
        """Most recent tuple, or ``None`` if the interval contained no data."""
        return self.tuples[-1] if self.tuples else None

    @property
    def last_timestamp(self) -> datetime | None:
        """Timestamp of :attr:`last` (useful to detect stale channels)."""
        return self.last.timestamp if self.last else None

    @property
    def last_value(self) -> float | None:
        """Convenience accessor for the value of :attr:`last`."""
        return self.last.value if self.last else None

    @classmethod
    def from_api(cls, data: JsonDict) -> Self:
        """Parse one element of the ``data`` block."""
        uuid = _require(data, "uuid", "data block")
        start = data.get("from")
        end = data.get("to")
        min_raw = data.get("min")
        max_raw = data.get("max")
        return cls(
            uuid=str(uuid),
            start=ms_to_datetime(start) if start else None,
            end=ms_to_datetime(end) if end else None,
            rows=int(data.get("rows", 0)),
            tuples=tuple(DataPoint.from_api(t) for t in data.get("tuples", ())),
            minimum=DataPoint.from_api(min_raw) if min_raw else None,
            maximum=DataPoint.from_api(max_raw) if max_raw else None,
            average=_opt_float(data.get("average")),
            consumption=_opt_float(data.get("consumption")),
        )


# --------------------------------------------------------------------- entities
_ENTITY_CORE_KEYS = frozenset({"uuid", "type", "title", "children"})


@dataclass(frozen=True, slots=True)
class Entity:
    """A channel or group (aggregator) as returned by the entity contexts.

    ``properties`` holds every additional property the server sends
    (``public``, ``color``, ``resolution``, ``cost``, ...). Typed shortcuts for
    the most common ones are available as properties.
    """

    uuid: str
    type: str
    title: str | None = None
    properties: Mapping[str, Any] = field(default_factory=dict)
    children: tuple[Entity, ...] = ()

    @property
    def is_group(self) -> bool:
        """``True`` for aggregators (groups), which may contain children."""
        return self.type == "group" or bool(self.children)

    @property
    def public(self) -> bool:
        """Whether the entity is listed publicly."""
        return bool(self.properties.get("public", False))

    @property
    def resolution(self) -> float | None:
        """Meter resolution (impulses per kWh / unit), if configured."""
        return _opt_float(self.properties.get("resolution"))

    @property
    def description(self) -> str | None:
        """Free text description."""
        value = self.properties.get("description")
        return str(value) if value is not None else None

    @property
    def color(self) -> str | None:
        """Chart color in the frontend, e.g. ``#f9b400``."""
        value = self.properties.get("color")
        return str(value) if value is not None else None

    @property
    def cost(self) -> float | None:
        """Price per consumption unit as configured (e.g. EUR per **Wh** for power)."""
        return _opt_float(self.properties.get("cost"))

    @property
    def active(self) -> bool:
        """Whether the channel is active (missing property means active)."""
        return bool(self.properties.get("active", True))

    @classmethod
    def from_api(cls, data: JsonDict) -> Self:
        """Parse an entity object (recursively for groups)."""
        return cls(
            uuid=str(_require(data, "uuid", "entity")),
            type=str(_require(data, "type", "entity")),
            title=data.get("title"),
            properties={k: v for k, v in data.items() if k not in _ENTITY_CORE_KEYS},
            children=tuple(cls.from_api(c) for c in data.get("children", ())),
        )


# --------------------------------------------------------------------- prognosis
@dataclass(frozen=True, slots=True)
class Prognosis:
    """Result of the ``/prognosis/<uuid>.json`` context.

    Date fields are kept as strings because the middleware formats them in its
    local time zone (``d.m.Y`` or ``d.m.Y H:i:s``) without offset information.
    """

    start: str
    end: str
    consumption: float | None
    factor: float | None
    current_partial_consumption: float | None
    reference_partial_consumption: float | None
    reference_consumption: float | None

    @classmethod
    def from_api(cls, data: JsonDict) -> Self:
        """Parse the top-level document of a prognosis response."""
        prog = _require(data, "prognosis", "prognosis response")
        periods = data.get("periods", {})
        current = periods.get("current", {})
        reference = periods.get("reference", {})
        return cls(
            start=str(prog.get("from", "")),
            end=str(prog.get("to", "")),
            consumption=_opt_float(prog.get("consumption")),
            factor=_opt_float(prog.get("factor")),
            current_partial_consumption=_opt_float(current.get("partial_consumption")),
            reference_partial_consumption=_opt_float(reference.get("partial_consumption")),
            reference_consumption=_opt_float(reference.get("consumption")),
        )


# --------------------------------------------------------------------- capabilities
@dataclass(frozen=True, slots=True)
class EntityDefinition:
    """Description of an entity type (``power``, ``gas``, ``group``, ...).

    Comes from ``capabilities/definitions.json`` and tells e.g. which unit the
    values of a channel type have - important for Home Assistant sensors.
    """

    name: str
    unit: str | None
    has_consumption: bool
    interpreter: str | None
    is_group: bool
    translations: Mapping[str, str] = field(default_factory=dict)

    @property
    def consumption_unit(self) -> str | None:
        """Unit of the ``consumption`` value (e.g. ``Wh`` for ``W``).

        The middleware integrates power over hours, so a rate unit ``X/h``
        becomes ``X`` and a power unit ``W`` becomes ``Wh``.
        """
        if not self.has_consumption or not self.unit:
            return None
        if self.unit.endswith("/h"):
            return self.unit[:-2]
        return self.unit + "h"

    @classmethod
    def from_api(cls, data: JsonDict) -> Self:
        """Parse one element of ``definitions.entities``."""
        interpreter = data.get("interpreter")
        model = str(data.get("model") or "")
        return cls(
            name=str(_require(data, "name", "entity definition")),
            unit=data.get("unit"),
            has_consumption=bool(data.get("hasConsumption", False)),
            interpreter=str(interpreter).rsplit("\\", 1)[-1] if interpreter else None,
            is_group=model.endswith("Aggregator"),
            translations=dict(data.get("translation") or {}),
        )


@dataclass(frozen=True, slots=True)
class Capabilities:
    """Server information from ``/capabilities.json``.

    The structure differs between middleware versions and requested sections,
    therefore only the API ``version`` is typed and the rest is exposed as ``raw``
    with a few convenience accessors.
    """

    version: str | None
    raw: Mapping[str, Any]

    @property
    def contexts(self) -> tuple[str, ...]:
        """API contexts offered by the server (``data``, ``channel``, ...)."""
        return tuple(self.raw.get("contexts", ()))

    @property
    def formats(self) -> tuple[str, ...]:
        """Output formats offered by the server (``json``, ``csv``, ...)."""
        return tuple(self.raw.get("formats", ()))

    def supports(self, context: str) -> bool:
        """Whether the server offers a context (older versions lack ``prognosis``/``iot``)."""
        return context in self.contexts

    @property
    def entity_definitions(self) -> tuple[EntityDefinition, ...]:
        """Definitions of the available entity types (``power``, ``gas``, ...)."""
        definitions = self.raw.get("definitions", {})
        if not isinstance(definitions, Mapping):
            return ()
        return tuple(EntityDefinition.from_api(d) for d in definitions.get("entities", ()))

    def definition(self, entity_type: str) -> EntityDefinition | None:
        """Look up the definition for an entity type such as ``power``."""
        return next((d for d in self.entity_definitions if d.name == entity_type), None)

    @classmethod
    def from_api(cls, document: JsonDict) -> Self:
        """Parse the full response document."""
        return cls(
            version=document.get("version"),
            raw=dict(document.get("capabilities", {})),
        )
