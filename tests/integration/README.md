# Integration tests

Shared commands, layout, hermetic setup and file-ownership rules are in [`tests/README.md`](../README.md); read that first. This file is owned by integration-test work.

These run the program's boundaries end to end: the command line (in-process and as a subprocess) and the real server on a loopback port, over the real settings file and the SQLite fallback database in the test's home.

## Fixtures (`conftest.py`)

| Fixture | What it gives you |
| --- | --- |
| `cli` | `cli('search', 'cat', '--json')` -> `CliResult(stdout, stderr, code, out)`, **in process** (fast; `strata_python.testing.run_cli`). Raises with the output on a non-zero exit unless `check=False`. |
| `cli_subprocess` | The same through a real `python -m etch` process (`run_module`): entry-point smoke test, and anything that must not share this process's state. |
| `server` (in `test_server_api.py`) | The app under uvicorn on a free loopback port (the plugin's `live_app`); its base URL. |
| `sample`, `imported` | The sample catalogue and icon sets as files (`tests/utils/sample.py`), and the same imported through the CLI into the test home's database. |

## Real-client boundary

`test_shared_client.py` (**new**) uses the actual merged `EtchClient` against a separate local HTTP server: specs, regions, repeat manifests, open spec requests, SVG/PNG bodies and source digests, and aliases with encoded slashes, spaces, parentheses and percent signs. `svg()` and `png()` return raw bytes; `X-Etch-Sha256` names the immutable SVG master, not a PNG encoding digest. The test body is compared for deterministic rendering.

Each module owns its own `server` fixture; use the local fixture or `shared_client` rather than importing fixtures between test modules.

## Coverage

Not gated. `pytest tests/integration -n auto --cov --cov-fail-under=0 --cov-report=term-missing`.

| Area | Tests |
| --- | --- |
| `cli.py` | `test_cli.py`: doctor, an import into the SQLite fallback in the app home and a search, approval kept between commands, settings, `openapi --check`, real subprocess |
| `server/app.py` | `test_server_api.py`: the CLI's import served, searched, approved and rendered over HTTP; requests made over HTTP and seen by the CLI; error bodies; a reload on any screen |
| `solid/kits.py` | `test_kits.py`: a pack imported by the CLI from a folder, approved over HTTP, then a kit with a model inside |
