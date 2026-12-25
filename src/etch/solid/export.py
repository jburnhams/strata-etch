"""A model as another program's files (Quake 2's MD2, OBJ). The formats are `strata_python.model3d`'s, shared with any
app that keeps GLB masters; this says which of the library's models goes in and what the files are called."""

import os
import re
from dataclasses import replace

from sqlalchemy.orm import Session
from strata_python.model3d import detail, pcx
from strata_python.model3d.export import FORMATS, Export, Options, export

from etch import settings
from etch.solid import library, sounds


def slug(words: str) -> str:
    """A folder name for a model: "chocolate, dark" is "chocolate-dark"."""
    return re.sub(r"[^a-z0-9_]+", "-", words.lower()).strip("-")[:24].strip("-") or "model"


def palette(path: str = "") -> bytes | None:
    """The game's palette from `path`, else from the `quake2_palette` setting; None when neither says."""
    path = path or settings.SETTINGS.get("quake2_palette")
    if not path:
        return None
    try:
        with open(os.path.expanduser(path), "rb") as f:
            data = f.read()
    except OSError as e:
        raise ValueError(f"The palette file {path} cannot be read: {e.strerror}.") from e
    return pcx.palette_from(data)


def of_model(db: Session, model_id: int, format: str, options: Options, level: detail.Level = "full") -> Export:
    """Model `model_id` as `format`. An empty name is the model's own; the palette is the setting's unless given."""
    m = library.detail(db, model_id)  # a KeyError (404) for no such model
    if not options.name:
        options = replace(options, name=slug(f"{m.name} {m.variant}"))
    chosen = FORMATS.get(format)
    if options.palette is None and chosen is not None and "palette" in chosen.options:
        options = replace(options, palette=palette())
    if chosen is not None and "sounds" in chosen.options:
        options = replace(options, sounds=sounds.takes(db, model_id))
    with open(library.glb_path(m.sha256, level), "rb") as f:
        return export(f.read(), format, options)
