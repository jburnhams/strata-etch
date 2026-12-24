import json
import string
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session
from strata_python.clients import models
from strata_python.testing import FakeModels

from etch import cli, embeddings, specs
from etch import library as library_lib
from etch.models import Concept, ConceptEmbedding


def _vector(text: str) -> list[float]:
    """A letter-count vector: words that share letters are near, which is all these tests need of an embedder."""
    t = text.lower()
    return [float(t.count(ch)) for ch in string.ascii_lowercase]


@pytest.fixture
def embedder(fake_models: FakeModels) -> FakeModels:
    """strata-models' text-embed answered over real HTTP by strata-python's stand-in, with letter-count vectors, so the
    app's own `clients.models.embed_text` call runs unchanged."""

    def answer(params: dict[str, Any]) -> dict[str, Any]:
        return {"vectors": [_vector(t) for t in params["texts"]], "dim": 26}

    fake_models.results["text-embed"] = answer
    return fake_models


def test_build_embeds_each_concept_once_and_again_only_when_its_text_changes(library: Session, embedder: FakeModels):
    n = len(list(library.scalars(select(Concept))))
    first = embeddings.build(library)
    assert (first.embedded, first.up_to_date, first.model) == (n, 0, "fake-text-embed")
    again = embeddings.build(library)
    assert (again.embedded, again.up_to_date) == (0, n)

    cat = library.get(Concept, 1)
    assert cat is not None
    specs.add_words(cat, [("zzwhisker", "keyword")])
    library.commit()
    assert embeddings.build(library).embedded == 1
    stored = library.scalars(select(ConceptEmbedding).where(ConceptEmbedding.concept_id == 1)).one()
    assert "zzwhisker" in stored.text
    assert stored.vector == _vector(stored.text)
    assert embeddings.build(library, everything=True).embedded == n


def test_a_new_model_replaces_every_vector_so_spaces_are_never_mixed(library: Session, embedder: FakeModels):
    embeddings.build(library)
    embedder.models["text-embed"] = "newer"  # the service's default moves
    cat = library.get(Concept, 1)
    assert cat is not None
    specs.add_words(cat, [("zzpurr", "keyword")])
    library.commit()
    result = embeddings.build(library)  # one concept changed, but the new default must take every vector with it
    assert result.embedded == len(list(library.scalars(select(Concept))))
    assert set(library.scalars(select(ConceptEmbedding.model))) == {"newer"}


def test_match_finds_the_nearest_concepts_by_the_rows_model(library: Session, embedder: FakeModels):
    with pytest.raises(ValueError, match="run `etch embed` first"):
        embeddings.match(library, "cat")
    embeddings.build(library)
    found = embeddings.match(library, "cats")
    assert found[0].name == "cat"
    assert found[0].close
    assert found[0].picture_id == 1
    assert found[0].distance < found[-1].distance
    assert len(embeddings.match(library, "cats", k=2)) == 2
    assert not embeddings.match(library, "zzzz qqqq")[0].close  # nothing near is not called close
    library_lib.set_status(library, 1, "candidate")
    assert embeddings.match(library, "cat")[0].picture_id is None  # a picture that is not approved answers nothing


def test_match_refuses_an_empty_or_overlong_name(library: Session, embedder: FakeModels):
    embeddings.build(library)
    with pytest.raises(ValueError, match="Say what the picture should show"):
        embeddings.match(library, "  ")
    with pytest.raises(ValueError, match="at most 120"):
        embeddings.match(library, "x" * 121)


def test_the_service_being_down_is_unavailable_not_a_wrong_answer(library: Session, embedder: FakeModels):
    embedder.down = True
    with pytest.raises(models.Unavailable):
        embeddings.build(library)


def test_the_route_and_the_commands(
    client: TestClient, sample: Any, embedder: FakeModels, capsys: pytest.CaptureFixture[str]
):
    args = ["import", "flashtap", str(sample.catalogue), "--noto", str(sample.noto), "--lucide", str(sample.lucide)]
    assert cli.main(args) == 0
    assert client.get("/api/concepts/match", params={"name": "cat"}).status_code == 400
    capsys.readouterr()
    assert cli.main(["embed"]) == 0
    assert "embedded" in capsys.readouterr().out
    assert cli.main(["embed", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["embedded"] == 0
    assert cli.main(["match", "cats"]) == 0
    assert "cat" in capsys.readouterr().out
    assert cli.main(["match", "cats", "--json", "--limit", "1"]) == 0
    assert json.loads(capsys.readouterr().out)[0]["name"] == "cat"
    r = client.get("/api/concepts/match", params={"name": "cats", "limit": 2})
    assert r.status_code == 200
    assert r.json()[0]["name"] == "cat"
    embedder.down = True
    with pytest.raises(SystemExit, match="not reachable"):
        cli.main(["match", "cats"])
    with pytest.raises(SystemExit, match="not reachable"):
        cli.main(["embed", "--all"])
    with pytest.raises(SystemExit, match="Say what"):
        cli.main(["match", " "])
