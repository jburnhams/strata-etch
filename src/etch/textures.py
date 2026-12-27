"""Materials with a surface, baked onto a model's own shape, so no tile repeats across it.

A look's `recipe` names an Infinigen shader preset. The first request for a model in it bakes colour, roughness and
relief into images and keeps the GLB; the same request is then a file. Small sizes take seconds on a CPU and can be made
ahead (`etch materials bake`); large ones take minutes and are made when asked for."""

import hashlib
import os
import re
import subprocess
import tempfile
from collections.abc import Mapping
from pathlib import Path

from strata_python.files import write_bytes_atomic
from strata_python.model3d import slim
from strata_python.oslib import file_lock

from etch import settings

WORKER = Path(__file__).with_name("bake_worker.py")
AHEAD = (128, 256, 512)
SIZES = (*AHEAD, 1024, 2048)
TIMEOUT = 1800  # a large bake of several parts on a CPU
VERSION = 1  # raise when the worker's output changes, so that what is kept is baked again
# The worker imports the module it names, so only a shader preset may be named.
RECIPE = re.compile(r"(base_materials|composites)\.[a-z0-9_]+:[a-z0-9_]+_preset")


def check_recipe(recipe: str) -> str:
    if not RECIPE.fullmatch(recipe):
        raise ValueError(f"{recipe!r} is not a shader preset, such as base_materials.leather:leather_animal_preset.")
    return recipe


def bake(glb: bytes, recipes: Mapping[str, str], size: int) -> str:
    """The path of `glb` with each material named in `recipes` replaced by images of its recipe, `size` pixels square."""
    if size not in SIZES:
        raise ValueError(f"A texture is {', '.join(map(str, SIZES))} pixels; not {size}.")
    said = [f"{name}={check_recipe(recipe)}" for name, recipe in sorted(recipes.items())]
    digest = hashlib.sha256(glb + "\n".join(said).encode()).hexdigest()
    path = os.path.join(settings.stills(), f"{digest}-baked{VERSION}-{size}.glb")
    if os.path.isfile(path):
        return path
    python = settings.infinigen_python()
    if not python:
        raise ValueError("Textured materials need Infinigen: set ETCH_INFINIGEN_PYTHON to a Python that has it.")
    os.makedirs(settings.stills(), exist_ok=True)
    # One bake of a thing at a time: a second request waits and then finds the file.
    with open(f"{path}.lock", "a+b") as lock, file_lock(lock):
        if not os.path.isfile(path):
            _run(python, glb, said, size, path)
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
