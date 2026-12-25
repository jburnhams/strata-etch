"""Matching by meaning: strata-taxonomy says what is near, Etch which of those it has and the picture for each."""

import json
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session
from strata_python.clients.taxonomy import Near, Unavailable
from strata_python.clients.taxonomy_memory import MemoryTaxonomy

from etch import cli, embeddings
from etch import library as library_lib
from etch.models import Concept


def _nearby(taxonomy: MemoryTaxonomy, refs: list[int]) -> None:
    taxonomy.nearby = [
        Near(ref, taxonomy.held[ref].name, round(0.1 * n, 4), n < 4) for n, ref in enumerate(refs, start=1)
    ]


def test_match_answers_with_what_etch_has_and_its_picture(library: Session, taxonomy: MemoryTaxonomy):
    rows = list(library.scalars(select(Concept).order_by(Concept.id)))
    cat = next(c for c in rows if c.name == "cat")
    _nearby(taxonomy, [cat.ref, *(c.ref for c in rows if c.ref != cat.ref)])
    found = embeddings.match(library, "moggy of mine")
    assert (found[0].concept_id, found[0].name, found[0].picture_id, found[0].close) == (cat.id, "cat", 1, True)
    assert found[0].distance < found[-1].distance
    assert len(embeddings.match(library, "cats", k=2)) == 2
    library_lib.set_status(library, 1, "candidate")
    assert embeddings.match(library, "cat")[0].picture_id is None  # a picture that is not approved answers nothing


def test_match_refuses_an_empty_or_overlong_name_and_says_when_meaning_is_away(
    library: Session, taxonomy: MemoryTaxonomy
):
    with pytest.raises(ValueError, match="Say what the picture should show"):
        embeddings.match(library, "  ")
    with pytest.raises(ValueError, match="at most 120"):
        embeddings.match(library, "x" * 121)
    taxonomy.meaning_down = True
    with pytest.raises(Unavailable):
        embeddings.match(library, "cat")


def test_the_route_and_the_command(
    client: TestClient, sample: Any, taxonomy: MemoryTaxonomy, capsys: pytest.CaptureFixture[str]
):
    args = ["import", "flashtap", str(sample.catalogue), "--noto", str(sample.noto), "--lucide", str(sample.lucide)]
    assert cli.main(args) == 0
    _nearby(taxonomy, [c.id for c in taxonomy.held.values() if c.name == "cat"])
    capsys.readouterr()
    assert cli.main(["match", "cats"]) == 0
    assert "cat" in capsys.readouterr().out
    assert cli.main(["match", "cats", "--json", "--limit", "1"]) == 0
    assert json.loads(capsys.readouterr().out)[0]["name"] == "cat"
    r = client.get("/api/concepts/match", params={"name": "cats", "limit": 2})
    assert r.status_code == 200
    assert r.json()[0]["name"] == "cat"
    taxonomy.meaning_down = True
    assert client.get("/api/concepts/match", params={"name": "cats"}).status_code == 503
    with pytest.raises(SystemExit, match="not available"):
        cli.main(["match", "cats"])
    with pytest.raises(SystemExit, match="Say what"):
        cli.main(["match", " "])
