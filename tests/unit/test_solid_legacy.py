"""What was strata-threedee's address still finds the same thing, and models stay out of the pictures' way."""

import pytest
from fastapi.testclient import TestClient
from sample import Sample
from shapes import a_pack, a_wav, reader
from sqlalchemy import select
from sqlalchemy.orm import Session

from etch import concepts, db, library
from etch.importer import import_flashtap
from etch.models import Concept, Model, Sound
from etch.solid import importer, sounds
from etch.solid import library as models


def test_an_old_link_is_sent_to_the_new_one(stocked: TestClient):
    with db.session() as s:
        car = s.get_one(Model, 3)
        car.legacy_id = 40
        s.commit()
    for old, new in (
        ("models/40", "../../models/3"),
        ("compare/40", "../../models/compare/3"),
        ("compare", "../models/compare"),
        ("", "../models"),
        ("api/models/40/still.png?look=toon", "../../../../api/models/3/still.png?look=toon"),
        ("api/v1/instances/40/meta", "../../../../../api/v1/instances/3/model/meta"),
        ("api/v1/concepts/7/meta", "../../../../../api/v1/concepts/7/model/meta"),
        ("api/v1/models/car/meta", "../../../../../api/v1/models/car/meta"),
    ):
        sent = stocked.get(f"/from-threedee/{old}", follow_redirects=False)
        assert (sent.status_code, sent.headers["location"]) == (308, new)
    assert stocked.get("/from-threedee/api/models/40").json()["id"] == 3  # followed, the relative path lands
    assert stocked.get("/from-threedee/api/models/99").status_code == 404


def test_pictures_and_models_share_a_library_without_answering_for_each_other(db_session: Session, sample: Sample):
    import_flashtap(db_session, sample.catalogue, {"noto": sample.noto, "lucide": sample.lucide})
    pictures = library.facets(db_session).total
    importer.load(db_session, "shapes", a_pack(), reader())
    assert library.facets(db_session).total == pictures
    assert models.facets(db_session).models == 4
    model = db_session.scalars(select(Model.id)).first()
    assert model is not None
    for read in (library.detail, library.instance, library.svg):
        with pytest.raises(KeyError):
            read(db_session, model)
    with pytest.raises(KeyError):
        models.detail(db_session, 1)  # a picture's id


def test_merging_two_concepts_keeps_their_models_and_sounds(db_session: Session):
    importer.load(db_session, "shapes", a_pack(), reader())
    carrot, car = models.find(db_session, "carrot"), models.find(db_session, "car")
    sounds.add(db_session, carrot.id, "idle", a_wav(), "test", "CC0-1.0")
    sounds.add(db_session, car.id, "idle", a_wav(), "test", "CC0-1.0")
    sounds.add(db_session, car.id, "run", a_wav(), "test", "CC0-1.0")
    db_session.commit()
    concepts.merge(db_session, "carrot", "car")
    kept = db_session.scalars(select(Concept.id)).one()
    assert {m.concept_id for m in db_session.scalars(select(Model))} == {kept}
    assert len(db_session.scalars(select(Model)).all()) == 4
    assert sorted(x.action for x in db_session.scalars(select(Sound))) == ["idle", "run"]
