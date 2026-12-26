"""User settings: one JSON file, `~/.etch/settings.json` (the folder moves with the ETCH_HOME environment variable).

ETCH_DEFAULT_LOOK overrides the file (handy for tests and one-off runs).

  default_look  the look a request is answered in when it names none and that look has the picture (default: 'noto').
  agent_url     the strata-agent service that draws (for example http://127.0.0.1:8373/strata-agent); empty means drawing is off.
                The bearer token is never a setting: it is read from the ETCH_AGENT_TOKEN environment variable.
  agent_runs_url  where strata-agent's run pages are, as people reach them (for example https://host/strata-agent/runs); a drawn
                picture links to <agent_runs_url>/<run id>. Empty means no link.
  quake2_palette  where the owner's copy of Quake 2's palette is, for exports.
  author_model, judge_model  exact registry ids of the free models that draw and judge; there is no default, so nothing is
                drawn until a person chooses them (a drawing run may never cost anything).

The file handling, precedence, validation and the `GET`/`PUT /api/settings` routes are
[strata_python.settings](https://github.com/jburnhams/strata-python); this module only declares the app's settings."""

import os

from strata_python.files import BlobStore
from strata_python.settings import Setting, Settings, absolute_path, non_empty

SETTINGS = Settings(
    "etch",
    [
        Setting("default_look", default="noto", normalise=non_empty),
        Setting("agent_url", default="", normalise=lambda v: v.strip().rstrip("/")),
        Setting("agent_runs_url", default="", normalise=lambda v: v.strip().rstrip("/")),
        Setting("author_model", default="", normalise=lambda v: v.strip()),
        Setting("judge_model", default="", normalise=lambda v: v.strip()),
        # pics/colormap.pcx, or the .pak holding it; empty: an exported skin carries a palette of its own.
        Setting("quake2_palette", default="", normalise=lambda v: absolute_path(v) if v.strip() else ""),
    ],
)


def default_look() -> str:
    """The look a request is answered in when it names none."""
    return SETTINGS.get("default_look")


def model_files() -> BlobStore:
    """The models' GLB files and their sounds, named by their SHA-256. On disk rather than in the database (they are
    megabytes, and a browser streams them) and never in git. `ETCH_MODELS_DIR` moves the folder: not a setting, so
    that no request can point the server at another one. Read each time, so a test's ETCH_HOME is followed."""
    return BlobStore(os.environ.get("ETCH_MODELS_DIR") or os.path.join(SETTINGS.home(), "models"))


def sound_files() -> BlobStore:
    """WAV sound blobs named by their SHA-256. Defaults to `model_files()` so existing sounds need no file move."""
    override = os.environ.get("ETCH_SOUNDS_DIR")
    return BlobStore(override) if override else model_files()


def stills() -> str:
    """The folder of drawn stills and lighter copies of models: a cache, remade whenever a file is missing."""
    return os.path.join(SETTINGS.home(), "stills")


def infinigen_python() -> str:
    """A Python 3.11 that has `infinigen`, for textured materials; empty when there is none. An environment variable for
    the same reason as `blender_python`."""
    return os.environ.get("ETCH_INFINIGEN_PYTHON", "")


def blender_python() -> str:
    """A Python that has bpy, for realistic stills; empty when there is none. An environment variable and not a setting:
    it names a program the server runs, which no request may change."""
    return os.environ.get("ETCH_BLENDER_PYTHON", "")
