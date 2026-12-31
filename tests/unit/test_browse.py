"""The library as a tree: small categories fold into the one above."""

import pytest
from fastapi.testclient import TestClient
from sample import Sample
from sqlalchemy import select
from sqlalchemy.orm import Session
from strata_python.clients.taxonomy import CategoryNode, Material
from strata_python.clients.taxonomy_memory import MemoryTaxonomy

from etch import browse, db
from etch import library as lib
from etch.importer import import_flashtap
from etch.models import Concept, MaterialLook, Sound
from etch.solid.library import page as model_page

NODES = (
    CategoryNode("animals", "Animals"),
    CategoryNode("mammals", "Mammals", parent="animals"),
    CategoryNode("birds", "Birds", parent="animals"),
)


@pytest.fixture
def filed(library: Session, taxonomy: MemoryTaxonomy) -> Session:
    """The sample's cat and dog are mammals and its elephant an animal; the rest are not placed."""
    _file(library, taxonomy)
    return library


def _file(library: Session, taxonomy: MemoryTaxonomy) -> None:
    taxonomy.category_nodes = NODES
    nodes = {"cat": "mammals", "dog": "mammals", "elephant": "animals"}
    taxonomy.category_of = {c.said.id: nodes[c.name] for c in library.scalars(select(Concept)) if c.name in nodes}
    browse.forget()


def _at(db: Session, node: str, fold: int) -> list[str]:
    return [p.name for p in lib.search(db, concepts=browse.concepts_at(db, node, fold, None, None)).items]


def test_a_category_big_enough_is_a_branch_and_the_rest_shows_here(filed: Session):
    top = browse.view(filed, fold=3)
    assert [(b.key, b.count) for b in top.branches] == [("animals", 3)]
    assert (top.total, top.loose) == (5, 2)
    assert _at(filed, "", 3) == ["apple", "pine tree"]
    animals = browse.view(filed, "animals", fold=2)
    assert [(b.key, b.count) for b in animals.branches] == [("mammals", 2)]
    assert [c.label for c in animals.trail] == ["Animals"]
    assert _at(filed, "animals", 2) == ["elephant"]


def test_a_small_category_folds_into_the_one_above(filed: Session):
    assert browse.view(filed, "animals", fold=3).branches == []
    assert _at(filed, "animals", 3) == ["cat", "dog", "elephant"]
    assert _at(filed, "animals", 0) == ["cat", "dog", "elephant"]  # no folding asked: everything under it


def test_a_category_nobody_has_heard_of_is_refused(filed: Session):
    with pytest.raises(KeyError, match="no category"):
        browse.view(filed, "dragons")


def test_status_and_look_narrow_the_counts_and_several_branches_come_largest_first(filed: Session):
    deep = browse.view(filed, "animals", fold=1)
    assert [b.key for b in deep.branches] == ["mammals"]
    assert len(deep.branches[0].previews) == 2
    assert browse.view(filed, fold=1, status="candidate").total == 0
    assert browse.view(filed, fold=1, look="lucide").total < browse.view(filed, fold=1, look="noto").total
    with pytest.raises(ValueError, match="status"):
        browse.view(filed, status="bogus")


def test_a_node_the_tree_lost_shows_at_the_top(filed: Session, taxonomy: MemoryTaxonomy):
    taxonomy.category_of = dict.fromkeys(taxonomy.category_of, "gone")
    browse.forget()
    assert (browse.view(filed).total, browse.view(filed).loose) == (5, 5)


def test_the_routes_answer_over_a_library(client: TestClient, sample: Sample, taxonomy: MemoryTaxonomy):
    with db.session() as s:  # the server's database, which `db_session` is not
        import_flashtap(s, sample.catalogue, {"noto": sample.noto, "lucide": sample.lucide})
        _file(s, taxonomy)
    listed = client.get("/api/pictures?node=animals&fold=2").json()["items"]
    assert [p["name"] for p in listed] == ["elephant"]
    assert len(client.get("/api/pictures?node=animals&fold=0").json()["items"]) == 3
    assert client.get("/api/browse?node=animals&fold=2").json()["branches"][0]["key"] == "mammals"
    assert client.get("/api/browse?fold=0").status_code == 422
    assert client.get("/api/browse?status=bogus").status_code == 400


