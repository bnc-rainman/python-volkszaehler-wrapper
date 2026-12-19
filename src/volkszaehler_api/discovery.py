"""Find the middleware URL from whatever the user types in.

volkszaehler installations differ in where the middleware lives:

* default installation:      ``http://host/middleware.php``
* IoT box / sub folder:      ``http://host/volkszaehler.org/htdocs/middleware.php``
* reverse proxy (nginx):     ``http://host/middleware.php`` or ``http://host/api``

Users usually know the **frontend** URL (the one in the browser's address bar,
often with ``uuid[]=...`` parameters). This module turns any of these inputs
into an ordered list of middleware candidates and extracts the channel UUIDs,
so a Home Assistant config flow can ask for one URL only.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from yarl import URL

from .models import ms_to_datetime

MIDDLEWARE_FILE = "middleware.php"
FRONTEND_DIR = "frontend"

# Sub paths tried below a plain base URL, in this order.
_SUFFIXES = (
    "/middleware.php",
    "/htdocs/middleware.php",
    "/volkszaehler.org/htdocs/middleware.php",
    "/volkszaehler/htdocs/middleware.php",
    "/middleware",
    "",
)


def normalize_url(value: str) -> URL:
    """Parse user input, adding ``http://`` when no scheme is given."""
    value = value.strip()
    if "://" not in value:
        value = "http://" + value
    return URL(value)


def _root(url: URL, path: str) -> URL:
    return url.with_path(path.rstrip("/") or "/").with_query(None).with_fragment(None)


def middleware_candidates(value: str | URL) -> list[URL]:
    """Return possible middleware base URLs for the given input, best guess first.

    Accepted inputs: host name, base URL, sub folder URL, frontend URL (with or
    without query) or the middleware URL itself.
    """
    url = normalize_url(str(value))
    path = url.path.rstrip("/")
    segments = path.split("/")

    if MIDDLEWARE_FILE in segments:
        idx = segments.index(MIDDLEWARE_FILE)
        return [_root(url, "/".join(segments[: idx + 1]))]

    if FRONTEND_DIR in segments:
        prefix = "/".join(segments[: segments.index(FRONTEND_DIR)])
        suffixes: tuple[str, ...] = ("/middleware.php", "/middleware", "/api", "")
    else:
        prefix = path
        suffixes = _SUFFIXES

    result: list[URL] = []
    for suffix in suffixes:
        candidate = _root(url, prefix + suffix)
        if candidate not in result:
            result.append(candidate)
    return result


@dataclass(frozen=True, slots=True)
class FrontendLink:
    """Information contained in a frontend URL from the browser's address bar."""

    middleware_candidates: tuple[URL, ...]
    uuids: tuple[str, ...]
    start: datetime | None = None
    end: datetime | None = None


def parse_frontend_url(value: str | URL) -> FrontendLink:
    """Extract middleware candidates, channel UUIDs and time range from a frontend URL.

    Example::

        parse_frontend_url(
            "http://iot-box.example/volkszaehler.org/htdocs/frontend/?uuid[]=abc&uuid[]=def"
        ).uuids  # -> ("abc", "def")
    """
    url = normalize_url(str(value))
    uuids: list[str] = []
    for key in ("uuid[]", "uuid"):
        for item in url.query.getall(key, []):
            for uuid in item.split(","):
                if uuid and uuid not in uuids:
                    uuids.append(uuid)

    def _time(key: str) -> datetime | None:
        raw = url.query.get(key)
        return ms_to_datetime(int(raw)) if raw and raw.isdigit() else None

    return FrontendLink(
        middleware_candidates=tuple(middleware_candidates(url)),
        uuids=tuple(uuids),
        start=_time("from"),
        end=_time("to"),
    )
