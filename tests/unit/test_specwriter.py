import json
from typing import Any

import pytest
from sqlalchemy.orm import Session
from strata_python.testing import FakeModels

from etch import cli, specwriter
from etch.models import Concept
from etch.specs import PictureSpec

GOOD = {
    "kind": "illustration",
    "alt": "A red umbrella.",
    "elements": [{"id": "canopy", "what": "a red dome"}],
    "relations": ["the canopy is open"],
    "labels": [],
    "forbidden": [],
    "canvas": {"width": 512, "height": 512},
}


def _chat(answer: str) -> Any:
    def reply(params: dict[str, Any]) -> dict[str, Any]:
        reply.sent = params["messages"][-1]["content"]  # type: ignore[attr-defined]
        return {"text": answer, "model": "free-model"}

    return reply


def test_each_kind_has_a_prompt_with_the_shared_rules():
    for kind in specwriter.KINDS:
        text = specwriter.prompt(kind)
        assert "Be concrete and visible" in text
        assert "grow out of one another" in text  # the realism rule
        assert "cropped" in text
        assert "Replacing a picture" in text
        assert "Recognition first" in text
        assert "Repeated parts are one element" in text
        assert f"Kind: {kind}." in text
    with pytest.raises(ValueError, match="Kind must be"):
        specwriter.prompt("map")


def test_a_written_spec_is_saved_as_the_next_version_with_its_prompt_version(library: Session, fake_models: FakeModels):
    reply = _chat("Here you go:\n" + json.dumps(GOOD))
    fake_models.results["chat"] = reply
    rec = specwriter.write(library, "umbrella", note="for a weather game")
    assert (rec.version, rec.prompt_version, rec.author_model) == (1, "illustration-v8", "free")
    assert "Kind: illustration." in reply.sent  # type: ignore[attr-defined]
    assert "for a weather game" in reply.sent  # type: ignore[attr-defined]
    again = specwriter.write(library, "diagram:a thing", kind="diagram")
    assert (again.prompt_version, again.version) == ("diagram-v8", 1)
    assert specwriter.write(library, "umbrella").version == 2


def test_a_diagram_name_is_written_by_the_diagram_prompt(library: Session, fake_models: FakeModels):
    reply = _chat(json.dumps({**GOOD, "kind": "diagram"}))
    fake_models.results["chat"] = reply
    assert specwriter.write(library, "diagram:two things").prompt_version == "diagram-v8"
    assert "Kind: diagram." in reply.sent  # type: ignore[attr-defined]
    with pytest.raises(ValueError, match="Kind must be"):
        specwriter.write(library, "x", kind="map")


@pytest.mark.parametrize(
    ("answer", "why"),
    [
        ("no json here", "no JSON"),
        ('{"elements": "wrong"}', "not a valid spec"),
        ("{}", "no elements"),
        (json.dumps({**GOOD, "elements": [{"id": str(i), "what": "x"} for i in range(41)]}), "bigger"),
    ],
)
def test_an_unusable_answer_is_refused_with_its_reason(answer: str, why: str):
    with pytest.raises(specwriter.SpecWriteError, match=why):
        specwriter.parse(answer, "diagram")


def test_parse_forces_the_asked_kind():
    assert specwriter.parse(json.dumps(GOOD), "diagram") == PictureSpec.model_validate({**GOOD, "kind": "diagram"})


def test_the_commands(library: Session, fake_models: FakeModels, capsys: pytest.CaptureFixture[str], db_env: str):
    assert cli.main(["spec-prompt", "diagram"]) == 0
    assert "Kind: diagram." in capsys.readouterr().out
    fake_models.results["chat"] = _chat(json.dumps(GOOD))
    assert cli.main(["spec-write", "umbrella"]) == 0
    assert "spec v" in capsys.readouterr().out
    fake_models.results["chat"] = _chat("nothing")
    with pytest.raises(SystemExit, match="no JSON"):
        cli.main(["spec-write", "umbrella"])


def test_a_new_map_concept_keeps_its_own_kind(library: Session, fake_models: FakeModels):
    from sqlalchemy import select

    from etch.models import Concept

    fake_models.results["chat"] = _chat(json.dumps({**GOOD, "kind": "diagram"}))
    specwriter.write(library, "map:the old town")
    assert library.scalars(select(Concept).where(Concept.name == "map:the old town")).one().kind == "map"


def test_the_stored_description_is_not_part_of_the_brief(library: Session, fake_models: FakeModels):
    library.add(Concept(name="bicycle", kind="illustration", description="A vehicle leans against a wall."))
    library.flush()
    reply = _chat(json.dumps(GOOD))
    fake_models.results["chat"] = reply
    specwriter.write(library, "bicycle")
    assert "against a wall" not in reply.sent  # type: ignore[attr-defined]