def test_the_routes_answer(client: TestClient):
    assert client.get("/api/browse").json()["total"] == 0
    assert client.get("/api/pictures?node=&fold=24").json()["items"] == []
    assert client.get("/api/browse?node=dragons").status_code == 404


def test_models_are_filed_in_the_same_tree(library_db: Session, taxonomy: MemoryTaxonomy):
    taxonomy.category_nodes = NODES
    held = list(library_db.scalars(select(Concept)))
    taxonomy.category_of = {c.said.id: "mammals" for c in held}
    browse.forget()
    seen = browse.view(library_db, fold=1, kind="models")  # the approved ones unless asked
    assert [(b.key, b.count) for b in seen.branches] == [("animals", seen.total)]
    at = browse.concepts_at(library_db, "mammals", 0, None, None, "models")
    assert len(model_page(library_db, concepts=at).items) == seen.total > 0
    assert model_page(library_db, concepts=set()).items == []
    assert browse.view(library_db, kind="models", status="rejected").total == 0


def test_the_models_routes_answer_and_leave_a_branch_out_of_its_parents_list(
    stocked: TestClient, taxonomy: MemoryTaxonomy
):
    with db.session() as s:
        said = {c.name: c.said.id for c in s.scalars(select(Concept))}
    taxonomy.category_nodes = NODES
    taxonomy.category_of = {said["carrot"]: "mammals"}
    browse.forget()

    def listed(query: str) -> list[int]:
        return [m["id"] for m in stocked.get(f"/api/models?{query}").json()["items"]]

    top = stocked.get("/api/browse?kind=models&fold=1").json()
    assert [(b["key"], b["count"], b["previews"]) for b in top["branches"]] == [("animals", 2, [2])]
    assert listed("node=&fold=1") == [3, 4]
    assert listed("node=animals&fold=0") == [1, 2]
    assert listed("node=animals&fold=1") == []


def test_materials_are_filed_by_family(client: TestClient, taxonomy: MemoryTaxonomy):
    taxonomy.made_of = (  # pyright: ignore[reportAttributeAccessIssue]  # conftest's double
        Material(3, "oak", "wood", 700.0, 0.5, 0.1, "estimate", "handbook"),
        Material(4, "slate", "stone", 2700.0, 0.6, 0.1, "estimate", "handbook"),
    )
    with db.session() as s:
        for concept_id in (3, 3, 4, 99):  # 99 is a material no longer
            s.add(MaterialLook(concept_id=concept_id, colour="#000000", metallic=0, roughness=1, status="approved"))
        s.commit()
    top = client.get("/api/browse?kind=materials&fold=2").json()
    assert [(b["key"], b["count"]) for b in top["branches"]] == [("wood", 2)]
    assert (top["total"], top["loose"]) == (3, 1)
    assert [m["name"] for m in client.get("/api/materials?node=&fold=2").json()["items"]] == ["slate"]
    assert len(client.get("/api/materials?node=wood&fold=0").json()["items"]) == 2


def test_sounds_are_filed_in_the_same_tree_as_pictures(client: TestClient, sample: Sample, taxonomy: MemoryTaxonomy):
    with db.session() as s:
        import_flashtap(s, sample.catalogue, {"noto": sample.noto, "lucide": sample.lucide})
        _file(s, taxonomy)
        cat = next(c for c in s.scalars(select(Concept)) if c.name == "cat")
        s.add(Sound(concept_id=cat.id, action="moo", sha256="0" * 64, source="test", licence="CC0", status="approved"))
        dog = next(c for c in s.scalars(select(Concept)) if c.name == "dog")  # no approved take
        s.add(
            Sound(concept_id=dog.id, action="bark", sha256="1" * 64, source="test", licence="CC0", status="candidate")
        )
        s.commit()
    top = client.get("/api/browse?kind=sounds&fold=1").json()
    assert [(b["key"], b["count"], b["previews"]) for b in top["branches"]] == [("animals", 1, [])]
    assert len(client.get("/api/sounds?node=animals&fold=0").json()["items"]) == 1
    assert client.get("/api/sounds?node=&fold=1").json()["items"] == []
    listed = client.get("/api/sounds?node=animals").json()["items"]
    assert [x["action"] for x in listed] == ["moo"]
    every = client.get("/api/sounds?status=&node=animals").json()["items"]
    assert sorted(x["action"] for x in every) == ["bark", "moo"]
