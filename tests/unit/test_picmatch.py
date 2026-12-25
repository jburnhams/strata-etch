import json
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sample import Sample, say
from sqlalchemy import delete, select
from sqlalchemy.orm import Session
from strata_python.testing import FakeModels

from etch import cli, db, picmatch
from etch.models import Concept, ConceptClipText, Picture, PictureEmbedding

DIM = 8


def _axis(i: int, tilt: float = 0.0) -> list[float]:
    v = [0.0] * DIM
    v[i % DIM] = 1.0
    v[(i + 1) % DIM] = tilt
    return v


@pytest.fixture
def clip(library: Session, fake_models: FakeModels) -> FakeModels:
    """strata-models' `image-embed` answered with a vector that points along the picture's concept (by the id in its file
    name), and along the concept for a description, so same-concept pictures match and others do not."""
    described = {c.description or f"about {c.name}": c.id for c in library.scalars(select(Concept))}
    for c in library.scalars(select(Concept)):
        say(library, c.name, description=f"about {c.name}")
    library.commit()

    fake_models.results["image-embed"] = _same_concept(library, described)
    return fake_models


def _same_concept(library: Session, described: dict[str, int] | None = None) -> Any:
    concept_of = {p.id: p.concept_id for p in library.scalars(select(Picture))}
    texts = described or {c.description: c.id for c in library.scalars(select(Concept))}

    def answer(params: dict[str, Any]) -> dict[str, Any]:
        out: dict[str, Any] = {"dim": DIM, "images": [], "texts": []}
        for path in params.get("paths", []):
            assert Path(path).read_bytes().startswith(b"\x89PNG")
            out["images"].append(_axis(concept_of[int(Path(path).stem)]))
        for text in params.get("texts", []):
            out["texts"].append(_axis(texts[text]))
        return out

    return answer


def _approve_all(db: Session) -> None:
    for p in db.scalars(select(Picture)):
        p.status = "approved"
    db.commit()


def test_build_embeds_each_picture_and_description_once(library: Session, clip: FakeModels):
    n = len(list(library.scalars(select(Picture))))
    first = picmatch.build(library)
    assert first.pictures == n
    assert first.concepts == len(list(library.scalars(select(Concept))))
    assert picmatch.built(library)
    assert picmatch.build(library) == picmatch.BuildResult(pictures=0, concepts=0)
    pic = library.scalars(select(PictureEmbedding)).first()
    assert pic is not None
    pic.svg_sha256 = "old"
    library.commit()
    assert picmatch.build(library).pictures == 1


def test_a_picture_that_matches_its_own_concept_is_said_to(library: Session, clip: FakeModels):
    _approve_all(library)
    picmatch.build(library)
    pictures = list(library.scalars(select(Picture).order_by(Picture.id)))
    target = pictures[0]
    twin = Picture(
        concept_id=target.concept_id,
        look_id=target.look_id,
        svg=target.svg,
        svg_sha256=target.svg_sha256,
        origin="generated",
        status="candidate",
        source_ref="t:twin",
    )
    library.add(twin)
    library.commit()
    clip.results["image-embed"] = _same_concept(library)
    picmatch.build(library)
    row = picmatch.check(library, twin.id)
    assert row.verdict == "matches"
    assert row.best_concept_id == target.concept_id
    assert row.own_rank == 1
    assert row.nearest_picture_id == target.id


def test_a_picture_that_looks_like_another_concept_is_flagged(library: Session, clip: FakeModels):
    pictures = list(library.scalars(select(Picture).order_by(Picture.id)))
    _approve_all(library)
    picmatch.build(library)
    a = pictures[0]
    other = next(p for p in pictures if p.concept_id != a.concept_id)
    # make `a` point where `other`'s concept does: its vector is replaced by a copy of the other's
    ea = library.scalars(select(PictureEmbedding).where(PictureEmbedding.picture_id == a.id)).one()
    eo = library.scalars(select(PictureEmbedding).where(PictureEmbedding.picture_id == other.id)).one()
    ea.vector = list(eo.vector)
    ta = library.scalars(select(ConceptClipText).where(ConceptClipText.concept_id == a.concept_id)).one()
    to = library.scalars(select(ConceptClipText).where(ConceptClipText.concept_id == other.concept_id)).one()
    ta.vector = list(to.vector)  # a description that reads like the other concept's, so the text half agrees
    library.commit()
    row = picmatch.check(library, a.id)
    assert row.verdict == "looks-like-other"
    assert row.best_concept_id == other.concept_id
    shown = picmatch.out(library, a.id)
    assert shown.best_concept is not None
    assert shown.own_rank is None or shown.own_rank > 1


def test_a_missing_picture_or_vector_is_a_plain_error(library: Session, clip: FakeModels):
    with pytest.raises(KeyError, match="no picture 999"):
        picmatch.check(library, 999)
    first = library.scalars(select(Picture)).first()
    assert first is not None
    with pytest.raises(ValueError, match="not been embedded"):
        picmatch.check(library, first.id)
    with pytest.raises(KeyError, match="not been checked"):
        picmatch.out(library, first.id)


def test_the_check_command_and_route(
    client: TestClient, sample: Sample, clip: FakeModels, capsys: pytest.CaptureFixture[str]
):
    args = ["import", "flashtap", str(sample.catalogue), "--noto", str(sample.noto), "--lucide", str(sample.lucide)]
    assert cli.main(args) == 0
    capsys.readouterr()
    assert cli.main(["check", "--json"]) == 0  # no candidates after an import approves them: nothing to check
    assert json.loads(capsys.readouterr().out) == []
    assert cli.main(["check", "1", "--json"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out[0]["picture_id"] == 1
    assert client.get("/api/pictures/1/check").json()["picture_id"] == 1
    assert client.get("/api/pictures/2/check").json() is None
    assert client.get("/api/pictures/999999/check").status_code == 404
    with pytest.raises(SystemExit, match="no picture 999"):
        cli.main(["check", "999"])
    with db.session() as s:
        s.execute(delete(PictureEmbedding))
        s.commit()
    clip.down = True
    with pytest.raises(SystemExit, match="not reachable"):
        cli.main(["check", "1"])


def test_pictures_are_embedded_a_few_at_a_time(library: Session, clip: FakeModels, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(picmatch, "PICTURE_BATCH", 2)
    n = len(list(library.scalars(select(Picture))))
    assert n > 2
    picmatch.build(library)
    sizes = [len(j["params"]["paths"]) for j in clip.jobs if j["params"].get("paths")]
    assert max(sizes) == 2
    assert sum(sizes) == n
