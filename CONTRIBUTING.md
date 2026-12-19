# Contributing

Thanks for your interest in improving `volkszaehler-api`!

## Reporting bugs and requesting features

Please open an [issue](https://github.com/bnc-rainman/python-volkszaehler-wrapper/issues) and include:

- the library version (`python -c "import volkszaehler_api; print(volkszaehler_api.__version__)"`),
- the middleware version (`<middleware-url>/capabilities.json` → `version`),
- what you expected and what happened, ideally with the middleware's JSON response.

**Remove private data first:** replace host names, channel UUIDs, channel titles and
prices with example values.

## Pull requests

1. Fork the repository and create a branch from `main`.
2. Set up the development environment as described in
   [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md).
3. Keep pull requests focused on one change and add tests for it. New middleware
   responses go to `tests/fixtures/` (anonymized).
4. Make sure everything passes before pushing:

   ```bash
   ruff check . && ruff format --check . && mypy && pytest
   ```

5. Add a line to the `Unreleased` section of [CHANGELOG.md](CHANGELOG.md).

## AI-assisted contributions

AI tools are fine as an aid, but you are responsible for every line you submit and must
be able to explain it. Pull requests created autonomously by agents will be closed.

## Releases (maintainers)

1. Update the version in `src/volkszaehler_api/__init__.py` and move the `Unreleased`
   entries in `CHANGELOG.md` to a new version section.
2. Commit, push and wait for CI to pass.
3. Create a GitHub release with the tag `v<version>` (e.g. `v0.1.0`). The release
   workflow builds the package and publishes it to PyPI via Trusted Publishing.
