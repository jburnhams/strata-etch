# Implementation plan

Etch's milestones follow [design.md](design.md) (section 9). The template's earlier milestones are at the foot.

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
