"""What a vision model names in each picture, without being told what the picture is for."""

import json
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session
from strata_python.testing import FakeModels

from etch import cli, concepts, db, seen
from etch.models import Concept, Picture
from etch.specs import Shows
from etch.words import VOCABULARY


@pytest.fixture
def looker(fake_models: FakeModels) -> FakeModels:
    fake_models.results["vision-language"] = {"text": "", "json": {"things": ["A dog", "Puppy", "dog", " "]}}
    return fake_models


def _approved(s: Session) -> list[Picture]:
    return list(s.scalars(select(Picture).where(Picture.status == "approved").order_by(Picture.id)))


def test_each_picture_is_looked_at_once_and_keeps_its_other_facts(library: Session, looker: FakeModels) -> None:
    pictures = _approved(library)
    pictures[0].shows = {"colour": "brown"}
    pictures[-1].shows = {"things": ["cat"]}  # a person said so
    library.commit()
    first = seen.build(library, limit=1, every=True)
    assert (first.looked, first.skipped, first.remaining) == (1, 0, len(pictures) - 2)
    seen.build(library, every=True)
    assert pictures[0].shows == {"things": ["dog", "puppy"], "colour": "brown"}
    assert pictures[-1].shows == {"things": ["cat"]}
    assert seen.build(library, every=True).looked == 0
    assert {j["model"] for j in looker.jobs} == {seen.MODEL}
    asked = looker.jobs[0]["params"]
    assert all(name not in asked["prompt"] for _, name, _ in seen.named(library) if name not in ("dog", "leg"))


def test_only_a_picture_that_is_not_for_a_noun_is_looked_at(
    library: Session, looker: FakeModels, taxonomy: Any
) -> None:
    pictures = _approved(library)
    ids = {p.id: library.get_one(Concept, p.concept_id) for p in pictures}
    verb, noun = list(dict.fromkeys(c.ref for c in ids.values()))[:2]
    taxonomy.change_concept(verb, meaning="oewn-01313411-v")
    taxonomy.change_concept(noun, meaning="oewn-02086723-n")
    VOCABULARY.stale()
    verbs = {i for i, c in ids.items() if c.ref == verb}
    neither = {i for i, c in ids.items() if c.ref not in (verb, noun)}
    r = seen.build(library)
    assert {p.id for p in pictures if "things" in (p.shows or {})} == verbs
    assert (r.looked, r.remaining, r.unknown) == (len(verbs), 0, len(neither))
    assert {i for i, _ in seen.unknown(library)} == neither
    assert len(looker.jobs) == len(verbs)


def test_a_persons_answer_given_while_the_model_looks_is_kept(
    library: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    first = max(p.id for p in _approved(library))

    def look(_svgs: list[str], _model: str, _folder: str) -> list[list[str]]:
        concepts.set_shows(library, first, Shows(things=["cat"]))
        return [["dog"]]

    monkeypatch.setattr(seen, "_look", look)
    seen.build(library, limit=1, every=True)
    assert library.get_one(Picture, first).shows == {"things": ["cat"]}


def test_an_answer_with_no_list_leaves_the_picture_to_be_looked_at_again(library: Session, looker: FakeModels) -> None:
    looker.results["vision-language"] = {"text": "a dog", "json": None}
    r = seen.build(library, limit=1, every=True)
    assert (r.looked, r.skipped) == (0, 1)
    assert r.remaining == len(_approved(library))


def test_names_are_tidied() -> None:
    long = "a very long description of everything in the picture"
    assert seen.tidy({"things": ["The Fox.", "fox", "an  egg", long]}) == ["fox", "egg"]
    assert seen.tidy({"things": []}) == []  # looked at, and nothing to name
    assert seen.tidy({"things": [" ", long]}) is None  # not "nothing to name": asked again
    assert seen.tidy({"things": "dog"}) is None
    assert seen.tidy(None) is None


@pytest.mark.usefixtures("client")
def test_the_seen_command(sample: Any, looker: FakeModels, capsys: pytest.CaptureFixture[str]) -> None:
    args = ["import", "flashtap", str(sample.catalogue), "--noto", str(sample.noto), "--lucide", str(sample.lucide)]
    assert cli.main(args) == 0
    capsys.readouterr()
    assert cli.main(["seen", "--every", "--limit", "1", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["looked"] == 1
    assert cli.main(["seen", "--unknown"]) == 0
    assert "\tdog" in capsys.readouterr().out
    assert cli.main(["seen", "--list"]) == 0
    assert "dog, puppy" in capsys.readouterr().out
    with db.session() as s:
        first = _approved(s)[0].id
    assert cli.main(["shows", str(first), "--thing", "cat", "--thing", "kitten"]) == 0
    assert "things cat / kitten" in capsys.readouterr().out
    looker.down = True
    with pytest.raises(SystemExit, match="not reachable"):
        cli.main(["seen", "--every"])
