"""Asynchronous Python client for the volkszaehler.org middleware API."""

from __future__ import annotations

from .client import TimeSpec, VolkszaehlerClient
from .const import DataOption, Group, PrognosisPeriod
from .exceptions import (
    VolkszaehlerApiError,
    VolkszaehlerConnectionError,
    VolkszaehlerError,
    VolkszaehlerNotFoundError,
    VolkszaehlerResponseError,
    VolkszaehlerTimeoutError,
)
from .models import Capabilities, ChannelData, DataPoint, Entity, Prognosis
from .protocol import VolkszaehlerApi

__version__ = "0.1.0"

__all__ = [
    "Capabilities",
    "ChannelData",
    "DataOption",
    "DataPoint",
    "Entity",
    "Group",
    "Prognosis",
    "PrognosisPeriod",
    "TimeSpec",
    "VolkszaehlerApi",
    "VolkszaehlerApiError",
    "VolkszaehlerClient",
    "VolkszaehlerConnectionError",
    "VolkszaehlerError",
    "VolkszaehlerNotFoundError",
    "VolkszaehlerResponseError",
    "VolkszaehlerTimeoutError",
    "__version__",
]
