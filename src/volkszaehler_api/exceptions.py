"""Exception hierarchy of the library.

All exceptions derive from :class:`VolkszaehlerError`, so callers (for example a
Home Assistant coordinator) can catch a single base class.
"""

from __future__ import annotations


class VolkszaehlerError(Exception):
    """Base class for all errors raised by this library."""


class VolkszaehlerConnectionError(VolkszaehlerError):
    """The middleware could not be reached (network error, DNS, refused, ...)."""


class VolkszaehlerTimeoutError(VolkszaehlerConnectionError):
    """The middleware did not answer within the configured timeout."""


class VolkszaehlerResponseError(VolkszaehlerError):
    """The middleware answered, but the response was not what we expected.

    Typical causes: HTTP error status without JSON body, invalid JSON,
    or a JSON document that is missing required fields.
    """

    def __init__(self, message: str, *, status: int | None = None) -> None:
        """Store the HTTP status (if known) next to the message."""
        super().__init__(message)
        self.status = status


class VolkszaehlerApiError(VolkszaehlerError):
    """The middleware reported an error in its JSON ``exception`` block.

    Example payload::

        {"version": "0.3", "exception": {"message": "Invalid UUID", "type": "Exception", "code": 0}}
    """

    def __init__(
        self,
        message: str,
        *,
        exception_type: str | None = None,
        code: int | None = None,
        status: int | None = None,
    ) -> None:
        """Keep the server-side details available for callers."""
        super().__init__(message)
        self.exception_type = exception_type
        self.code = code
        self.status = status


class VolkszaehlerNotFoundError(VolkszaehlerApiError):
    """A requested entity (UUID) does not exist on the middleware."""
