import pytest
from sqlalchemy.orm import Session

from etch import library as lib
from etch import requests as asks
from etch import settings


def test_a_request_for_a_name_with_an_approved_picture_is_answered(library: Session):
    r = asks.create(library, "Cat", note="  for the farm round ")
    assert (r.name, r.note, r.audience, r.state, r.picture_id) == ("Cat", "for the farm round", None, "answered", 1)
    assert asks.create(library, "dogs").picture_id == 2  # the plural counts, any case


def test_a_request_with_no_picture_is_open_and_with_none_approved_is_unapproved(library: Session):
    assert asks.create(library, "  zebra   crossing ").name == "zebra crossing"  # spaces tidied
    assert asks.create(library, "zebra").state == "open"
    lib.set_status(library, 1, "candidate")
    r = asks.create(library, "cat")
    assert (r.state, r.picture_id) == ("unapproved", None)
    lib.set_status(library, 1, "approved")
    assert [(x.name, x.state) for x in asks.page(library).items if x.name == "cat"] == [
        ("cat", "answered")
    ]  # follows approvals


def test_the_look_asked_for_wins_then_the_default_look_then_any(library: Session, monkeypatch: pytest.MonkeyPatch):
    from etch.models import Concept, Picture

    cat = library.get(Concept, 1)
    assert cat is not None
    library.add(
        Picture(
            concept_id=cat.id,
            look_id=2,
            svg="<svg/>",
            svg_sha256="0" * 64,
            origin="imported",
            source_ref="lucide:cat",
            status="approved",
        )
    )
    library.commit()
    assert asks.create(library, "cat").picture_id == 1  # default look: noto
    assert asks.create(library, "cat", "lucide").picture_id == 6
    monkeypatch.setenv("ETCH_DEFAULT_LOOK", "lucide")
    assert settings.default_look() == "lucide"
    assert asks.create(library, "cat").picture_id == 6
    lib.set_status(library, 6, "candidate")
    assert asks.create(library, "cat", "lucide").picture_id == 1  # nothing approved in that look: fall back


def test_a_bad_request_is_refused_with_the_reason(library: Session):
    with pytest.raises(ValueError, match="Say what the picture should show"):
        asks.create(library, "   ")
    with pytest.raises(ValueError, match="at most 120 characters for the name; this is 121"):
        asks.create(library, "x" * 121)
    with pytest.raises(ValueError, match="at most 300 characters for the note; this is 301"):
        asks.create(library, "cat", note="x" * 301)
    with pytest.raises(ValueError, match="no look called 'oil'; the looks are lucide, noto"):
        asks.create(library, "cat", "oil")
    assert asks.count(library) == 0


def test_the_list_is_newest_first_by_a_cursor_and_removal_returns_the_request(library: Session):
    for n in ("a", "b", "c"):
        asks.create(library, n)
    first = asks.page(library, limit=2)
    assert ([r.name for r in first.items], first.next) == (["c", "b"], "2")
    rest = asks.page(library, after=int(first.next or 0), limit=2)
    assert ([r.name for r in rest.items], rest.next) == (["a"], None)
    assert asks.remove(library, 2).name == "b"
    assert [r.name for r in asks.page(library).items] == ["c", "a"]
    assert asks.page(library, after=2).items[0].name == "a"  # the cursor survives its own removal
    with pytest.raises(KeyError, match="There is no request 2"):
        asks.remove(library, 2)
