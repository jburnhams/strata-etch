# Design brief

## 1. Goal

Own and serve the pictures the strata apps use: SVG is the master, bitmaps are derived on demand, a name finds a picture, and a person decides which pictures are approved. [design.md](design.md) is the whole proposal (request flow, data model, matching by embedding, the specs and looks, open questions); this file describes what is built.

## 2. Architecture

- **Python CLI and HTTP server (`src/etch/`)**:
  Everything shared (settings files, the web server's common routes and error answers, the CLI's common commands, the database plumbing, the SVG renderer, the test fixtures and the gate) is [strata-python](https://github.com/jburnhams/strata-python); this package is the app's own declarations and logic.
  - `cli.py`: command-line interface (`doctor`, `import flashtap`, `import icons`, `search`, `approve`, `unapprove`, `reject`, `decisions`, `request`, `requests`, `match`, `manifest`, `set`, `serve`, `openapi`), invoked as `uv run etch` (the `etch` console script; `./etch` and `etch.cmd` wrap it).
  - `server/app.py`: FastAPI application: strata-python's health, settings, system and docs routes and error answers, the typed `/api/pictures` and `/api/requests` routes, picture rendering, descriptive `/api/v1/` metadata/binary/manifest routes, and the built React app at every other path (falling back to `server/landing.html` when `web/` has not been built).
  - `settings.py`: `default_look`, on strata-python's `Settings` (`~/.etch/settings.json`, `ETCH_HOME` override).
  - `models.py`, `migrations/`, `strata-db.toml`, `db.py`: `looks`, `concepts` (a local id and the id of the strata-taxonomy concept), `specs`, immutable `pictures`, `requests` and append-only audit `decisions`; their Alembic revisions; and where the database is.
  - `verdicts.py`: tells strata-agent what a person decided about a picture it drew (an outbox, sent again until it is taken).
  - `library.py`: search (every word at the start of a word in the name, plural, category or tags; cursor paging by id), facets, one picture with its immutable spec, `set_status`, explicit rejection, restoration and decision history, the SVG and the PNG (`render_svg_to_png`, 16 to 1024 px). Approval locks the concept and supersedes older live work while retaining the original immutable identity and art.
  - `words.py` and `specs.py`: the concepts' names, headings and variants as strata-taxonomy holds them (read over HTTP, kept in memory, re-checked by version); exact name precedence, complex picture briefs and normalised hit regions.
  - `solid/real.py`, `solid/importer.py`, `solid/cli.py`: 3D model sizing overlays live `strata-taxonomy` world facts onto `sizes.txt` (keeping wildcards like `flag:*` and clean offline fallback), and `etch models seed-taxonomy` seeds `sizes.txt` into Taxonomy while preserving `measured` records.
  - `solid/kits.py`, `solid/kit_layouts.py`, `solid/compose.py`: things made to measure out of pieces (a lorry, a van, a cage, a glass case), served as one file. `KITS` declares each one's parameters, pieces and room inside; `kit_layouts` says where every piece goes and is what the makers and tests follow too; `compose` joins files with each mesh, picture and skeleton written once and same-named moves playing together. Nothing is stretched: a bigger thing has more pieces, and what does not fit inside is refused.
  - `generators/foliage.py`: the parts of a living hedge, each a model with its own clips made as closed solids so the library's lighter levels work on it.
  - `generators/`: procedural multi-part physics-enabled buildings (`building_params.py`, `building.py`), street furniture/signs/kerbstones/park/rail/river props (`street_params.py`, `street.py`, `curated_street.py` -> `solid/packs/streetscape.toml`), townscapes emitting 6-layer `TownDocument` (`town_params.py`, `town.py`), Taxonomy overlay (`taxonomy.py`), curated building showcase pack (`curated.py` -> `solid/packs/buildings.toml`), and CLI (`cli.py`, `etch generate building|prop|material|town|pack|street-pack`) built on `strata_python.model3d.{builder,kit,params,textures,town}`.
  - `requests.py`: asking and listing. An ask's answer is read from the library each time (`answered`, `unapproved`, `open`), so approving a picture answers the asks for it with no further step.
  - `importer.py`: Flashtap's catalogue plus the iconify sets into concepts, looks and approved pictures; running it again adds nothing.
  - `system.py`: the app's own numbers on the shared System page (pictures, approved, requests, size of its home).
- **React frontend (`web/`)**, built on strata-react (components, UX patterns, the token contract and the testing and screenshot tooling):
  - Screens (`web/src/screens/`): Library (`/`, search and filters in the URL, a cursor-paged grid), Picture (`/pictures/:id`, structured brief and regions, provenance, candidate rejection/reopening, restoration and decision history), Requests (`/requests`, ask, list with answers, undoable removal), System and Settings.
  - React 19, TypeScript, Vite 8, Tailwind CSS v4 with Strata's token contract, bundled faces. The palette is still the template's placeholder (`web/src/styles/`), until Etch's own look is chosen.
  - React Router with real paths (`web/src/routes.tsx`, one tree shared by the app, the tests and the stories). The server answers every page path with the app and a relative `<base>`, so one build works at `/` or behind a reverse proxy at `/<subpath>/`.
  - Types from the server: `./etch openapi` writes `web/openapi.json`, `strata-api-types` writes `web/src/api.generated.ts`, and `createTypedApi<paths>()` checks every path, parameter, body and answer against it. Pictures are `<img>`s of the server's PNG (`api.url`), never inlined SVG.
  - MSW handlers for every endpoint (`web/src/mocks/`) serve the jsdom tests, Storybook and the visual suite.
  - `npm run build` outputs directly to `src/etch/server/static/`.

## 3. Principles

- **Hermetic tests by default**: every test run gets an isolated home and data directory outside `tmp_path`, stripped environment overrides, and a socket guard that blocks outbound network calls.
- **Two-tier test suites**: fast unit tests (`tests/unit/`, `web/tests/unit/`) and end-to-end integration tests (`tests/integration/`, `web/tests/integration/`), with clear file ownership so parallel agent branches never conflict.
- **Ratcheting coverage floors**: Python unit coverage (`fail_under` in `pyproject.toml`) and web combined coverage (`web/coverage-floor.json`) only ratchet up.
