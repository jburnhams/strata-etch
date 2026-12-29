# Procedural 3D Makers

Shared procedural 3D builders for `strata-etch` packs (`animals` and `theatre`). Placed outside `src/etch/` so
`bpy` / `scikit-image` stay optional and never enter CI test coverage.

## Modules

- `rig.py`: Pure-Python stdlib skeleton builder (`frame(...)`, zero `bpy`/`numpy`) defining the shared 30-bone standing
  animal armature: the 27 base bones plus 3 carry attachment sockets (`carry.L` on `hand.L`, `carry.R` on `hand.R`, and
  `carry.two` on `chest` cleared by `carry_depth` in front of each species' belly).
- `sculpt.py`: SDF marching-cubes sculptor, armature builder, NLA track recorder, flat-material Principled BSDF
  helper (no textures, no vertex colours so `strata_python.colours.recolour_glb` works directly), and GLB exporter
  (`export_yup=True`, Blender `-Y` becomes glTF `+Z`).
- `moves.py`: Pure-Python library (`math` + `dataclasses` only, zero `bpy` import) defining 26 skeletal moves: the 10
  original Potion Shop moves (`idle`, `walk`, `talk`, `laugh`, `startled`, `drink`, `pleased`, `grumpy`, `shiver`,
  `float`), 10 theatre/action moves (`jump`, `dance`, `sleep`, `sit`, `eat`, `sad`, `bow`, `shrug`, `drop`, `wear`),
  and 6 carry/shop moves (`carry_walk`, `carry_idle`, `hold_walk`, `impatient`, `peer`, `serve`).
- `animals.py`: 10 Potion Shop animals (`goat`, `frog`, `toad`, `owl`, `penguin`, `hedgehog`, `bear`, `cow`, `fox`,
  `dragon`) with optional `headgear=False` (`standing` vs `shopper` variants) plus 4 new animals (`duck`, `cat`,
  `elephant`, `rabbit`) and `squirrel` (Hazel, the Treasure Maze's explorer).
- `treats.py`: the Treasure Maze's six treats (golden acorn, hazelnut stump, pine cone, walnut cake, berry jam,
  toadstool basket), still models in `src/etch/solid/packs/treats.toml`, each waiting for a person.
- `theatre.py`: `theatre-stage.glb` (animated opening curtain clip `open`), `theatre-audience.glb` (7-viewer MST3K
  silhouette row with `idle`, `applause`, `boo` clips), `theatre-tomato.glb`, and `theatre-chair.glb`.
- `freight*.py`: Freight Shift's depot: `freight_cargo.py` (cargo on exact footprints), `freight_depot.py` (the van, in
  one-square pieces; its docstring says how they assemble) and `freight_marlow.py` (Marlow and the folding rule).
  `freight_lorry.py` is a flatbed lorry as a kit of 32 pieces: three cabs, chassis 1 to 4 units long and 1 or 2 wide, beds
  from 1x1 to 4x3 squares with four kinds of side and three decks. Its docstring has the positions, the sizes that go
  together and the parts to recolour or make of another material; `lorry_layout(...)` lists the pieces of one lorry, and
  `finish(stem, wanted)` says what to ask Etch for each. `freight.py` gathers them all into
  `src/etch/solid/packs/freight.toml`; only Marlow needs Blender.
- `build.py`: Builds GLBs, validates every entry's `parts` via `recolour_glb`, and generates
  `src/etch/solid/packs/{animals,theatre}.toml` with `--write-packs`.

## Build and Import

```bash
uv run --python 3.13 --with bpy --with numpy --with scikit-image \
    python makers/build.py --out /tmp/etch-3d-build --write-packs

STRATA_DB_LIVE=1 STRATA_DB_DATABASE=omarchy uv run etch models import animals --folder /tmp/etch-3d-build
STRATA_DB_LIVE=1 STRATA_DB_DATABASE=omarchy uv run etch models import theatre --folder /tmp/etch-3d-build
STRATA_DB_LIVE=1 STRATA_DB_DATABASE=omarchy uv run etch models import treats --folder /tmp/etch-3d-build
STRATA_DB_LIVE=1 STRATA_DB_DATABASE=omarchy uv run etch models import freight --folder /tmp/etch-3d-build
```
