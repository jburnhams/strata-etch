"""Materials with a surface, baked onto a model's own shape, so no tile repeats across it.

A look's `recipe` names either an Infinigen shader preset (`base_materials.*:*_preset` / `composites.*:*_preset`) or a
pure-Python procedural PBR generator (`procedural:<name>[?colour=...&scale=...&wear=...&seed=...]`) implemented in
`strata_python.model3d.textures`. Procedural recipes bake in-process with zero Blender dependency; Infinigen recipes
run in the owner's `ETCH_INFINIGEN_PYTHON`. The first request for a model in a look bakes colour, roughness, metal and
relief into images and keeps the GLB; the same request is then a file."""

import hashlib
import math
import os
import re
import subprocess
import tempfile
from collections.abc import Mapping
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl

from strata_python.colours import hex_value
from strata_python.files import write_bytes_atomic
from strata_python.model3d import slim
from strata_python.model3d.textures import PROCEDURAL_MATERIALS, PBRMaps, apply_pbr_textures, generate_pbr
from strata_python.oslib import file_lock

from etch import cache, scans, settings

WORKER = Path(__file__).with_name("bake_worker.py")
AHEAD = (128, 256, 512)
SIZES = (*AHEAD, 1024, 2048)
TIMEOUT = 1800  # a large bake of several parts on a CPU
VERSION = 7  # raise when the baker's output changes, so that what is kept is baked again
# The worker imports the module it names, so only a shader preset or built-in procedural generator may be named.
# A preset has its own colours and sizes, in metres. `colour` repaints it in one colour, keeping its light and dark;
# `scale` makes everything in it that many times larger.
RECIPE = re.compile(r"(base_materials|composites)\.[a-z0-9_]+:[a-z0-9_]+_preset(?:\?([A-Za-z0-9_=&.%#-]*))?")
PROCEDURAL_RECIPE = re.compile(r"procedural:([a-z0-9_]+)(?:\?([A-Za-z0-9_=&.,#%-]*))?")
SCANNED_RECIPE = re.compile(r"scanned:([a-z0-9_-]+)")  # a name in `seeds/scans.json`
_FLOAT_PARAMS = frozenset({"roughness", "metallic", "scale", "wear", "normal_strength"})
_HEX_PARAMS = frozenset({"colour", "secondary_colour"})


def is_procedural_recipe(recipe: str) -> bool:
    """Return True when `recipe` names a pure-Python `procedural:*` PBR generator."""
    return PROCEDURAL_RECIPE.fullmatch(recipe) is not None


def parse_procedural_recipe(recipe: str) -> tuple[str, dict[str, Any]]:
    """Validate and parse `procedural:<name>[?k=v&...]` into `(generator_name, kwargs)`."""
    match = PROCEDURAL_RECIPE.fullmatch(recipe)
    if match is None:
        raise ValueError(f"{recipe!r} is not a shader preset or procedural material recipe.")
    name, raw_query = match.group(1), match.group(2)
    if name not in PROCEDURAL_MATERIALS:
        known = ", ".join(sorted(PROCEDURAL_MATERIALS))
        raise ValueError(f"{recipe!r} is not a shader preset or known procedural generator. Known: {known}.")
    kwargs: dict[str, Any] = {}
    if raw_query:
        try:
            pairs = parse_qsl(raw_query, keep_blank_values=True, strict_parsing=True)
        except ValueError as bad:
            raise ValueError(f"{recipe!r} is not a shader preset: invalid query string ({bad}).") from bad
        for key, value in pairs:
            if not value:
                raise ValueError(f"{recipe!r} is not a shader preset: blank value for {key!r}.")
            if key in _HEX_PARAMS:
                try:
                    kwargs[key] = hex_value(value)
                except ValueError as bad:
                    raise ValueError(f"{recipe!r} is not a shader preset: invalid {key}={value!r}.") from bad
            elif key in _FLOAT_PARAMS:
                try:
                    val = float(value)
                except ValueError as bad:
                    raise ValueError(f"{recipe!r} is not a shader preset: invalid {key}={value!r}.") from bad
                if not math.isfinite(val):
                    raise ValueError(f"{recipe!r} is not a shader preset: non-finite {key}={value!r}.")
                kwargs[key] = val
            elif key == "seed":
                try:
                    kwargs[key] = int(value)
                except ValueError as bad:
                    raise ValueError(f"{recipe!r} is not a shader preset: invalid seed={value!r}.") from bad
            else:
                raise ValueError(f"{recipe!r} is not a shader preset: unknown parameter {key!r}.")
    return name, kwargs


