import json
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sample import say
from sqlalchemy import select
from sqlalchemy.orm import Session
from strata_python.testing import FakeModels

from etch import cli, describe, embeddings
from etch.models import Concept


def _answer(params: dict[str, Any]) -> dict[str, Any]:
    names = [line[2:] for line in params["messages"][-1]["content"].splitlines() if line.startswith("- ")]
    return {"text": json.dumps({n: f"A picture of {n}." for n in names if n != "skipme"}), "model": "free-model"}


@pytest.fixture
def chatter(fake_models: FakeModels) -> FakeModels:
    fake_models.results["chat"] = _answer
    return fake_models


def test_build_describes_each_concept_once(library: Session, chatter: FakeModels):
    n = len(list(library.scalars(select(Concept))))
    first = describe.build(library)
    assert (first.described, first.skipped, first.remaining) == (n, 0, 0)
    assert describe.build(library).described == 0
    cat = library.get(Concept, 1)
    assert cat is not None
    assert cat.description.startswith("A picture of")
    assert describe.build(library, everything=True, limit=2).described == 2


def test_a_concept_the_model_leaves_out_or_overdoes_stays_undescribed(library: Session, chatter: FakeModels):
    cat = library.get(Concept, 1)
    assert cat is not None
    say(library, cat.name, name="skipme", heading="")
    result = describe.build(library)
    assert (result.skipped, result.remaining) == (1, 1)
    chatter.results["chat"] = lambda p: {"text": json.dumps({"skipme": "x" * 400})}
    assert describe.build(library).skipped == 1


def test_parse_ignores_what_is_not_a_json_object():
    assert describe._parse("no json here") == {}  # pyright: ignore[reportPrivateUsage]
    assert describe._parse("{broken") == {}  # pyright: ignore[reportPrivateUsage]
    assert describe._parse('{"a": " two   words ", "b": 3, "c": ""}') == {"a": "two words"}  # pyright: ignore[reportPrivateUsage]


def test_the_description_is_part_of_the_embedded_text(library: Session):
    cat = library.get(Concept, 1)
    assert cat is not None
    say(library, cat.name, description="A small furry pet.")
    assert embeddings.concept_text(cat).endswith("A small furry pet.")


def test_the_describe_command_reports_and_needs_the_service(
    client: TestClient, sample: Any, chatter: FakeModels, capsys: pytest.CaptureFixture[str]
):
    args = ["import", "flashtap", str(sample.catalogue), "--noto", str(sample.noto), "--lucide", str(sample.lucide)]
    assert cli.main(args) == 0
    capsys.readouterr()
    assert cli.main(["describe", "--limit", "1", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["described"] == 1
    assert cli.main(["describe"]) == 0
    assert "described" in capsys.readouterr().out
    chatter.down = True
    with pytest.raises(SystemExit, match="not reachable"):
        cli.main(["describe", "--all"])
