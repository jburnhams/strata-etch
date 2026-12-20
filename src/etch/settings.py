"""User settings: one JSON file, `~/.etch/settings.json` (the folder moves with the ETCH_HOME environment variable).

ETCH_DEFAULT_LOOK overrides the file (handy for tests and one-off runs).

  default_look  the look a request is answered in when it names none and that look has the picture (default: 'noto').
  close_distance  how far (cosine distance, 0 to 2) a concept may be from a name and still count as a close match. A
                  placeholder, not a measured value: strata-models' `picture-match` eval is to choose it (design.md §4).

The file handling, precedence, validation and the `GET`/`PUT /api/settings` routes are
[strata_python.settings](https://github.com/jburnhams/strata-python); this module only declares the app's settings."""

from strata_python.settings import Setting, Settings, non_empty, number_between

SETTINGS = Settings(
    "etch",
    [
        Setting("default_look", default="noto", normalise=non_empty),
        Setting("close_distance", default="0.3", normalise=number_between(0, 2)),
    ],
)


def default_look() -> str:
    """The look a request is answered in when it names none."""
    return SETTINGS.get("default_look")