def _check_preset_query(recipe: str, query: str) -> None:
    for key, value in parse_qsl(query, keep_blank_values=True):
        try:
            if key == "colour":
                hex_value(value)
            elif key != "scale" or not 0.1 <= float(value) <= 10:
                raise ValueError(key)
        except ValueError as bad:
            raise ValueError(
                f"{recipe!r} is not a shader preset: {key}={value!r}; a preset takes colour and scale (0.1 to 10)."
            ) from bad


def is_scanned_recipe(recipe: str) -> bool:
    """Return True when `recipe` names one of the scans in the manifest."""
    found = SCANNED_RECIPE.fullmatch(recipe)
    return found is not None and found.group(1) in scans.manifest()


def check_recipe(recipe: str) -> str:
    if is_scanned_recipe(recipe):
        return recipe
    if shader := RECIPE.fullmatch(recipe):
        if query := shader.group(2):
            _check_preset_query(recipe, query)
        return recipe
    if PROCEDURAL_RECIPE.fullmatch(recipe):
        parse_procedural_recipe(recipe)
        return recipe
    raise ValueError(
        f"{recipe!r} is not a shader preset, such as base_materials.leather:leather_animal_preset or procedural:brick."
    )


def bake(glb: bytes, recipes: Mapping[str, str], size: int) -> str:
    """The path of `glb` with each material named in `recipes` replaced by images of its recipe, `size` pixels square."""
    if size not in SIZES:
        raise ValueError(f"A texture is {', '.join(map(str, SIZES))} pixels; not {size}.")
    validated = {name: check_recipe(recipe) for name, recipe in sorted(recipes.items())}
    said = [f"{name}={recipe}" for name, recipe in validated.items()]
    digest = hashlib.sha256(glb + "\n".join(said).encode()).hexdigest()
    path = os.path.join(settings.cache_dir(), f"{digest}-baked{VERSION}-{size}.glb")
    if os.path.isfile(path):
        return cache.used(path)

    proc_items: list[tuple[str, str]] = []
    inf_said: list[str] = []
    scanned: list[tuple[str, str]] = []
    for name, recipe in validated.items():
        if is_scanned_recipe(recipe):
            scanned.append((name, recipe.removeprefix("scanned:")))
        elif is_procedural_recipe(recipe):
            proc_items.append((name, recipe))
        else:
            inf_said.append(f"{name}={recipe}")

    python = settings.infinigen_python() if inf_said else None
    if inf_said and not python:
        raise ValueError("Textured materials need Infinigen: set ETCH_INFINIGEN_PYTHON to a Python that has it.")

    os.makedirs(settings.cache_dir(), exist_ok=True)
    # One bake of a thing at a time: a second request waits and then finds the file.
    with open(f"{path}.lock", "a+b") as lock, file_lock(lock):
        if not os.path.isfile(path):
            current = glb
            if proc_items or scanned:
                maps: dict[str, PBRMaps] = {name: scans.maps(scan, size) for name, scan in scanned}
                for name, recipe in proc_items:
                    gen_name, kwargs = parse_procedural_recipe(recipe)
                    maps[name] = generate_pbr(gen_name, size, **kwargs)
                current = apply_pbr_textures(current, maps)
            if inf_said and python:
                _run(python, current, inf_said, size, path)
            else:
                write_bytes_atomic(path, slim.slim(current))
    return path


def _run(python: str, glb: bytes, said: list[str], size: int, path: str) -> None:
    with tempfile.TemporaryDirectory() as folder:
        source, out = os.path.join(folder, "in.glb"), os.path.join(folder, "out.glb")
        Path(source).write_bytes(glb)
        try:
            # -I, so nothing in the folder it runs from is imported.
            ran = subprocess.run(  # noqa: S603 - our own script, run by the Python the owner named
                [python, "-I", str(WORKER), source, out, str(size), *said],
                capture_output=True,
                text=True,
                timeout=TIMEOUT,
                check=False,
            )
        except subprocess.TimeoutExpired as late:
            raise ValueError("The texture was not baked in half an hour; ask for a smaller size.") from late
        if ran.returncode or not os.path.isfile(out):
            last = (ran.stderr.strip() or ran.stdout.strip() or "no message").splitlines()[-1]
            raise ValueError(f"The texture was not baked: {last}")
        write_bytes_atomic(path, slim.slim(Path(out).read_bytes()))
