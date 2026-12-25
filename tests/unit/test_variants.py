"""The taxonomy's variants: one concept, the ways its pictures differ, and the ones it has no picture of."""

import pytest
from sample import say, thing
from sqlalchemy import select
from sqlalchemy.orm import Session

from etch import concepts, importer, library, specs
from etch.models import Picture


def _put(db: Session, name: str, look: str, status: str = "approved", origin: str = "imported") -> int:
    n = len(db.scalars(select(Picture.id)).all()) + 1
    svg = f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {n} {n}"/>'
    return specs.put_picture(db, name, look, svg, status=status, origin=origin).id


@pytest.fixture
def lib(db_session: Session) -> Session:
    for look in ("own", "other"):
        importer.add_look(db_session, look, look.title())
    for name in ("cat", "ham"):
        _put(db_session, name, "own")
    say(db_session, "cat", variants="part: whole face")
    say(db_session, "ham", variants="cut: whole sliced")
    return db_session


def _slots(db: Session, name: str) -> dict[str, int | None]:
    return {v.value: v.picture_id for v in concepts.detail(db, thing(db, name).id).variants}


def test_a_variant_with_no_picture_is_a_gap(lib: Session):
    face = _put(lib, "cat", "other", origin="generated")
    concepts.set_tags(lib, face, ["face"])
    concepts.set_tags(lib, 1, ["whole"])
    assert _slots(lib, "cat") == {"whole": 1, "face": face}
    assert _slots(lib, "ham") == {"whole": None, "sliced": None}
    assert [c.name for c in concepts.page(lib, show="gaps").items] == ["ham"]


def test_the_first_variant_answers_a_plain_request_unless_a_person_chose(lib: Session):
    concepts.set_tags(lib, 2, ["whole"])
    sliced = _put(lib, "ham", "other", origin="generated")
    concepts.set_tags(lib, sliced, ["sliced"])
    assert library.meta_by_name(lib, "ham").picture_id == 2
    assert library.meta_by_name(lib, "ham", "other").picture_id == sliced
    concepts.prefer(lib, sliced)
    assert library.meta_by_name(lib, "ham").picture_id == sliced
