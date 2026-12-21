# Unit tests

Shared commands, layout, hermetic setup and file-ownership rules are in [`tests/README.md`](../README.md); read that first. This file is owned by unit-test work.

Fast and isolated: synthetic data, a migrated SQLite copy per test for the records; no external services, no network. `pytest tests/unit --cov` is what CI gates on (`fail_under` in `pyproject.toml`).

## Where things are tested

| Module | Tests | Coverage | Status | Notes |
| --- | --- | --- | --- | --- |
| `settings.py` | `test_settings.py` | 100% | done | the default look, environment override, save/reset |
| `importer.py` | `test_importer.py` | 100% | done | the sample catalogue and icon sets (`tests/utils/sample.py`) imported: concepts, looks, approved pictures, running twice, entries with no icon skipped, unreadable inputs |
| `library.py` | `test_library.py` | 96% | done | search, facets, approval/rejection/reopening/restoration, immutable picture/spec/source identity, decision history, SVG/PNG, and deterministic two-connection SQLite approve/approve and approve/reject races that prove admission precedes every review SELECT |
| `requests.py` | `test_requests.py` | 100% | done | asking and its limits, the answer read live (answered, unapproved, open; the look asked for, then the default), paging, removing |
| `models.py`, `migrations/` | `test_database.py` | 100% | done | strata-python's standard tests: migrations up and down, schema matches the models |
| `system.py` | `test_system.py` | 100% | done | folder sizes (files that vanish mid-walk) |
| `cli.py`, `db.py` | `test_cli.py` | done | doctor, imports, search, approval/rejection/reopening, decision history, requests, settings, serve delegation and OpenAPI |
| `specs.py` | `test_specs.py` | 99% | done | validated regions, immutable specs, name/alias precedence, manifest hashes, and complex-name routes |
| `server/app.py` | `test_server.py` | 98% | done | committed OpenAPI/static index, library and requests, errors, system, settings and main; the additional live shared-client suite is in tests/integration |
