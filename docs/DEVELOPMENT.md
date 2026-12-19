# Development guide

> German version: [ENTWICKLUNG.md](ENTWICKLUNG.md)

## 1. Set up the environment

### With Anaconda

```bash
cd <project folder>
conda env create -f environment.yml
conda activate volkszaehler-api
pytest
```

### With venv

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
pytest
```

The project is installed in *editable mode* (`pip install -e`), so changes under `src/`
take effect immediately without reinstalling. After changing `pyproject.toml` (e.g. new
dependencies) run `pip install -e ".[dev]"` again.

## 2. IDE (PyCharm)

1. **Interpreter:** *Settings → Project → Python Interpreter → Add Interpreter*, then select
   the conda environment `volkszaehler-api` or `.venv`.
2. **Source folders:** mark `src` as *Sources Root* and `tests` as *Test Sources Root*.
3. **Test runner:** *Settings → Tools → Python Integrated Tools → Default test runner: pytest*.
4. **Ruff (optional):** the "Ruff" plugin lints and formats on save.

## 3. Commands

| Purpose | Command |
|---|---|
| All tests | `pytest` |
| Single test | `pytest tests/test_client.py::test_get_data` |
| Test coverage | `pytest --cov --cov-report=term-missing` |
| Lint | `ruff check .` (`--fix` fixes automatically) |
| Format | `ruff format .` |
| Type check | `mypy` |
| Everything before a commit | `ruff check . && ruff format . && mypy && pytest` |

The GitHub Action (`.github/workflows/ci.yml`) runs linting, type checking and the tests on
Python 3.12 and 3.13 for every push and pull request.

Coverage is not measured in the default run because PyCharm's test runner (Community
Edition) crashes on the coverage report of recent `coverage` versions.

Optionally, `pre-commit install` sets up a Git hook that runs ruff before every commit.

## 4. Project layout

```
src/volkszaehler_api/
├── __init__.py     public API
├── client.py       VolkszaehlerClient - all HTTP calls
├── discovery.py    locate the middleware URL (sub folders, frontend links)
├── models.py       immutable data classes and parsing
├── exceptions.py   exception hierarchy
├── const.py        enums and constants
├── protocol.py     VolkszaehlerApi (typing.Protocol) for typing and mocks
├── testing.py      MockMiddleware - local fake server for tests
├── __main__.py     command line tool (python -m volkszaehler_api)
└── py.typed        PEP 561 marker: package ships type information
tests/
├── conftest.py              shared fixtures
├── fixtures/*.json          constructed sample responses
├── fixtures/real/*.json     recorded, anonymized responses of a real installation
├── test_models.py           parsing tests without HTTP
├── test_client.py           client against MockMiddleware
├── test_discovery.py        URL discovery
├── test_real_responses.py   replay of the recorded responses
├── test_installations.py    read-only checks: recorded + real installations
├── live.example.toml        example configuration for real installations
└── live.local.toml          your installations (git-ignored, create it yourself)
```

The `src/` layout makes sure tests import the installed package and never pick up files
from the working directory by accident.

## 5. Design decisions

1. **Asynchronous:** all client methods are coroutines (`async def`). Home Assistant runs
   on an asyncio event loop where blocking calls are not allowed.
2. **Session injection:** the client only creates its own `aiohttp.ClientSession` if none is
   passed in. Home Assistant passes its shared session (`async_get_clientsession(hass)`).
3. **Single network entry point:** every call goes through `VolkszaehlerClient._request`.
4. **Immutable models:** responses are converted right away into typed
   `@dataclass(frozen=True, slots=True)` objects. Unknown fields are kept in `properties` or
   `raw`, so new middleware fields are never lost.
5. **Fake server instead of monkey patching:** `MockMiddleware` starts a real local HTTP
   server with canned responses and records every request. This is more robust than
   libraries that patch aiohttp internals (aioresponses, for example, is incompatible with
   aiohttp 3.14). `mount=` simulates installations in a sub folder.
6. **Protocol:** code using the library type-hints against `VolkszaehlerApi` and can use any
   fake or `AsyncMock(spec=VolkszaehlerClient)` in its tests.
7. **Compatibility:** older middleware versions lack `prognosis`/`iot` and ignore `uuid[]` in
   the entity context. `get_entities(uuids)` therefore requests entities one by one; the
   available contexts can be checked with `Capabilities.supports()`.

## 6. Adding a feature

1. Fetch a sample response from the middleware, e.g. open
   `<middleware-url>/<context>.json` in a browser, and save it as JSON under
   `tests/fixtures/`. **Anonymize it before committing:** replace host names, UUIDs, channel
   titles and prices with example values.
2. If needed, add a model with `from_api` to `models.py` and test it in `test_models.py`.
3. Add the method to `client.py` (via `self._request`).
4. Write a test in `test_client.py` using `server.add(...)` and check the parameters that
   were sent (`server.requests[0].params`).
5. `ruff check . && ruff format . && mypy && pytest`, then commit.

## 7. Testing against real installations (read only)

`tests/test_installations.py` contains read-only checks (discovery, capabilities, units,
entities, current values, today's consumption, error handling). Every check runs:

* **always** against `recorded`: a local fake middleware with anonymized responses recorded
  from a real installation. These run without any hardware, also in CI.
* **additionally** against every real installation you configure. These carry the marker
  `live`. An installation that cannot be reached is **skipped**, not failed, so the test run
  stays green when you are away from home.

**Configure your installations once:** copy `tests/live.example.toml` to
`tests/live.local.toml` and enter the frontend URLs from your browser's address bar. The
file is ignored by git (`*.local.toml`), so host names and UUIDs never end up in the
repository. Optional expectations per installation: `middleware_path` and
`max_age_minutes` (the newest value must be younger than this).

```bash
pytest                     # recorded + configured live installations
pytest -m "not live"       # recorded only
pytest -m live -v          # live installations only
pytest -rs                 # also show why something was skipped
```

Alternatives to the file: `VZ_LIVE_CONFIG=<path to toml>` or `VZ_LIVE_URL=<url1>;<url2>`.

**Command line:** a quick overview of one installation:

```bash
volkszaehler-api "http://<host>/volkszaehler.org/htdocs/frontend/?uuid[]=<uuid1>"
```

## 8. References

* Middleware source code: <https://github.com/volkszaehler/volkszaehler.org> (`lib/Controller`)
* API reference: <https://wiki.volkszaehler.org/development/api/reference>
* Predecessor library: <https://github.com/home-assistant-ecosystem/python-volkszaehler>
