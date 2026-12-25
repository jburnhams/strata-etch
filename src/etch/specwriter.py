"""The spec-writing prompt, one for illustrations and one for diagrams, and a writer that applies it.

The prompt is the rule for how much detail a spec has and how a judge can check it, so it is one text for everyone: the
app's `etch spec-write` sends it to the `free` group, and `etch spec-prompt KIND` prints it for a person or a subagent
that writes a spec by hand. `spec_prompts/common.md` holds the rules, `illustration.md` and `diagram.md` the detail each
kind needs. A spec written here is saved as the next version of its concept with `prompt_version` set to
`<kind>-v<VERSION>`, so a picture can be traced to the wording that produced its brief; change the wording, raise VERSION."""

import json
import re
from importlib import resources
from typing import Any, cast

from sqlalchemy.orm import Session
from strata_python.clients import models

from etch.assets import resolve_concept
from etch.briefs import MAX_ELEMENTS, MAX_LABELS, MAX_RELATIONS
from etch.embeddings import APP
from etch.models import Concept, PictureSpecRecord
from etch.specs import PictureSpec, hold_concept, infer_kind, save_spec

VERSION = 8
GROUP = "free"
KINDS = ("illustration", "diagram")


class SpecWriteError(ValueError):
    """The model's answer could not be used as a spec; the sentence says why."""


def prompt(kind: str) -> str:
    """The full spec-writing prompt for `kind` ("illustration" or "diagram")."""
    if kind not in KINDS:
        raise ValueError(f"Kind must be one of {', '.join(KINDS)}.")
    base = resources.files("etch").joinpath("spec_prompts")
    return base.joinpath("common.md").read_text() + "\n" + base.joinpath(f"{kind}.md").read_text()


def prompt_version(kind: str) -> str:
    return f"{kind}-v{VERSION}"


def _kind_of(name: str, kind: str | None) -> str:
    """The prompt kind for a concept: asked for, else from its name's prefix; a `map:` is written like a diagram."""
    if kind:
        if kind not in KINDS:
            raise ValueError(f"Kind must be one of {', '.join(KINDS)}.")
        return kind
    return "illustration" if infer_kind(name) == "illustration" else "diagram"


def parse(text: str, kind: str) -> PictureSpec:
    """The spec in a model's answer, with the bounds strata-agent accepts. SpecWriteError when it is unusable."""
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        raise SpecWriteError("The answer held no JSON object.")
    try:
        data = cast("dict[str, Any]", json.loads(m.group(0)))
        spec = PictureSpec.model_validate({**data, "kind": kind})
    except (ValueError, TypeError) as e:
        raise SpecWriteError(f"The answer was not a valid spec: {e}") from e
    if not spec.elements:
        raise SpecWriteError("The spec has no elements.")
    if len(spec.elements) > MAX_ELEMENTS or len(spec.labels) > MAX_LABELS or len(spec.relations) > MAX_RELATIONS:
        raise SpecWriteError("The spec is bigger than a drawing accepts.")
    return spec


def write(db: Session, name: str, *, kind: str | None = None, note: str = "") -> PictureSpecRecord:
    """Ask the free group for a spec of `name` by the prompt for its kind and save it as the concept's next version.
    `note` is anything the writer should know (what it is for, what must be told apart). SpecWriteError when the
    answer is unusable; strata_python.clients.models.Unavailable when the service is down."""
    concept: Concept | None = resolve_concept(db, name)
    label = concept.name if concept else " ".join(name.split()).lower()
    use = _kind_of(label, kind)
    # The concept's stored description is left out on purpose: it is one generated sentence that often adds a setting
    # (the bicycle's leans against a wall), and a spec writer draws whatever it is told.
    detail = f"Concept: {label}\n"
    if note:
        detail += f"Notes: {note}\n"
    answer = models.ChatAnswer.from_json(
        models.chat(
            [{"role": "user", "content": f"{prompt(use)}\n\n{detail}"}],
            APP,
            model=GROUP,
            max_tokens=4000,
            priority="low",
        )
    )
    spec = parse(answer.text, use)
    if concept is None:  # made here so a `map:` name keeps its own kind, not the prompt's
        hold_concept(db, label, kind=infer_kind(label))
        db.flush()
    return save_spec(db, label, spec, author_model=GROUP, prompt_version=prompt_version(use))
