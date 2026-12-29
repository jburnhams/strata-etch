# Unit tests

Shared commands, layout, hermetic setup and file-ownership rules are in [`tests/README.md`](../README.md); read that first. This file is owned by unit-test work.

Fast and isolated: synthetic data, a migrated SQLite copy per test for the records; no external services, no network. `pytest tests/unit --cov` is what CI gates on (`fail_under` in `pyproject.toml`). The two PostgreSQL-only different-picture races report a deliberate `requires a real throwaway PostgreSQL server; run with --pg` skip on SQLite. `uv run pytest tests/unit --pg` runs them and all ordinary tests on the plugin's throwaway PostgreSQL, never a live database; their database-level synchronization tests are not replaced with a SQLite simulation or a mocked lock.

## Where things are tested

| Module | Tests | Coverage | Status | Notes |
| --- | --- | --- | --- | --- |
| `settings.py` | `test_settings.py` | 100% | done | the default look, environment override, save/reset |
| `importer.py` | `test_importer.py` | 100% | done | the sample catalogue and icon sets (`tests/utils/sample.py`) imported: concepts, looks, approved pictures, running twice, entries with no icon skipped, unreadable inputs |
| `library.py` | `test_library.py` | 93% | done | search, facets, immutable identity and audit history; deterministic two-connection SQLite races whose first SQL is a write, plus explicit `--pg` same-group/different-picture approval/replacement and rejection races proving Concept-only lock then Picture lock, resolved selection, unchanged masters/specs/regions/source and failed-rejection rollback |
| `verdicts.py` | `test_verdicts.py` | 98% | done | the outbox against a transport double for strata-agent: one row per decision in its transaction, newest wins, retry, refusal, nothing for other pictures |
| `requests.py` | `test_requests.py` | 100% | done | asking and its limits, the answer read live (answered, unapproved, open; the look asked for, then the default), paging, removing |
| `models.py`, `migrations/` | `test_database.py` | 100% | done | strata-python's standard tests: migrations up and down, schema matches the models |
| `system.py` | `test_system.py` | 100% | done | folder sizes (files that vanish mid-walk) |
| `cli.py`, `db.py` | `test_cli.py` | done | doctor, imports, search, approval/rejection/reopening, decision history, requests, settings, serve delegation and OpenAPI |
| `specs.py` | `test_specs.py` | 99% | done | validated regions, immutable specs, name/alias precedence, manifest hashes, and complex-name routes |
| `maps.py` | `test_maps.py` | 98%+ | done | bundled `map:uk` / `map:world` seeds, unlabelled SVG rendering, `/api/v1/` and manifest hashes, inline and `--svg-dir` export round-trips, validation errors, 11 geometric shape SVGs and CLI commands |
| `solid/kits.py`, `solid/kit_layouts.py`, `solid/compose.py` | `test_solid_kits.py`, `test_solid_compose.py` | 97%+ | done | the real pieces (`tests/utils/shelf.py`) put together over HTTP: sizes, what goes inside and what is refused, colours and materials by part, moves, the kept files |
| `server/app.py` | `test_server.py` | 98% | done | committed OpenAPI/static index, library and requests, errors, system, settings and main; the additional live shared-client suite is in tests/integration |
