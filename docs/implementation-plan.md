# Implementation plan

Etch's current status, replacing the stale milestone descriptions below it, follows [design.md](design.md) (the original proposal).

- [x] **E0 first library** (2026-12-20): the imported library, approval, requests, PNG on demand, web screens and CLI.
- [x] **E1 names and the v1 contract** (2026-12-21, #5): the taxonomy's `domains/pictures/concepts.csv` is loaded from a file into Etch's own concepts; taxonomy aliases resolve after heading, name and plural. Categories are illustration, diagram and map. Immutable specs, regions, `/api/v1/` descriptive routes, manifests and standalone icon imports are in main. Etch never calls `term.py` at runtime.
- [x] **E1b usable client contract** (current change): the shared strata-python client exercised over real HTTP, including encoded descriptive names, hashes, metadata, manifests and requests; migration and deployment checks documented.
- [/] **E2 measured matching**: the `picture-match` eval and its runner are merged in strata-models (#394, 2026-12-21; text, visual and combined evidence, image-model text tower only). Still to do: run it live through the GPU queue so results land in the eval DB, then choose the model and replace the `0.3` placeholder with the measured threshold, then reviewed alias proposals and explicit `accept=close`.
- [/] **E3 asynchronous drawing**: merged as strata-agent #198 (2026-12-21), a narrow rebuild replacing the broken WIP #196. HTTP routes `/api/etch/drawings` (submit, status, cancel, retry, consume) over the `diagram_svg`/`diagram_shapes` kinds, exact allow-listed free model ids, zero-cost budgets, candidates stay unapproved. Off unless `etch-service.json` enables it; Etch's client is in strata-etch (`etch draw`, `etch jobs`), switched off until `agent_url`, the two models and strata-agent's `etch-service.json` are set.
- [/] **E4 looks, review and consumers**: immutable rejection/replacement/decision history and candidate review are merged (#10); pinned snapshots landed in strata-python #284 and the Flashtap pilot in flashtap #231 (2026-12-21). Still to finish: prove one use-case-led non-imported look, measure render caching, then real map/diagram consumers and wiring Etch to the strata-agent drawing routes.

## Current order and evidence

The first useful consumer deliverable does not need model calls: exact names, approved specs and immutable pinned assets come before fuzzy matching and drawing. Every change keeps the scripts/check, integration, web, generated-type and both-database evidence current. Real model quality, production state and candidate appearance need their own evidence; proposed work is not a result. See `docs/design.md` for the original goals and resolved questions, and `docs/progress.md` for dated decisions.

## Original milestones (superseded by the above)

- [x] **E0 the first app** (2026-12-20): replace the template with the library: pictures, looks, concepts and requests in the database; import of Flashtap's catalogue and icon sets; search; approve and unapprove; requests answered from the library; PNG on demand; the Library, Picture and Requests screens; the CLI for the same.
- [ ] **E1 names from the taxonomy**: resolve a request by the heading word, then by alias, using taxonomies' `term.py lookup` and the `pictures` domain it does not have yet (design.md, open questions).
- [ ] **E2 matching by embedding** (text half built 2026-12-20: `concept_embeddings`, `etch embed`, `etch match`, no model or threshold chosen; the picture half, the eval and `proposed` aliases remain): pgvector columns for text and picture embeddings from strata-models (`text-embed`, `image-embed`), a name-to-picture eval in strata-models to choose the models and thresholds, `proposed` aliases (design.md section 4).
- [ ] **E3 specs and drawing**: a look-independent spec by an LLM through strata-models, then strata-agent's diagram task for the SVG, the result stored as a `candidate` picture with its spec (needs an HTTP route in strata-agent that takes a brief, design.md Q9).
- [ ] **E4 audiences and looks of its own**: Etch's own consistent look and the looks by audience.

## The template's milestones

- [x] **M0 scaffold**: repository layout, `uv sync` setup (replaced the earlier `setup_env` scripts on 2026-11-09), `./app` and `app.cmd` launchers, `oslib.py`, `settings.py`, `doctor` CLI command.
- [x] **M1 hello-world backend & CLI**: `greet.py` domain module, `hello` and `messages` CLI commands, FastAPI server (`server/app.py`) with `landing.html` fallback.
- [x] **M2 React web app**: Vite + React 19 + Tailwind CSS v4 frontend (`web/`), hash router (`route.ts`), reverse-proxy-safe API client (`api.ts`), greeting and settings pages.
- [x] **M3 test suites & CI**: hermetic pytest unit and integration suites, Vitest unit (node) and integration (jsdom + msw) suites, coverage gates, and GitHub Actions workflows (`unit.yml`, `integration.yml`).
- [x] **M5 a thin app on the shared libraries** (2026-11-23): strata-python 0.2.6 from PyPI and strata-react 1.3.3; greetings in a database (`strata_python.db`, SQLite fallback, migrations, tested on Postgres too); typed routes, `openapi.json` and generated web types; shared error answers and System page; the plugin's fixtures instead of the template's own; Biome and oxlint on the web side.
- [x] **M4 web app on strata-react**: the frontend rebuilt on [strata-react](https://github.com/jburnhams/strata-react) as a worked example for new apps (Greetings, Log, System, Settings screens; React Router with real paths; TanStack Query through `useLoad`; a theme generated from the subject), with Storybook and `strata-visual` screenshot tests in CI. The API gained `GET /api/system`, `GET /api/messages/page` and `DELETE /api/messages/{id}`, and serves the app at every page path.
