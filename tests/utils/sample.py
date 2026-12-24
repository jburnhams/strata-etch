"""A small flashtap catalogue and the two iconify icon sets it points at, written into a test's own folder, so the
importer and everything after it run on real files (no mocks). Shapes follow the real ones: the catalogue's `pictures`
entries carry `id`, `name`, `title_plural`, `category` and `tags`; an iconify file has `icons` (each with a `body`) and the
set's `width` and `height`."""

import json
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

CATALOGUE = [
    {
        "id": "noto:cat",
        "name": "cat",
        "title_plural": "cats",
        "category": "animals-nature",
        "tags": ["pet", "whiskers"],
    },
    {"id": "noto:dog", "name": "dog", "title_plural": "dogs", "category": "animals-nature", "tags": ["pet", "bark"]},
    {
        "id": "noto:elephant",
        "name": "elephant",
        "title_plural": "elephants",
        "category": "animals-nature",
        "tags": ["trunk"],
    },
    {"id": "noto:apple", "name": "apple", "title_plural": "apples", "category": "food-drink", "tags": ["fruit"]},
    {
        "id": "lucide:tree-pine",
        "name": "pine tree",
        "title_plural": "pine trees",
        "category": "animals-nature",
        "tags": ["forest"],
    },
    {"id": "noto:no-such-icon", "name": "ghost", "title_plural": "ghosts", "category": "objects", "tags": []},
]

if TYPE_CHECKING:
    from sqlalchemy.orm import Session

    from etch.models import Concept


@dataclass(frozen=True)
class Sample:
    catalogue: Path
    noto: Path
    lucide: Path


def _icons(names: list[str], size: int, prefix: str) -> dict[str, object]:
    body = '<circle cx="8" cy="8" r="6" fill="#cc0000"/>'
    return {"prefix": prefix, "width": size, "height": size, "icons": {n: {"body": body} for n in names}}


def write_sample(folder: Path) -> Sample:
    catalogue = folder / "catalogue.json"
    catalogue.write_text(json.dumps({"version": 1, "pictures": CATALOGUE, "sources": {}}), encoding="utf-8")
    noto = folder / "noto.json"
    noto.write_text(json.dumps(_icons(["cat", "dog", "elephant", "apple"], 128, "noto")), encoding="utf-8")
    lucide = folder / "lucide.json"
    lucide.write_text(json.dumps(_icons(["tree-pine"], 24, "lucide")), encoding="utf-8")
    return Sample(catalogue, noto, lucide)


def thing(db: "Session", name: str) -> "Concept":
    """Etch's row for a name there is certainly one of."""
    from etch.assets import resolve_concept

    found = resolve_concept(db, name)
    assert found is not None, f"nothing is called {name!r}"
    return found


def say(db: "Session", of: str, **fields: str) -> None:
    """Have strata-taxonomy say something else about a thing."""
    from etch.words import VOCABULARY

    VOCABULARY.learn(VOCABULARY.client.change_concept(thing(db, of).said.id, **fields))
