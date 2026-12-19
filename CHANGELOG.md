# Changelog

All notable changes to this project are documented in this file.
The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the
project uses [Semantic Versioning](https://semver.org/).

## [Unreleased]

## [0.1.0] - 2026-12-19

First public release.

### Added

- Async client `VolkszaehlerClient` for the middleware contexts `data`, `entity`,
  `channel`, `group`, `prognosis`, `capabilities` and `iot`: read, add and delete data,
  read multiple channels in one request, create/edit/delete channels and groups.
- Immutable, typed models (`ChannelData`, `DataPoint`, `Entity`, `EntityDefinition`,
  `Prognosis`, `Capabilities`) and an exception hierarchy based on `VolkszaehlerError`.
- Middleware discovery for installations in sub folders and behind reverse proxies:
  `VolkszaehlerClient.discover(url)`, `from_host(base_path=...)`, `middleware_candidates()`.
- `parse_frontend_url()` extracts channel UUIDs and the time range from a frontend link.
- Compatibility with older middleware versions (no `prognosis`/`iot`, entity context
  ignoring `uuid[]`).
- `VolkszaehlerApi` protocol and `volkszaehler_api.testing.MockMiddleware` for tests of
  downstream projects.
- Read-only installation checks (`tests/test_installations.py`) that run against recorded
  responses and, optionally, against real installations from `tests/live.local.toml`.
- Read-only command line tool: `volkszaehler-api <url>` / `python -m volkszaehler_api <url>`.

[Unreleased]: https://github.com/bnc-rainman/python-volkszaehler-wrapper/compare/v0.1.0...HEAD
[0.1.0]: https://github.com/bnc-rainman/python-volkszaehler-wrapper/releases/tag/v0.1.0
