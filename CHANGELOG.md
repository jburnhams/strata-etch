# Changelog

Newest first, grouped by day. One entry per change, in the same commit or PR as the change.

## 2027-01-01 (A globe turned to a spot, with a dot on it)

**A map's name can say which way a globe looks and ask for a dot.** For Flashtap's globe round (the owner: "use etch
endpoint for maps, extend it to support globe as needed").

- `src/etch/geo.py`, `src/etch/mapdraw.py`: `dot` draws a plain dot at `centre`, or the middle of the area.
- `src/etch/named.py`: `centre=lat,lon` and `dot=true` in a name, as in `map:world by=continents view=globe centre=-25,134 dot=true`.
- `src/etch/maps_api.py`, `web/openapi.json`, `web/src/api.generated.ts`: `GET /api/v1/maps` takes `centre` and `dot`.
- `src/etch/maps_saved.py`: a saved map with a dot is tagged so. `tests/unit/test_geo.py`, `tests/unit/test_named.py`, `README.md`.

## 2027-01-01 (Only pictures of actions, states and parts)

**`etch seen` looks only at pictures likely to show more than their word.** The owner: "I think we can be smarter and
only look at pics that aren't for a noun. Strata taxonomy should have enough metadata to make clear." Sampled first: 19
of 20 pictures of actions and describing words show something else a child could name, 2 to 6 of 20 nouns do.

- `src/etch/seen.py`: `for_more` picks by strata-taxonomy's category (actions, describing, body), not by WordNet meaning,
  which is blank there for nearly all of them, and by name for eight animal parts filed with the animals.
  `MODEL` is now the small group with Haiku first, so a run goes on with another model when Haiku's account is out of
  credit, as it was today (the owner: "free or small group" for model calls). A group call has no batch price, so
  Haiku costs twice what the entry below says: about $0.03 for these 161 pictures.
  `src/etch/cli.py`: `etch seen --every` looks at all pictures. `tests/unit/test_seen.py`, `README.md`, `AGENTS.md`.

## 2027-01-01 (Haiku says what is in each picture)

**`etch seen` asks Haiku, a hundred pictures at a time.** Tried on 30 drawings before the first full run: Haiku named
the main thing in 29, the role's small local default in 6, and a larger local model called the cat a dog. A full run of
about 1,900 pictures costs about $0.20. Corrects the entry below, which left the model to the role.

- `src/etch/seen.py`: `MODEL`, `AT_ONCE` (one low-priority call at a time would have taken days), room in the answer
  for the model to think first (200 tokens came back empty), and a prompt with no example animal in it.
- `src/etch/cli.py`: `etch seen --model`. `tests/unit/test_seen.py`, `AGENTS.md`.

## 2027-01-01 (What is in each picture)

**Etch records what can be seen in a picture, not only what it is for.** The owner met a round that asked for the dog
beside the picture for "dig", a puppy digging: "Need to know from metadata what is pictured somehow and spot the clash."

- `src/etch/specs.py`: `Shows.things`, every name a picture could fairly be given; empty is "looked at, nothing to
  name", absent is "nobody has looked". It reaches apps in every `/meta` answer. No migration: `shows` is a JSON column.
- **new** `src/etch/seen.py`, `etch seen [--limit N | --list]`: strata-models' `vision-language` role is shown each
  approved picture, without its name, and its list is kept. A picture that has one, a person's included, is not asked
  about again, so the command can run after every batch of approvals.
- `src/etch/cli.py`: `etch shows ID --thing dog` for a person's answer.
- `tests/unit/test_seen.py` (**new**), `test_server.py`; `web/openapi.json`, `web/src/api.generated.ts`, `README.md`.

## 2026-12-31 (Browse materials and sounds too)

**Browse covers materials and sounds as well.** The owner asked for anything that fits the taxonomy.

- `src/etch/browse.py`: `kind=sounds` files the sounds in the pictures' tree; `kind=materials` files material looks by
  strata-taxonomy's family, since they are nearly all one node of that tree.
- `src/etch/sounds.py`, `sounds_api.py`, `materials.py`, `solid/api.py`: `GET /api/sounds` and `GET /api/materials`
  take `node` and `fold`.
- `web/src/screens/BrowseScreen.tsx`, `SoundsScreen.tsx`: two more choices; tests, mocks, `openapi.json`,
  `api.generated.ts` and screenshots follow.

## 2026-12-31 (Shared model health checks, scale/render/VLM gates, and side table relabel)

**3D model health checks move onto `strata-python>=1.18.0`, adding real-world scale, multi-angle render, and cached semantic VLM checks.**

- `pyproject.toml`, `uv.lock`: bumped `strata-python[db,svg,model3d,looks]>=1.18.0,<2`.
- `src/etch/solid/health.py`: re-exports shared `strata_python.model3d.health` checks and adds Etch-specific `expected_size` / `check_scale` (Taxonomy world facts with `sizes.txt` fallback) and disk-cached `check_semantic` (top-down front/back renders with steeper `-45°` pitch for flat assets, studio-backdrop prompt via `strata-models` `judge-vision`).
- `src/etch/solid/library.py`, `src/etch/solid/cli.py`, `src/etch/autoapprove.py`, `src/etch/cli.py`: added `check_targets`, `--render` / `--semantic` flags on `etch models check`, `--semantic` gating on `etch auto-approve`, and per-model error handling for `JobFailed` / malformed verdicts.
- `src/etch/solid/packs/simready.toml`: relabeled `lighting-lamp-table-a01` from `"table lamp"` to `"side table"` after the semantic check flagged it.
- `tests/unit/test_solid_health.py`, `tests/unit/test_solid_cli.py`, `tests/unit/test_solid_library.py`, `tests/unit/test_autoapprove.py`.

## 2026-12-31 (Browse 3D models too)

**Browse covers the 3D models as well as the 2D pictures.** The owner asked for both.

- `src/etch/browse.py`: `kind=models` files the models in the same tree, the approved ones unless a status is asked
  for. A branch's size is `count` (was `pictures`).
- `src/etch/server/app.py`, `src/etch/solid/api.py`, `src/etch/solid/library.py`: `GET /api/browse?kind=` and
  `GET /api/models?node=&fold=`.
- `web/src/screens/BrowseScreen.tsx`: a "2D pictures" and "3D models" choice (`?show=models`); tests, mocks,
  `openapi.json`, `api.generated.ts` and the screenshots follow.

## 2026-12-31 (old machinery for Freight Shift's warehouse)

**Five models in the `freight` pack:** `freight shift` variants `works-boiler`, `works-crane`, `works-lathe`, `works-drill` and `works-gears`, made in `makers/freight_depot.py`, each standing on the floor with its back to a wall. They wait for review like the rest of the pack.

## 2026-12-31 (Amazon models that failed the automatic checks)

**A shop's model is mended as it comes in, and `import-abo --mend` does it for those already waiting.** The owner asked for
the Amazon models to be checked against the new checks. Of 153, 13 failed: 8 with small parts inside out, 4 with over
200,000 triangles, and a batting tee whose medium copy loses part of its underside. Another 4 had over 100,000 triangles.
The first two kinds, and those 4, now pass, and drew the same as before beside each other. The tee is as it was: its own file is sound,
and the fault is in the lighter copy.

- **new** `src/etch/solid/mend.py`: triangles that do not show are taken out until 100,000 are left (the surface moves by
  0.1% of its radius at most), closed pieces wound backward are turned, and faces lit from the wrong side get normals of
  their own. A model without these faults keeps its bytes.
- `src/etch/solid/abo.py`, `cli.py`: every product goes through it; `--mend` fetches the waiting ones that fail again. A
  mended model takes the old one's place and still waits for a person; a lost file is made again, and a fault that is left is said; one somebody decided about is left alone.
- `tests/unit/test_solid_mend.py` (**new**), `test_solid_abo.py`, `README.md`.

## 2026-12-30 (More Amazon models: kinds of thing SimReady lacks)

**`import-abo --looked-at` takes 49 more real products, of kinds NVIDIA's SimReady assets do not have.** The owner is
loading SimReady apart and asked what Amazon Berkeley Objects can add to it. Each was drawn beside its shop photo and
its size and weight compared with the listing. Where a side differs by more than a seventh the reason was seen: a
wagon's handle is up, a footrest is tilted, a bench's feet are wider than its seat.

- `src/etch/solid/abo_looked_at.txt`: the new products.
- `src/etch/solid/abo.py`: a fifth field in a list, `pieces`, for a product sold as a set and modelled as one: the
  shop's weight is for all of them (a classroom chair sold in sixes came out at 8.5 kg, and is 1.4 kg). A later run without the list keeps it.
- `src/etch/solid/products.py`, `web/openapi.json`, `web/src/api.generated.ts`, `web/src/mocks/models/handlers.ts`: a product says its `pieces`.
- `src/etch/solid/cli.py`: the help names the field.
- `tests/unit/test_solid_abo.py`: the shared weight, and a count that is no number.
- `README.md`: how many are on the list.

## 2026-12-30 (Browse by category)

**The library can be browsed as a tree.** The owner asked to browse it by strata-taxonomy's hierarchy, with branches too
small to be worth a step folded into the one above.

- **new** `src/etch/browse.py`, `src/etch/server/app.py`: `GET /api/browse` counts pictures into the taxonomy's
  categories; a category with fewer than `fold` pictures (24) is no branch, and its pictures show with its parent's.
  `GET /api/pictures?node=&fold=` lists them; `src/etch/library.py` takes the concepts.
- **new** `web/src/screens/BrowseScreen.tsx` at `/browse`, in the menu; `routes.tsx`, `Layout.tsx`, mocks, `openapi.json`
  and `api.generated.ts` follow.
- **new** `tests/unit/test_browse.py`, `web/tests/integration/BrowseScreen.test.tsx`.
- `pyproject.toml`, `uv.lock`: strata-python 1.16.1, whose client reads the tree.

## 2026-12-30 (Allow encoded hex colours in bundle requests)

**Bundle requests carrying percent-encoded hex colour query params (such as `?colour=%23d32f2f`) returned HTTP 400.**

- `pyproject.toml`, `uv.lock`: bumped `strata-python[db,svg,model3d,looks]>=1.15.1,<2`.
- `tests/unit/test_bundle_api.py`: added a regression test bundling a `%23` hex-colour recolour URL alongside an
  ordinary model request.

## 2026-12-30 (Bulk asset bundle and DB pool relief)

**A caller can fetch up to 256 read-only binary assets in one request, and model/sound file routes no longer hold Postgres connections across disk or CPU work.** Cold loads issuing dozens of concurrent uncached asset requests previously risked exhausting the DB connection pool.

- **new** `src/etch/bundle_api.py`, mounted in `src/etch/server/app.py`: `POST /api/v1/bundle` (`application/x-strata-bundle`, via `strata_python.bundle`), resolving all DB metadata in one short transaction, rolling back immediately, then materializing bytes with zero DB connections held.
- `src/etch/solid/library.py`: DB-only `find_row`, `of_concept_row`, and `instance_row` helpers; per-path `file_lock` in `glb_path` (`level != "full"`), `shrunk_path`, and `still_path`.
- `src/etch/materials.py`: split `paint_model` into DB-only `plan_paint` (skipping `listed(db)` when no material is requested) and pure-CPU/disk `apply_paint`.
- `src/etch/solid/api.py`, `src/etch/sounds_api.py`: switched file/still/frame/sheet/export/canopy routes to the lightweight row lookups and released the DB transaction via `s.rollback()` before slow disk/CPU work.
- `tests/unit/test_bundle_api.py` (**new**); bumped `strata-python>=1.15.0,<2`; regenerated `web/openapi.json` and `web/src/api.generated.ts`.

## 2026-12-30 (Houses in a row)

**A building made to measure can stand against the next one.** In Market World's files the roofs of neighbouring houses ran
about 70 cm into each other, as every building had eaves, a plinth and window surrounds past its side walls.

- `src/etch/solid/api.py`, `measured.py`: `joined=true`; `web/openapi.json`, `web/src/api.generated.ts`, `README.md`.
- `src/etch/generators/building.py`, `building_params.py`: `party_walls`: no windows or half-timbering in the
  sides and nothing past them: a porch too wide for the front is left off, steps and chimneys stop at the walls, and a rear
  wing, cone or dome is refused. Without it every building is as it was.
- `tests/unit/test_solid_measured.py`, `test_generators_building.py`.
- `src/etch/solid/api.py`: the comment on what is cached for good says what may still change behind a model's number.

## 2026-12-30 (Smaller textures, kept as WebP)

**A model's textures are shrunk and kept as WebP when it comes in, and sent in whatever format is asked for.** Asked: "all
textures should be shrunk to sensible amount and webp", "store as webp and serve as whatever format they want", with a
largest size for what comes in. Measured on eight Amazon models, 0.5 to 44 MB as they came: 0.3 to 7 MB kept, and at most
1.4 MB sent to a viewer, where a lighter mesh alone had left a 41 MB file at 41 MB.

- **new** `src/etch/solid/shrink.py`: `kept` (512 pixels for a thing under 25 cm, 1024 under a metre, else
  `texture_size`; the largest halved while a model's pictures are over `texture_mb`), `sent` (1024 pixels at medium, then 512, 256
  and 128) and `in_format`.
- `src/etch/settings.py`: `texture_size`, 2048 pixels, and `texture_mb`, 8, unless set.
- `src/etch/solid/importer.py`: every way in goes through `load`, so all of them shrink. A model already here keeps its file
  and its number when its pack is imported again, also after the settings change, and when its file was lost and is made again. A run's model is found by its key, as its bytes are no longer the ones sent.
- `src/etch/models.py`, **new** `migrations/20261230_4b9ca5a4d786_models_came_as.py`: `came_as`, the hash of the file as it
  came, by which one sent again is known.
- `src/etch/solid/library.py`: each level's file has pictures to match; `shrunk_path`, the whole mesh with smaller pictures,
  for a model with no levels, and for `kits.py`.
- `src/etch/solid/api.py`, `cli.py`: `?textures=webp|jpeg|png` on the four model routes, `--textures` on `etch models get`.
- `tests/unit/test_shrink.py` (**new**), `test_server.py`; `web/openapi.json` and the types made
  from it; `README.md`, `AGENTS.md`; strata-python 1.13.1, whose `compress_textures` can convert.
- `src/etch/cache.py`: a copy with textures of an older version is out of date too. `src/etch/autoapprove.py`: a real
  product's model always waits for a person, as the owner asked.
- `web/tests/integration/LooksScreen.test.tsx`: the WebGPU test looks at another scene than the one before it, whose last
  request it could count as its own (it failed CI once).

## 2026-12-30 (Sound new assets are approved without a person)

The server now approves, every quarter of an hour, a new picture, 3D model or material look whose concept has nothing
approved yet and which passes its checks, and moving-part sets where nothing moves or only wheels turn cleanly. Nothing is
rejected by a check: what does not pass waits for a person, as sounds and animations still do.

- **new** `src/etch/autoapprove.py`, `etch auto-approve [--dry-run]`. Decisions are recorded as actor `auto` (moving-part sets have no actor: their note starts `auto:`), and are not
  sent to strata-agent as a person's verdict.
- **new** `src/etch/motion.py`: moving parts posed at the ends of their movement.
- **new** `tools/motion_dataset.py`: past decisions as the dataset of strata-models' `part-motion` eval.

## 2026-12-30 (Amazon Berkeley Objects' products)

**Real products' 3D models, each with everything the dataset says of it.** The owner asked for the full models with all
their data. 7,953 products have a model (glTF, metres, CC BY 4.0), about 155 GB in all; 7,475 can be told what they are.

- **new** `src/etch/solid/abo.py`, `src/etch/solid/cli.py`: `etch models import-abo` (`--thing`, `--per-thing`, `--limit`,
  `--approve`, `--data`, `--dry-run`). Models go in unchanged, as candidates unless `--approve` is given.
- **new** `src/etch/solid/products.py`, `src/etch/models.py`, **new** `migrations/20261230_cf50e9a5a1b2_model_products.py`:
  `model_products` keeps every marketplace's listing and the model's own figures.
- `src/etch/solid/library.py`, `web/openapi.json`, `web/src/api.generated.ts`, `web/src/mocks/models/fixtures.ts`:
  `product` on a model's detail.
- **new** `tests/unit/test_solid_abo.py`.
- **new** `src/etch/solid/abo_looked_at.txt` (`--looked-at`, or `--ids FILE`): 104 models each looked at. `NOTICE` credits.
- A shop's width, height and length are put in the order that fits the model; listing text holding an email address is left out.
- `web/src/screens/ModelScreen.tsx`: **The real one** on a model's page, with its mock, story, test and baselines.
- Not done: the catalogue photographs and turntable images, and the part labels.

## 2026-12-30 (NVIDIA SimReady Assets pack)

**Added the `simready` model pack for `nvidia/simready-assets` (CC-BY-4.0) and bumped `strata-python` to `>=1.13.0,<2`.**
Asked to deploy the upgraded Etch build and import the SimReady assets with `0.2%` hero reduction, WebP textures, and
embedded physics.

- **new** `src/etch/solid/packs/simready.toml`: 6 SimReady assets (`file cabinet`, `office chair`, `book`, `fork`,
  `croissant`, `soy sauce`) with `review = true`, `own_physics = true`, and `real_size = true`. `soy sauce` omits
  `variant` so the concept has a plain entry across packs.
- `pyproject.toml`, `uv.lock`: bumped `strata-python[db,svg,model3d,looks]` to `>=1.13.0,<2` for USD
  `KHR_physics_rigid_bodies` export and `ground_center`.
- `tests/unit/test_solid_importer.py`: registered `simready` in `test_the_packs_in_the_repository_are_whole` and added
  `test_simready_pack_imports_khr_physics_and_webp_with_levels`.

## 2026-12-30 (Stale cache files are cleared, new models always prepared)

- `src/etch/cache.py`: files made by an older version of their maker, and other files unused for a month,
  are removed without waiting for the cache to fill.
- A fifth of `cache_gb` is kept free: past four fifths, replaced prepared copies go first (whatever their age beyond 15
  minutes), then the longest unused.
- `src/etch/solid/ahead.py`: replaced prepared files go six hours after their last use, superseded and rejected models'
  too, and so do prepared copies made on request. New and changed models are always prepared ahead (the 80% rule is gone); one removed to make room is made again
  only when looked at.

## 2026-12-30 (The drawn files are held to a size)

`~/.etch/stills`, now `~/.etch/cache`, had grown to 5 GB, as every model was made ready for the browser and nothing made on request was dropped.

- **new** `src/etch/cache.py`: past the `cache_gb` setting (default 5) what has gone longest unused is removed, down to
  nine tenths of it, and made again when asked for. Downloaded scans and material swatches are outside it.
- `src/etch/solid/ahead.py`: models not yet made are prepared ahead only while the cache is under 80% of its size; scenes
  and changed models are remade as before.

## 2026-12-30 (Buildings made to measure)

**A town building can be asked for at an exact width, depth and wall height.** Market World's OpenUSD files refer to Etch's
buildings, and a finished model scaled to fit was narrower than the rooms inside it (a house 5.3 m wide for one of 6.4 m).

- **new** `src/etch/solid/measured.py`: generates the approved preset again at the size asked, sharing the height out between
  its floors. Fixed and round shapes (clock tower, bandstand, church, ...) are refused, and so is one nobody has approved.
- `src/etch/solid/api.py`, `web/openapi.json`, `web/src/api.generated.ts`: `GET /api/v1/buildings/{name}/model.glb`.
- `src/etch/generators/building.py`: `centre_on_walls`, as steps and barrels in front put the middle of the whole model
  somewhere else. Without it every building is as it was.
- **new** `tests/unit/test_solid_measured.py`; `README.md`: how to ask.

## 2026-12-30 (Upgraded animals, Batch & Captain Edd, 36 moves, procedural sounds)

**Richer town cast across all shared animal rigs.** Asked to upgrade existing animals with more animations, sounds, and
sculptural detail, add signature residents for the bakery and town places, and give every shopper the full carry rig.

- `makers/moves.py`: expanded shared skeletal animations from 26 to 36 (`knead`, `nudge`, `doze`, `count_rows`, `stir`,
  `wave`, `yawn`, `clap`, `read`, `cheer`).
- `makers/animals.py`, `src/etch/solid/packs/animals.toml`: added specular eye catchlights across every animal, fringed
  scarf tassels, brow ridges + scalloped shawl hem + violet brooch gem on `toad` (Bramble), `shopper` outfits for `duck`
  (bonnet), `cat` (cape), and `rabbit` (Wick's peaked lamplighter cap), plus new `badger` (Batch: bold continuous face
  stripes, tilted baker's hat, apron, wooden spoon, red tea towel, flour dusting) and `otter` (Captain Edd: Breton jersey,
  yellow oilskin sou'wester) on the 30-bone carry rig.
- **new** `makers/sounds.py`, `tests/unit/test_makers_sounds.py`: deterministic pure-NumPy CC0-1.0 32 kHz mono 16-bit PCM
  WAV synthesizer for `badger`, `toad`, regulars, `bakery`, and `potion shop` Foley.
- `tests/unit/test_makers_moves.py`: updated for all 36 moves and minimum swing coverage on the 10 new moves.

## 2026-12-30 (The agreed words for a town)

**The town maker writes strata-python's new names.** Asked: "use the new names", from the
[`world` glossary](https://github.com/jburnhams/taxonomies/blob/main/domains/world/glossary.md). A generated town is the same
model, byte for byte; its document says plots, links and fixtures where it said lots, edges and props.

- `src/etch/generators/town.py`, `tests/unit/test_generators_town.py`: the renames, and only for strata-python's town format.
  Etch's own `street_prop` generator, `prop_type` parameter and `PropPlacement` keep their names, and a plot's id still starts `lot_`.
- `pyproject.toml`, `uv.lock`: strata-python 1.11.2, which has the names and still reads documents with the old ones.

## 2026-12-29 (On-demand GLB normalization and texture caps)

**Expose `strata-python`'s two-pass GLB normalization and texture compression over HTTP and CLI.**

- `src/etch/solid/api.py`: add `?normalize=true` and `?max_texture=N` (`64..2048`) to all four model `model.glb` routes (not `/api/v1/kits/{name}/model.glb`), using `BY_NAME` cache headers for transformed responses while preserving `?texture=N` procedural material baking and the un-transformed `FileResponse` fast path.
- `src/etch/solid/cli.py`: add `--normalize` and `--max-texture` to `etch models get` (requiring `-o/--out`, rejecting values outside `64..2048`, and refusing to overwrite the stored source GLB).
- `web/openapi.json`, `web/src/api.generated.ts`: regenerated for the new query parameters.
- **new** `tests/unit/test_normalize_api.py`: cover `?max_texture=`, `?normalize=`, `422` bounds, `?texture=` coexistence, cache headers, and CLI flags.

## 2026-12-29 (freight models: more that can be recoloured)

**Every surface worth changing on the freight models can take another colour or material.** Asked: as many as possible where appropriate, such as sofa cloth, so a game can customise them.

- `makers/freight_cargo.py`: wood legs and frames, sofa feet, felt, cloth, rope, linings, blankets, hanging clothes, tape and the fitted bases' top are now parts.
- `makers/freight_depot.py`: van trim, rails, lining, chassis and floor, brickwork, stone, wood, apron and yard too; surfaces whose colour is in their picture declare the whole picture as their patch.
- `src/etch/solid/packs/freight.toml`: written again by the makers. The aluminium trim is a part; other metal fittings, glass, lamps and rubber stay as drawn.

## 2026-12-29: browser faults are logged

- Takes strata-react 3.24.6 and starts its client log in the web app's `main.tsx`, so errors and slow or failed requests reach the site's collector.

## 2026-12-29 (Turn the Day looks: luminous, impressionist, watercolour-wash)

**Three new artistic looks served by Etch.** Asked: add each of the Turn the Day looks to Etch (`luminous`, `impressionist`, and `watercolour-wash`, leaving existing `watercolour` untouched).

- `pyproject.toml`, `uv.lock`: bump `strata-python[db,svg,model3d,looks]` to `>=1.11.1,<2` for the three looks in `model3d.looks`.
- `tests/unit/test_solid_looks.py`: assert `luminous`, `impressionist`, and `watercolour-wash` are listed by `/api/v1/looks` and their `.wgsl` and `.json` files are served by `/api/v1/looks/files/`.

## 2026-12-28 (foliage textures)

**A foliage texture made from our own leaves.** Asked: the solid body of the maze hedge shows through; procedurally make
a texture that matches the leaf models, by rendering very many of them on top of each other.

- **new** `src/etch/generators/canopy.py`: heaps leaf models and looks down on them: a tileable colour map and normal
  map, seeded.
- `src/etch/solid/api.py`, `src/etch/solid/library.py`: **new** `GET /api/v1/canopy.png?leaf=name[:variant]`, from the
  approved models, drawn once and kept.
- `src/etch/generators/cli.py`: **new** `etch generate canopy`.
- `web/openapi.json`, `web/src/api.generated.ts`: the route.
- **new** `tests/unit/test_generators_canopy.py`; `README.md`.

## 2026-12-29 (Freight Shift: things and their bases apart)

**Cargo is now the thing alone, and the base or pallet under it a model of its own.** Asked: separate the footprint and other
freight details so the models can be used in other games, and packed in more ways.

- `makers/freight_cargo.py`: each thing is `prop` (the crate is the plain one) standing on y = 0, with no base and no base
  colour. **New** `fitted base` and `pallet` models for every footprint, with the same four moves.
- `makers/freight.py`, `src/etch/solid/packs/freight.toml`, `tests/unit/test_makers_freight.py`,
  `makers/README.md`: to match.

## 2026-12-29 (Freight Shift: a corner piano)

**The grand piano is a corner of three squares, not an L of four.** Asked: the L looked a bit weird.

- `makers/freight_cargo.py`: the keyboard is as it was and the case behind it half as long, so it fills two by two less the
  treble corner. `tests/unit/test_makers_freight.py` to match.

## 2026-12-29 (Cages are for fighters)

**The cage holds the human fighters, not animals.** Asked: animals are people in this world.

- `src/etch/solid/kits.py`, `README.md`, `makers/holders.py`: the cage is described and shown with `knight`, `soldier` and
  `pirate`. Any model that fits can still be put inside.

## 2026-12-29 (a grain for each wood)

**The drawn woods are told apart by more than colour.** Asked: each wood its own grain.

- `src/etch/seeds/materials.json`: drawn oak, pine, walnut, birch, plywood and cedar each use their own generator.
- `src/etch/textures.py`: `VERSION` 7, so kept textures and pictures are made again.
- `pyproject.toml`, `uv.lock`: strata-python 1.9.9 or later, which has these generators.

## 2026-12-29 (Kits: one model for a set of sizes, cages and glass cases)

**Etch puts a kit together: ask for a lorry, van, cage or glass case with its sizes and get one GLB.** Asked: different
dimensions with one model, with cab colours and materials for each part, extending Etch to do it; and a cage that can
contain the animals and a glass case that can contain other things, both of variable size.

- **new** `src/etch/solid/kits.py`: the kits as data (parameters, pieces, room inside), what goes inside and where, and the
  files kept. What is inside is never resized: the smallest size that holds it is chosen, or a size too small is refused
  with the one that would do.
- **new** `src/etch/solid/compose.py`: many files as one, each mesh, picture and skeleton written once. Animated contents go
  on moving; moves of one name play together.
- **new** `src/etch/solid/kit_layouts.py`: where every piece goes. `lorry_layout`, `van_layout` and the sizes and kinds they
  use moved here from `makers/freight_lorry.py` and `makers/freight_depot.py`, which are not in the installed app.
- `src/etch/solid/api.py`: `GET /api/v1/kits`, `/api/v1/kits/{name}/meta` and `/api/v1/kits/{name}/model.glb`;
  `web/openapi.json` and `web/src/api.generated.ts` with them.
- `src/etch/materials.py`: `has_surface`, whether any of some materials takes `texture=`.
- **new** `makers/holders.py`, `src/etch/solid/packs/holders.toml`: a cage in 11 pieces and a glass case in 9, and one whole
  glass case, each waiting for a person. `makers/build.py` builds them; their surfaces are in `makers/freight_depot.py`.
- Tests: **new** `tests/unit/test_solid_kits.py`, `test_solid_compose.py`, `test_makers_holders.py`,
  `tests/integration/test_kits.py` and `tests/utils/shelf.py`; `tests/utils/shapes.py` (a box that moves),
  `tests/unit/test_solid_importer.py` and `test_makers_freight.py`.
- `README.md` ("Kits"), `docs/overview.md`, `makers/README.md`, `AGENTS.md`, `tests/unit/README.md`.

## 2026-12-29 (Freight Shift's cargo: shapes and damage)

**Cargo in the shapes things really are, and four ways for each to come to grief.** Asked: a grand piano that is an L, more
things that are naturally an L or a corner, and cargo that can be dropped, squashed or otherwise damaged.

- `makers/freight_cargo.py`: the piano is an L of four squares (it filled a square of two by two). **New** pieces: a chaise sofa (the other L),
  a corner desk, a baker's corner counter with a glass case and a till, a conversation seat (an S), the theatre's flying
  machine (a T) and a canoe (four in a row). In every piece, what can come loose is now a node of its own, and glass is made
  of the pieces it breaks into.
- **new** `makers/freight_damage.py`: the clips `bumped` and `dropped`, which end at rest, and `squashed` and `broken`, which
  hold the damage. What breaking means is the piece's own: keys fly off the piano, the case's glass falls in on the cakes,
  the wardrobe's mirrors and doors go, the crate's lid bursts, the canoe parts in the middle.
- `src/etch/solid/packs/freight.toml`: the new models, each waiting for a person. The older pieces' bytes changed too, so
  they are to be reviewed again.
- `tests/unit/test_makers_freight.py`: the shapes, and every move of every piece.
- `makers/README.md`: the cargo's shapes and moves.

## 2026-12-29 (Freight Shift's flatbed lorry)

**A flatbed lorry in pieces, for any size of chassis and bed.** Asked: the vehicle as separate parts, a cab and chassis at
most two units wide under a bed up to three, chassis lengths 1 to 4, beds from 1x1 to 3x4, cab colours, several kinds of
flatbed, and several materials for each.

- Fixed the van cab's front and roof, which were wound inside out (`makers/freight_depot.py`), so a game that hides back faces drew no roof.
- **new** `makers/freight_lorry.py`: 32 pieces (cabs, chassis, decks, sides, corners, headboards), none ever stretched;
  `lorry_layout` lists the pieces of one lorry and refuses the sizes that could not stand. Colours and materials are
  Etch's own `colour.<part>` and `material.<part>`: no file is made twice for them.
- `makers/freight_depot.py`: the lorry's surfaces in `SKINS`. The van's other pieces and the depot's are the same bytes as before.
- `makers/freight.py`, `src/etch/solid/packs/freight.toml`: the lorry's models, each waiting for a person.
- `tests/unit/test_makers_freight.py`: every size laid out, bed edges that meet, skins that face outwards, and a bed served
  in other materials through the API.
- `makers/README.md`: the kit.

## 2026-12-28 (Freight Shift's depot models)

**Models for the first Freight Shift job.** Asked: start on the Freight Shift spec, making new models with the generator
code and the existing materials.

- **new** `makers/freight_cargo.py`: 16 pieces of cargo, each on a base that is exactly its footprint.
- **new** `makers/freight_depot.py`: a removal van assembled from one-square pieces for any floor from 2x1 to 4x3, and the depot.
- **new** `makers/freight_marlow.py`: Marlow the pangolin on the standing animals' bones, and the folding rule.
- **new** `makers/freight.py`, `src/etch/solid/packs/freight.toml`: the pack, each model waiting for a person.
- `makers/build.py`, `makers/README.md`: build and import the pack.
- **new** `tests/unit/test_makers_freight.py`; `tests/unit/test_solid_importer.py`: the new pack.
- After review: `freight_cargo.py` run on its own exits 1 when a model fails its checks; `freight_marlow.py` keys the
  load's socket on every sample of `lower`; `freight_depot.py` says the far wheel plays `drive` backwards; the freight test finds `makers` through pytest's `pythonpath` (`pyproject.toml`), with no
  `sys.path` change.

## 2026-12-28 (icing look)

**The icing look.** Asked: put Cube Cakes and the icing look live.

- `uv.lock`, `pyproject.toml`: strata-python 1.9.7, which adds the `icing` look.
- `tests/unit/test_solid_looks.py`: **new** test that the look is listed and its files served.

## 2026-12-28 (finer drawn looks, four scans retinted)

**Sharper drawn surfaces, and four scans that did not look like their names.** Asked: better procedural textures; thatch,
sandstone, green marble and red leather looked wrong.

- `uv.lock`: strata-python 1.9.6, with finer drawn wood, brick, cobblestone, leather and cloth.
- `src/etch/textures.py`: `VERSION` 6, so kept textures and pictures are made again. Looks already approved change too.
- `src/etch/seeds/scans.json`, `src/etch/seeds/materials.json`: thatch is straw, sandstone lighter, green marble and red
  leather brighter.
- `src/etch/materials.py`: loading a retinted scan updates its look and keeps the decision on it.
- `tests/unit/test_materials.py`: **new** test for that.

## 2026-12-28 (scanned textures)

**About 50 more scanned looks, each askable by name.** Asked: better texture packs, and more for variety; then paler pine
and birch.

- `src/etch/seeds/scans.json`, `src/etch/seeds/materials.json`: CC0 scans from Poly Haven and ambientCG, added as
  candidates. Pale pine and pale birch are new looks; the first pine and birch scans stay, as "honey pine" and "brown
  birch".
- `src/etch/materials.py`, `src/etch/scans.py`, `src/etch/review.py`: a scan may have a `variant` name ("red leather").
  `material=red leather` asks for it; `material=leather` still means the usual look. Loading tells two scans with the same
  factors apart.
- `web/src/`: the variant is the look's title.
- `uv.lock`: strata-python 1.9.4, so a sample block's picture shows the surface's relief (grain, mortar, weave).

**Plywood, wool, leather, pine, oak and birch can be a scan of the real thing.** Asked: CC0 scanned textures beside the procedural looks, waiting for review, with source and licence.

- **new** `src/etch/scans.py`, `src/etch/seeds/scans.json`: a `scanned:<name>` recipe; each scan's page, licence and checksums. Fetched on first use and kept in the cache, so none is in git.
- `src/etch/materials.py`, `seeds/materials.json`: six more looks, candidates of their own beside the approved ones (approving one makes it what `material=oak` gets, being the newest). `etch materials load` adds them.
- `seeds/materials.json`: terracotta is plain matt clay (`procedural:plaster`), not glazed tiles.
- `src/etch/textures.py`: bakes them in-process. A tile is a metre across, so anything larger shows it again.
- `web`: a material's page says where a scan came from. **new** `tests/unit/test_scans.py`.

## 2026-12-28 (materials you can tell apart)

**Sample blocks read as their material.** Asked: cedar did not look like cedar; carry on until the blocks can be recognised.

- `src/etch/seeds/materials.json`: woods use `procedural:wood_grain` in their own two colours (timber `wood_planks`); brick, cobblestone, terracotta (as tiles), leather, cotton and wool use the procedural generators, whose Infinigen presets streaked down the sides of a block; steel and zinc `brushed_metal`.
- `pyproject.toml`, `uv.lock`: strata-python 1.9.3, whose stills show a reflection on metal.
- Still short: plywood and wool, and one wood from another beyond colour; a scanned CC0 texture is the way there.

## 2026-12-28 (model health checks)

**Etch looks for faults in models itself.** Asked: "have a model health check to programmatically spot issues?", after a robin that was inside out and foliage that only swung as one block.

- **new** `src/etch/solid/health.py`: faces wound against their normals (fail), clips that only move the whole model (warn), and with `--waste`, spare, flat or hidden triangles from `strata_python.model3d.waste` (warn).
- `src/etch/solid/{cli,library}.py`: `etch models check [pack ...] [--waste]`; a model's detail carries the quick checks as `health`. Nothing is blocked from approval yet.
- `web/src/screens/ModelScreen.tsx` lists the faults above the decision; `web/openapi.json`, `api.generated.ts`, mocks.
- **new** `tests/unit/test_solid_health.py`; CLI and model screen tests.

## 2026-12-28 (zoom buttons on 3D views)

Asked: "should have zoom controls on viewer".

- `web/package.json`, `package-lock.json`: strata-react 3.24.1, whose 3D views have Zoom in and Zoom out beside Reset view.

## 2026-12-28 (colour the hedge's leaves in groups)

**The hedge's leaves, petals and berries can be repainted, leaf groups separately.** Asked: named parts to tint each differently.

- `generators/foliage.py`, `solid/packs/hedge.toml`: each sprig's leaves are dealt into three materials, declared as `shaded` parts.
- `materials.py`: none of these parts is the main one, so `material=` and the Model page's whole-model choice still paint all of the model; `tests/unit/test_materials.py` holds it.
- `pyproject.toml`, `uv.lock`: strata-python 1.9.2 (`Part.shaded`).
- `web/openapi.json`, `web/src/api.generated.ts`: `shaded` on a part.
- `tests/unit/test_generators_foliage.py`, `tests/unit/test_colours.py`: leaf groups paint separately; parts report `shaded`.

## 2026-12-28 (materials in their own colour; woods that look like wood)

Cedar did not look like cedar: shader presets ignored the look's colour (cedar was weathered grey decking).

- `src/etch/textures.py`: a shader preset takes `?colour=` (repaint, keeping light and dark) and `&scale=` (features that many times larger); `VERSION` 5.
- `src/etch/bake_worker.py`: applies both; brick walls are drawn on each face, where they were smeared into stripes down the sides.
- `src/etch/seeds/materials.json`: woods use Infinigen's solid grain presets in their own colours (no planks); other presets are repainted in the look's colour; steel, iron and zinc are repainted too, on their glossy colour; slate is slates, not bricks. Run `etch materials load` to apply.
- `tests/unit/test_textures.py`: the new recipe options.
- `README.md`: says what a preset takes.

## 2026-12-28 (the robin right side out, and leaves that move and differ)

**The hedge's robin looked inside out, and its foliage only swung as one block.** Asked after looking at them on the review page.

- `generators/foliage.py`: the lofted body, head and wings are wound anticlockwise from outside; each sprig leaf, berry leaf and every third tuft of the clump is its own node on its stalk, and `sway`, `rustle`, `bob` move them out of step. Each leaf also has its own seeded shade.
- `tests/unit/test_generators_foliage.py`: tests for both.

## 2026-12-28 (Hazel the squirrel and her treats)

**The Treasure Maze's explorer and treasure.** Asked: a better model for the hero, and treasure to match, as big detailed squirrel delights.

- `makers/animals.py`, `src/etch/solid/packs/animals.toml`: a red squirrel on the shared animal skeleton, with ear tufts, a brush, a scarf and a map satchel.
- **new** `makers/treats.py`, `src/etch/solid/packs/treats.toml`: a golden acorn, hazelnut stump, pine cone, walnut cake, berry jam and toadstool basket, each waiting for a person.
- `makers/build.py`, `makers/README.md`, `tests/unit/test_solid_importer.py`: the new pack.

## 2026-12-28 (per-material pages, bevelled sample blocks, and paginated materials library)

**Follow-up to PR #121: adds a dedicated detail page per material (`/materials/:id`), switches flat-shaded spheres to 1m bevelled sample blocks, adds cursor pagination/facets/decisions/downloads/WebGPU viewer scenes, and warms them in both background sweeps and `etch materials prebake`.** Asked: "materials review just shows a coloured sphere, doesnt seem to have any texture. Everything about it for material doesnt go anywhere. should have materials library page with a page per material".

- `src/etch/materials.py`: added `MaterialDetail`, `MaterialFacets` (with `families_by_status`), `MaterialDecisionIn`, `page()`, `facets()`, `detail()` (UTC-normalised `created_at`), `decide()` (validates taxonomy before committing), `_bare_swatch_glb()` (1m bevelled sample block via `SceneBuilder.add_beveled_box`), `swatch_glb_of()`, `draw_swatch()`, `swatch_glb()`, `swatch_png()` (allowlisted `SWATCH_SIZES`), and `prebake_swatches()`; bumped `SWATCH_VERSION = 2` so cached spheres re-render as bevelled blocks. Preserved `Surfaced`, `surfaced()`, `can_draw()`, `picture_path()`, and `draw_ball()` for `src/etch/solid/ahead.py` with no circular import.
- `src/etch/solid/ahead.py`: `run_ball()` now warms WebGPU scenes via `painted(materials.swatch_glb_of(of))` before publishing `swatch.png`.
- `src/etch/review.py`: `Preview = "material"`; `_materials_queue()` returns `src="/api/materials/{id}/swatch.glb"` and `link="/materials/{id}"`.
- `src/etch/solid/api.py`: replaced PR #121's unpaginated `GET /api/materials` / `ball.glb` / `ball.png` with `GET /api/materials` (`Page[Offer]`), `GET /api/materials/facets`, `GET /api/materials/{look_id}`, `POST /api/materials/{look_id}/decision`, `GET /api/materials/{look_id}/swatch.png`, `GET /api/materials/{look_id}/swatch.glb`, and `GET /api/v1/materials/{look_id}/viewed`. Public `GET /api/v1/materials` stays untouched.
- `src/etch/cli.py`: added `etch materials prebake` (passing `prepare=ahead.painted`).
- **new** `web/src/materials.ts`, `web/src/screens/{MaterialLook,MaterialScreen}.tsx`; replaced `web/src/screens/MaterialsScreen.tsx` (URL-synced search/family/status filters using per-status families, facets summary, cursor pagination, links to `/materials/:id`) and removed `web/src/screens/MaterialBall.tsx`.
- `web/src/screens/ReviewQueue.tsx`, `web/src/routes.tsx`, `web/src/mocks/{handlers,models/handlers,materials/handlers}.ts`, `web/stories/{materials,material}.stories.tsx`, `web/strata-visual.config.ts`, `web/tests/unit/materials.test.ts`, `web/tests/integration/{MaterialsScreen,MaterialScreen,ReviewScreen}.test.tsx`, `tests/unit/test_materials.py`, `web/openapi.json`, `web/src/api.generated.ts`, `README.md`, and material visual baselines. Kept `web/src/screens/Layout.tsx` untouched from `main`.

## 2026-12-28 (black metals)

Iron, steel and zinc baked black: their presets are glossy shaders, which the diffuse colour bake does not see.

- `src/etch/bake_worker.py`: for such a material, take the glossy colour and mark the surface as metal.
- `src/etch/textures.py`: `VERSION` 4.
- `tests/unit/test_textures.py`: bakes a metal with the real baker.

## 2026-12-28 (living hedge parts)

**Each part of a living hedge as its own animated model.** Asked: make each part of the hedge an asset in Etch for reuse with animations, with real shape and less detail far away, using the library's own simplifier and no second models. Every blade is a closed solid with no UVs, which that simplifier needs. Then, on seeing them: the robin and clump looked flat and low in detail.

- `generators/foliage.py`: shading is painted into the vertex colours, the robin is lofted smooth with rows of feathers, leaves have raised veins; `hedge.toml` written again. `uv.lock`: strata-python 1.9.0, whose simplifier has coarser levels. The painted shading keeps the medium and low copies close to full size (the simplifier holds the colour lines); the tiny and speck copies are the far ones. The parts can no longer be repainted, because the library will not tint over vertex colours.
- `web/openapi.json`, `api.generated.ts`, `tests/unit/test_solid_by_id.py`: the API now takes the `tiny` and `speck` levels.

- **new** `src/etch/generators/foliage.py`: four leaf sprigs, a dog rose, a berry cluster, a hedge clump and a robin, each with its own looping clips; medium and low copies are the library's.
- **new** `src/etch/solid/packs/hedge.toml` (written by the generator; every model waits for a person), `tests/unit/test_generators_foliage.py`.
- `generators/cli.py`: `etch generate hedge-pack`. `README.md`, `docs/overview.md`, `tests/unit/test_solid_importer.py`: the new pack.

## 2026-12-28 (baked surfaces in patches, and granite)

A textured ball came out as a patchwork of triangles, and the three granites did not bake.

- `src/etch/bake_worker.py`: join corners that sit together before unwrapping (the ball gives each triangle its own, so each became an island of a few pixels); make a material of a preset that returns the shader's parts.
- `src/etch/textures.py`: `VERSION` 3, so what is kept is baked again.
- `tests/unit/test_textures.py`: bakes a granite with the real baker.

## 2026-12-28: materials show their surface, and have a page

Asked: materials showed no detail on the review page, and there was no materials page. The preview was a ball drawn from colour, metalness and roughness only.

- `src/etch/materials.py`: `ball` (a sphere with the look's surface baked on) and `ball_picture` (a still of it) replace the flat `swatch`.
- `src/etch/solid/api.py`: `GET /api/materials?status=`, `/api/materials/{id}/ball.glb` and `ball.png`; `swatch.svg` is gone.
- `src/etch/review.py`: a material is reviewed as a `surface`, turned round in the browser.
- **new** `web/src/screens/MaterialsScreen.tsx`, `MaterialBall.tsx`; `ReviewQueue.tsx`, the routes, nav and mocks. The first view of an Infinigen surface bakes it, so it takes a while.
- `src/etch/solid/ahead.py`: every ball not yet drawn is queued at start and every five minutes, so the pages show pictures made ahead. The page filters by status, family and words.
- `tests/unit/test_materials.py`, **new** `web/tests/integration/MaterialsScreen.test.tsx`.
- `web/tests/visual/baselines/`: rewritten on the CI runner; every app screen moved by the new Materials entry in the nav, plus the new page.

## 2026-12-28 (ground, sea and sky models; birds)

**Fuller houses.** Asked: improve the house models, keeping their design.

- `src/etch/solid/packs/made.toml`, `sizes.txt`: `storybook` variants of house, cottage and cabin (scripts: strata-threedee `made/models/storybook_houses.py`).

**Detailed trees and bushes.** Asked: more and higher poly big tree and bush models.

- `src/etch/solid/packs/made.toml`, `sizes.txt`: oak, birch, willow, poplar, apple and spruce trees and three bushes, with repaintable leaves (scripts: strata-agent `made/models/trees_1.py`).

**Plants and trees can be repainted.** Asked: vary their colours in Post Island.

- `src/etch/solid/packs/made.toml`: `parts` for the two trees (leaves), the grasses, sprig, clover and fern (leaves), the flowers (petals) and the mushrooms (caps).

**10 more of our own models: puffins, terns, geese, pelicans and parrots, with repaintable feathers.** For Post Island.

- `src/etch/solid/packs/made.toml`: their entries with `parts`, so `?colour=` repaints them; the gull gained `parts` too (scripts: strata-agent `made/models/birds_1.py`).
- `src/etch/solid/sizes.txt`: their sizes, as modelled.

**28 more of our own models: grasses, flowers, mushrooms, stones, boats, gulls and butterflies.** For Post Island.

- `src/etch/solid/packs/made.toml`: their entries (scripts: strata-agent `made/models/ground_1.py`).
- `src/etch/solid/sizes.txt`: their sizes, as modelled.

## 2026-12-27 (standing animal carry sockets and 6 carry/shop animations)

**Upgraded all 14 standing and 10 shopper animal rigs from 27 to 30 bones (`carry.L`, `carry.R`, `carry.two`) and from 20 to 26 animations (`carry_walk`, `carry_idle`, `hold_walk`, `impatient`, `peer`, `serve`).** Asked: "upgrade the animal models with added animations and ways for them to carry items".

- **new** `makers/rig.py`: pure-Python stdlib `frame(...)` builder and `CARRY_BONES` (`carry.L` on `hand.L`, `carry.R` on `hand.R`, `carry.two` on `chest` cleared forward by species-specific `carry_depth`).
- `makers/animals.py`: wraps `rig.frame(...)` as numpy arrays and tunes `carry_depth` across species (`0.20` for frog up to `0.38` for elephant).
- `makers/moves.py`: added `carry_walk`, `carry_idle`, `hold_walk`, `impatient`, `peer`, and `serve` (all respecting `hop`, `wings`, and `girth`).
- `tests/unit/test_makers_moves.py`: verifies the 30-bone skeleton and all 26 animations across `Manner` variants.
- `makers/README.md`: updated bone/move counts.

## 2026-12-27 (streetscape generators, procedural PBR materials, and 6-layer Turn the Day TownDocument)

**Street furniture, signs, kerbstones, park/rail/river generators (`streetscape` pack), dual-backend pure-Python procedural PBR baking (42/42 materials textured), and the 6-layer `TownDocument` for `turn_the_day` and future town/city builders.**

- `src/etch/textures.py`, `src/etch/materials.py`: extended `check_recipe()` and `bake()` to accept `procedural:<name>[?k=v&...]` recipes backed in-process by `strata_python.model3d.textures` (zero Blender dependency), while preserving Infinigen 2 baking (`ETCH_INFINIGEN_PYTHON`), `slim.slim()` on baked outputs, and `choices().bakes` behavior when approved looks have no recipes.
- `src/etch/seeds/materials.json`: expanded from 34 to 42 materials (adding `asphalt`, `gravel`, `flagstone`, `cast iron`, `bronze`, `enamel`, `bark`, `soil`) and gave all 8 new and 8 previously-untextured materials verified `procedural:*` recipes (42/42 textured).
- **new** `src/etch/generators/{street_params,street,curated_street}.py`, `src/etch/solid/packs/streetscape.toml`: 37 parameterized multi-part physics-enabled props (kerbstones, pavements, zebra crossings + Belisha beacons, road drains, manhole covers, arched stone bridge, river jetty + swinging brass bell, fingerpost, signs, noticeboard, A-frame sign, bus shelter, postbox, phone box, street lamp, bollards, litter bin, bench, picnic table, planter box, fountain, bike rack, fences/railings/walls/gates/hedgerows, village pump, handcart, football goal, railway track, duck pond), with `variant = "town"` on colliding pack names (`pavement`, `postbox`, `bench`, `fountain`, `railway track`).
- `src/etch/generators/building.py`: added optional `texture_size` for in-process procedural PBR texture baking onto opaque building materials.
- `src/etch/generators/{town_params,town}.py`: added `include_street_furniture`, `PropPlacement`, full 6-layer `TownDocument` output (`document`), `generate_town(..., document=...)` to render hand-authored town JSONs, arched stone bridge replacing the flat bridge slab, street furniture/kerbstones/signs, duck pond, football pitch + goals, railway track past the Station, owl tree, and river jetty; all 21 `turn-the-day` `JOBS` are mapped and A*-reachable.
- `src/etch/generators/{cli,taxonomy,__init__}.py`: added `etch generate prop`, `etch generate street-pack`, `etch generate material`, `building --texture-size`, and `town --doc-out`/`--from`.
- `tests/unit/{test_generators_street,test_generators_building,test_generators_town,test_generators_cli,test_materials,test_textures,test_solid_importer}.py`.
- `README.md`, `docs/overview.md`: documented Stage 2 generators, `TownDocument`, and 42 textured materials.
- Depends on `strata-python 1.8.0` (pure-Python PBR textures, 27 streetscape kit helpers + `add_chain_span`, `TownDocument`, `SceneBuilder.remove_part`).

## 2026-12-27: compare and review draw models with WebGPU

**The model page draws with WebGPU.** The last screen on the three.js viewer; asked for as part of moving everything to WebGPU.

- `pyproject.toml`, `uv.lock`: strata-python 1.8.1, where a flat pane of glass no longer slides what is behind it in the looks (a picture frame's photo looked loose).
- `src/etch/solid/api.py`: `/api/v1/models/{id}/viewed` takes `material`, `colour` and `texture`, as `model.glb` does.
- `src/etch/solid/ahead.py`, `looks.py`: a repainted model's scene files are made when asked for, named by the repainted file, and dropped by the same tidying a day later.
- `web/src/screens/ModelScreen.tsx`, `ModelLook.tsx`, `DrawnLook.tsx`, `web/src/looks.ts`: every look is drawn by the WebGPU viewer, in the material and colour picked. The view's Detail toggle is gone (a screen always gets medium); "About this model" now gives the full file's triangles and size. A big render is still of the model as made.
- `web/src/screens/LookChoice.tsx` (**new**), `ReviewQueue.tsx`: the review queue offers the same looks as the model page (asked for by Jonathan).
- `web/openapi.json`, `api.generated.ts`, tests and the model page's visual baselines.

Asked: standardise on WebGPU. These two screens drew with the WebGL model viewer.

- **new** `web/src/screens/ModelLook.tsx`: a model in one of the server's looks, from its prepared scene files (light first, then medium).
- `web/src/screens/CompareScreen.tsx`, `ReviewQueue.tsx`: use it in place of `ModelViewer`. They no longer load the whole GLB. The flat look is no longer turned side-on in the live view.
- `web/src/screens/LiveLook.tsx`: waits for the browser to say whether it has WebGPU, so focus is not lost when the viewer is swapped.
- Still on the old viewer: the model page, whose repainted models the server has no scene files for yet.

## 2026-12-27: scenes prepared on the server, ahead and cached

Asked: everything to originate from data, expanded into quick endpoints per consumer, preprocessed on the server and remade in the background when it changes.

- `solid/ahead.py`: a `light` and a `medium` scene for each try-out scene and shown model, hash-named from its inputs, made on a new low-priority queue (`prepare_jobs`, migration `089d704781b9`) at start and every five minutes; old files are served until the new are there.
- Hashed URLs with immutable private caching and gzip made once; the looks are one bundle; `/api/v1/scenes`, `/api/v1/looks` and `/api/v1/models/{id}/viewed` answer 304 when unchanged.
- The browser shows the light scene first; the small pictures use it alone.
- What Etch builds or bakes itself is slimmed before it is stored (stored models are not rewritten).
- The try-out scenes use the smaller ten customers.
- strata-python 1.7.8, strata-react 3.20.6. Its scene player moved to `@babylonjs/lite` (now a dependency, replacing `@babylonjs/core` and `loaders`), and needs WebGPU.

## 2026-12-27 (procedural building and townscape generators, multi-part physics, architectural materials)

**Multi-part physics-enabled procedural building and townscape generators (`src/etch/generators/`) with 11 architectural materials and verified Infinigen 2 shader recipes.**
Asked: build procedural building and town generators in `strata-etch` using shared `strata-python` 3D builder/kit helpers and `strata-taxonomy` world facts (without `strata-agent`), lots of discrete physics parts for damage/modification, verified Infinigen 2 material recipes, and a curated `buildings` showcase pack (`review = true`).

- **new** `src/etch/generators/{__init__,taxonomy,building_params,building,town_params,town,curated,cli}.py`:
  - `taxonomy.py`: `TaxonomyWorldSource`, `BuildingWorldProfile`, `MaterialVisual` with deterministic offline defaults overlaid by live `strata-taxonomy` world facts.
  - `building_params.py`: 34 `BuildingType`s, 9 `StyleRegion`s, correlated Pydantic `ApiModel` schemas, `DamageParams`, `sample_building_params`, and `modify_building_params`.
  - `building.py`: discrete multi-part rigid-body buildings (`KHR_physics_rigid_bodies` joints, `breakForce`, role metadata, optional `move` clip), 7 landmarks (`clock_tower`, `windmill`, `lighthouse`, `castle`, `bandstand`, `market_stall`, `church`), modular walls/floors/wings/roofs/dormers/chimneys/porches/balconies/awnings/signs/lanterns/props, and procedural/explicit damage.
  - `town_params.py`, `town.py`: non-overlapping town layouts (`square`, `high_street`, `crossroads`, `riverside`, `turn_the_day` preset with 14 slots) returning JSON `TownLayout` plus assembled preview GLB.
  - `curated.py`, `cli.py`: 26 curated showcase presets (`buildings` pack manifest, `review = true`, `real_size = true`, `own_physics = true`, no GLBs in git) and `etch generate building|town|pack`.
- `src/etch/cli.py`: registered `etch generate ...` commands.
- `src/etch/seeds/materials.json`: expanded from 23 to 34 materials, adding 11 architectural materials (`slate`, `limestone`, `sandstone`, `concrete`, `cobblestone`, `terracotta`, `plaster`, `thatch`, `zinc`, `cedar`, `timber`) and verified Infinigen 2 shader recipes (plus recipes for `granite`, `steel`, `iron`, `plywood`, `plastic`, `rubber`).
- **new** `src/etch/solid/packs/buildings.toml`: curated showcase pack manifest (12 free plain names + 14 `variant = "town"`).
- `tests/unit/test_materials.py`, `tests/unit/test_solid_importer.py`, **new** `tests/unit/test_generators_{taxonomy,building,town,cli}.py`.
- `README.md`, `docs/overview.md`, `AGENTS.md`: documented `etch generate ...` and the 34 architectural materials.
- `pyproject.toml`, `uv.lock`: upgraded `strata-python` to `>=1.7.6,<2` (removing the temporary git pin once `strata-python#415` shipped in `v1.7.6`).

## 2026-12-27: the whole Looks page is drawn in the browser, and models move in every look

Asked: the page itself running on WebGPU from the look data, and movements in every look.

- Every picture on `/looks` is drawn by the browser (strata-react's `LookPictures`), turning with the large one. Server stills are asked for only where the browser has no WebGPU (`screens/gpu.ts`). A look that fails to draw says "No picture" rather than asking the server.
- The scene files keep each thing's moves (`prepare(moves=True)`), so the viewer offers them in any look, with the model's sounds. The Render button still draws the model at rest.
- strata-python 1.7.3 (61 looks, with `flat` and `realistic`).

## 2026-12-27 (a long texture bake lost its database)

Asked: `etch materials bake` stopped partway through 1,053 textures when Postgres dropped a connection left idle in a transaction, and its failures were only listed at the end.

- `src/etch/materials.py`: the transaction ends before each bake (so for a request's on-demand bake too); `bake_ahead` reports each refusal as it happens.
- `src/etch/cli.py`: prints each refusal at once.
- `tests/unit/test_textures.py`: no transaction open during a bake.

## 2026-12-27: app-refresh can see that Etch is idle

- `GET /api/jobs` and its siblings (strata-python's queue routes) over the render queue. Since the looks workers keep idle job processes, app-refresh had no answer from `/api/jobs?state=running` and always counted Etch as busy.

## 2026-12-27 (recolourable cast SVGs for fox, penguin, and dragon)

- **new** `src/etch/seeds/svg/cast/{fox,penguin,dragon}.svg`; updated `src/etch/seeds/cast.json`: added `child-vivid` recolourable cast SVGs (`fur`, `coat`, `scale` with `main: true, any_colour: true`) and regions for `fox`, `penguin`, and `dragon`, bringing `cast.json` to 17 entries.
- `README.md`: updated `cast.json` import count from 14 to 17.
- `tests/unit/test_importer.py`: updated cast seed assertion from 14 to 17 entries, verifying default, `blue`, and `red` SVG recolouring for all 17.

## 2026-12-27: a map can colour in a sea or ocean

- `highlight=` colours seas as well as countries.
- A named map may join its words with `+` (`map:uk+highlight=irish+sea`), for places that need one word.

## 2026-12-26 (looks, scenes and renders)

Asked: a looks page with collections, a few scenes to try them on, and a Render button on the model page that makes a high quality, high resolution server render in the selected look.

- **new** `src/etch/solid/looks.py`, `solid/scenes.json`, `migrations/…_render_jobs.py`: looks from `strata_python.model3d.looks` drawn by wgpu in two queued workers (stills, renders). `models.py`, `server/app.py`, `solid/api.py`: the looks, scene, frames, sheet and render routes. No Blender is needed for any of them.
- **new** web `screens/LooksScreen.tsx`, `DrawnLook.tsx`, `DrawnPicture.tsx`, `looks.ts`, `mocks/looks.ts`, `stories/looks.stories.tsx`; `ModelScreen.tsx` offers every look and a Render button; `routes.tsx`, `Layout.tsx`.
- `pyproject.toml`: the `looks` extra of strata-python, from release 1.7.1. `ci.yml`: a software Vulkan driver.
- Takes over the routes of the Blender-painted lamplit draft (never merged).
- Live view: the large picture on the Looks page and a drawn look on a model page are strata-react's `LookViewer` (WebGPU), with the server's still behind it (`screens/LiveLook.tsx`). It does not play a model's movements. A look's settings are not adjustable yet.
- The potion shop scene's camera is nearer (2.4).
- **new** `tests/unit/test_solid_looks.py`, `web/tests/integration/LooksScreen.test.tsx`; `README.md`, `web/openapi.json`, `web/src/api.generated.ts`.

## 2026-12-27 (canonical colours from strata-taxonomy, live sizing default and shows-check)

- `pyproject.toml`, `uv.lock`: upgraded `strata-python` to `>=1.7.0,<2`.
- `src/etch/colours.py`, `src/etch/materials.py`, `src/etch/propose.py`: removed temporary hardcoded `NAMES` and read canonical colours and aliases directly from `strata-taxonomy` `GET /api/v1/colours` via `colours.names()` (cached weakly per client), skipping the lookup for explicit `#` hex requests.
- `src/etch/solid/importer.py`: switched `packs()` default to `from_taxonomy=True` so imports read live `strata-taxonomy` world facts first.
- `src/etch/colours.py`, `src/etch/cli.py`: added `colours.check_shows()` and `etch shows-check [--strict] [--json]` to validate recorded picture `shows` colours against `strata-taxonomy` and valid scene states.
- `tests/conftest.py`, **new** `tests/unit/test_etch_client_contract.py`: cleared colour name cache per test and locked `EtchClient` routes/`PictureMeta` against OpenAPI.

## 2026-12-27: map regions lose their repeated corner points

- `mapdraw._region`: points pinned to the frame are kept once per run (the Atlantic round Britain had 266 on one corner).

## 2026-12-26 (choosing materials on a model)

Asked: make it easy to choose between materials and colours, let a model with no parts take a material all over, and keep a model's own painting as one of the choices.

- `src/etch/materials.py`: `choices` (parts, the colours each may be, approved materials, whether surfaces can be baked); a model with no parts is painted all over with `strata_python.materials.with_material`.
- `src/etch/solid/api.py`: `GET /api/models/{id}/choices`.
- `web/src/screens/ModelScreen.tsx`, `web/src/models.ts`: a material and colour picker per part, held in the address; the viewer, download and app path follow it.
- `web/src/mocks/models/handlers.ts`, `tests/unit/test_materials.py`, `web/tests/integration/ModelScreen.test.tsx`, README.md, `web/openapi.json`, `web/src/api.generated.ts`.
- Parts made of texture patches can now take a material (strata-python 1.6.7), correcting the README.
- `pyproject.toml`, `uv.lock`: strata-python 1.6.7 or later.
- `web/tests/visual/baselines/`: rewritten on the CI runner; the model screens gained the pickers.

## 2026-12-26 (shared rigged standing animals and Silly Theatre 3D models)

Asked: move the Potion Shop standing animal generator into `strata-etch` with optional headgear, expanded moves, multi-part colourable materials, 4 more animals, and 3D theatre models (opening curtain, MST3K silhouette audience, tomato, flat-material chair).

- `src/etch/solid/importer.py`: added optional `Entry.parts` validated via `colours.Part`, `colours.check_parts`, and trial `colours.recolour_glb`, persisted on new `Model` rows and updated idempotently on matching `sha256`.
- **new** `makers/{sculpt,moves,animals,theatre,build}.py`, `makers/README.md`: shared 29-bone SDF sculptor with clean flat Principled BSDF materials; pure-Python 20-move library (10 Potion Shop + 10 theatre moves); 14 standing animals (`goat`, `frog`, `toad`, `owl`, `penguin`, `hedgehog`, `bear`, `cow`, `fox`, `dragon`, `duck`, `cat`, `elephant`, `rabbit`) with `headgear: bool = False`; `theatre-stage.glb` (`open` clip), `theatre-audience.glb` (`idle`, `applause`, `boo` clips), `theatre-tomato.glb`, and `theatre-chair.glb`.
- **new** `src/etch/solid/packs/animals.toml`, `src/etch/solid/packs/theatre.toml`: pack manifests with declarative `parts` (`toad` plain + `shopper`, other 13 `standing` + 9 `shopper`, `theatre stage`/`theatre audience` plain, `tomato`/`chair` variant `theatre`).
- `tests/unit/test_solid_importer.py`, **new** `tests/unit/test_makers_moves.py`.

## 2026-12-26 (materials load on the live taxonomy)

`etch materials load` failed: strata-taxonomy calls eleven of them "oak material", "glass material" and so on.

- `src/etch/materials.py`: the " material" ending may be left off, both in the seed file and in `?material=`.

## 2026-12-26 (recolourable parts for all Silly Theatre cast SVGs)

Asked: `crown?colour=blue` failed because only 6 of the 14 cast SVGs declared recolourable parts.

- `src/etch/seeds/cast.json`: added `main: true, any_colour: true` `parts` to the 8 remaining entries (`bear`, `frog`, `duck`, `cat`, `elephant`, `crown`, `shortcake`, `apple`) so all 14 cast SVGs support `?colour=`.
- `tests/unit/test_importer.py`: verified every entry in `cast.json` exposes a main `any_colour` part and returns `#1565c0` for `colour=blue` and `#d32f2f` for `colour=red`.

## 2026-12-26 (3D sizes from strata-taxonomy world facts)

**Live `strata-taxonomy` world-model overlay for 3D model sizes** (branch `feat/taxonomy-world-sizes`).
Asked: migrate `sizes.txt` onto `strata-taxonomy` concept-level world facts while preserving offline fallback and wildcards.

- `pyproject.toml`, `uv.lock`: upgraded `strata-python` to `>=1.5.0,<2` (bringing `WorldFacts` and `TaxonomyClient.world*`).
- `src/etch/solid/real.py`: extended `Size` with optional `friction` / `restitution` overrides in `fit()`, added `sizes_from_concepts()`, `sizes_with_taxonomy()` (overlays live Taxonomy world facts onto `sizes.txt` with clean offline fallback), and `seed_taxonomy_sizes()` (dry-run by default, preserves `measured` records and existing `parts`).
- `src/etch/solid/importer.py`, `src/etch/solid/cli.py`: added `from_taxonomy=False` on `packs()` (`cmd_import` passes `from_taxonomy=True`) and added `etch models seed-taxonomy [--apply] [--create-missing] [--source ...]`.
- `docs/overview.md`: how sizes come from strata-taxonomy and are seeded there.
- `tests/unit/test_solid_real.py`, `tests/unit/test_solid_cli.py`: unit coverage for custom material coefficients, Taxonomy overlay/fallback, seeding, and CLI.

## 2026-12-26 (which way a wheel turns)

Asked: the bicycle goes backwards; rotation needs a direction.

- `tags.py`: a part has `turn` (`clockwise`, `anticlockwise`, `either`, the default), read from `data-turn` too; the preview follows it, and `either` goes round and back.
- `web/src/screens/PartsScreen.tsx`: a direction for each wheel.

## 2026-12-26 (textured materials, baked on request)

**A model's part can be asked for in a material with a surface, without a repeating tile.** Asked for small sizes made ahead and high quality on demand.

- **new** `src/etch/textures.py`: sizes, the cache (by the painted file, recipes and size, one bake of a thing at a time) and the run of the baker under `ETCH_INFINIGEN_PYTHON`.
- **new** `src/etch/bake_worker.py`: unwraps each named part and bakes an Infinigen shader preset's colour, roughness and relief into the GLB. Type checkers cannot read Blender, so it is checked by running it.
- `src/etch/materials.py`, **new** `migrations/20261226_a4f7d19c6e52_material_recipes.py`: a look may name a recipe; `GET /api/v1/materials` says which are `textured`; `bake_ahead`.
- `src/etch/seeds/materials.json`: recipes for oak, pine, walnut, birch, leather, marble, brick, cotton and wool.
- `src/etch/solid/api.py`: `texture=` on the model.glb routes. `src/etch/cli.py`: `etch materials bake`. `src/etch/settings.py`: `ETCH_INFINIGEN_PYTHON`.
- **new** `tests/unit/test_textures.py`, `README.md`, `web/openapi.json`, `web/src/api.generated.ts`.

## 2026-12-26 (materials for models)

Asked: a materials library with properties that link to taxonomy, asked for like colours.

- **new** `src/etch/materials.py`, `seeds/materials.json`, `migrations/…_material_looks.py`: a look (colour, metal, roughness) per strata-taxonomy material, offered once approved.
- `solid/api.py`: `?material=` and `material.<part>=` on every `model.glb` route; `GET /api/v1/materials`.
- `review.py`: looks wait on the review page, shown as a ball of the material.
- `cli.py`: `etch materials load|list|approve|reject`. `README.md`, `web/openapi.json`, `web/src/api.generated.ts`.
- A part made of texture patches (the atlas-painted packs) cannot take a material yet.
- **new** `tests/unit/test_materials.py`; `tests/conftest.py`.

## 2026-12-26 (picture regions API/CLI and Silly Theatre child-vivid cast seeds)

Asked to extend `strata-etch` with named `0..1` picture regions and full-body `child-vivid` character/prop SVG masters (with regions and recolourable parts) for The Silly Theatre.

- `src/etch/concepts.py`, `src/etch/server/app.py`, `src/etch/cli.py`: added `set_regions()`, `PUT /api/pictures/{picture_id}/regions`, and `etch regions ID [FILE | --clear]`.
- `src/etch/importer.py`: validated and stored optional `"regions"` and `"parts"` fields on seeded SVG entries in `import_icons`.
- **new** `src/etch/seeds/cast.json` and 14 transparent-ready 512×512 SVGs under `src/etch/seeds/svg/cast/` (`bear`, `frog`, `duck`, `cat`, `elephant`, `top hat`, `crown`, `glasses`, `shortcake`, `apple`, `balloon`, `chair`, `bicycle`, `drum`), with `regions` anchors and live-recolourable `parts` on the 6 made props.
- `src/etch/solid/sizes.txt`: corrected `balloon` from `h 0.6 0.2` to `h 0.3 0.01`.
- `web/openapi.json`, `web/src/api.generated.ts`: regenerated schema and types.
- `tests/unit/test_concepts.py`, `tests/unit/test_importer.py`, `README.md`, `AGENTS.md`: added tests and docs.

## 2026-12-26 (a sound that is no movement)

Asked: why an approved model answered 404. Its thing had a "beep" sound, and only movements such as walk and jump could be matched to a clip.

- `src/etch/solid/sounds.py`: any other sound goes with a movement of its own name, or with none.
- `tests/unit/test_solid_sounds.py`.

## 2026-12-26 (library filters and one review screen)

**Filter the library by what a picture has, and review everything in one place**

Asked: filter the main library by moving parts and other features; make the review page work through everything that needs approval.

- `src/etch/features.py` (**new**): narrows the pictures by moving parts, recolouring, animation, sound and physics.
- `src/etch/review.py` (**new**): one queue for each kind waiting for approval (pictures, moving parts, animations, 3D models, sounds); a new kind is one entry in `KINDS`.
- `src/etch/library.py`, `src/etch/server/app.py`: the filters on `/api/pictures`, and `/api/review`.
- `web/src/screens/ReviewScreen.tsx`, `ReviewQueue.tsx` (**new**), `LibraryScreen.tsx`, `web/src/api.ts`, `web/src/mocks/handlers.ts`: the kind switch, the queue screen and the five filters.
- `tests/unit/test_review.py` (**new**), `web/tests/integration/ReviewScreen.test.tsx`: tests; `web/openapi.json`, `api.generated.ts` regenerated.

## 2026-12-26 (proposals that repainted other things)

Some of the first parts took in another thing of a near hue: toast with its toaster, a tree with its house.

- `src/etch/propose.py`: nothing is offered when a shade of the main group is over 12 degrees of hue from the body's. Two things of the same hue still cannot be told apart, so the sheet is still looked over.
- `tests/unit/test_propose.py`.

## 2026-12-26 (propose-parts on the live database)

The first live run died with an idle-in-transaction timeout.

- `src/etch/propose.py`: the pictures are read and the transaction ended before the drawings are measured.
- `propose.py`, `cli.py`, `README.md`: `--only FILE` declares nothing but the ids that were looked over.
- `tests/unit/test_propose.py`.

## 2026-12-26 (maps and drawn objects by name)

Asked: Flashtap should use Etch directly, with all the metadata it needs; maps, shapes, rulers and the like as assets.

- **new** `named.py`: a `map:` or `diagram:` name is drawn and served by the picture routes, nothing stored.
- `specs.py`, `library.py`: picture metadata says `width` and `height`.
- `geo.py`, `mapdraw.py`, `maps_api.py`: `tap_seas` makes only those seas tap regions.
- `README.md`, `tests/unit/test_named.py`.

## 2026-12-26 (propose paintable parts)

Asked: could what may be repainted be rules based, or come from strata-taxonomy, at least for a first pass.

- **new** `src/etch/propose.py`, `etch propose-parts [--sheet F] [--apply] [--leave ID]`: taxonomy says which colours a thing may be, a hue rule finds the drawing's body. Nothing changes without `--apply`.
- `pyproject.toml`, `uv.lock`: strata-python 1.6.2 (`TaxonomyClient.colouring`).
- **new** `tests/unit/test_propose.py`; `README.md`.

## 2026-12-26 (ocean and UK sea maps)

Asked: Etch should have maps (lessons on the oceans and the seas round the UK had none).

- `seeds/maps.json`: **new** `map:oceans` (five oceans) and `map:uk-seas` (Atlantic, English Channel, Irish Sea, North Sea), tap regions from Natural Earth, no labels.
- `tools/build_map_seeds.py`, `tests/unit/test_maps.py`.

## 2026-12-26 (tags for moving parts)

- A drawing can mark its own moving parts (`data-moves`, `data-pivot`); a drawing from the agent that does is tagged as a candidate on arrival.
- `etch elements` and `etch tags`, with `/api/pictures/{id}/elements`, `/tags` and `/api/tags`: which elements of a drawing move, how and about which point. A migration adds `part_tags`.
- Physics records can hold a real width and a lift.

## 2026-12-26

**Textured models can be recoloured.** The furniture pack is painted from one texture, so its sofas could not take a colour.
- `pyproject.toml`, `uv.lock`: strata-python 1.6.1, whose parts may name patches of a texture.
- **new** `docs/parts/kaykit-couch.json`, `kaykit-couch-pillows.json`: the sofas' parts, to set with `etch parts ID FILE`.
- **new** `tests/unit/test_parts_files.py`: every file there is a sound list of parts.
- `README.md`: textured parts.

**The compare screenshots are taken one at a time.** CI failed on the compare shot (still drawing after 15s) and on `sounds--default` (Protocol error from `Page.captureScreenshot`), which runs beside it and shares its GPU process.

- `web/package.json`, `web/package-lock.json`: strata-react 3.18.0 (`alone` in strata-visual; the office chair's seat turns with a push).
- `web/strata-visual.config.ts`: `alone: ['compare']`.

**Transparent picture background option (`?background=transparent`).** Lets games and UI consumers request SVGs and RGBA PNGs without full-canvas backdrop rectangles while keeping the default opaque white RGB output unchanged.

- `pyproject.toml`, `uv.lock`: `strata-python>=1.6.0,<2` (`strip_svg_background`, transparent `render_svg_to_png`).
- `src/etch/library.py`: added `Background = Literal["white", "transparent"]`, `apply_background`, and `background: Background = "white"` on `svg`, `png`, `svg_by_name`, `png_by_name`, and `render`.
- `src/etch/server/app.py`: added `background: Literal["white", "transparent"] = "white"` across `/api/pictures/{picture_id}/svg`, `/api/pictures/{picture_id}/png`, `/api/v1/picture`, `/api/v1/pictures/{name:path}`, `/api/v1/concepts/{concept_id}/picture`, and `/api/v1/instances/{picture_id}/picture`, and appended `:transparent` to `ETag` on transparent by-name responses so HTTP caches do not collide with `white`.
- `web/openapi.json`, `web/src/api.generated.ts`: regenerated schema and client types.
- `tests/unit/test_server.py`: added coverage for transparent RGBA PNGs, `<rect data-bg="1">` and unmarked full-canvas `<rect>` stripping, default white RGB output, ETag separation, and invalid `background` rejection across all 6 routes.

**A model an authoring run made can be handed in.** Asked after a run's letterbox had to be imported by hand.
- `solid/api.py`: `POST /api/v1/models` takes a GLB with its name, category and source, and answers its number.
- `solid/importer.py`: `submit` files it in the `authored` pack as a candidate, once per run; it is in metres with its own physics, so it is not resized.
- `tests/unit/test_solid_server.py`, `web/openapi.json`, `web/src/api.generated.ts`: the same.

**A pushed chair goes straight on the model page** (branch `claude/project-thread-db51p5`). The live office chair walked round in an arc when pushed forward or back.

- `web/package.json`, `web/package-lock.json`: strata-react 3.16.1 (from ^3.12.0), which has the fix and the push and steer controls for anything on wheels that strata-threedee had (its PR 31). No code change here.
**Pictures that bounce.** Asked: after a trial with the beach ball, build animation, physics and sound into Etch. This is the first step: physics, rigs and baked animations served as animated SVG. Sound and MP4 are not in yet.
**Pictures that bounce.** Asked: after a trial with the beach ball, build animation, physics and sound into Etch. This is the first step: physics, rigs and baked animations served as animated SVG, and as MP4 with a generated impact sound.
**Pictures that bounce.** Asked: after a trial with the beach ball, build animation, physics and sound into Etch. This is the first step: physics, rigs and baked animations served as animated SVG, and as MP4 with a generated impact sound. A round thing bounces; part of a drawing swings from a hinge.

- **new** `src/etch/animation.py`: physics records linked to assets and shared by a thing's assets, a picture's rig, baking a scene into keyframes and impact events, composing the moving SVG, approve and reject.
- **new** `web/render/bake.ts` and `web/vite.bake.config.ts`: the Rapier 2D bake, built beside the picture renderer by `npm run build:render`. `web/package.json` adds `@dimforge/rapier2d-deterministic-compat`.
- `src/etch/models.py` and **new** `src/etch/migrations/20261226_e2ac766e2291_animations_physics_and_rigs.py`: `physics`, `physics_links`, `animations`, `animation_decisions`, and `assets.rig`.
- **new** `src/etch/animation_media.py`: the impact sound (generated through strata-models, kept in `sounds` with the action `impact`), the soundtrack timed from the impacts, and the MP4. `solid/sounds.py` leaves `impact` out of a model's game sounds.
- `.github/workflows/ci.yml`, `extended.yml`: install ffmpeg. `docs/deploying.md`: what animations need.
- `src/etch/server/app.py`, `cli.py`: the routes and `etch rig`, `physics`, `animate`, `animation`, `impact-sound`. **new** `tests/unit/test_animation.py`; `tests/integration/test_server_api.py` animates a picture over HTTP; `README.md`, `web/openapi.json` and types follow.

## 2026-12-25 (colours)

**Pictures and models can be asked for in other colours.** Asked: elements that can be recoloured, requested by name or value, and filtering that includes what could be a colour.

- **new** `src/etch/colours.py`: repainting on request, `offering` for filtering, setting a picture's parts.
- `src/etch/server/app.py`, `library.py`, `specs.py`, `cli.py`: `?colour=` on the picture routes, `GET /api/v1/colours`, `PUT /api/pictures/{id}/parts`, `etch parts`, `parts` in a picture's metadata.
- `src/etch/solid/api.py`, `library.py`: the same for models (`?colour=` on the `model.glb` routes, `PUT /api/models/{id}/parts`, `parts` in a model's record, `kind=model` when filtering). Textured materials are refused; stills and exports are not recoloured. `web/src/mocks/models/fixtures.ts` follows.
- `pyproject.toml`: strata-python 1.3.4. **new** `tests/unit/test_colours.py`; `README.md`, `web/openapi.json` and types follow.

**Sounds screens and audio review UI** (branch `feat/sounds-ui`, PR 74).
Asked: add operator web UI screens for the separate sounds library, keeping the same review workflow as visual assets and linking sounds to concepts, pictures, models, animation clips and tags.

- **new** `web/src/sounds.ts`: shared sound types from `api.generated.ts`, query keys, WAV URL helper, status/family labels, request validation matching backend limits, `/api/v1/sounds/best.wav` path helper, and linked-asset navigation helper.
- **new** `web/src/screens/SoundsScreen.tsx` (`/sounds`), `SoundScreen.tsx` (`/sounds/:id`), `SoundReviewScreen.tsx` (`/sounds/review`), `SoundRequestsScreen.tsx` (`/sounds/requests`): URL-filtered library with inline playback, detail screen with `MediaPlayer` (`controls="strata"`), review decisions (approve/reject with reason and note/reopen/prefer/restore), tag editor, sibling takes, decision history, keyboard-driven review queue (`a`/`r`/`s`/`u` with undo), and live-answered sound requests.
- `web/src/screens/Layout.tsx`, `web/src/routes.tsx`, `web/src/screens/ModelScreen.tsx`: added **Sounds** to the side nav, registered sound routes, and linked each sound on `ModelScreen` to `/sounds/:id`.
- **new** `web/src/mocks/sounds/fixtures.ts`, **new** `web/src/mocks/sounds/handlers.ts`, `web/src/mocks/handlers.ts`, `web/src/mocks/models/handlers.ts`: deterministic silent WAV and stateful MSW handlers; removed the duplicate `/api/sounds/:id.wav` stub from `models/handlers.ts`.
- **new** `web/tests/unit/sounds.test.ts`, **new** `web/tests/integration/Sound*Screen.test.tsx`, **new** `web/stories/sound*.stories.tsx`, `web/strata-visual.config.ts`: full unit/integration coverage (100% gate), Storybook stories, and light/dark visual baselines (including updated nav baselines).

**First-class sounds library, separate from visual assets** (branch `feat/sounds-library`, PR 72).
Asked: keep `assets` strictly for visual assets (`Picture` and `Model`), give `sounds` the same review workflow as visual assets, link sounds to assets/animations/variants, and govern sound actions from `strata-taxonomy` (AudioSet-backed `sound-actions` list).

- `src/etch/models.py`, **new** `src/etch/migrations/20261225_758a4d10fdef_sounds_workflow_and_links.py`: `Sound` inherits `AssetRow` with `asset_id` (optional link to a picture or model), `action` (`String(60)`), `clip`, `at`, `duration_s`, `origin`; **new** `SoundDecision` (`sound_decisions`) and `SoundRequest` (`sound_requests`). Pre-existing rows backfill to `status = 'approved'`.
- `src/etch/words.py`: loads and caches `sound-actions` from `strata-taxonomy` (`GET /api/v1/lists/sound-actions`) with alias resolution (`boing` → `bounce`, `ribbit` → `croak`) and graceful 404 fallback to the 8 animation actions.
- `src/etch/settings.py`: `sound_files()` (`ETCH_SOUNDS_DIR`, defaulting to `model_files()` so existing WAV blobs need no move).
- **new** `src/etch/sounds.py`, **new** `src/etch/sounds_api.py`, **new** `src/etch/sound_cli.py`: review workflow (`candidate`, `approved`, `rejected`, `reopen`, scoped `prefer` per `(concept, action, asset, clip)`), multiple approved takes per slot, specificity lookup (asset + clip + tag fallback), live `sound_requests`, `/api/sounds*` and `/api/v1/*` sound routes, and `etch sound ...` CLI commands.
- `src/etch/solid/sounds.py`, `src/etch/solid/adopt.py`, `src/etch/solid/api.py`, `src/etch/server/app.py`, `src/etch/cli.py`: `solid/sounds.py` delegates to `etch.sounds`; `solid/adopt.py` matches `Sound.asset_id.is_(None)` and inserts adopted `strata-threedee` sounds with `status="approved"`; removed duplicate `/api/sounds/{sound_id}.wav` from `solid/api.py`; registered sound routes and CLI commands.
- `tests/conftest.py`, `tests/unit/test_solid_sounds.py`, `tests/unit/test_solid_adopt.py`, **new** `tests/unit/test_sounds.py`: served `sound-actions` in `TestTaxonomy`, replaced `"moo"` with `"zorkblat"` in invalid-action tests, asserted adopted sounds are `approved`, and added unit coverage for actions, review workflow, specificity, HTTP routes, requests, and CLI.
- `web/openapi.json`, `web/src/api.generated.ts`: regenerated for the new sound routes. Web UI screens follow in a separate PR.
- Addressed `strata-agent` review `6513640769`: honored requested approval when re-adding an existing unapproved sound in `src/etch/sounds.py` (with regression test in `tests/unit/test_sounds.py`), pushed `order_by`/`limit` into SQL in `sounds.page()`, replaced the N+1 concept lookup in `sounds.facets()` with a joined `group_by` on `Concept.ref`, and shared the duplicated public/operator route handlers in `src/etch/sounds_api.py`.

**strata-threedee's data can be copied into Etch** (branch `claude/project-thread-fjdgd7`, PR 70), for the switch.

- `src/etch/solid/adopt.py` (**new**) and `etch models adopt`: copies packs, models, decisions, sounds and their files. Concepts match on strata-taxonomy's id, each model keeps its old number as `legacy_id`, and it can be run again to pick up later decisions.
- `src/etch/solid/packs/made.toml`, `movers.toml`: our own models now point at strata-agent, where they are made.
- `docs/deploying.md`: how to rehearse and switch.

## 2026-12-25

**The model screens are in Etch's web app** (branch `claude/project-thread-fjdgd7`, PR 70). Next step of moving strata-threedee into Etch: its four screens, on the routes this library already had ported.

- `web/src/screens/`: **new** `ModelsScreen` (`/models`), `ModelScreen` (`/models/:id`), `ContestedScreen` (`/models/compare`), `CompareScreen` (`/models/compare/:id`); **Models** added to the menu.
- `web/src/models.ts` (**new**) and `web/src/mocks/models/` (**new**): their types, addresses and mock server, apart from the pictures' because several names are the same.
- `web/package.json`: `three` and Babylon (`core`, `loaders`, `havok`), the optional peers of strata-react that the viewer and physics player need, as strata-threedee had them; strata-react to 3.12.
- `web/stories/`, `web/tests/`, `web/strata-visual.config.ts`: threedee's stories, tests and shots. Every earlier baseline with the app's frame changed, for the new menu entry.
- `src/etch/solid/legacy.py`: old `/`, `/compare` and `/compare/{id}` pages redirect too.

**3D models in Etch.** Asked: move strata-threedee into Etch and retire it; 2D or 3D is an attribute of an asset. This is its backend; the screens follow.

- `src/etch/models.py`: **new** `Model`, an asset like `Picture` (same ids, statuses and decisions), with **new** `Pack` and `Sound`; `legacy_id` keeps the number strata-threedee gave a model.
- **new** `src/etch/migrations/20261225_e2cefe99c98f_3d_models_their_packs_and_sounds.py`: the columns and tables; a picture's `look_id` and `svg` are no longer required by the database, since a model has neither.
- **new** `src/etch/solid/`: the importer and packs, real sizes, sounds, exports, routes (`api.py`), commands (`etch models ...`) and old-link redirects (`legacy.py`, `/from-threedee/`). Drawing and reading GLB files is `strata_python.model3d`. Metadata by id is at `.../model/meta`, so it does not clash with the pictures'.
- `src/etch/concepts.py`: merging two concepts moves their models and sounds, which removing the old concept would otherwise have deleted.
- `src/etch/settings.py`: `quake2_palette`; `ETCH_MODELS_DIR` for where model files are kept, `ETCH_BLENDER_PYTHON` for realistic stills.
- `pyproject.toml`: the `model3d` extra of strata-python 1.3.3.
- `tests/`: strata-threedee's tests, ported. Of two equally good models the newest now answers, as for pictures.

**One assets table, ready for 3D models.** Asked: Etch and strata-threedee become one asset library in which 2D or 3D is an attribute of an asset. First step: pictures move into it; nothing a caller sees changes.

- `src/etch/models.py`: `pictures` is now `assets`, with a `kind` and a `parts` column (colour parts); `Picture` is its first kind, `svg_sha256` is `sha256`, and `decisions.picture_id` is `asset_id`.
- **new** `src/etch/migrations/20261225_b1a5e7c4d9f2_one_assets_table.py`: renames and adds only, so every id and decision is kept.
- `src/etch/*.py`, `tests/unit/`: follow the names; a test carries a filled database across.

**strata-taxonomy reads requests; Etch keeps the pictures.** Asked: taxonomy should own the understanding of a request.

- `embeddings.py`: matching by meaning asks strata-taxonomy; `models.py`, **new** migration drops `concept_embeddings`; `cli.py` loses `etch embed`; `settings.py` loses `close_distance`.
- `places.py`, `geo.py`, `words.py`: country names come from `GET /api/v1/places`. `geodata/places.json` and `tools/build_places_data.py` moved to strata-taxonomy.

## 2026-12-25 (newest approved picture)

**Of equally good approved pictures, the newest answers (branch `claude/newest-wins`)**
Jonathan asked for the most recent where several are approved.

- `pyproject.toml`, `uv.lock`: strata-python 1.3.2, where the rule is.
- `src/etch/importer.py`, `src/etch/maps.py`: comments. `tests/unit/test_concepts.py`: the newest answers until one is preferred.

## 2026-12-25 (errors stay where they happen)

**Etch on strata-react 3.11.2 (branch `claude/project-thread-738ib8`)**
Jonathan: apps should not die on one error.

- `web/package.json`, `package-lock.json`: strata-react 3.11.2, which contains a render error to its own section and shows a notice with details.
- `web/src/routes.tsx`: `RouteError` as the root `errorElement`.

## 2026-12-25 (a second-choice look)

**A concept can be asked for in one look, else another (branch `claude/fallback-look`)**
Jonathan wants Flashtap to show child-vivid pictures where there are any, and what it shows now where there are not.

- `src/etch/server/app.py`, `library.py`, `assets.py`: `?fallback=` on `/api/v1/concepts/{id}/picture` and `/meta`.
- `tests/unit/test_by_id.py`, `README.md`.
- Pictures asked by name are now cached for 5 minutes, not an hour, so a newer approval shows as soon as by id.

## 2026-12-25 (the brief first, in full)

**The structured brief leads a picture's details and is never cut off (branch `claude/project-thread-738ib8`)**
Jonathan: show the structure first and fully, it was truncated.

- `web/src/screens/PictureDetails.tsx`: brief values wrap; one line per element, relation and forbidden item.
- `web/src/screens/ReviewScreen.tsx`, `PictureScreen.tsx`: the brief comes first. Visual baselines.

## 2026-12-25 (unchecked pictures)

**A picture with no library check is no longer a 404 (branch `claude/project-thread-738ib8`)**
Jonathan saw `.../pictures/1352/check` answer 404 from the Review screen. Not having been checked is the usual state of a new picture.

- `src/etch/picmatch.py`, `src/etch/server/app.py`: `GET /api/pictures/{id}/check` answers `null` for a picture with no check; 404 only for no such picture.
- `web/src/screens/PictureDetails.tsx`: no longer swallows every failure as "No check".
- `web/openapi.json`, `web/src/api.generated.ts`, `web/src/mocks/handlers.ts`, `tests/unit/test_picmatch.py`.

## 2026-12-25 (which pictures are there)

**An app can ask which pictures would be served before it shows them (branch `claude/picture-status`).** Jonathan: Flashtap checks a round's assets are all present before showing it.

- `src/etch/specs.py`, `src/etch/library.py`, `src/etch/server/app.py`: `POST /api/v1/status`, up to 500 items by picture id, concept id or name.
- `tests/unit/test_by_id.py`, `web/openapi.json`, `web/src/api.generated.ts`, `README.md`.

## 2026-12-25 (review screen)

**A screen that reviews the waiting pictures one after another (branch `claude/project-thread-738ib8`)**
Jonathan: one big picture on the left with a sidebar of full details, approve and reject under it, moving to the next by itself, loading instantly.

- `web/src/screens/ReviewScreen.tsx` (**new**): the queue of candidates; decisions through `useUndoable`, keys `a`/`r`/`s`/`u`, the next three pictures and their details prefetched.
- `web/src/screens/PictureDetails.tsx` (**new**): the detail sections, moved out of `PictureScreen.tsx` so both screens show the same. Its two "no brief" and "no hit regions" sentences were nearly invisible (`text-muted` is a background tone) and now use `text-muted-foreground`.
- `web/src/routes.tsx`, `web/src/screens/Layout.tsx`: `/review` and its nav item.
- `web/tests/integration/ReviewScreen.test.tsx`, `web/stories/review.stories.tsx` (**new**), `web/strata-visual.config.ts`, visual baselines (every screen moved: the nav has a new item), `README.md`.

## 2026-12-25 (pictures by id)

**Pictures can be asked for by concept id or picture id (branch `claude/picture-concept-ids`)**
Jonathan: Etch should expose ids, both for a concept and for specific instances, so an app such as Flashtap can name the concept and call Etch directly.

- `src/etch/specs.py`, `src/etch/library.py`: metadata adds `concept_id` (strata-taxonomy's), `source_ref` and `status`.
- `src/etch/server/app.py`: `/api/v1/concepts/{id}/picture`, `/api/v1/instances/{id}/picture` (each with `/meta`) and `/api/v1/sources/{ref}/meta`.
- `tests/unit/test_by_id.py` (**new**), `web/openapi.json`, `web/src/api.generated.ts`, `README.md`.

## 2026-12-25 (what a picture shows)

**A picture records what can be seen in it: its colour, its state, a broken part, what someone is doing (branch `claude/project-thread-iesqfr`)**
Jonathan: the test scene of strata-taxonomy's master plan. A scene that says "blue, broken" over a drawing of a brown, whole table would ask questions with the wrong answer, so an app needs to know what the drawing shows.

- `src/etch/models.py`, **new** migration `937daf842c55`: `pictures.shows`, empty for every picture until it is recorded. A fact not recorded is not known, never "no".
- `src/etch/specs.py`: `Shows`, in the words of `strata_python.scene`. What a thing is made of cannot be seen, so it is refused.
- `src/etch/concepts.py`, `src/etch/library.py`, `src/etch/server/app.py`: `PUT /api/pictures/{id}/shows`, and `shows` in a picture's `/api/v1/` metadata and in its concept.
- `src/etch/cli.py`: `etch shows 12 --colour blue --state broken --part leg`.
- Tests, `web/openapi.json`, `web/src/api.generated.ts`, `web/src/mocks/handlers.ts`, `README.md`, `AGENTS.md`. The web app does not show it yet.

## 2026-12-24 (names live in strata-taxonomy)

- **`etch jobs --refresh` collects every unfinished drawing.** Asked: add stories to Etch as they are drawn. It only looked at the 50 newest, so an older finished one was never stored.

- **A picture spec can name the scene it must match.** Asked: keep scenes of one story matching. `first_scene` (a concept name or `#id`) sends that picture to the author with the drawing request.

**Etch keeps only a reference to each concept; strata-taxonomy holds its names, variants and meaning**
Asked (Jonathan): connect Etch and threedee to strata-taxonomy, which owns the words and concepts, so the apps have no data of their own about them.

- **new** `src/etch/words.py`: the concepts read from strata-taxonomy, held in memory and re-checked by version. While it is down the last copy is served; before the first read the API answers 503.
- `models.py`: `concepts` is an id and a `ref`; the names, heading, category, description, variants and meaning are read-only properties from the taxonomy. The `aliases` table is gone.
- **new** migration `f3a91c6d2b47`: hands every concept and alias to strata-taxonomy, then drops Etch's copies. It needs the service running and it cannot be undone without a backup.
- `specs.py`, `assets.py`, `importer.py`, `maps.py`, `specwriter.py`, `flags.py`, `coded_saved.py`, `maps_saved.py`, `library.py`, `concepts.py`, `describe.py`, `server/app.py`: read and write words through the taxonomy.
- `cli.py`: `etch taxonomy load` and `merge` are removed with their tests. `taxonomy.py` now holds only `missing`, which reads the taxonomy's words (`tests/unit/test_missing.py`, **new**).
- `pyproject.toml`: strata-python 1.2.0, for `assets.referenced`.
- Tests use an in-memory taxonomy (`MemoryTaxonomy`). `README.md`, `AGENTS.md`, `docs/`: say where the words are.

## 2026-12-25

**Pictures for the new concepts** — strata-taxonomy gave more key-concept words a concept of their own.

- **new** `made/pictures/`: 39 more drawings, made the same way, to be loaded as candidates.
- **new** `made/pictures/`: paw, fruit and open, the last key words that found no picture.

**Our own pictures for the key concepts** — asked: see which other key concepts have no picture and add them, with
scripts that generate them.

- **new** `made/draw.py`, `words.py`, `words.json`, `manifest.py`, `pictures.json`, `README.md`: one reply from the
  author model per word, kept as an SVG.
- **new** `made/pictures/`: 427 drawings, to be loaded as candidates.
- `ball` and `pant` drawn again and an empty path dropped from `restaurant`, after review.
- **new** `made/other-names.json`: 48 words that already have a picture under another name.

## 2026-12-24 (what the library is missing)

**`etch taxonomy missing`: the key things no approved picture shows** (branch `claude/project-thread-iesqfr`)
Asked (Jonathan): strata-taxonomy should serve a list of key concepts for pictures, and each app read it to check it has them.

- `src/etch/taxonomy.py`, `cli.py`: `missing` compares strata-taxonomy's `key-concepts` (or `--list NAME`) with the approved pictures, by meaning first, so `ewe` answers for a sheep. `--level 1` is the commonest words only, `--group` one group. Nothing is changed.
- `tests/unit/test_taxonomy.py`; `README.md`, `AGENTS.md`: the command.
- `pyproject.toml`, `uv.lock`: strata-python 1.1.1, for `clients.taxonomy.missing`.

**43 Noto pictures of the body and people, for a person to approve** (branch `claude/project-thread-iesqfr`)
Asked (Jonathan): bring in the ready-made Noto pictures for body parts and people, the largest gap among the commonest key concepts.

- **new** `src/etch/seeds/body-and-people.json`: 42 words, each icon looked at first; `heart` has two to choose from. Left out because Noto's icon would not be recognised: family (a grey sign), hair, head, king, friend and nurse, among others.
- `importer.py`, `cli.py`: `etch import icons ... --for-review` adds every new picture as a candidate and changes no approved one. Without it an import still approves a concept's first picture.
- `tests/unit/test_specs.py`; `README.md`, `AGENTS.md`: the option.

## 2026-12-24 (rulers, shapes and flags from code)

**Emoji rulers, clock faces and shapes can be swapped for exact drawings**
Asked (Jonathan): draw what simple rules and maths can, with strata-react, and switch Etch over to those drawings.

- `web/package.json`: strata-react 3.5.2. `web/render/render.tsx`: kinds `ruler` (cm or inches), `flat_shape`, `solid`
  and `flag` (the plain national flags), and the primary ramp that shades solids.
- `src/etch/coded.py`: reads the emoji names ("one o'clock", "twelve-thirty", "straight ruler") and unambiguous shape names.
- `coded_saved.py`, `cli.py`: `etch drawn --switch` files the drawing of every such concept beside its imported emoji or icon, to approve;
  `--approve` also approves each and makes it preferred, so it answers in place of the emoji.
- `tests/unit/test_coded.py`: the new kinds and names.
- Review fixes: `cli.py` leaves a rejected drawing rejected and reports it; `coded_saved.py` skips a descriptive brief and takes up a run that stopped before preferring; `drawing.py` checks the spec version asked for (`described` moved to `specs.py`); `README.md`: plain flags are not found by name; tests in `test_coded.py`.

## 2026-12-24: Python 3.13 or later

- `requires-python`, `uv.lock` and the lint and type-check targets now say 3.13, the version CI and the deployments already run.

## 2026-12-24 (one library with strata-threedee)

**Finding, searching and deciding are strata-python's now, and the Library page is strata-react's**
Asked (Jonathan): share the browsing and searching code with strata-threedee. The API's shapes are the same, and on the whole catalogue (902 pictures, 3,493 names) every name gets the same picture as before in every look.

- **new** `src/etch/assets.py`: `PICTURES`, Etch's `strata_python.assets.AssetLibrary` (one approved picture per concept, look and tags; each decision tells strata-agent), `by_look` and `resolve_concept` (from `specs.py`).
- `models.py`: `Concept`, `ConceptAlias`, `Picture` and `PictureDecision` take the shared columns. The tables do not change, so there is no migration; in Python a decision's `picture_id` is `asset_id`.
- `library.py`, `requests.py`, `concepts.py`, `specs.py`: lookup, ranking, search, counts, locking, approving, rejecting and preferring go to `PICTURES`; Etch's copies are gone.
- Search also finds a picture by its concept's other names and its own tags ("airplane" finds 5, was 3), and a word with a hyphen (`animals-nature`).
- Some refusals are worded differently ("Only a waiting picture can be rejected; this one is approved.").
- `web/src/screens/LibraryScreen.tsx`: strata-react's `AssetLibrary`; its tiles are a little shorter. 22 baselines of the Library page changed, no others.
- `pyproject.toml`, `web/package.json`: strata-python 1.0.36 and strata-react 3.5.3, the first releases with the shared code. `.gitignore`: Storybook's lock file.

## 2026-12-24 (words from strata-taxonomy)

**Etch reads its names from strata-taxonomy, and an everyday word finds the picture that means it**
Asked (Jonathan): get the word lists in so Etch can switch to them.

- `src/etch/taxonomy.py`, `cli.py`: `etch taxonomy load` and `merge` with no file read strata-taxonomy (`strata_python.clients.taxonomy`). A file still works.
- Words that name no picture now find one: the picture a word list chose ("sheep": `ewe`, "car": `automobile`), else the only one that means exactly the same ("torch": `flashlight`). Where several do, none is guessed.
- `src/etch/specs.py`: such a word is a name (`WORD`), so "car", "bowl" and "couch" find a picture again, now the right one; a search word still never does.
- `src/etch/models.py`, **new** migration: `Concept.meaning`, the id other apps' words and models of the same thing carry. `concepts.py`: a concept lists its `words` and `meaning`; `web/src/screens/ConceptScreen.tsx` shows the words with its other names.
- An alias held for another reason (a merged name) no longer clashes with a taxonomy alias of the same text.
- `pyproject.toml`, `uv.lock`: strata-python 1.0.36, the first with the taxonomy client.
- `tests/unit/test_taxonomy.py`, `test_cli.py`, `web/tests`, `web/src/mocks/handlers.ts`, `web/openapi.json`, `web/src/api.generated.ts`, `README.md`, `AGENTS.md`, `docs/`.

## 2026-12-24: one CI job per PR

- `.github/workflows/ci.yml`: one Linux job with parallel steps replaces the separate jobs a PR waited for.
- `.github/workflows/extended.yml`: other platforms and older Pythons, which nothing waits for.

## 2026-12-24 (search words are not names)

**Asking for "car" no longer answers with an aerial tramway**
Found while comparing Etch with strata-threedee: a taxonomy load filed the search words each picture's emoji came with as names, and the lowest id won, so "bowl" gave american football, "book" a blue book and "sheep" a ewe.

- `src/etch/specs.py`: `resolve_concept` answers from names only; a `keyword` or `merged-word` alias never does.
- `src/etch/taxonomy.py`: words in `aliases` with only spaces between them load as `keyword`; entries with `|` or `,`, and exact ids (`map:uk-countries`), stay names. A load no longer fails on a word a merge already left on the concept.
- `src/etch/concepts.py`: a merge passes on the merged concept's other names as names, and its search words as search words.
- **new** `src/etch/migrations/20261224_b7d2f5a90c18_keyword_aliases.py`: turns the single words already filed as names into search words, so nothing has to be loaded again.
- What changes for a caller: such a word now finds no picture by name, including the few that were right by luck ("burger", "torch"). They come back when the taxonomy's file lists them as names (`burger|`). Searching the library finds them as before.
- `src/etch/models.py`, `docs/design.md`, `AGENTS.md`: say so. Tests in `test_taxonomy.py`, `test_specs.py`, `test_concepts.py`, `test_database.py`.

## 2026-12-24 (country flags)

**A country's official flag by name or ISO code, fetched from Wikimedia Commons**
Asked (Jonathan): endpoints for flags like the ones for maps, returning a flag for a given country by name, ISO code and so on, with country data taken from taxonomies.

- **new** `src/etch/flags.py` (import and lookup), `flags_api.py` (`GET /api/v1/flags/{country}` and `/meta`, `get_flag` on `/mcp`), `places.py` (which country a word means).
- **new** `src/etch/geodata/places.json`, built by **new** `tools/build_places_data.py` from a pinned revision of taxonomies `data/places/`.
- `cli.py`: `etch import flags` (UN members unless told otherwise) and `etch flag`. `maps_api.py`, `server/app.py`: the routes and tool. `web/openapi.json`, `api.generated.ts`: the new shape.
- Which file is a country's flag is Wikidata's flag image (P41, preferred), so Etch keeps no list of file names. Flags are filed as candidates in the look `official`; only approved ones are served. Each keeps its own page, author and licence.
- **new** `tests/unit/test_flags.py`. A trial import of the 193 UN members added all of them: 192 public domain, Oman's under the OGL-om 1.0.

## 2026-12-24 (pictures drawn from code)

**Clocks, fractions, coins, number lines and the like are drawn by strata-react, not by a model**
Asked (Jonathan): where something can be drawn programmatically, do that instead of a still or an agent drawing; the drawing code can stay in strata-react.

- **new** `web/render/render.tsx`, `web/vite.render.config.ts`: renders one strata-react component to a standalone SVG, built into `src/etch/coded_render/`. The server now needs Node to draw these.
- **new** `src/etch/coded.py` (asking the renderer, reading a name's words), `coded_saved.py` (filing as candidates), `tests/unit/test_coded.py`.
- `requests.py`: a request whose whole name is one of these is drawn and filed. `drawing.py`: no model is asked for one. `server/app.py`: `GET`/`POST /api/v1/drawings`. `cli.py`: `etch drawn`.
- `web/package.json`: strata-react 2.7 to 3.4 (chosen by Jonathan; 2.7 has none of these components); `build` also builds the renderer.
- `pyproject.toml`: the built files are now `artifacts` of every target. Correction: `uv build` had been leaving the web app out of the wheel, because it builds the wheel from the sdist.
- `.github/workflows/`: the Python jobs build the renderer first.
- **new** `picture_tools.py`, on `/mcp`: `find_picture` and `get_picture` give an authoring agent an approved library picture or one drawn from code, with the SVG only when asked for, to copy or edit. No model is started.
- `save_variant` on `/mcp` files an agent's edit of an approved picture as a candidate variant (tags say what changed, `derived:<id>` where from). An edit of an icon-set picture goes to a `<set>-edited` look with the set's licence and credit.

## 2026-12-24 (specs stick to the named thing)

The bicycle spec asked for a wall because the concept's one-line description said it leaned against one. The spec writer
is now given the name and notes only, illustration specs may hold only parts of the named thing
with at most 3 forbidden entries, no water under boats, and new descriptions are asked for without scenery (spec prompt v8).

## 2026-12-24 (dependency age)

**Third-party releases wait 48 hours before we take them** (branch `claude/project-thread-h713dv`)
Asked: drop the ask-first rule for version updates, and hold third-party releases for 48 hours, enforced in code.

- `.github/dependabot.yml`, `AGENTS.md`, `pyproject.toml`, `uv.lock`, `web/.npmrc` (**new**): uv `exclude-newer`, npm `min-release-age` and Dependabot `cooldown` where the repo uses them, and the written rule updated to match.

## 2026-12-24 (maps and globes from real geography)

**Etch draws maps and globes with labels, on request, from words, and as an MCP tool**
Asked (Jonathan): use factual data with our looks, label countries, seas and capitals or cities as required, give a structured endpoint, pick requests up from prose and specs, and offer an MCP tool to authoring jobs.

- **new** `src/etch/geo.py` (data, areas, `MapRequest`, detection in words), `mapdraw.py` (projection, looks, labels, tap regions), `maps_saved.py` (filing as candidates), `maps_api.py` (routes and `/mcp`), `geodata/` (trimmed Natural Earth and the Instrument Sans font, OFL).
- **new** `tools/build_geodata.py`, `tools/build_map_seeds.py`, `tests/unit/test_geo.py`.
- `seeds/maps.json`, `seeds/svg/map-uk.svg`, `map-world.svg`: real outlines replace the hand-drawn blocks; names and region ids are unchanged.
- `specs.py`: a polygon region may have `more` parts (islands). `requests.py`: a request for a map draws and files it. `library.py`: PNGs render with the bundled font, so labels show. `cli.py`: `etch map`. `server/app.py`, `web/openapi.json`, `api.generated.ts`, two web test files: the routes and the new field.
- `pyproject.toml`: strata-python floor 1.0.30, for its MCP server.
- Asked next: `click_seas`, `click_capitals`, `click_cities` add sea and city regions; **new** `POST /api/v1/maps/locate` gives the place clicked, the distance to a target and the nearest cities. The data now holds sea outlines.
- Clicking: regions are painted and listed biggest first, so enclaves are reachable, and labels take no pointer events.
- Label options, asked after the first look at a crowded Europe: `label_order` (by drawn size, the default, or atlas importance), `label_size`, `label_spacing`, `max_labels`. Widths are measured with the bundled font, and a city dot no longer lands on another label.

**Spec prompt v7: one thing, no scenery, joined parts overlap**
A bicycle spec demanded a wall to lean on; "head is left of body" pushed an elephant's head off its body.

- `spec_prompts/illustration.md`.

**Pictures are drawn child-vivid by default**
Asked: make the better drawing process the default.

- `drawing.py`: an illustration is drawn in child-vivid however many parts its spec has; diagrams keep the size rule.

**Spec prompt v6: specs leave the look to the look**
Specs asked for outlines, thin poles and small subjects, which drawings then had to match.

- `spec_prompts/common.md`, `illustration.md`: no outlines, seams or shading in a spec; natural colours; chunky parts, a face for animals, the best-known view, a subject filling the canvas, fewer position tests.

## 2026-12-23 (macOS CI runs apart)

**macOS CI runs in its own workflow, so nothing waits for it**
Asked: still see real macOS failures, without waiting for runners that are slow to start.

- **new** `.github/workflows/macos.yml`: the macOS jobs, moved as they were.
- The other workflows no longer have macOS in their matrices; docs that describe CI say so.

## 2026-12-23 (strata-agent hears what a person decided)

**Approving or rejecting a picture strata-agent drew tells strata-agent, with a quick reason**
- Jonathan: strata-agent learns what goes wrong with its drawings from a person's verdict, and its route for one had no caller. The reason is a quick pick with free text beside it, his choice.
- **new** `src/etch/verdicts.py`: `note` keeps a verdict to send in the decision's own transaction (approved or rejected only, and only for a picture a drawing job made), `deliver` sends it. strata-agent being off never blocks or undoes a decision: the verdict waits and is tried again every 15 minutes while the server runs, and by `etch jobs --refresh`. A later decision on the same picture, reopening it included, marks one still waiting `replaced`, so it is never sent. An answer that will not change is kept as `refused` with its sentence.
- `drawing.py`: the call takes a timeout (a command waits 5 seconds, not 30), and an answer that is not JSON no longer reads as strata-agent being away.
- `models.py` and migration `3506868b0deb`: `decisions.reason`, and **new** table `drawing_verdicts`. Decisions made before this are not sent: they have no row.
- `library.py`, `server/app.py`: reject takes `reason`; a decision says its `reason`, whether strata-agent was `told` and its `answer`.
- `cli.py`: `etch reject ID [--reason unclear] [--note ...]`; `etch decisions` shows both.
- `PictureScreen.tsx`: the reject form asks for a reason and, optionally, your own words; the history shows the reason and whether strata-agent knows. `api.ts`, the mocks, the generated types and the two `picture--rejected` baselines (light and dark: two more lines in the history) follow.
- **new** `tests/unit/test_verdicts.py`; `test_server.py`, `PictureScreen.test.tsx` and `picture.stories.tsx` extended.
- `README.md`, `docs/design.md`, `docs/overview.md`, `tests/unit/README.md`: say the same; `docs/deploying.md` step 7 (**new**) sets drawing up.
- Correction: `AGENTS.md` and `docs/implementation-plan.md` said drawing through strata-agent was not built; `drawing.py` has done it since the drawing jobs landed.

## 2026-12-23 (variants from the taxonomy)

**A concept knows which variants its pictures should cover, and shows the ones it lacks**
- Jonathan: two views of a thing are one concept, the taxonomy says how they differ (orientation, whole or sliced), and Etch may have a picture for each. `taxonomy load` reads the new `facets` column into `Concept.variants` (migration `a4c8e2d71b60`), and reports names that belong to another concept (`variant_of`) apart from the `same_as_ids` pairs a person must judge.
- `etch taxonomy merge FILE` joins those names with the row's `variant` as the tag, and tags a concept's imported pictures with its own variant. Etch's own drawings are left for a person to tag. One refused merge does not stop the rest; running it again is safe.
- A plain request gets the first variant listed, before the default look: "paw print" stays one print though the default look has only a pair. The look asked for and the preferred picture still come first.
- `taxonomy load` follows a renamed concept by its old name.
- Concept page: each variant with its picture, the one waiting, or "No picture yet". Concepts: `?show=gaps`. The search box's example is short enough to be read.
- `tests/unit/test_variants.py`.

## 2026-12-23 (concepts: one per thing, with a choice of pictures)

**Two concepts that are one thing can be merged, and a concept's pictures are seen, preferred and tagged together**
- Jonathan: aeroplane and airplane were two entries although the taxonomy links them. `taxonomy load` ignored `same_as_ids`; it now lists the linked pairs still apart. It does not merge them itself: the taxonomy also links two views of a thing (cat, cat face).
- `etch concepts merge KEEP OTHER [--tag TAG]` (`concepts.py`) moves pictures, specs, drawings and words, and leaves the old name as a `merged` alias that imports, specs and drawings follow (`specs.named_concept`), so nothing makes it again. Two approved pictures in one look and tags: the kept concept's stays, the other is superseded, unless `--tag` tells them apart. Refused when both have specs.
- A merged name keeps the tags of the pictures it meant: "cat face" merged into cat with `--tag face` still answers with the face, and keeps its own line in the manifest, so an app that knew the name sees no change. A spec for such a name is refused (it would become the concept's latest). `etch concepts rename NAME NEW [--tag TAG]` gives a concept a plainer name ("traffic light") once it holds several kinds.
- Pictures have `tags` and `preferred` (migration `e5a1c7f09d42`). One approved picture per concept, look and set of tags. `/api/v1` name routes take `tag=` (repeatable, all must match, 404 if none does); without tags the order is look asked for, preferred, default look, untagged, oldest.
- Screens: Concepts (`/concepts`, `?show=several|waiting`) and a concept with all its pictures. Commands: `etch concepts show`, `prefer`, `tag`.
- `tests/unit/test_concepts.py`, `web/tests/integration/ConceptScreens.test.tsx`.

## 2026-12-23 (own pictures stay out of imported looks)

**Only the icon-set imports may file pictures in the `noto` and `lucide` looks**
- 22 of Etch's own drawings (made before `etch look add`, when the default look `noto` was the only choice) were recorded as Noto, Apache-2.0, Google. The data was corrected by hand (moved to `child-vivid` / `educational` by `drawing.look_for`, with their 27 drawing jobs).
- It could still happen: `etch draw --look noto`, a fallback to the default look when the chosen look was not registered, and `etch import maps` / seed SVGs in `import icons`, which used the default look. All now refuse (`src/etch/iconsets.py`); maps and seed SVGs need `--look`.

## 2026-12-22 (drawing budget, raised)

**A drawing may use 50 turns and 500 000 tokens in**
- Jonathan: do not limit turns or tokens much, a complex picture may need them. The judge's repeated-complaint stop and the cost ceiling are the guards against waste. `MAX_TURNS` 50, `MAX_TOKENS_IN` 500 000 (the most strata-agent accepts); supersedes the 30 and 250 000 below.
- `tests/unit/test_drawing.py`.

## 2026-12-22 (spec prompt v5)

**The spec prompt asks for the cues that make a thing recognisable, counts repeated parts as one element and no longer limits element counts or asks for small specs; prompt version 5**
- Jonathan asked whether the grapes would have gone better with a better starting spec. They would: the v3 spec listed six identical circles as six elements (the 1 to 5 element guidance and "keep it small" pushed the writer) and forbade leaves and highlights, so the drawing was a pyramid of balls that CLIP scored 0.70 and a vision critique called geometric. Rules 10 (recognition cues, organic not grid, never forbid an expected cue) and 11 (repeated parts are one counted element) are added; `VERSION = 4` (raised to 5 below).
- Jonathan: "1 to 5 elements" and "keep it small" are bad advice, an SVG is small and simple by nature. v5 removes them (illustration and diagram element ranges, rule 8 now says as many as the picture needs to be recognised and judged; the 40 bound strata-agent accepts stays). A/B on Haiku with fresh specs for lamp, jigsaw, map and ruler (limits kept vs removed): CLIP scores tied (lamp 0.81 vs 0.81, jigsaw 0.81 vs 0.79), drawings equally recognisable.
- `tests/unit/test_specwriter.py`.

## 2026-12-22 (paid drawings)

**`etch draw --author MODEL --max-cost DOLLARS` draws with another (paid) author under a cost ceiling of at most $1**
- Jonathan: paid models are fine for the pictures the free ones draw badly. The default is unchanged (free models, ceiling 0). `DrawingJob.max_cost_usd` (migration `d7e2b4a91c33`) keeps the ceiling asked for; a run that cost more than it is not kept. Needs strata-agent #211 and the model in its `allowed_models`.
- `tests/unit/test_drawing.py`.

## 2026-12-22 (drawing budget)

**A drawing may use 30 turns and 250 000 tokens in, not 15 and 100 000; it still may never cost money**
- With strata-agent judging every drawing on realism (strata-agent #209), five of nine runs ended `budget_exhausted` on the defaults. `drawing.MAX_TURNS`, `MAX_TOKENS_IN` go in the request's `budget`.
- `tests/unit/test_drawing.py`.

## 2026-12-22 (spec: replacing a picture)

**The spec prompt asks the writer to follow the notes about the picture being replaced (rule 9); prompt version 3**
- The first Lucide replacements showed "grape" as one grape where the icon is a bunch, and "ham" as slices where the icon is a leg: a name alone has more than one meaning. Pass what the old picture shows with `etch spec-write NAME --note "..."`; the prompt now says to keep its subject, count and pose.
- `src/etch/spec_prompts/common.md`, `specwriter.VERSION = 3`, `tests/unit/test_specwriter.py`.

## 2026-12-22 (spec realism rule)

**The spec prompt asks for touching supports, merged outlines and nothing cropped (rule 7); prompt version 2**
- Jonathan: the bridge touched no ground and the bone had every part outlined inside. strata-agent now judges every Etch drawing on those (strata-agent #209); the spec prompt tells the writer to make them easy to meet, with `a overlaps b` as the checkable form for things that must join. `specwriter.VERSION = 2`, so new specs carry `<kind>-v2`.
- `src/etch/spec_prompts/`, `tests/unit/test_specwriter.py`.

## 2026-12-22 (spec-writing prompt)

**One prompt for how a spec is written, for the app and for subagents, with a version for illustrations and one for diagrams**
- Jonathan: specs need consistent detail and rules the judge can check (the three little pigs' houses said "plank lines" but nothing made a plain box fail). `src/etch/spec_prompts/` holds `common.md` (the JSON shape and the rules: concrete and visible, relations true or false at a glance in the forms strata-agent also checks with code, say what tells similar things apart, exact counts, no style words, concrete forbidden entries, as small as the picture allows), `illustration.md` and `diagram.md` (the detail each kind needs, with an example).
- `etch spec-prompt KIND` prints it for a person or subagent. `etch spec-write NAME [--kind K] [--note TEXT]` sends it to the `free` group and saves the answer as the concept's next spec version with `prompt_version` `<kind>-vN`. An unusable answer, or one over the bounds a drawing accepts, is refused with its reason.
- `src/etch/specwriter.py`, `tests/unit/test_specwriter.py`.

## 2026-12-22 (review screen)

**A drawn candidate shows how it was made, its library check and the pictures it sits beside**
- Jonathan: each new picture should link to and give details of the agent process. `DrawingJob.agent_run_id` (migration `c3d9a7e51b20`) is kept from strata-agent's status (`agent_run_id`, strata-agent #208). `PictureDetail.drawing` gives the job, author and judge models, cost and the run link (`<agent_runs_url>/<id>`; the new `agent_runs_url` setting says where run pages are). `PictureDetail.others` lists the approved pictures of the same concept in any look.
- The picture screen shows "How it was drawn", the "Library check" of a candidate (verdict and score, or "No check" when none was kept) and "Already approved for this concept" beside it. Approval stays by hand.
- `tests/unit/test_drawing.py`, `web/tests/integration/PictureScreen.test.tsx`.

## 2026-12-22 (picture check batch)

**Pictures are embedded 8 at a time**
- 32 pictures at once held about 9 GB of the shared GPU (the model's registered VRAM figure was wrong, now fixed in strata-models). `picmatch.PICTURE_BATCH = 8`; texts stay at 32 a request.
- `tests/unit/test_picmatch.py`.

## 2026-12-22 (default look by complexity)

**A drawing with no `--look` is made in `child-vivid` when simple and `educational` otherwise**
- `drawing.look_for`: at most 5 elements and 2 labels is simple (`child-vivid`); anything bigger or more labelled is `educational`. `--look` still wins, and `default_look` still only decides which existing picture answers a request. The look must be registered here (`etch look add`).
- `tests/unit/test_drawing.py`.

## 2026-12-22 (looks of Etch's own)

**`etch look add` makes a look for pictures drawn here, so they are not filed under an imported icon set**
- The only looks were the imported `noto` (Google, Apache-2.0, with attribution) and `lucide`, and `default_look` is `noto`, so the first drawings were filed under Noto's licence. `src/etch/importer.py` `add_look` and `etch look add NAME --title T [--licence L] [--attribution A]` make a look of Etch's own (lower-case name, unique, with a title). `etch draw NAME --look NAME` draws into it.
- `tests/unit/test_importer.py`.

## 2026-12-22 (diagram briefs)

**`etch import briefs` turns strata-agent's diagram corpus into diagram concepts with specs, ready to draw**
- `src/etch/briefs.py`, `etch import briefs SOURCE`: each `DiagramBrief` JSON (a file, or a folder such as strata-agent's `docs/diagram-briefs/corpus`) becomes a `diagram:<title>` concept and its first `PictureSpec`. Elements, labels and canvas carry over; relations and requirements become sentences; the judge's intent is the alt text; the look supplies the palette. A brief outside strata-agent's bounds (40 elements, 40 labels, 80 relations, at least one relation) is named and left out, never trimmed. Running it again changes nothing.
- `tests/unit/test_briefs.py`.

## 2026-12-22 (picture matching)

**New candidates are matched against the library with the eval's picture model and threshold**
- `src/etch/picmatch.py`: `clip-vit-bigg`, picture and the concept's description fused at text weight 0.25, accept at 0.778 (strata-models `picture-match`, E2). Pictures are rendered 256 px on white and embedded by strata-models' `image-embed` role. Per picture it keeps a `verdict`: `matches`, `looks-like-other` or `unclear`, the best concept and score, the own-concept score and rank, and the closest other picture of its own concept. Advice for review only; nothing is approved or rejected by it.
- Tables `picture_embeddings`, `concept_clip_texts`, `picture_checks` (migration `20261222_4955d258de61`). `etch check [PICTURE ...]` embeds what is missing and checks the given pictures (default: every candidate); `GET /api/pictures/{id}/check`.
- `src/etch/drawing.py`: a drawing that comes back is checked at once, when the library has been embedded; a missing service or build never fails the drawing.
- `tests/unit/test_picmatch.py`; `web/openapi.json` and `web/src/api.generated.ts` regenerated. Not done: showing the verdict in the review screen.

## 2026-12-22 (close distance)

**`close_distance` is 0.35, the eval's fitted value, now that names are embedded with their descriptions**
- Live library described and re-embedded (880 concepts). 778 other-name queries: top-1 right 62%; at 0.35, 19% accepted, 83% of those right; at 0.4, 46% accepted, 78% right; 0 of 20 absent names accepted at 0.35 (1 at 0.4); the old 0.3 accepted 3%.
- `close` stays a hint on a match; nothing is accepted automatically. `src/etch/settings.py`, `docs/implementation-plan.md`.

## 2026-12-22 (concept descriptions)

**Each concept gets a one-line description, embedded with the rest of its text**
Jonathan: carry on with matching names; the eval matched names against a description, which Etch did not store.
- `src/etch/models.py` and migration `20261222_a89c6d46739e`: `Concept.description` (empty until written).
- `src/etch/describe.py`, `etch describe [--all] [--limit N]`: asks strata-models' `free` group (not a model id) for a plain sentence per concept, in batches of 40; a concept the model leaves out stays empty and is tried again.
- `src/etch/embeddings.py`: the description is part of a concept's embedded text, so `etch embed` re-embeds a concept once it has one.
- `tests/unit/test_describe.py`. Next: run it on the live library, then try a close distance of about 0.35 on real requests before `close_distance` changes.

## 2026-12-21 (picture-match decision)

**The matching models are chosen: `clip-vit-bigg` combined for pictures, bge-m3 for names**
Documentation only. From the live run of strata-models' `picture-match` on corpus v2; numbers, thresholds and caveats in docs/implementation-plan.md (E2) and docs/progress.md. `close_distance` is unchanged.

## 2026-12-21 (picture-match run)

**The picture-match eval was run live; no model or threshold chosen yet**
Documentation only. 11 candidates, 484 outputs, none failed; the pre-registered answer is "unclear, keep `bge-match`" because the tune split holds 12 known items. A larger corpus is the next step (docs/implementation-plan.md, E2).

## 2026-12-21 (drawing client)

**Etch can ask strata-agent to draw a concept's spec and keeps the result as an unapproved candidate**
The Etch side of E3, for strata-agent's `/api/etch/drawings` routes (strata-agent #198). Nothing is switched on: it needs `agent_url`, `author_model` and `judge_model` set and `ETCH_AGENT_TOKEN` in the environment, and strata-agent's own `etch-service.json` enabled.

- `src/etch/drawing.py` and table `drawing_jobs` (migration `f40f8c649a60`): `submit` sends the concept's latest spec (or `--spec-version`) with exactly the two chosen free models and a zero cost cap; `refresh` collects a finished drawing, checks its hash and cost, stores it as a `candidate` picture (`origin="generated"`, linked to the spec version, source `strata-agent:<run>`) and hands it back as consumed; a failed, cancelled, paid or mis-hashed run is only recorded. A drawing of the same spec and look already under way is refused.
- `etch draw NAME [--look] [--spec-version]`, `etch jobs [--refresh]`, `etch cancel JOB`. Settings `agent_url`, `author_model`, `judge_model` (empty: drawing is off). `web/openapi.json` and the web types carry the three settings.
- `tests/unit/test_drawing.py`: the request body, every refusal, the stored candidate, paid and wrong-hash runs, cancel, the real transport against a local server, and the commands.

## 2026-12-21 (plan status after the finish-off)

**The plan and progress notes record E2 to E4 as merged or still open**
Documentation only: the picture-match eval (strata-models #394), the drawing adaptor (strata-agent #198), the lifecycle (#10), pinned snapshots (strata-python #284) and the Flashtap pilot (flashtap #231) are merged; the live eval run, the threshold and Etch's drawing client remain.

## 2026-12-21 (taxonomy whitespace aliases)

**The taxonomy loader reads whitespace-separated aliases and rejects over-long ones before writing**
The canonical `concepts.csv` separates single-word aliases with spaces, which the loader treated as one alias.

- `src/etch/taxonomy.py`: an aliases cell without `|` or `,` is split on whitespace; with a delimiter each entry stays a phrase. Every alias is validated (120 characters, the column limit) before any row is touched, so a bad row cannot leave a partial load.
- `tests/unit/test_taxonomy.py`: covers both forms, the limit and the no-partial-load guarantee.

## 2026-12-21 (PostgreSQL review lock ordering)

**Clears the PostgreSQL different-picture review deadlock**
The independent re-review reproduced a `DeadlockDetected` on PostgreSQL: candidate approval had locked Picture 1 and its Concept, while concurrent unapproval of the current winner Picture 2 had locked that picture and waited for the Concept; approval then superseded Picture 2 and closed the cycle. All legitimate review actions now acquire PostgreSQL locks in one Concept-before-Picture order, without weakening SQLite's earlier block on any preliminary read.

- `src/etch/library.py`: distinguishes SQLite's necessary first picture write from PostgreSQL's concept-group admission. PostgreSQL joins the immutable picture FK to find its Concept and uses `FOR UPDATE OF concepts` only, then locks the target picture and reads its current review state. Approval, rejection, reopening and current-winner unapproval all use that admission. No preliminary plain read is added to SQLite, every change remains in one caller-owned transaction, and SVG/spec/region/source identities are untouched.
- `tests/unit/test_library.py`: two real two-session PostgreSQL races cover candidate approval/replacement and rejection against current-winner unapproval. A normal SQLAlchemy commit hook overlaps the contenders, and executed SQL proves Concept-only locking precedes picture locking on both. Both requests complete without deadlock; the accepted new master stays selected after old-art unapproval, rejection leaves no winner, exact per-picture history and raw identities survive, and a later invalid rejection leaves no partial change. The PostgreSQL-only cases skip with an explicit reason on SQLite and execute through the plugin's existing `--pg` switch, not a mocked database.
- `docs/design.md`, `docs/progress.md`, `tests/unit/README.md`: record the finding, the different lock order needed on each engine, the actual regression coverage, and the distinction between these throwaway-database tests and independent pre-PR re-review or deployment.

## 2026-12-21 (lifecycle review corrections)

**SQLite admission and review controls now match their correctness claims**
The independent lifecycle review reproduced SQLite snapshot-promotion failures, a live Cancel during rejection, and mutation errors incorrectly painted onto successful writes followed by failed reads. This change fixes those paths without changing immutable masters, review history, API contracts or migrations.

- `src/etch/library.py`: starts review admission through strata-python's existing `db.writes.lock_row`, before the picture lookup on SQLite. Its primary-key no-op write acquires SQLite's write lock before any SELECT can pin a stale read snapshot; PostgreSQL still locks picture and concept rows `FOR UPDATE`, followed by refreshed review state. No image or metadata field changes just to acquire a lock. Approval, rejection and reopening now share this admission and retain their original idempotency, validation and savepoint behavior.
- `tests/unit/test_library.py`: deterministic two-connection SQLite races for approve/approve and approve/reject prove both sessions' first SQL is a write, one approval event remains, both ordinary successful responses preserve the same identity, and a losing rejection has a coherent invalid-transition error with no partial history. The original art, source, spec/region nullability and decided timestamp are checked.
- `web/src/screens/PictureScreen.tsx`: approval, unapproval, rejection and reopening/restoration use one typed review action. Pending state disables every review control, note editing and Cancel; only pre-submit cancellation dismisses the form. Accepted responses update the existing picture query and screen revision before invalidation, so `useLoad`/`DataView` owns a later failed GET honestly without saying the accepted mutation failed. Approval completion retains its original action label.
- `web/tests/integration/PictureScreen.test.tsx`: delayed real MSW handlers cover pre-submit cancellation without a refetch, disabled approval/rejection/note/Cancel controls and no duplicate submission during pending writes. Successful rejection and approval followed by failed detail/history reads retain accepted state and audit evidence, then recover through real read retries without another POST.
- `tests/unit/README.md`, `web/tests/README.md`, `docs/design.md`, `docs/progress.md`: correct the earlier implication that a post-SELECT no-op write refreshed SQLite's snapshot, document what the concurrency and read-retry tests prove, and distinguish isolated validation from a live rollout.

## 2026-12-21 (phase 5C: region-backed map seeds and 11 geometric shape SVGs)

**Declarative seeds and CLI import/export for Flashtap's region-backed maps (`map:uk`, `map:world`), plus geometric SVG assets for the 11 missing coloured shapes (branch `claude/etch-maps-and-missing-17`).** Implements the `strata-etch` half of Phase 5C (`docs` repo `tech/code/learning-architecture/`).

- `src/etch/seeds/maps.json`, `src/etch/seeds/svg/map-uk.svg`, `src/etch/seeds/svg/map-world.svg` (**new**): declarative `PictureSpec` map seeds with normalised `0..1` polygons matching Flashtap's `src/flashtap/packs/geography.toml` (`map:uk` with alias `map:uk-countries`, 4 country polygons; `map:world` with alias `map:world-continents`, 7 continent polygons), region names in `spec.forbidden`, and unlabelled SVG masters.
- `src/etch/seeds/svg/<shape>.svg` (**new**, 11 files), `src/etch/seeds/missing-word-concepts.json`: geometric SVG seed assets for the 11 missing coloured shapes (`red-circle` through `orange-diamond`, dark border on `white-square`), aligned `heading`/`subject_group`/`aliases` with `taxonomies/domains/pictures/concepts.csv` (`unsorted` pending a future facet round), and preserved `ref: "noto:..."` import paths for the other 6 concepts (`keycap 10`, `tooth`, `thumbs up`, `woman`, `man`, `boy`).
- `src/etch/maps.py` (**new**): `MapSeed`, `MapSeedFile`, `MapImportResult`, idempotent atomic `import_maps()`, `export_maps()`, and `write_maps_export()` supporting inline SVGs or `--svg-dir` standalone SVG files inside `-o`'s directory (colons replaced with hyphens for Windows filenames), checking `aspect` matches `spec.canvas.aspect`, and skipping region-less maps on export.
- `src/etch/importer.py`: extracted shared `ensure_look()` and `read_safe_svg()` (refusing path traversal and non-SVG content); extended `_import_entries()` and `import_icons()` to accept local relative `"svg"` seed files (`origin="seeded"`, content-hashed `source_ref` and demoting prior seeded approvals in the same look so edited seed SVGs are served), optional `look`, and optional `heading`/`subject_group`/`aliases` without overwriting existing taxonomy-loaded values.
- `src/etch/cli.py`: added `etch import maps [FILE] [--look NAME] [--json]` and `etch export maps [-o FILE] [--look NAME] [--svg-dir DIR] [--json]`; allowed `etch import icons FILE [--look NAME]` without icon-set flags when the manifest supplies local `"svg"` entries.
- `tests/unit/test_maps.py` (**new**), `tests/integration/test_cli.py`: unit and CLI subprocess coverage for map seeds, `/api/v1/` metadata/SVG/PNG/manifest responses with `regions` and `regions_hash`, export/import round-trips, validation errors, and the 17 missing early-learning seeds.
- `README.md`, `AGENTS.md`, `docs/progress.md`, `tests/unit/README.md`: documented the new map import/export commands, bundled seed assets, and the note that `origin="seeded"` distinguishes Etch-authored seed SVGs inside the default `noto` look until an Etch-owned look (E4) is introduced.

## 2026-12-21 (release-backed client and rollout inputs)

**Move Etch's compatible client dependency to the published 1.0.16 release and verify its live rollout inputs.** The roadmap asked for one shared client, reproducible dependencies and preservation of existing approved assets during the queued v1 rollout.

- `pyproject.toml`, `uv.lock`: require `strata-python[db,svg]>=1.0.16,<2`, resolve the published release, and remove the temporary source-revision pin. The release includes both the original v1 client and the slash/query fallback.
- `README.md`, `AGENTS.md`: document the released minimum dependency and why it is required; remove expiry instructions for the former temporary pin.
- `docs/progress.md`: distinguish released-client verification from still-required production rollout. Record repeat-identical live manifest payloads and the missing optional seed concepts; preserve the existing artwork and the read-only canonical taxonomy source. The separate active taxonomy working branch is not modified.
- Compatibility remains release-backed, with no second client. In the same-day interoperability entry below, replace the earlier temporary-pin statement with its released resolution and record the shared-client release and CI evidence.

## 2026-12-21 (auditable picture lifecycle)

**Approval, rejection, replacement and restoration preserve immutable picture identity and an auditable review trail**
The user authorized the remaining roadmap. Imported flat SVGs keep working, while candidates are reviewed without disturbing the current live picture and old approved work stays recoverable.

- `src/etch/models.py`, `src/etch/migrations/20261221_99b4b3605633_picture_review_decisions.py` (**new**): additive `decisions` table for real status changes, an optional review note, an explicit operator role and UTC time. There are no invented human decisions for initial imports.
- `src/etch/library.py`: serializes per-concept/look review writes on PostgreSQL and SQLite. `candidate`, `approved`, `rejected` and `superseded` statuses preserve SVG, digest, source, spec and regions; approval selects a new immutable identity. Explicit rejection/reopening carries its audit trail; restoring old approved work is another recorded decision rather than a silent deletion. Detail responses retain the attached immutable structured spec.
- `src/etch/server/app.py`, `web/openapi.json`, `web/src/api.generated.ts`: adds typed decision-history queries and rejection with bounded notes. Keeps the v1 exact-name meta/binary responses and selection rules.
- `web/src/api.ts`, `web/src/screens/PictureScreen.tsx`, `web/src/mocks/fixtures.ts`, `web/src/mocks/handlers.ts`: exposes structured briefs, complete hit-region geometry, licences, provenance and dated decisions. Adds candidate rejection with a bounded optional reason, cancellation, reopen after rejection, explicit restoration and error/empty/loading states. Operation labels retain the user's intent across pending and completion. Empty ordinary-icon specs are not padded with empty rows.
- `web/tests/integration/PictureScreen.test.tsx`, `web/stories/picture.stories.tsx`: covers real MSW-backed rejection/review/error/cancellation/reopen/restoration flows and every hit-region shape, plus structured-spec, rejected and superseded stories. Picture-state fixtures reset independently so they cannot leak between tests.
- `tests/unit/test_library.py`, `tests/unit/test_server.py`, `tests/integration/test_shared_client.py`: verifies failed-validation atomicity, immutable masters on rejection/replacement, manifest selection, previous-art restoration, no duplicate approval timestamps, unknown IDs, and the typed HTTP reject/reopen/history flow over real imported data.
- `src/etch/cli.py`, `tests/unit/test_cli.py`: thin operator commands `etch reject ID [--note ...]` and `etch decisions ID`, using the same lifecycle library and audit rows; includes guarded wrong-state, bounded-note, JSON/text, empty-history and reopen/approve workflows rather than a second review mechanism.
- `tests/unit/README.md`, `tests/integration/README.md`, `web/tests/README.md`: documents the expanded ownership and story-state coverage.
- `README.md`, `AGENTS.md`, `docs/design.md`, `docs/overview.md`, `docs/implementation-plan.md`, `docs/progress.md`, `docs/deploying.md`: describes the actual review invariants, additive migration and acceptance checks, distinguishing immutable saved bytes from mutable live selection. Measured visual matching, generated drawing, the first Etch-owned look and measured render caching remain separate work, not claims of this commit.
- `web/tests/visual/baselines/`: **new** light/dark structured-candidate, rejected and superseded baselines. Updates the affected existing wide/phone approved and waiting routes for the new spec/provenance/history sections after inspecting the diffs, not by changing the theme or tolerances.

Validation and remaining rollout are recorded in `docs/progress.md` and the PR checks. No production model call, candidate auto-approval, automatic close threshold or public template-ID migration is introduced here.

## 2026-12-21 (v1 client interoperability and rollout proof)

**Real shared-client coverage and encoded descriptive-name support**
Jonathan authorized the remaining Etch roadmap and #5 merged; this change tests and documents the delivered contract, with separate shared-library work for snapshots, measured matching and free-only asynchronous drawing.

- `src/etch/server/app.py`: v1 metadata and content routes use `{name:path}` so encoded slashes survive ASGI decoding before routing. Query-name routes handle slashed names that end `/meta` unambiguously. Ordinary-name responses stay identical.
- `tests/integration/test_shared_client.py` (**new**): real `EtchClient` against a real local HTTP server: metadata/specs/regions, SVG/PNG bodies, manifests, and open spec requests; case-insensitive aliases with slashes, spaces, parentheses and percent characters. Tests follow the client's actual raw-byte API, and valid request audiences name existing looks.
- `pyproject.toml`, `uv.lock`: initially used an explicit source reference for the real merged-client integration. The interoperable client was then released as [strata-python 1.0.16](https://github.com/jburnhams/strata-python/releases/tag/v1.0.16); its final minimum dependency and released lockfile replace that pin. The client PR's seven CI checks passed and final review found no new findings. No second client.
- `README.md`, `AGENTS.md`, `docs/design.md`, `docs/overview.md`, `docs/implementation-plan.md`, `docs/progress.md`, `docs/deploying.md`: replace stale milestone descriptions, mark original proposal evidence historical, record current decisions, and add generic migration/rollout acceptance checks.
- `tests/unit/README.md`, `tests/integration/README.md`: document specs/client coverage and ownership for the new real-client path.
- Merged with the related #6 port correction: Etch's default remains 8376, matching the local user service.

## 2026-12-21 (Etch, port)

**Default port is 8376 (branch `etch-port-8376`)**
Jonathan: create a PR for Etch. The deployment on the owner's machine found 8375 already held by another service, so it runs on 8376; the default in the CLI, the server, the unit file, the README and AGENTS.md now matches, so a fresh clone and the deployed unit agree.

## 2026-12-20 (Etch, Phase 2 contract)

**Concept kinds, aliases, versioned picture specs, interactive regions, by-name `/api/v1/` routes, manifests, and standalone icon imports (branch `claude/etch-phase2-contract`)**
Implements the `strata-etch` half of Phase 2 of the cross-app learning ecosystem architecture (`docs` repo `tech/code/learning-architecture/`).

- `src/etch/models.py`, `src/etch/migrations/20261220_dbc546336d2e_concept_kind_aliases_specs_and_picture_.py` (**new**): added `Concept.kind` (`illustration` | `diagram` | `map`, default `illustration`), `aliases` (`ConceptAlias`), `specs` (`PictureSpecRecord`), `Picture.spec_id`, `Picture.regions`, and `PictureRequest.spec`.
- `src/etch/specs.py` (**new**): `PictureRegion` (normalised `0..1` `polygon`/`rect`/`circle` validation), `PictureSpec`, `PictureMeta`, `Manifest`, `ManifestItem`, `infer_kind` (`map:` / `diagram:` prefixes), `resolve_concept` (`heading` -> `name` -> `plural` -> `alias`), `save_spec`, and `put_picture`.
- `src/etch/taxonomy.py`: ingests optional `aliases` (replaces `source="taxonomy"` rows for updated concepts) and `kind` columns while remaining backward-compatible.
- `src/etch/library.py`: added `kind`, `spec_version`, and `regions` to `PictureDetail`; added `resolve_picture`, `meta_by_name`, `svg_by_name`, `png_by_name`, and `manifest`.
- `src/etch/requests.py`: resolves requests through `specs.resolve_concept`; added optional validated `spec` on `create()` and `RequestOut`.
- `src/etch/importer.py`, `src/etch/seeds/missing-word-concepts.json` (**new**): added `import_icons()` and the 17 early-learning Noto concept entries missing from the initial catalogue import.
- `src/etch/server/app.py`, `src/etch/cli.py`: added `GET /api/v1/manifest`, `GET /api/v1/pictures/{name}/meta`, `GET /api/v1/pictures/{name}?look=&format=svg|png&size=`, `POST /api/v1/requests`, `etch import icons`, `etch manifest`, and `etch request --spec`.
- `web/openapi.json`, `web/src/api.generated.ts`, `web/src/mocks/fixtures.ts`: regenerated schema/types and updated fixtures.
- `tests/unit/test_specs.py` (**new**): covers geometry validation, prefix inference, specs/regions/manifest, taxonomy aliases/kind, icon seed, `/api/v1/` routes, and CLI commands.

## 2026-12-20 (Etch, taxonomy load)

**`etch taxonomy load`: Etch takes its concept names from the taxonomy as a file (branch `taxonomy-load`)**
Jonathan: Etch needs its own load command, because it will own the pictures, not Flashtap. The `pictures` domain of the taxonomies repo (PR 201) holds a heading, plural and subject group for each of the 902 imported concepts in `domains/pictures/concepts.csv`; this reads such a file.

- `src/etch/models.py`, `migrations/20261220_df6e68945ecd_concept_heading_subject_group.py` (**new**, generated, `server_default=''` added by hand so the 902 existing rows migrate): `Concept.heading`, `subject_group` (indexed) and `taxonomy_version`. `name` is unchanged: it is what imports and requests use, so nothing that resolves today stops resolving.
- `src/etch/taxonomy.py` (**new**): `load(db, path, version)` reads a CSV with `name` (finds the concept), `heading`, `subject_group` and optionally `plural`; a name that matches no concept is listed, never created; a repeated heading, a missing column or an empty file is refused with the reason; one commit; running it again changes nothing. The version defaults to a hash of the file.
- `src/etch/cli.py`: `etch taxonomy load FILE [--version TEXT] [--json]`; tells the person to run `etch embed` afterwards.
- `src/etch/library.py`: search also looks in heading and subject group; `PictureSummary` gains `heading` and `subject_group`. `src/etch/embeddings.py`: a concept's text uses heading and subject group when set (`etch embed` re-embeds the concepts whose text changed). `web/openapi.json`, `web/src/api.generated.ts`, `web/src/mocks/fixtures.ts` follow.
- Review fixes (strata-agent's review and the `database` CI job): a short or blank row is refused with its line instead of crashing; a UTF-8 byte order mark is ignored; a heading already held by a concept the file does not name is refused (the documented rule was only checked inside one file); the new columns carry `server_default=''` in the model as well as the migration, so `strata-db check` sees no drift on Postgres.
- Tests: `tests/unit/test_taxonomy.py` (**new**), `test_cli.py`, `test_server.py`. Not done: the web app does not show heading or subject group yet; qualifier-aware resolution (`bat (animal)`) and the design's `aliases` table.

## 2026-12-20 (Etch, matching by meaning)

**Concepts found by meaning: embeddings through strata-models, `etch embed` and `etch match` (branch `claude/project-thread-88mw7a`)**
Jonathan said "continue app build". The next milestones need his answers (the `pictures` taxonomy domain, Haiku for specs and the strata-agent drawing route are design.md questions 4, 6 and 9, unanswered), so this takes the part of E2 that does not: the text half of matching. Nothing picks a model or a threshold, because the `picture-match` eval that should has not been run.

- `src/etch/models.py`, `migrations/20261220_77b183027b7d_concept_embeddings.py` (**new**, generated by `strata-db revision`, `import strata_python.db.vectors` added by hand because autogenerate left it out): `concept_embeddings` (concept, model, the text embedded, the vector; one row per concept). The column has no fixed dimension, so no HNSW index (it needs one); a few thousand concepts are scanned in the database.
- `src/etch/embeddings.py` (**new**): `build` embeds concepts with no vector or changed text through `strata_python.clients.models.embed_text` and stores the model the service answered with; if the service's default has moved while it is embedding, it embeds every concept again in the same call, so the table never holds two models' spaces (with nothing stale it does not ask the service, so a moved default is adopted by `etch embed --all` or the next change). `picture_id` uses `requests.best_picture_id`, the rule requests answer by. `match` embeds the name with the model of the stored rows (not the current default) and returns the nearest concepts with their distance, whether each is within `close_distance`, and the approved picture a request for it would get.
- `src/etch/settings.py`: setting `close_distance` (default 0.3, a placeholder: not measured).
- `src/etch/cli.py`, `server/app.py`: `etch embed [--all] [--model]`, `etch match NAME`, `GET /api/concepts/match?name=&limit=`. Requests are not changed: they still answer only by exact name or plural, as design.md §4 reserves close matches for `accept=close`.
- `web/openapi.json`, `web/src/api.generated.ts`, `web/src/mocks/fixtures.ts`, `web/tests/integration/SettingsScreen.test.tsx`: the new setting is in the settings type.
- `tests/unit/test_embeddings.py` (**new**): against strata-python's `fake_models` stand-in over real HTTP (letter-count vectors), on the real SQLite; the service is a true external, so this is the allowed fake. Not run: Postgres (none here), so the unconstrained `vector` column and `<=>` search are checked only on SQLite.
- `.github/workflows/unit.yml`: the Postgres runs (`strata-db check`, unit tests with `--pg`) move to a `database` job on a pgvector service container, as strata-models does; the first Postgres run failed with `type "public.vector" does not exist` because the runner's own Postgres has no pgvector. The migration also runs `CREATE EXTENSION IF NOT EXISTS vector SCHEMA public` on Postgres, as strata-models' face-store migration does, since a fresh database has no extension and nothing else creates it.
- `README.md`, `AGENTS.md`, `docs/implementation-plan.md`, `docs/progress.md`: updated.

## 2026-12-20 (Etch, first app)

**The first Etch app: pictures, approval and requests, replacing the template (branch `claude/project-thread-h8l2an`)**
Jonathan asked for the initial commit: replace the template with the basic features, which are seeing and searching the picture library, approving and unapproving, and making and viewing requests. The package is renamed `app` to `etch`, the port is 8375 (8365 to 8374 are taken on the owner's machine), and the greetings sample is gone. Matching by embedding, the taxonomy, specs and drawing are not built (see `docs/implementation-plan.md`).

- `src/app/` -> `src/etch/`, `app`/`app.cmd` -> `etch`/`etch.cmd`, `deploy/app.service` -> `deploy/etch.service`, `pyproject.toml`: renamed (package, console script, `ETCH_*` variables, `~/.etch`, `strata-db.toml`, `.gitignore`); `strata-python[db,svg]` (the `svg` extra brings resvg-py and pillow, which strata-python already depends on as an extra, no new package); `[tool.ty.environment] extra-paths` so `tests/utils` resolves.
- `src/etch/models.py`, `migrations/20261220_4fe3f41e4c2f_library.py` (**new**, generated by `strata-db revision` and read): `looks`, `concepts`, `pictures` (the SVG, its SHA-256, origin, source, status, one per concept, look and source) and `requests`. `greet.py` and its migration removed.
- `src/etch/library.py` (**new**): search by words (the start of a word in the name, plural, category or tags), facets, detail, `set_status`, the SVG and the PNG (strata-python's resvg renderer, 16 to 1024 px).
- `src/etch/requests.py` (**new**): ask, list (newest first, cursor), remove; the answer is read live from the library, never stored.
- `src/etch/importer.py` (**new**): Flashtap's `catalogue.json` and the `@iconify-json/noto` and `lucide` sets into approved pictures; idempotent; entries with no icon are listed, not guessed.
- `src/etch/cli.py`, `server/app.py`, `server/landing.html`, `settings.py`, `system.py`, `db.py`: the commands (`import flashtap`, `search`, `approve`, `unapprove`, `request`, `requests`), the routes (`/api/pictures`, `/api/requests`, picture SVG and PNG), the one setting `default_look`, and the System numbers (pictures, approved, requests).
- `web/src/screens/LibraryScreen.tsx`, `PictureScreen.tsx`, `RequestsScreen.tsx` (**new**), `Layout.tsx`, `routes.tsx`, `SettingsScreen.tsx`, `SystemScreen.tsx`, `NotFoundScreen.tsx`, `api.ts`, `mocks/*`: the screens, the mock server and the typed client; `GreetingsScreen` and `LogScreen` removed. `web/openapi.json` and `api.generated.ts` regenerated. The palette is still the template's, flagged in `theme.css`.
- Tests: `tests/unit` (35, 100%), `tests/integration` (10), `tests/utils/sample.py` (**new**), `web/tests` (52 across unit and jsdom, branches 100%), stories for Library, Picture and Requests, and the visual config; 102 baselines rewritten in a Chromium that is not the pinned one (see `docs/progress.md`).
- `README.md`, `AGENTS.md`, `docs/overview.md`, `docs/implementation-plan.md`, `docs/progress.md`, `docs/deploying.md`, the test READMEs and prompts: describe Etch instead of the template.

## 2026-12-20 (Etch design)

**Design proposal for Etch, the illustration service (branch `claude/project-thread-h8l2an`)**
Jonathan asked for an app that owns illustrations (SVG stored, bitmap served), reuses flashtap's pictures, draws with strata-agent, names with taxonomies, matches with strata-models embeddings and themes by audience. Nothing is built yet: this is the design and the questions it depends on.

- `docs/design.md` (**new**): what the sibling repos give today, the proposed decisions, request flow, spec generation, matching, data model, taxonomy plan, flashtap import, API, milestones and eight open questions.
- `README.md`, `AGENTS.md`: the docs list links it.
- Review fixes (strata-agent's automated review, all checked and valid): specs are look-independent; alias resolution and who files taxonomy issues made consistent; `offered` outcome and the restyle response; render cache key; image routes are not `ApiModel`s; flashtap's route; review-first and Haiku stated as subject to Q6/Q7.
- **Correction to the first version of this entry:** flashtap's pictures are Noto colour emoji (Apache-2.0) and Lucide icons (ISC) from `@iconify-json`, in a 902-picture catalogue, not Twemoji; `docs/design.md` §2, §7, §8 and questions 1 and 8 follow (the Twemoji claim came from flashtap's stale `NOTICE` and `docs/progress.md`). Also: picture rows' drawn content is immutable, their status is not.
- **Second correction, after re-reading the repos' code (Jonathan asked)**: strata-agent's look names are `child-vivid`, `educational`, `soft-pastel`, `clean-technical` (textbook and storybook are aliases); the diagram task has run on real models, the "nothing has run" claim was from a stale paragraph of its doc; **no HTTP route in strata-agent takes a diagram brief** (new question 9); strata-models' embedding models named; the vector search note corrected; `Picture` draws per-icon SVG files; new §10 lists the file each claim comes from and what is inferred.
- **Third correction (Jonathan: stop assuming, research)**: Etch's vectors go in the shared Postgres with pgvector (HNSW cosine), schema `etch`, as strata-models' face store does, not a brute-force search; what strata-models' evals do and do not show about CLIP and text embedders is now stated (nothing measures name-to-illustration matching, so the models and thresholds become a proposed `picture-match` eval); the text-embed role and its eval report disagree on the model, noted.
- Not run: `scripts/check` (documentation only; no code or dependency changed).

## 2026-12-20

**Every dependency current: strata-python 1.0, strata-react 2.7, the System screen on `SystemPanel` (branch `claude/project-thread-8dbn9d`)**
Jonathan asked for the latest of every dependency and for the template to adopt what strata-python and strata-react have added since 2026-11-26. strata-python went 0.2.7 to 1.0.13 and strata-react 1.3.3 to 2.7.3; none of the breaking lines in strata-python's changelog (effects, stories, scores) touch the template, and strata-react's `UPGRADING.md` lists nothing the template used, so the move was the version bump and a refreshed lockfile.

- `pyproject.toml`, `uv.lock`, `AGENTS.md`: `strata-python[db]>=1.0.13,<2` (the cap is the next major now that it is 1.x); the lock also moves fastapi, starlette, uvicorn, sqlalchemy, httpx, ruff, ty 1.4, coverage, hypothesis and diff-cover.
- `web/package.json`, `web/package-lock.json`: `strata-react ^2.7.3`, `typescript7` ~7.1, the lock regenerated so every caret range sits on its newest release. Held back on purpose: `vite-plus` 1.8.0 / `vitest` 5.1.1 (the pins strata-react itself uses; 1.9 and later need vitest 5.1.2 and `npm install` failed on that pair here, so try it on Node 26), `msw-storybook-addon` pinned at 3.0.3 (3.0.4 declares a peer of msw ^2 while the template is on msw 3), `playwright` 1.65.1 (the Chromium the baselines are written with), Storybook at 10 (strata-react is on 10; 11 is out).
- `web/src/screens/SystemScreen.tsx`: **changed** to strata-react's `SystemPanel` (server, folders with their disk, `facts` for the greetings count) read through `usePoll` with a `PauseButton`, instead of the hand-written Data disk and Running sections; the finding, the `CompositionBar` and the link cards stay. The stale notice now comes from the panel, and "Not answering" lives only in the finding.
- `web/strata-visual.config.ts`: the clock is frozen (`time`), because `SystemPanel` prints the uptime from the current time and the System shots then differed on every run (found when the baselines workflow's own check failed).
- `web/tests/integration/SystemScreen.test.tsx`: the meter is named by the panel (`home folder disk space used`); the Answering and unread-disk assertions follow the new screen.
- `web/tests/integration/SystemScreen.test.tsx`, `pyproject.toml`: a test with fake timers that the poll reads each minute, stops while paused and reads at once on resume, and the strata-python comment now says a major release is what may break (an automated review's two findings).
- Checked: `scripts/check` (24 unit tests, 100%), `pytest tests/integration` (9), `app openapi --check`, web `lint`, `typecheck`, `api-types:check`, `test:coverage:gate` (41 tests, 100%), `test:integration`, `build`, `build-storybook`. Not done: `test:visual --update`. This sandbox has Chromium 158, the baselines are 159, and 54 shots differ by under 0.2% of pixels (glyph edges, checkboxes) plus the System screen's new layout; run the manual `update-visual-baselines.yml` workflow on this branch so they are written on the CI runner.

## 2026-11-26

**Web toolchain on Vite+ (branch `claude/project-thread-wu2cpj`)**
Jonathan asked whether the template used the full VoidZero stack and then to adopt Vite+ to standardise; strata-react did the same in jburnhams/strata-react#394. The template already had Vite 8, Vitest 5 and Oxlint; Biome did the formatting and the general linting. Dependencies: `vite-plus` added; `@biomejs/biome`, `oxlint` and `oxlint-tsgolint` removed (Vite+ brings Oxlint and its type-aware backend, and Oxfmt does the formatting).

- `web/package.json`: scripts call `vp` (`vp dev`, `vp build`, `vp test`), `lint` is `vp check --deny-warnings`, `format` is `vp fmt`. `vite` and `vitest` are `overrides` pointing at Vite+'s builds, and `vite-plus` is overridden to itself, because Storybook's optional peer `vite-plus ^0.1.15 || ^0.2.0` otherwise pulls in 0.2.9 and `vp migrate` then downgrades Vite and Vitest.
- `web/vite.config.ts`: new `fmt` block (single quotes, no semicolons, width 140, the style the code already had) and `lint` block (the type-aware rules from the old `.oxlintrc.json`, plus Oxlint's default correctness rules, which Biome used to cover in part). `web/biome.json` and `web/.oxlintrc.json` deleted. Not carried over: Biome's own lint rules (accessibility and style rules among them); Strata's components carry the accessibility behaviour.
- `web/tests/**`, `web/vitest*.config.ts`: imports of `vitest` rewritten to `vite-plus/test`; Oxfmt reformatted a few test files that Biome had formatted slightly differently. `web/.gitignore` **new** (`.vitest/`).
- `.github/workflows/unit.yml`, `README.md`, `AGENTS.md`, `docs/overview.md`: wording for the new lint and format commands.
- Checked: `npm run lint`, `typecheck`, `test:coverage:gate` (100% on every measure), `build`, and `test:visual` (78 of 78 shots match). `scripts/check` (lockfile, ruff, pyright, ty, 24 unit tests at 100% coverage): all passed.

## 2026-11-23

**strata-python 0.2.7: the system and page types come from the schema (branch `claude/project-thread-61o806`)**
Jonathan asked for the template to take the strata-python release that fixed the two issues found in the move above (strata-python#45, #46), so the web app no longer writes those types by hand.

- `pyproject.toml`, `uv.lock`: `strata-python[db]>=0.2.7,<0.3`.
- `src/app/server/app.py`: the `extra` callable returns `AppNumbers` and is annotated so, so `/api/system` is `PythonAppTemplateSystemInfo` in the schema with `greetings` and `home_bytes`.
- `web/openapi.json`, `web/src/api.generated.ts`: regenerated; `Page.next`, `Page.total`, `Folder.free_bytes`/`total_bytes` and `SystemInfo.commit` are required (sent, possibly null).
- `web/src/api.ts`: `SystemStatus` is `Schema<'PythonAppTemplateSystemInfo'>`, no hand-written fields.
- `web/src/screens/LogScreen.tsx`: the `page.next ?? null` fill-in is gone.
- `web/src/mocks/handlers.ts`, `web/tests/unit/logic.test.ts`: mock pages send `total: null` as the server does; a folder fixture names its unread disk fields.

**Latest strata-python and strata-react, every dependency current, the template as the example app (branch `claude/project-thread-61o806`)**
Jonathan asked for the template to use the latest strata-python and strata-react, for every other dependency to be at its latest, and for it to adopt the working practices that make it a good starting point for new apps. That meant taking strata-python from PyPI rather than a git source, keeping the sample's greetings in a database through `strata_python.db`, typing the API end to end, and moving the web tooling onto leaflet-node's stack (Biome + oxlint). Correction: the earlier rule that the template ships no database is superseded; greetings now live in SQLite (or Postgres) and `data_dir` is gone.

- `pyproject.toml`, `uv.lock`: `strata-python[db]>=0.2.6,<0.3` from PyPI, dev group `strata-python[dev]` plus hypothesis and diff-cover; lock upgraded; `[tool.strata-db]`; pytest `--import-mode=importlib` so both suites run together.
- `.github/dependabot.yml`: grouped uv, npm and Actions updates. `.github/workflows/upgrade-strata-python.yml`: removed (Dependabot does it).
- `src/app/strata-db.toml`, `src/app/models.py`, `src/app/db.py`, `src/app/migrations/`: **new**; the greetings table, its first revision, and where the records are (`STRATA_DB_URL`/`APP_DATABASE_URL`, else `~/.app/app.db`).
- `src/app/settings.py`: `greeting` and `style` (`choices`); `data_dir` removed.
- `src/app/greet.py`: `ApiModel` contracts (`Greeting`, `Sent`, `Cleared`), database reads and writes, a cursor-paged `Page[Sent]`; times read back from Postgres answered in UTC.
- `src/app/system.py`: the app's own numbers on the shared `/api/system`.
- `src/app/server/app.py`: `base_app(commit=)`, `add_error_handlers`, `add_database`, `add_system`; typed routes. `src/app/server/landing.html`: no data folder.
- `src/app/cli.py`: `hello --save` and `messages` through `db.session()`; `openapi [--check]`.
- `web/openapi.json`, `web/src/api.generated.ts`: **new**, generated (`uv run app openapi`, `npm run api-types`).
- `web/package.json`, `web/package-lock.json`: strata-react 1.3.3 and every dependency at its latest (React Router 8, MSW 3, Vitest 5, Storybook 10.6, Playwright 1.65.1); the TypeScript 6/7 split; `lint`, `format`, `api-types`, `api-types:check`. `web/biome.json`, `web/.oxlintrc.json`: **new**.
- `web/src/api.ts`, `web/src/main.tsx`, `web/src/screens/*`, `web/src/mocks/*`: `createTypedApi`, `appBase()`, `ButtonLink`, `useAsyncAction` field errors, `ChoiceGroup`, the system page from `/api/system`; mocks answer the new shapes (new `systemUnread` state).
- `web/stories/`, `web/tests/`, `web/strata-visual.config.ts`: React Aria roles, `expectOneFilledButton`, new disk-unread story; the selected state presses Space on the row checkboxes.
- `web/tests/visual/baselines/`: all 78 rewritten (React Aria controls, lucide 1.78, Chromium 159, the new system and settings screens).
- `tests/`: the plugin's `db_session`/`db_env`/`live_app` and `strata_python.testing` (`run_cli`, `run_module`, `assert_openapi_current`, the standard database tests) replace the app's own helpers; `tests/utils/fakes.py` removed.
- `.github/workflows/unit.yml`: `strata-db check`, `strata-public-check` on the tree and wheel, unit tests on Postgres, web lint and generated-types check. `update-visual-baselines.yml`: checkout v7.
- `README.md`, `AGENTS.md`, `docs/*`, `deploy/app.service`, `tests/**/README.md`, `web/tests/README.md`: describe the database, the typed API and the new commands; `APP_DATA` and `withBase()` references removed.

## 2026-11-09

**Regenerate visual baselines on the CI runner (branch `claude/project-thread-iw7199`)**
Jonathan wants every dependency kept current, including Dependabot's playwright and lucide-react bumps. Those change the Chromium or the icons behind every screenshot, and a laptop cannot reproduce the CI Chromium, so the baselines are now written by a manual workflow.

- `.github/workflows/update-visual-baselines.yml`: **new**; manual run on a chosen branch: `test:visual:update`, then `test:visual` to prove stability, then commits `web/tests/visual/baselines` to that branch.
- `AGENTS.md`: CI section mentions it.

**Move onto the strata-python library (branch `claude/project-thread-iw7199`)**
Jonathan asked for the shared server code to live in a `strata-python` project (like strata-react) so the template stops duplicating it, and for apps to track its latest. This replaces the template's own copies; behaviour is unchanged except where noted.

- `pyproject.toml`, `uv.lock`: depend on `strata-python` as a git source tracking `main` (the lock pins the commit); pytest options `strata_env_prefix`/`strata_tuning_vars` configure the library's plugin.
- `src/app/oslib.py`, `scripts/check.py`, `tests/utils/http_server.py`, `tests/unit/test_oslib.py`, `tests/unit/test_http_server.py`: **removed**, now `strata_python.oslib`, `strata-check` and the plugin's `http_server` fixture (the library tests them, with real processes and sockets).
- `src/app/settings.py`: declares the two settings with `strata_python.settings.Settings`; same files and `APP_*` variables. Corrections: a bad `data_dir` or blank greeting now raises ValueError from `save` (the API answers 400, as it did for a relative path), `~` in `data_dir` is expanded when saved, and a bad stored or environment value falls back to the default instead of crashing.
- `src/app/server/app.py`, `src/app/cli.py`: health, settings and page routes, `serve`, `doctor` and `set` come from the library; the app keeps its own routes and `hello`/`messages`.
- `tests/conftest.py`: hermetic environment, no-network guard and `http_server` fixture removed (plugin). The `fake_*` fixtures stay as last resorts.
- `scripts/check`, `.github/workflows/unit.yml`: run `strata-check`. `.github/workflows/upgrade-strata-python.yml` **new**: weekly lock upgrade that runs the gate and opens a PR.
- `AGENTS.md`, `README.md`: describe the library, the tracking-main rule and the upgrade workflow.

**Testing policy: real code over mocks (branch `claude/project-thread-iw7199`)**
Asked to steer tests away from mocks towards real HTTP, embedded databases and installed tools, and to make skipping deliberate.

- `AGENTS.md`: **new** Testing policy section (real by default; mocks only for true externals in quick many-case unit tests; install ffmpeg and the like instead of mocking; no silent skips, a skip is a marker with a reason and a switch; machine-heavy tests are marked and run where the machine is).
- `tests/utils/http_server.py`, `tests/unit/test_http_server.py`: **new**. A real loopback HTTP server scripted per test (`http_server` fixture in `tests/conftest.py`); a request no route answers fails the test at teardown.
- `tests/utils/fakes.py`: docstring marks the doubles as a last resort. `tests/README.md`: layout notes point to the policy.
- `pyproject.toml`: ruff `TID` rules selected, `pytest.importorskip` banned with the reason.

**AGENTS.md reorganised as the basis for apps made from the template (branch `claude/project-thread-iw7199`)**
Asked to make the agent instructions suitable as the starting point for future apps, and to point database work at the shared database project.

- `AGENTS.md`: regrouped into rules for every change (run `scripts/check`, changelog and docs in the same commit, comment the why, no secrets or machine-specific details, strict types, tests, report what was run), layout, Python tooling, tests, web, CI and a closing checklist. Says which parts to keep unchanged in a derived app. Content of the earlier bullets is kept.
- `AGENTS.md`: **new** Database section. Apps use [jburnhams/database](https://github.com/jburnhams/database) (one shared database, one schema per app, models and migrations in the app repo, `dbtool check` in CI, never one database per app) and link its adoption guide rather than repeating it.

**Generic deployment notes and a systemd unit example (branch `claude/project-thread-iw7199`)**
A Docker image was dropped from the plan because apps are not deployed that way. These files are deliberately free of machine-specific details.

- `deploy/app.service`: **new**. Example systemd user unit running `uv run --locked --no-dev app serve`.
- `docs/deploying.md`: **new**. Build, install, run, reverse-proxy and how to keep a service file in step with the repo.
- `AGENTS.md`: points to them; the stale `setup_env` mention is gone (corrects the earlier line left behind by the uv change).

**Move the Python side to uv, typed strict, one gate (branch `claude/project-thread-iw7199`)**
Asked for an evaluation of this template against current best practice; the tooling gaps it found are closed here. Behaviour of the app is unchanged.

- `pyproject.toml`: now a real project (`[project]`, hatchling build, `app` console script, `[dependency-groups] dev`), with `--strict-markers --strict-config` for pytest, ruff rules `E,F,I,B,UP,SIM,RUF,C4,PT,S` at line length 120, and pyright strict.
- `uv.lock`, `.python-version`: **new**. Builds are reproducible; CI installs with `uv sync --locked`.
- `requirements.txt`, `requirements-test.txt`, `scripts/setup_env.sh`, `scripts/setup_env.ps1`: **removed**; `uv sync` replaces them. `app` and `app.cmd` stay as thin wrappers over `uv run app`.
- `scripts/check`, `scripts/check.py`: **new**. The one gate (lockfile, ruff lint and format, pyright, ty, unit tests with coverage) for git hooks, agents and CI.
- `src/app/`: fully annotated; `__version__` now reads the package metadata. `oslib.py` relaxes pyright for that one file because its Windows branches use APIs the Linux stubs lack. Formatting is `ruff format` (separate commit, no behaviour change).
- `tests/`: new `test_version.py` and a partial-settings test (coverage is 100% again); a few asserts split for ruff's PT018.
- `.github/workflows/unit.yml`, `integration.yml`: uv with cache; lint, format and types run once on Linux 3.13; weekly `uv audit`. `.github/dependabot.yml`: **new** (uv, npm, actions).
- README, AGENTS.md, test READMEs, docs: commands updated to uv and `scripts/check`.
- Not done yet: Dockerfile and systemd unit, copier conversion, release workflow (next phases).
