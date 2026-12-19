# Changelog

## 0.2.0 – unreleased

- Middleware in sub folders: `from_host(base_path=...)` and
  `VolkszaehlerClient.discover(url)` (accepts host, base, frontend or middleware URL).
- `parse_frontend_url()` extracts UUIDs and time range from a frontend link.
- Compatibility with older middleware versions: `get_entities(uuids)` requests entities
  individually; `Capabilities.supports()`.
- `EntityDefinition` with unit and consumption unit; `Capabilities.definition()`.
- `Entity.description/color/cost/active`, `ChannelData.last_timestamp`.
- `MockMiddleware(mount=...)` to simulate sub folder installations.
- Real recorded responses as test fixtures; optional live test suite (`pytest -m live`).
- Read-only CLI: `python -m volkszaehler_api <url>`.

## 0.1.0 – unreleased

- Initial version: async client for the `data`, `entity`, `channel`, `group`,
  `prognosis`, `capabilities` and `iot` contexts.
- Immutable typed models, exception hierarchy, `VolkszaehlerApi` protocol.
- `volkszaehler_api.testing.MockMiddleware` for tests of downstream projects.
