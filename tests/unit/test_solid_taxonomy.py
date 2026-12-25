"""The words are strata-taxonomy's: what a pack tells it, what it says wins, and what happens without it."""

from collections.abc import Callable
from contextlib import AbstractContextManager

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from shapes import ENTRIES, a_pack, reader
from sqlalchemy.orm import Session
from strata_python.clients.taxonomy import Concept, ConceptName
from strata_python.clients.taxonomy_memory import MemoryTaxonomy

from etch import cli
from etch.solid import importer, library

Live = Callable[..., AbstractContextManager[str]]


def test_a_model_is_filed_under_the_thing_already_known(db_session: Session, taxonomy: MemoryTaxonomy):
    taxonomy.put(Concept(7, "automobile", meaning="car-n", names=(ConceptName("car"),)))
    assert importer.load(db_session, "shapes", a_pack(), reader()).skipped == []
    car = library.find(db_session, "car")
    assert (car.name, car.meaning) == ("automobile", "car-n")
    assert {"car", "motor car"} <= set(car.aliases)
    assert taxonomy.held[7].category == "vehicle"  # a blank filled from the pack


def test_a_name_that_means_something_else_is_left_and_told(db_session: Session, taxonomy: MemoryTaxonomy):
    taxonomy.put(Concept(1, "tram", names=(ConceptName("motor car"),)))
    skipped = importer.load(db_session, "shapes", a_pack(), reader()).skipped
    assert any("'motor car' already means tram" in line for line in skipped)


def test_a_name_that_stands_for_a_variant_tags_the_model(db_session: Session, taxonomy: MemoryTaxonomy):
    taxonomy.put(Concept(1, "carrot", names=(ConceptName("baby carrot", "small", "catalogue"),)))
    entry = ENTRIES[0].model_copy(update={"name": "baby carrot"})
    importer.load(db_session, "more", a_pack(models=[entry]), reader())
    assert library.find(db_session, "carrot", "small").name == "carrot"


def test_without_the_service_a_new_process_says_so(stocked: TestClient, taxonomy: MemoryTaxonomy):
    taxonomy.down = True
    library.VOCABULARY.use(taxonomy)  # as a process that has read nothing yet
    assert stocked.get("/api/v1/models/car/meta").status_code == 503
    with pytest.raises(SystemExit, match="strata-taxonomy is down"):
        cli.main(["models", "search", "car"])


def test_what_there_is_no_model_of(
    stocked: object,
    taxonomy: MemoryTaxonomy,
    live_app: Live,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
):
    car = library.VOCABULARY.named("car")
    assert car is not None
    library.VOCABULARY.learn(taxonomy.change_concept(car[0].id, meaning="car-n"))
    app = FastAPI()

    def item(word: str, meaning: str, group: str) -> dict[str, object]:
        return {"id": word, "label": word, "meaning": meaning, "relation": "exact", "fields": {"group": group}}

    @app.get("/api/v1/lists/key-concepts")
    def wanted() -> dict[str, object]:
        items = [
            item("automobile", "car-n", "transport"),  # the car, by what it means
            item("carrot", "orange-n", "materials"),  # the carrot has no meaning here, so its name counts
            item("kite", "kite-n", "toys"),
            item("run", "run-v", "actions"),  # nothing a model could show
        ]
        return {"name": "key-concepts", "version": "v1", "items": items, "meanings": {}}

    with live_app(app) as url:
        monkeypatch.setenv("STRATA_TAXONOMY_URL", url)
        assert cli.main(["models", "missing"]) == 0
        assert capsys.readouterr().out.splitlines() == ["1 of 3 key things have no approved model", "  toys (1): kite"]
        assert cli.main(["models", "missing", "--group", "transport"]) == 0
        assert capsys.readouterr().out == "0 of 1 key things have no approved model\n"
    with pytest.raises(SystemExit, match="did not give the list"):
        cli.main(["models", "missing"])
