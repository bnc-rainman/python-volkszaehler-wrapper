"""Constants and enumerations used across the library."""

from __future__ import annotations

from enum import StrEnum
from typing import Final

DEFAULT_TIMEOUT: Final = 10.0
"""Default request timeout in seconds."""

DEFAULT_MIDDLEWARE_PATH: Final = "/middleware.php"
"""Path of the middleware on a default volkszaehler installation."""

USER_AGENT: Final = "python-volkszaehler-wrapper"


class Group(StrEnum):
    """Values for the ``group`` query parameter (server-side aggregation)."""

    MINUTE = "minute"
    HOUR = "hour"
    DAY = "day"
    WEEK = "week"
    MONTH = "month"
    YEAR = "year"


class PrognosisPeriod(StrEnum):
    """Values for the ``period`` parameter of the prognosis context."""

    DAY = "day"
    MONTH = "month"
    YEAR = "year"


class DataOption(StrEnum):
    """Values for the ``options`` query parameter of the data context."""

    SKIP_DUPLICATES = "skipduplicates"
    """When adding data: silently ignore tuples whose timestamp already exists."""
    EXACT = "exact"
    """Return exactly the requested interval instead of aligning it to stored tuples."""
    CONSUMPTION = "consumption"
    """Return consumption per tuple instead of power (only for channels with consumption)."""
    RAW = "raw"
    """Return raw database values without interpretation."""
    SLOW = "slow"
    """Bypass the aggregation tables (slower, but exact)."""
    NOCACHE = "nocache"
    """Do not use the middleware's internal cache."""
