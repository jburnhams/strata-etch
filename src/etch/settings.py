"""User settings: one JSON file, `~/.etch/settings.json` (the folder moves with the ETCH_HOME environment variable).

ETCH_DEFAULT_LOOK overrides the file (handy for tests and one-off runs).

  default_look  the look a request is answered in when it names none and that look has the picture (default: 'noto').
  agent_url     the strata-agent service that draws (for example http://127.0.0.1:8373/strata-agent); empty means drawing is off.
                The bearer token is never a setting: it is read from the ETCH_AGENT_TOKEN environment variable.
  agent_runs_url  where strata-agent's run pages are, as people reach them (for example https://host/strata-agent/runs); a drawn
                picture links to <agent_runs_url>/<run id>. Empty means no link.
  author_model, judge_model  exact registry ids of the free models that draw and judge; there is no default, so nothing is
                drawn until a person chooses them (a drawing run may never cost anything).
  close_distance  how far (cosine distance, 0 to 2) a concept may be from a name and still count as a close match. The
                  default, 0.35, is the distance strata-models' `picture-match` eval fitted for names, checked on the live
                  library (docs/implementation-plan.md E2); it only marks a match `close`.

The file handling, precedence, validation and the `GET`/`PUT /api/settings` routes are
[strata_python.settings](https://github.com/jburnhams/strata-python); this module only declares the app's settings."""

from strata_python.settings import Setting, Settings, non_empty, number_between

SETTINGS = Settings(
    "etch",
    [
        Setting("default_look", default="noto", normalise=non_empty),
        Setting("agent_url", default="", normalise=lambda v: v.strip().rstrip("/")),
        Setting("agent_runs_url", default="", normalise=lambda v: v.strip().rstrip("/")),
        Setting("author_model", default="", normalise=lambda v: v.strip()),
        Setting("judge_model", default="", normalise=lambda v: v.strip()),
        Setting("close_distance", default="0.35", normalise=number_between(0, 2)),
    ],
)


def default_look() -> str:
    """The look a request is answered in when it names none."""
    return SETTINGS.get("default_look")
