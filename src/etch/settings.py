"""User settings: one JSON file, `~/.etch/settings.json` (the folder moves with the ETCH_HOME environment variable).

ETCH_DEFAULT_LOOK overrides the file (handy for tests and one-off runs).

  default_look  the look a request is answered in when it names none and that look has the picture (default: 'noto').

The file handling, precedence, validation and the `GET`/`PUT /api/settings` routes are
[strata_python.settings](https://github.com/jburnhams/strata-python); this module only declares the app's settings."""

from strata_python.settings import Setting, Settings, non_empty

SETTINGS = Settings("etch", [Setting("default_look", default="noto", normalise=non_empty)])


def default_look() -> str:
    """The look a request is answered in when it names none."""
    return SETTINGS.get("default_look")
