# Etch

Etch owns and serves the pictures the strata apps use. A picture is stored as SVG and served as a bitmap on demand; it has a name, a look and a status (approved or not). A FastAPI backend and CLI (`src/etch/`) and a React 19 + TypeScript frontend (`web/`) built on [strata-react](https://github.com/jburnhams/strata-react), started from the python-app-template. The whole design, and what is still ahead (matching a request by embedding, writing a spec, drawing the picture through strata-agent), is in [docs/design.md](docs/design.md).

What it does today: the library of pictures (searched by descriptive name, taxonomy heading, plural, alias, word or category; filtered by status, look and category), a page for each picture with provenance, structured specs and regions, and decisions from an immutable SVG through approval, rejection and replacement. Requests are answered from approved library pictures. Complex assets use `map:`/`diagram:` prefixes, immutable versioned `PictureSpec` records and validated normalised hit regions. The `/api/v1/` contract serves names, aliases, metadata, deterministic manifests and binary assets. The merged strata-python client is exercised against this API over real HTTP. Drawing, measured close matching and Etch-owned looks remain ahead.

**Checks approve what is new.** Every quarter of an hour (or `etch auto-approve`, `--dry-run` to look first) a new picture, model or material look is approved when nothing is approved for its concept, nobody has decided about it (material looks keep no history: reject one to keep it out), and it passes: a picture draws something and the library check does not say it looks like another thing, a model has no inside-out surface, a material's sample block draws. Moving parts pass when nothing moves or only wheels turn cleanly and no set of that picture has been decided before; the approval is marked `auto:` in the set's note. These check soundness, not taste; reject what is wrong. The rest waits for a person.

**Review without losing previous art.** Status is `candidate`, `approved`, `rejected` or `superseded`; the old SVG and source identity never change. Approving a candidate atomically selects it for that concept and look and archives the previous choice as superseded. A rejected candidate or failed replacement does not disturb the selected picture. Existing imports have no invented person decision. Subsequent decisions append `{status, reason, note, actor, created}` to a `decisions` table, with the operator role explicit rather than a guessed identity. If strata-agent drew the picture, approving or rejecting it is sent back there (`verdicts.py`), and the history says whether it has been told. A rejected candidate may be reopened as a candidate, and an operator can explicitly restore a previously approved identity. The UI shows the recorded brief, geometry, provenance, notes and dated decision history; an ordinary icon without a brief has no empty-spec clutter. Client metadata/manifests follow the approved identity; the archived picture remains readable by its original ID and any immutable export remains pinned to saved bytes.

The web app's **Review** screen (`/review`) shows each kind that waits for approval (pictures, moving parts, animations, 3D models, sounds) with its count; `/review?kind=models` links to one. The library narrows by what a picture has: moving parts, recolouring, animation, sound, physics. For pictures it takes the waiting pictures one at a time, oldest first: the picture large, its details beside it, Approve and Reject under it (keys `a`, `r`, `s` to skip, `u` to undo). A decision shows the next picture at once and is sent after the Undo window or with the next decision; the next few pictures are fetched ahead.

## Colours

A picture can declare parts that may be recoloured (`etch parts ID parts.json`, or `PUT /api/pictures/{id}/parts`; the format is `strata_python.colours.Part`). The picture routes then take `?colour=blue&colour.buttons=green`, as names or `#` values: a concept answers with a picture that can be them, and a colour a part cannot be is a 400 saying what it can. `GET /api/v1/colours?colour=red&concept=ID...` lists what is or could be red. The drawing itself never changes. 3D models do the same: a part names materials of the GLB, or, where the colour is a patch of a texture atlas, those patches (`swatches`; [docs/parts/](docs/parts/) has the KayKit sofas), `PUT /api/models/{id}/parts` declares them, every `model.glb` route takes the same parameters, and `/api/v1/colours?kind=model` lists them. Stills and exports are as made. The colour names are a short list in `colours.py` until strata-taxonomy serves them.

`etch materials load` adds looks (colour, metal, roughness) for strata-taxonomy's materials as candidates, `etch materials approve all` offers them, and `etch materials prebake` warms cached bevelled-block previews (`swatch.png`, `swatch.glb`, and WebGPU scenes) ahead of the background prepare queue. Browse and decide them in the web app under **Materials** (`/materials`) and per-material pages (`/materials/:id`); the Review queue opens each waiting material as its textured sample block and links directly to `/materials/:id`. A model is then asked for as `model.glb?material=oak` or `?material.legs=steel`; one with no parts declared takes the material all over, in place of its painting. A model's page picks among these and the colours (`GET /api/models/{id}/choices`), "As made" being its own painting.

`etch propose-parts --sheet proposals.html` proposes a recolourable body for every approved picture without one, by rule: strata-taxonomy says which colours the thing may be, and the drawing is offered only when one hue clearly is its body. Look the sheet over, then run it again with `--apply` (`--only FILE` of the ids you accept, or `--leave ID` for each one that is wrong).

## Tags for moving parts

Which elements of a drawing move, and how. `etch elements ID --sheet sheet.png` numbers the elements (a path holding
separate pieces is cut apart, without changing the stored drawing). A set of tags puts them into a tree of parts: the body,
and parts that are `attached` to their parent, `still` against the stage, or a `wheel`, `hinge`, `slider`, `chain` or `soft`
part moving on it about a pivot. Anything left out belongs to the body. `etch tags add tags.json --picture ID --source NAME`
proposes a set, `etch tags svg N -o test.svg` writes a test motion to look at, and `etch tags approve N` accepts it. The same
is at `/api/pictures/{id}/elements`, `/api/pictures/{id}/tags` and `/api/tags`. A drawing can also say its own parts: `data-moves` on a shape or group (with `data-pivot`, `data-limits`, `data-travel`, `data-turn` for which way a wheel goes, `data-on`), which `tags.declared` reads. A drawing arriving from the drawing agent with these is proposed as a candidate set.

A thing's real `width` in metres and its `lift` belong with its physics. They are recorded; the baker does not use them yet.

## Animations

A picture can be made to move. It takes two things, kept apart from the drawing, which never changes:

- **a rig** (`etch rig ID rig.json`): the moving body's circle in the drawing's units (`{"x": 256, "y": 256, "radius": 232}`), and in `fixed` the top-level shapes that stay with the light, such as a shine, by `id` or by position;
- **physics** (`etch physics ID physics.json`): radius in metres, mass, friction, bounciness and how far it squashes (`animation.PhysicsBody`). The other assets of the same thing share it until they have their own.

`etch animate ID "beach ball bounce" -o ball.svg` throws it onto a floor (`animation.Scene`), runs Rapier 2D once under Node and keeps the keyframes and impacts as a candidate; `etch animation N approve` accepts it. The SVG moves by itself, also in an `<img>`. `etch impact-sound ID "a single bounce of an inflatable beach ball"` generates the sound the thing makes when it hits something, through strata-models, and `etch animation N mp4 -o ball.mp4` renders the video with it: every impact plays that one take, quieter and duller the weaker it is (needs `ffmpeg`).

**Something hung from a hinge** takes a `hinge` in place of the circle: `{"hinge": {"x": 256, "y": 94, "moving": [4, 5, 6], "depth": true}}`, with a `length` in its physics. With `depth` it swings towards and away from the viewer, as a swing seen from the front does, and is drawn shorter and a little bigger or smaller; without, it turns across the picture like a pendulum. The SVG keeps the picture's own canvas.

Those are the two ways of moving that are baked today: one round body or one hinge. They are approved on the Review screen.

## Quick start

```bash
uv sync                              # creates .venv from uv.lock (install uv: https://docs.astral.sh/uv/)
uv run etch doctor                   # check the environment
# Flashtap's catalogue (src/flashtap/pictures/catalogue.json) and the two iconify sets (each the icons.json, or the folder
# holding it, of the npm packages @iconify-json/noto and @iconify-json/lucide, e.g. under web/node_modules/@iconify-json/):
uv run etch import flashtap path/to/catalogue.json --noto path/to/noto --lucide path/to/lucide
uv run etch look add etch --title "Etch drawings"
uv run etch import icons src/etch/seeds/missing-word-concepts.json --noto path/to/noto --look etch   # 11 bundled shapes + 6 Noto icons; add --look NAME (your own look) for the shapes
uv run etch import icons src/etch/seeds/body-and-people.json --noto path/to/noto --for-review   # 43 Noto pictures of the body and people, waiting for approval
uv run etch look add child-vivid --title "Child Vivid"   # create the look once on a fresh database
uv run etch import icons src/etch/seeds/cast.json --look child-vivid   # 17 full-body puppet cast/prop SVGs with regions and recolourable parts
uv run etch regions 12 regions.json   # replace (or `--clear`) a picture's normalised 0..1 regions/anchors
uv run etch import maps --look etch                                                       # bundled countries, continents, oceans and UK seas
uv run etch export maps -o maps.json --svg-dir maps-svg                                  # round-trippable export of approved maps
uv run etch search pet               # find pictures; --status candidate lists those waiting for approval
uv run etch concepts merge aeroplane airplane   # one thing under two names; both keep working (concepts show NAME lists its pictures)
uv run etch prefer 12                # the picture a concept uses by default; `etch tag 12 side-view flying` sets it apart for ?tag=
uv run etch shows 12 --colour blue --state broken --part leg  # what can be seen in it, so an app knows what it may ask
uv run etch seen --limit 50          # a vision model names what is in each picture of an action, a state or a part nobody has looked at (`--every`: of anything; `--list` prints what is recorded for the ones already looked at; `etch shows 12 --thing dog` is a person's answer)
uv run etch approve 12               # or unapprove 12; `etch reject 12 [--reason unclear] [--note ...]`; `etch decisions 12` shows audit history
uv run etch request unicorn          # ask for a picture; `etch requests` lists the asks and their answers
uv run etch match cats                        # concepts near a name in meaning (needs strata-taxonomy and strata-models)
# Names, headings, variants and meanings are strata-taxonomy's, read from STRATA_TAXONOMY_URL: nothing to load
uv run etch taxonomy missing --level 1    # the commonest things a picture library should show and this one does not
uv run etch serve                    # the web app and API on http://127.0.0.1:8376/
```

The server code comes from [strata-python](https://github.com/jburnhams/strata-python) on PyPI (`strata-python[db,svg,model3d]`): settings, the server skeleton, shared error answers, `/api/system`, the database layer, the CLI commands and the SVG renderer (resvg, no system fonts, so the same SVG gives the same bitmap everywhere). Pictures are kept in a SQLite file in the app's home (`~/.etch/etch.db`, moved with `ETCH_HOME`) unless `STRATA_DB_URL` or `ETCH_DATABASE_URL` names a database (the shared Postgres in a deployment). The API is typed end to end: `uv run etch openapi` writes `web/openapi.json` and `cd web && npm run api-types` turns it into `web/src/api.generated.ts`.

For hot-reload frontend development, run `./etch serve` in one terminal and `cd web && npm run dev` in another (Vite proxies `/api` to `127.0.0.1:8376`).

The API (see `/api/docs` on a running server): `GET /api/pictures` (search, paged), `GET /api/pictures/facets`, `GET /api/pictures/{id}`, `GET /api/pictures/{id}/svg` and `/png?size=`, `GET /api/pictures/{id}/decisions`, and `POST /api/pictures/{id}/approve`, `/unapprove` or `/reject`. Rejection accepts `{reason, note}` (a quick reason, and up to 500 characters). `GET`/`POST /api/requests` and `DELETE /api/requests/{id}` retain the original CLI/workflows. The compatible public contract is `GET /api/v1/manifest?look=`, `GET /api/v1/pictures/{name:path}/meta?look=`, `GET /api/v1/pictures/{name:path}?look=&format=svg|png&size=`, and `POST /api/v1/requests`. The older `/api/v1/pictures/{name:path}` forms remain for ordinary names; slash-bearing names use `GET /api/v1/picture?name=` and `/api/v1/picture/meta?name=`, avoiding ambiguous metadata suffixes and encoded-slash proxy restrictions. Metadata carries both ids: `concept_id` (strata-taxonomy's, the same thing in every app) and `picture_id` (one drawing). Ask by them with `GET /api/v1/concepts/{concept_id}/picture?look=&tag=&format=&size=`, which follows approvals (`fallback=` names the look to take when there is none in `look`, rather than the default), or `GET /api/v1/instances/{picture_id}/picture`, which never changes (each has `/meta`); `POST /api/v1/status` with `{"items": [{"concept_id": 1, "look": "noto"}]}` says which would be served; `GET /api/v1/sources/noto:red-apple/meta` finds an imported picture by where it came from. The hash in metadata and `X-Etch-Sha256` identifies the immutable SVG master; PNG responses use it as their source identifier, with cache entries still scoped by format and size. Manifests and metadata identify the selected immutable picture. Live name lookups may change with later approval or restoration; consumers retain pinned bytes rather than resolving `latest` on replay.

Release-backed client interoperability uses strata-python>=1.0.16 from PyPI: its shared client carries the v1 methods, unambiguous slash/query routing and the default port documented above. The earlier temporary `[tool.uv.sources]` pin was removed after [strata-python#283](https://github.com/jburnhams/strata-python/pull/283) was released; the lockfile records the released package rather than a second client implementation.

## 3D models

Models are assets like pictures, found by the same names and approved the same way. They come from packs (`src/etch/solid/packs/`, openly licensed: CC0-1.0, CC-BY-4.0 or Apache-2.0 only) as GLB files kept in `~/.etch/models` (`ETCH_MODELS_DIR` moves it), never in git.

```
uv run etch models adopt --dry-run          # bring strata-threedee's library across (docs/deploying.md)
uv run etch models packs                    # what can be imported
uv run etch models import kaykit-furniture  # fetch, size and file a pack
uv run etch models check                    # faults: inside-out faces, movement as one block (--waste: spare or hidden triangles)
uv run etch models search chair
uv run etch models still chair -o chair.png
uv run etch models export chair --format obj -o out/
```

The HTTP routes are listed in `src/etch/solid/api.py`. Realistic stills need Blender: `ETCH_BLENDER_PYTHON` names a Python that has `bpy`.

### Buildings to measure

`/api/v1/buildings/{name}/model.glb?width=6.4&depth=7.6&height=7.2` is an approved town building (the `buildings` pack; `&variant=town` where it has one) made again with walls that size in metres, to the centimetre, so that a room of a made-up world fits inside. `height` is to the top of the walls, with the roof above; 0 is in the middle of the walls, on the ground. Doors and windows stay their own size unless the front is too narrow for them, and colours and materials are asked for by part as for any model. `&joined=true` is for one with another against its side: it has no side windows, and its roof, gutters and foundation stop at its side walls. Clock towers, churches and the other fixed shapes are a 400: scale their models instead.

### Kits

A kit is a thing made to measure out of approved pieces, as one GLB: `flatbed-lorry`, `box-van`, `cage` and `glass-case`. `GET /api/v1/kits` lists them with every parameter; `/api/v1/kits/{name}/model.glb` is the file, and `/api/v1/kits/{name}/meta` with the same query says its size, parts, moves, room and pieces.

```
/api/v1/kits/flatbed-lorry/model.glb?length=4&width=2&bed_length=4&bed_width=3&bed=stake&cab=nose&colour.paint=red&material.deck=oak
/api/v1/kits/box-van/model.glb?length=4&width=2&body=closed
/api/v1/kits/cage/model.glb?inside=knight&height=2
/api/v1/kits/cage/model.glb?length=4&width=2&height=2&inside=soldier&inside=pirate&material.bars=brass
/api/v1/kits/glass-case/model.glb?length=2&inside=golden acorn&material.wood=oak&texture=256
```

- **Colours and materials** are asked for as for any model, by part, all through the kit. `colour.2.coat` is a part of the second thing inside.
- **`inside=`** (a cage or a case; up to 12) is a model's name, `name/variant` or `id/1234`. It is never resized or turned. Sizes left out are the smallest that hold it; one that is too small is a 400 that names the smallest that would do. A thing is measured through its `idle` move, or as its file has it when it has none, so other moves (a leap, a wave) may reach through the bars.
- **Moves**: those of one name play together, a short looping one going round until the longest ends. A cage's door is `open`; a lorry's sides are `drop near`, `drop far` and `drop rear`. A thing's own move that the kit has too is `inside <move>`.
- **Pieces** come from the packs `freight` and `holders`, and all of a kit's must be approved before it is served (404 until then, naming those that wait). Physics and interactivity in a file are not carried into the whole.
- **Another kit** is a line in `KITS` (`src/etch/solid/kits.py`), a layout in `kit_layouts.py` and a pack of pieces; it needs no route. Files are kept in the cache folder under `kits/`, the 400 last asked for.

### Materials with a surface

Materials with a surface are baked onto the model's own shape, so no tile repeats: `…/model.glb?material=oak&texture=256` (128, 256 or 512 take seconds on a CPU; 1024 and 2048 take minutes and are made when first asked for). Each is kept and served as a file after that; `etch materials bake [ID ...] [--size N]` makes the small ones ahead. A shader preset may be given `?colour=%23rrggbb` and `scale=N` (features N times larger). Pure-Python `procedural:*` recipes bake in-process with zero Blender or Infinigen dependency. `scanned:<name>` recipes are CC0 photographs listed in `src/etch/seeds/scans.json`, fetched once from Poly Haven or ambientCG and cached; one with a variant name is asked for by it (`material=red leather`). Shader-preset recipes use [Infinigen](https://github.com/princeton-vl/infinigen), which needs Python 3.11 of its own (`python3.11 -m venv DIR && DIR/bin/pip install infinigen==1.27.0`, about 2 GB); `ETCH_INFINIGEN_PYTHON` names that Python. Without it, `texture=` on an Infinigen-only material answers 400. `RUN_INFINIGEN=DIR/bin/python` also runs the one test that uses the real baker.

In the web app they are under **Models** (`/models`): search, look round one in 3D, play with it under Physics, approve it, and compare the models of one thing.

`uv run etch models import-abo --per-thing 5` brings in real products from [Amazon Berkeley Objects](https://amazon-berkeley-objects.s3.amazonaws.com/index.html) ((c) Amazon.com, CC BY 4.0): each full model with its listings (`product` on the model's detail), waiting for a person unless `--approve`. `--looked-at` takes only the 153 that were looked at one at a time. Too many triangles and small inside-out parts are mended on the way in; `--mend` does it for those already waiting. A model is about 20 MB and all of them about 155 GB; `--dry-run` counts.

## Looks

A model can be drawn in any of the looks of `strata_python.model3d.looks` (lamplit, pencil, halftone and others), which are data: a JSON file and WGSL, run here on the graphics card with wgpu and, unchanged, by a browser. `GET /api/v1/looks` lists them by collection with their credits.

- **Stills and moves.** `still.png?look=<name>&size=&yaw=&pitch=&action=&at=&ground=` (16 to 1024 pixels, cut out unless `ground=true`), and `frames`, `sheet.png` and `frames/{n}.png` for a move, under `/api/models/{id}/` and `/api/v1/models/{name}/`. Etch's own `standard` and `toon` stills keep those names, so the library's are `drawn-standard` and `drawn-toon`.
- **Renders.** `POST /api/models/{id}/render?look=&size=1024|2048|4096`, then `GET` the same for its state and `render.png` for the file. A size the card has no room for fails with a sentence and a smaller size to try.
- **Live.** Every picture on the Looks page and a drawn look on a model page are drawn in the browser (strata-react's `LookViewer` and `LookPictures`, WebGPU), with a model's movements and sounds. Where there is no WebGPU the server's pictures stand in.
- **Textures** (`solid/shrink.py`). A model that comes in has its textures made smaller and kept as WebP, sized per picture by its unwrapped world-space display span (512 pixels under 25 cm span, 1024 under a metre, else 2048; capped by `etch set texture_size N`), and 8 MB in all (`etch set texture_mb N`). A model file is sent with them at most 1024 at medium, which is what you get unless you ask, then 512, 256 and 128 at the levels below; `detail=full` is the file as kept. `?textures=webp|jpeg|png` on a `model.glb` route (`etch models get NAME --textures png -o FILE`) gives another format; with `jpeg`, see-through pictures and normal and roughness maps come as PNG. Models from before this keep their files, and are sent smaller all the same.
- **For a browser.** Scenes and models are prepared ahead, in the background, as files named by what made them (`solid/ahead.py`): a `light` and a `medium` level of each try-out scene and of every approved or candidate model (the full level is for the server's own renders). `GET /api/v1/scenes` and `GET /api/v1/models/{id}/viewed` say where the current files are (`/api/v1/looks/ahead/…`, gzipped once, kept by the browser for good; the lists themselves answer 304 when unchanged), and `GET /api/v1/looks` names one bundle of every look's files. A viewer shows the light scene first. What changes is made again, on its own queue (`prepare_jobs`) at low priority, one at a time, with the old files served until the new are there; what has none yet is made when asked (`scene.json` + `scene.bin`, `?detail=light|medium`). Replaced prepared files are removed six hours after their last use, as are prepared copies made on request (a pose, a repaint); files made by an older version of their maker go at once, and anything else unused for a month. The cache may take `etch set cache_gb N` gigabytes (default 5), a fifth of it kept free: when it needs the room, replaced copies go first and then the longest unused, to be made again when asked for. New and changed models are always prepared ahead.

Nothing is drawn inside a request: an undrawn picture answers 202. One worker draws stills and another renders, so a big render does not hold up the small ones; the renderer is dropped after 20 idle seconds so it holds no graphics memory. A graphics driver is needed (on Linux without a card, `mesa-vulkan-drivers` draws in software). Without one, the job fails and says so.

Procedural multi-part buildings, street furniture, signs, kerbstones, procedural PBR materials, and townscapes live in `src/etch/generators/` (built on `strata_python.model3d.{builder,kit,params,textures,town}` and `strata-taxonomy` world facts, with no `strata-agent` dependency). Every building and prop emits discrete `KHR_physics_rigid_bodies` parts and joints so doors, shutters, signs, clock hands, windmill sails, landing bells and breakable parts can move or be damaged individually:

```bash
uv run etch generate building bakery --seed 42 --complexity 4 --texture-size 256 --animate -o bakery.glb
uv run etch generate prop postbox --seed 7 --texture-size 256 -o postbox.glb
uv run etch generate material brick --size 256 --maps-dir ./maps -o brick.glb
uv run etch generate town --preset turn_the_day --layout-out town.json --doc-out town.doc.json -o town.glb
uv run etch generate town --from town.doc.json -o preview.glb
uv run etch generate pack --write-pack --out /path/to/buildings-out        # writes buildings.toml (never commits GLBs)
uv run etch generate street-pack --write-pack --out /path/to/street-out  # writes streetscape.toml (never commits GLBs)
uv run etch generate hedge-pack --out /path/to/hedge-out   # animated leaves, flower, berries, clump and robin; then `etch models import hedge --folder /path/to/hedge-out`
uv run etch generate canopy leaf.glb broad.glb -o foliage.png --normals relief.png   # a tileable foliage texture heaped from leaf models; served as /api/v1/canopy.png?leaf=…
```

`src/etch/seeds/materials.json` defines 42 materials (including 11 architectural and 8 streetscape materials such as `asphalt`, `gravel`, `flagstone`, `cast iron`, `bronze`, `enamel`, `bark` and `soil`), all 42 backed by verified Infinigen 2 or pure-Python `procedural:*` PBR texture recipes.

## Sounds

Sounds live in their own library (`sounds`, `sound_decisions`, `sound_requests`), separate from visual `assets` (pictures and 3D models). Each WAV sound belongs to a `strata-taxonomy` concept, a taxonomy-governed `action` (from `GET /api/v1/lists/sound-actions`, e.g. `moo`, `bounce`, `pop`, `merge`, `walk`, `death`), and optional `asset_id`, animation `clip`, timing offset `at`, and variant/style `tags`. Multiple approved takes can coexist; `prefer` chooses the default within the same `(concept, action, asset, clip)`.

```bash
uv run etch sound actions --family vocalisation
uv run etch sound add cow moo moo.wav --source "field recording" --licence CC0-1.0
uv run etch sound approve 1
uv run etch sound prefer 1
uv run etch sound request duck quack --note "friendly cartoon quack"
```

Over `/api/v1/`: `GET /api/v1/sound-actions`, `GET /api/v1/sounds?name=&action=&asset_id=&clip=&tag=`, `GET /api/v1/sounds/best.wav?...`, `GET /api/v1/sounds/{id}/meta`, `GET /api/v1/sounds/{id}.wav`, `GET /api/v1/concepts/{concept_id}/sounds`, `GET /api/v1/assets/{asset_id}/sounds`, and `POST /api/v1/sound-requests`. All operator routes are listed in `src/etch/sounds_api.py`.

## Flags

`uv run etch import flags` fetches each UN member's official flag from Wikimedia Commons (`--observers`, `--all` or `--country NAME` for others) and files it for a person to approve, in the look `official`, with its source page, author and licence. It goes slowly, as Commons rate-limits, so allow about ten minutes for all of them; run it again to retry failures.

Approved flags are asked for by name, another spelling or ISO code: `GET /api/v1/flags/Holland?format=png&width=400`, `GET /api/v1/flags/NLD/meta`, `uv run etch flag Holland -o nl.svg`, or `get_flag` on `/mcp`. The names are strata-taxonomy's (`GET /api/v1/places`), which takes them from [taxonomies](https://github.com/jburnhams/taxonomies) `data/places/`; fix a name there.

## Maps and globes

Etch draws maps in code from [Natural Earth](https://www.naturalearthdata.com/) (public domain, bundled in `src/etch/geodata/`, rebuilt by `tools/build_geodata.py`), so no model ever draws a coast or a border. Borders are Natural Earth's de facto ones.

- **Areas**: `world`, a continent, `uk`, or country names joined by commas; flat or `view=globe`; regions are countries, the UK's nations or (`by=continents`) continents.
- **Labels**, only when asked: `countries`, `seas`, `capitals`, `cities=N`, `names`; `highlight` colours countries; `markers` puts approved Etch pictures or words at a place. A label that does not fit is listed in `dropped`.
- **Crowding**: `label_order=size` (default) gives room to the biggest countries first and names one only if the name fits on it; `importance` uses the atlas ranking and lets names overhang. `label_size` (px), `label_spacing` (`tight`, `normal`, `roomy`) and `max_labels` set how much is written.
- **Clicks and highlights**: each region is a `<path>` in the SVG with the same id as its entry in `regions` (inline the SVG to reach them; an `<img>` cannot). `regions` carry 0..1 polygons (`points` plus `more` for islands) in paint order, so where two hold a point the last one wins. Labels ignore the pointer.
- **Seas and cities**: `click_seas` makes each sea a region (`sea_irish_sea`); `click_capitals` or `click_cities=N` draws unnamed dots as regions (`city_paris`).
- **Distance**: `POST /api/v1/maps/locate {map, x, y, target?, nearest?}` turns a click on a map (the same request it was drawn from, `x`/`y` as shares of its size) into latitude and longitude, the country, continent or sea there, the km to `target`, and the nearest cities or capitals.
- **Ask**: `POST /api/v1/maps` (JSON, `save` files a candidate to approve), `GET /api/v1/maps?area=...&format=svg|png`, `GET /api/v1/places?q=`, `POST /api/v1/maps/detect {text}`, or `uv run etch map "a map of Europe showing capitals" -o europe.svg`.
- **From a request**: `POST /api/v1/requests` for a name, note or spec that asks for a map (or has `canvas.geography`) draws and files it at once, under a name such as `map:uk (capitals)`. Detection is by rules (it must say map, globe or atlas).
- **Agents**: the MCP server at `/mcp` has `find_places` and `make_map`.

The bundled `map:uk`, `map:world`, `map:oceans` and `map:uk-seas` seeds are drawn this way (`tools/build_map_seeds.py`); run `etch import maps` again to take them up.

## Maps and drawn objects as ordinary assets

Ask for one by name, like any picture: `GET /api/v1/pictures/{name}` (SVG or `format=png`) and `/meta`. Nothing has to be filed or approved first; code draws it from the name, and an approved picture stored under that name wins.

- `map:europe`, `map:uk tap_seas=irish sea,north sea`, `map:world by=continents view=globe` (`look=educational` or `child-vivid`). `centre=lat,lon` turns a globe to a spot and `dot=true` marks it: `map:world by=continents view=globe centre=-25,134 dot=true`.
- `diagram:clock hours=3 minutes=15`, `diagram:ruler length=10`: the kinds and their parameters are listed by `GET /api/v1/drawings`.

`/meta` gives all an app needs to use it: `width`, `height`, `alt`, `attribution`, `svg_sha256` and, for a map, `regions` (tap areas in 0..1 of the picture, with `more` for further parts). A drawn one has `picture_id` 0.

## Drawn from code

Clocks (analogue and digital), fractions, number lines, ten frames, rekenreks, base-ten blocks, arrays, equal groups, number bonds, coins and notes, tally marks, thermometers, jugs, scales, length bars, fill levels, rulers (cm or inches) and flat and 3-D shapes are drawn by [strata-react](https://github.com/jburnhams/strata-react)'s own components, so they are exactly right. Plain flags are too, only when asked for as a `flag` drawing with a `code` (`POST /api/v1/drawings`), not by name. A request whose whole name is one of them ("a clock showing quarter past three", "3 by 4 array") is drawn and filed to approve. Also `uv run etch drawn "50p coin" -o coin.svg`, `uv run etch drawn --switch` (file the drawing beside every ruler, clock face and shape whose only approved pictures are imported emoji or icons, to approve, leaving out a brief with labels or elements and taking up again a drawing approved but never preferred; add `--approve` to approve each and prefer it over the emoji), and `GET`/`POST /api/v1/drawings`.

This needs `node` when serving (or `ETCH_NODE` set to it), and the renderer built: `cd web && npm ci && npm run build:render`.

Authoring agents use three tools on `/mcp`: `find_picture` (library matches, or that it can be drawn) and `get_picture` (size, alt text and attribution; `svg: true` for the source). `save_variant` keeps an edit (a new pose) as a candidate variant.

## Documentation

| Document | What it is |
|---|---|
| [docs/design.md](docs/design.md) | Etch's design proposal: flow, data model, API, integration points, open questions. |
| [docs/overview.md](docs/overview.md) | The design brief: goals, architecture, layout. |
| [docs/implementation-plan.md](docs/implementation-plan.md) | Milestones and what to build next, in order. |
| [docs/progress.md](docs/progress.md) | The log of what was tried, measured and decided. |
| [AGENTS.md](AGENTS.md) | Repository conventions and commands (for people and coding agents). |

## Tests

```bash
uv sync                                 # runtime + dev dependencies from uv.lock
uv run pytest tests/unit --cov                 # unit tests + coverage (CI gates on fail_under in pyproject.toml)
uv run pytest tests/integration -n auto        # CLI and HTTP API end-to-end
uv run pytest tests/unit --pg                  # the unit suite on a throwaway Postgres (needs Postgres installed)
uv run strata-db check                         # the migrations match the models
scripts/check                           # the whole gate (strata-check from strata-python): lockfile, ruff lint + format, pyright strict, ty, unit tests + coverage
cd web && npm run lint                  # Vite+: Oxfmt check, then Oxlint with type information (vp check)
cd web && npm run api-types:check       # api.generated.ts matches web/openapi.json
cd web && npm run test:coverage:gate    # web unit + jsdom integration tests against coverage-floor.json
cd web && npm run storybook             # every screen in every server state, on :6006
cd web && npm run test:visual           # build the app and Storybook, then screenshot both light and dark against tests/visual/baselines/
```

The web app needs Node 26 (`.nvmrc`). The visual suite needs the Chromium of the pinned Playwright: `cd web && npx playwright install chromium`. Write baselines on Linux in that Chromium (as CI does); look at the diffs in `web/tests/visual/output/` before accepting any.

See [tests/README.md](tests/README.md) and [web/tests/README.md](web/tests/README.md) for the test layout, hermetic fixtures, and file-ownership conventions.
