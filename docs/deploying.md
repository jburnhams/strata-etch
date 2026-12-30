# Deploying

The app is one process: `uv run etch serve` (FastAPI plus the built React app). Run it however you run long-lived services; [deploy/etch.service](../deploy/etch.service) is a systemd user-unit example.

1. Build the web app once per checkout: `cd web && npm ci && npm run build` (writes into `src/etch/server/static/`, and the picture renderer into `src/etch/coded_render/`). The service also needs `node` on its `PATH` (or `ETCH_NODE`) to draw clocks, fractions and the like and to bake animations; animation videos need `ffmpeg`, and generating their sounds needs strata-models (`STRATA_MODELS_URL`) on the same machine or with its job folder shared, since Etch reads the finished sound from the path strata-models gives.
2. `uv sync --locked --no-dev` installs the runtime dependencies only.
3. Choose where the records go. With nothing set they go to a SQLite file in the app's home, `~/.etch/etch.db` (move it with `ETCH_HOME`), outside the checkout, so a fresh checkout keeps them. For the shared Postgres, give the service `ETCH_DATABASE_URL` (or `STRATA_DB_URL`) and `STRATA_DB_LIVE=1` from an environment file only the service user can read; strata-python's README ("Database") has the rest. The schema is migrated when the server first needs it.
4. Start `uv run --locked --no-dev etch serve --host 127.0.0.1 --port <port>`. In a service, give uv's full path: systemd does not search `~/.local/bin`.
5. Put a reverse proxy in front if you want TLS or a shared hostname. The app works under a path prefix (`/<prefix>/`) with no configuration: see "Reverse-proxy support" in [AGENTS.md](../AGENTS.md). Forward the prefix-stripped path to the app.
6. Check `GET /api/health`: it returns `{"ok": true, "version": ..., "commit": ...}` (`commit` is the checkout's, or null for an installed wheel).
7. To have strata-agent draw pictures, `uv run etch set agent_url https://<strata-agent>` and give the service `ETCH_AGENT_TOKEN` (strata-agent's Etch token) from the same environment file, then restart it. Choose who draws and judges with `etch set author_model ID` and `etch set judge_model ID`, exact ids of models that strata-agent allows. Approving or rejecting a picture strata-agent drew is sent back to it: while it cannot be reached or is busy, the verdict waits and is tried again every 15 minutes; one it refuses is kept with its answer (`etch decisions ID`) and not sent again.

## Keep the service and the repo in step

A service file that names a launch command can go stale when the repo is restructured, and the failure only shows as a restart loop. So:

- Start the app only through the `etch` console script (`uv run etch serve`), never through a path to a source file.
- Change the unit in the same change as any rename of the package, the command or the port.
- After a restart, a port that answers is not proof the right app is running: compare `/api/health`'s `commit` with the checkout's (`git rev-parse HEAD`).
- Records live outside the checkout (step 3), so redeploying never touches them; a new revision in `src/etch/migrations/` is applied on the first request after the restart. Additive migrations do not change stored SVG bytes. A by-name manifest may select a later approval; old template exports retain captured bytes rather than resolving a live name again. The additive `decisions` migration adds review audit rows only: no picture master, spec version or region body is rewritten.
- `089d704781b9` adds the `prepare_jobs` table. After the restart the server prepares every scene, and every new or changed shown model, in the background (`<app home>/cache/looks/ahead`), one at a time at low priority; until a file is there it is made when asked. These jobs are not in `/api/jobs`, so they do not make app-refresh think Etch is busy.
- The drawn files (`<app home>/cache`) are held to `etch set cache_gb N` gigabytes (default 5, a fifth of it kept free). The folder was `stills`: move it to `cache` before restarting, or delete it. The first sweep after an update removes whatever is over, longest unused first.

## Moving from strata-threedee

`etch models adopt` copies strata-threedee's records and files into Etch and only reads the old ones. It finds the old database as strata-threedee did (`THREEDEE_DATABASE_URL`, `STRATA_DB_URL`, the shared Postgres, else `~/.threedee/threedee.db`; `--from` overrides) and the files in `~/.threedee/models` (`--files`). `--dry-run` only counts. It exits 1 if a file is missing.

1. Back up both apps' data with the database owner's procedure.
2. Rehearse on a copy of both, with `ETCH_HOME` or `ETCH_MODELS_DIR` set to a scratch folder, so nothing live is written.
3. Deploy, let the migration run, then `etch models adopt`. Stop strata-threedee, or run the command again after it stops.

## v1 migration and acceptance

Back up with the database owner's normal procedure before upgrading. Rehearse the additive revision on a copy, rather than treating an empty SQLite migration as a populated upgrade check. Keep the earlier SVG hashes/picture IDs and approved requests before migration, then compare them after starting with the new code. The schema check and unit suites cover SQLite and PostgreSQL, but they are not evidence about a private live deployment.

A schema-only PostgreSQL dump also needs its namespace and pgvector created on the destination before restore: the picture vectors use `public.vector`, a type the schema filter does not include. The rehearsal used a throwaway database, applied every migration, and compared all 902 source identities, metadata and actual SVG bytes from the old schema through `99b4b3605633`. There must be no imported human decision rows or invented spec/region contents before a person reviews anything. Never drop or ignore those fields to make a restore succeed; if an optional old field did not exist, compare the fields common to both schemas and then verify its new nullable/default state. Keep SQL dumps, SQL output and credentials out of the repo.

Populate a rehearsal with generic source placeholders:

```sh
uv run etch import flashtap /home/ada/flashtap/src/flashtap/pictures/catalogue.json --noto /home/ada/iconify/noto --lucide /home/ada/iconify/lucide
# set STRATA_TAXONOMY_URL: names are strata-taxonomy's, and Etch answers 503 until it has read them once
# Optional seed missing from the catalogue; run twice to prove idempotency.
uv run etch look add etch --title "Etch drawings"
uv run etch import icons /home/ada/etch/src/etch/seeds/missing-word-concepts.json --noto /home/ada/iconify/noto --look etch
```

Deploy strata-taxonomy first: Etch needs its `GET /api/v1/places` (flags and country names) and `POST /api/v1/understand` (matching by meaning), so check `curl -f <taxonomy url>/api/v1/places` answers before restarting Etch.

Keep licence/attribution records and approved imports. Aliases, kinds, specs, regions and request specs must not invent canonical names. Accept a rollout only after its own checks:

- `uv run strata-db check` passes fresh migration/model/downgrade checks on SQLite and Postgres with pgvector. A populated-copy rehearsal covers what an empty migration cannot.
- `./scripts/check`, the Python integration tests, web gates and visual suite for UI changes pass.
- `uv run etch manifest --look noto --json` repeats byte-for-byte. Check each look consumers pin, not just the default.
- Exercise encoded descriptive names and slashes; inspect media types, `X-Etch-Sha256`, SVG body hashes, regions and immutable spec versions.
- Use strata-python's real `EtchClient` (`available`, `meta`, `svg`, `png`, `manifest`, `request`) with `STRATA_ETCH_URL` pointing to the deployment. Its SVG/PNG methods return raw bytes.
- Snapshot/export consumers retain pinned bytes, full regions/specs, manifest hash and licence metadata. Test that a later live approval does not change an old pinned export.

Drawing and close matching remain disabled until their real-model evaluation and adapter checks are done. Matching by meaning is strata-taxonomy's, with its `close_distance`; it only marks a match as `close` and accepts nothing by itself.
