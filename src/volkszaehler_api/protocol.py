"""Structural interface of the client (like a Java ``interface``).

Code that *uses* the library - e.g. a Home Assistant ``DataUpdateCoordinator`` -
should type-hint against :class:`VolkszaehlerApi` instead of the concrete
:class:`~volkszaehler_api.client.VolkszaehlerClient`. In tests you can then pass
any object with the same methods (a fake, or ``unittest.mock.AsyncMock(spec=...)``)
and mypy still checks that it fits.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from typing import Protocol, runtime_checkable

from .client import TimeSpec
from .const import DataOption, Group, PrognosisPeriod
from .models import Capabilities, ChannelData, Entity, Prognosis


@runtime_checkable
class VolkszaehlerApi(Protocol):
    """Read-oriented subset of the client used by integrations."""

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
        """Read data of one channel or group."""
        ...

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
        """Read several channels with one request."""
        ...

    async def get_entity(self, uuid: str) -> Entity:
        """Read one entity."""
        ...

    async def get_channels(self) -> list[Entity]:
        """Read all public channels."""
        ...

    async def get_prognosis(
        self, uuid: str, period: PrognosisPeriod | str = PrognosisPeriod.DAY
    ) -> Prognosis:
        """Forecast consumption."""
        ...

    async def get_capabilities(self, section: str | None = None) -> Capabilities:
        """Read server capabilities."""
        ...

    async def test_connection(self) -> str | None:
        """Check reachability."""
        ...
