"""The library as a tree: small categories fold into the one above."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session
from strata_python.clients.taxonomy import CategoryNode
from strata_python.clients.taxonomy_memory import MemoryTaxonomy

from etch import browse
from etch import library as lib
from etch.models import Concept

NODES = (
    CategoryNode("animals", "Animals"),
    CategoryNode("mammals", "Mammals", parent="animals"),
    CategoryNode("birds", "Birds", parent="animals"),
)


@pytest.fixture
def filed(library: Session, taxonomy: MemoryTaxonomy) -> Session:
    """The sample's cat and dog are mammals and its elephant an animal; the rest are not placed."""
    taxonomy.category_nodes = NODES
    nodes = {"cat": "mammals", "dog": "mammals", "elephant": "animals"}
    taxonomy.category_of = {c.said.id: nodes[c.name] for c in library.scalars(select(Concept)) if c.name in nodes}
    browse.forget()
    return library


def _at(db: Session, node: str, fold: int) -> list[str]:
    return [p.name for p in lib.search(db, concepts=browse.concepts_at(db, node, fold, None, None)).items]


def test_a_category_big_enough_is_a_branch_and_the_rest_shows_here(filed: Session):
    top = browse.view(filed, fold=3)
    assert [(b.key, b.pictures) for b in top.branches] == [("animals", 3)]
    assert (top.total, top.loose) == (5, 2)
    assert _at(filed, "", 3) == ["apple", "pine tree"]
    animals = browse.view(filed, "animals", fold=2)
    assert [(b.key, b.pictures) for b in animals.branches] == [("mammals", 2)]
    assert [c.label for c in animals.trail] == ["Animals"]
    assert _at(filed, "animals", 2) == ["elephant"]


def test_a_small_category_folds_into_the_one_above(filed: Session):
    assert browse.view(filed, "animals", fold=3).branches == []
    assert _at(filed, "animals", 3) == ["cat", "dog", "elephant"]
    assert _at(filed, "animals", 0) == ["cat", "dog", "elephant"]  # no folding asked: everything under it


def test_a_category_nobody_has_heard_of_is_refused(filed: Session):
    with pytest.raises(KeyError, match="no category"):
        browse.view(filed, "dragons")


def test_the_routes_answer(client: TestClient):
    assert client.get("/api/browse").json()["total"] == 0
    assert client.get("/api/pictures?node=&fold=24").json()["items"] == []
    assert client.get("/api/browse?node=dragons").status_code == 404
