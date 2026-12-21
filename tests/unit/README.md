# Unit tests

Shared commands, layout, hermetic setup and file-ownership rules are in [`tests/README.md`](../README.md); read that first. This file is owned by unit-test work.

Fast and isolated: synthetic data, a migrated SQLite copy per test for the records; no external services, no network. `pytest tests/unit --cov` is what CI gates on (`fail_under` in `pyproject.toml`).

## Where things are tested

| Module | Tests | Coverage | Status | Notes |
| --- | --- | --- | --- | --- |
| `settings.py` | `test_settings.py` | 100% | done | the default look, environment override, save/reset |
| `importer.py` | `test_importer.py` | 100% | done | the sample catalogue and icon sets (`tests/utils/sample.py`) imported: concepts, looks, approved pictures, running twice, entries with no icon skipped, unreadable inputs |
| `library.py` | `test_library.py` | 100% | done | search by words, prefixes, plural, filters and cursor paging; facets; detail; approve and unapprove (a no-op keeps `decided`); the SVG; the PNG at a size |
| `requests.py` | `test_requests.py` | 100% | done | asking and its limits, the answer read live (answered, unapproved, open; the look asked for, then the default), paging, removing |
| `models.py`, `migrations/` | `test_database.py` | 100% | done | strata-python's standard tests: migrations up and down, schema matches the models |
| `system.py` | `test_system.py` | 100% | done | folder sizes (files that vanish mid-walk) |
| `cli.py`, `db.py` | `test_cli.py` | 100% | done | doctor, import, search, approve and unapprove, request and requests, set, serve delegation, openapi |
| `specs.py` | `test_specs.py` | 99% | done | validated regions, immutable specs, name/alias precedence, manifest hashes, and complex-name routes |
| `maps.py` | `test_maps.py` | 98%+ | done | bundled `map:uk` / `map:world` seeds, unlabelled SVG rendering, `/api/v1/` and manifest hashes, inline and `--svg-dir` export round-trips, validation errors, 11 geometric shape SVGs and CLI commands |
| `server/app.py` | `test_server.py` | 98% | done | committed OpenAPI/static index, library and requests, errors, system, settings and main; the additional live shared-client suite is in tests/integration |
