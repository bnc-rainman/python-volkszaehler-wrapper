# python-volkszaehler-wrapper

Modern, fully typed **asyncio** client for the [volkszaehler.org](https://volkszaehler.org)
middleware API, designed as the communication library for a future Home Assistant
integration.

> Development guide: [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md) · German version: [docs/ENTWICKLUNG.md](docs/ENTWICKLUNG.md)

## Why a new library?

The existing [`python-volkszaehler`](https://github.com/home-assistant-ecosystem/python-volkszaehler)
package is no longer actively maintained and only reads one channel's data into mutable
attributes. This library:

| | `python-volkszaehler` | this library |
|---|---|---|
| Response handling | mutable attributes on the client | immutable, typed dataclasses |
| Contexts | `data` (read only) | `data` (read/write/delete), `entity`, `channel`, `group`, `prognosis`, `capabilities`, `iot` |
| Several channels per request | no | `get_data_multiple()` |
| Error handling | one connection error | hierarchy incl. server-side API errors and timeouts |
| Typing | none | `py.typed`, `mypy --strict` |
| Testability | – | session injection, single transport method, `Protocol` interface, fixtures |

## Installation

```bash
pip install git+https://github.com/bnc-rainman/python-volkszaehler-wrapper
```

## Quick start

```python
import asyncio
from volkszaehler_api import Group, VolkszaehlerClient


async def main() -> None:
    async with VolkszaehlerClient("http://192.168.1.10/middleware.php") as vz:
        # newest value of a channel
        print(await vz.get_last_value("6f2a...-uuid"))

        # hourly aggregated data of today
        data = await vz.get_data("6f2a...-uuid", start="today", end="now", group=Group.HOUR)
        for point in data.tuples:
            print(point.timestamp, point.value)
        print("consumption:", data.consumption)

        # all public channels
        for channel in await vz.get_channels():
            print(channel.uuid, channel.type, channel.title)


asyncio.run(main())
```

### Installations in a sub folder / behind a reverse proxy

The middleware is not always at `http://host/middleware.php`. IoT boxes serve it from a
sub folder (e.g. `http://iot-box.example/volkszaehler.org/htdocs/middleware.php`),
reverse proxies from somewhere else. Three ways to configure it:

```python
# 1. full middleware URL
VolkszaehlerClient("http://iot-box.example/volkszaehler.org/htdocs/middleware.php")

# 2. from parts
VolkszaehlerClient.from_host("iot-box.example", base_path="/volkszaehler.org/htdocs")

# 3. let the library find it - accepts host, base URL, frontend URL or middleware URL
vz = await VolkszaehlerClient.discover(
    "http://iot-box.example/volkszaehler.org/htdocs/frontend/?uuid[]=11111111-..."
)
print(vz.base_url)  # store this in the HA config entry
```

`parse_frontend_url(url)` additionally extracts the channel UUIDs (`uuid[]=`) and the time
range from a frontend link, so a config flow can ask for a single pasted URL.

### Compatibility with older middleware versions

Verified against real installations running an older middleware (contexts `channel`,
`group`, `aggregator`, `entity`, `data`, `capabilities`):

* `prognosis` and `iot` do not exist there - check with `capabilities.supports("prognosis")`.
* The entity context ignores `uuid[]`; `get_entities(uuids)` therefore requests each
  entity individually.
* `get_channels()` only lists **public** channels; private channels need their UUIDs.

### Probe an installation from the command line (read only)

```bash
python -m volkszaehler_api "http://iot-box.example/volkszaehler.org/htdocs/frontend/?uuid[]=..."
```

Inside Home Assistant always inject the shared session:

```python
from homeassistant.helpers.aiohttp_client import async_get_clientsession

client = VolkszaehlerClient(url, session=async_get_clientsession(hass))
```

## API overview

| Method | Middleware call |
|---|---|
| `get_data(uuid, start=, end=, tuples=, group=, options=)` | `GET data/<uuid>.json` |
| `get_data_multiple([uuids], ...)` | `GET data.json?uuid[]=...` |
| `get_last_value(uuid, lookback="-1 hour")` | `GET data/<uuid>.json` |
| `add_data(uuid, value, timestamp=)` | `POST data/<uuid>.json?value=&ts=` |
| `add_data_bulk(uuid, [(ts, value), ...])` | `POST data/<uuid>.json` (JSON body) |
| `delete_data(uuid, start=, end=)` | `data/<uuid>.json?operation=delete` |
| `get_entity(uuid)` / `get_entities([uuids])` | `GET entity...` |
| `get_channels()` / `get_groups()` | `GET channel.json` / `group.json` |
| `create_channel(type, title, **props)` / `create_group(title)` | `POST channel.json` / `group.json` |
| `add_to_group()` / `remove_from_group()` | `group/<uuid>.json` |
| `edit_entity(uuid, **props)` / `delete_entity(uuid)` | `entity/<uuid>.json?operation=...` |
| `get_prognosis(uuid, period)` | `GET prognosis/<uuid>.json` |
| `get_capabilities(section)` / `test_connection()` | `GET capabilities.json` |
| `VolkszaehlerClient.discover(url)` | probes `capabilities/contexts.json` on candidate paths |
| `get_iot_entities(secret)` | `GET iot/<secret>.json` |

Time arguments accept a `datetime` (naive = UTC), milliseconds since epoch (`int`), or any
PHP `strtotime` expression understood by the middleware (`"now"`, `"today"`, `"-1 hour"`).

## Errors

```
VolkszaehlerError
├── VolkszaehlerConnectionError
│   └── VolkszaehlerTimeoutError
├── VolkszaehlerResponseError      (HTTP error, invalid JSON, missing fields)
└── VolkszaehlerApiError           (middleware returned an "exception" block)
    └── VolkszaehlerNotFoundError
```

## Testing your own code

Type-hint against the `VolkszaehlerApi` protocol and pass a mock in tests:

```python
from unittest.mock import AsyncMock
from volkszaehler_api import VolkszaehlerClient

api = AsyncMock(spec=VolkszaehlerClient)
api.get_last_value.return_value = 42.0
```

## Development

```bash
conda env create -f environment.yml
conda activate volkszaehler-api
pytest                      # unit tests incl. replayed real responses
# read-only tests against real installations (';'-separated frontend URLs):
VZ_LIVE_URL="http://vz.example/frontend/?uuid[]=..." pytest -m live -v
ruff check . && ruff format --check .
mypy
```

## License

MIT
