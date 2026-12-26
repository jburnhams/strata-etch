# Procedural 3D Makers

Shared procedural 3D builders for `strata-etch` packs (`animals` and `theatre`). Placed outside `src/etch/` so
`bpy` / `scikit-image` stay optional and never enter CI test coverage.

## Modules

- `sculpt.py`: SDF marching-cubes sculptor, 29-bone armature builder, NLA track recorder, flat-material Principled BSDF
  helper (no textures, no vertex colours so `strata_python.colours.recolour_glb` works directly), and GLB exporter
  (`export_yup=True`, Blender `-Y` becomes glTF `+Z`).
- `moves.py`: Pure-Python library (`math` + `dataclasses` only, zero `bpy` import) defining 20 skeletal moves: the 10
  original Potion Shop moves (`idle`, `walk`, `talk`, `laugh`, `startled`, `drink`, `pleased`, `grumpy`, `shiver`,
  `float`) plus 10 theatre/action moves (`jump`, `dance`, `sleep`, `sit`, `eat`, `sad`, `bow`, `shrug`, `drop`, `wear`).
- `animals.py`: 10 Potion Shop animals (`goat`, `frog`, `toad`, `owl`, `penguin`, `hedgehog`, `bear`, `cow`, `fox`,
  `dragon`) with optional `headgear=False` (`standing` vs `shopper` variants) plus 4 new animals (`duck`, `cat`,
  `elephant`, `rabbit`).
- `theatre.py`: `theatre-stage.glb` (animated opening curtain clip `open`), `theatre-audience.glb` (7-viewer MST3K
  silhouette row with `idle`, `applause`, `boo` clips), `theatre-tomato.glb`, and `theatre-chair.glb`.
- `build.py`: Builds GLBs, validates every entry's `parts` via `recolour_glb`, and generates
  `src/etch/solid/packs/{animals,theatre}.toml` with `--write-packs`.

## Build and Import

```bash
uv run --python 3.13 --with bpy --with numpy --with scikit-image \
    python makers/build.py --out /tmp/etch-3d-build --write-packs

STRATA_DB_LIVE=1 STRATA_DB_DATABASE=omarchy uv run etch models import animals --folder /tmp/etch-3d-build
STRATA_DB_LIVE=1 STRATA_DB_DATABASE=omarchy uv run etch models import theatre --folder /tmp/etch-3d-build
```
