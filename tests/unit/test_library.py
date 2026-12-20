import pytest
from sqlalchemy.orm import Session

from etch import library as lib


def names(
    db: Session, q: str = "", status: str | None = None, look: str | None = None, category: str | None = None
) -> list[str]:
    return [p.name for p in lib.search(db, q=q, status=status, look=look, category=category).items]


def test_search_matches_every_word_in_name_plural_category_or_tags(library: Session):
    assert names(library) == ["cat", "dog", "elephant", "apple", "pine tree"]
    assert names(library, q="ele") == ["elephant"]  # a prefix of a word counts
    assert names(library, q="DOGS") == ["dog"]  # the plural, any case
    assert names(library, q="pet") == ["cat", "dog"]  # a tag
    assert names(library, q="pet bark") == ["dog"]  # every word must match
    assert names(library, q="food") == ["apple"]  # the category
    assert names(library, q="nature") == ["cat", "dog", "elephant", "pine tree"]  # a hyphen is a word break
    assert names(library, q="lephant") == []  # the middle of a word does not count
    assert names(library, q="zebra") == []
    assert names(library, q="100%") == []  # LIKE wildcards in the words are plain characters


def test_search_filters_by_status_look_and_category(library: Session):
    lib.set_status(library, 1, "candidate")
    assert names(library, status="candidate") == ["cat"]
    assert names(library, status="approved") == ["dog", "elephant", "apple", "pine tree"]
    assert names(library, look="lucide") == ["pine tree"]
    assert names(library, category="food-drink") == ["apple"]
    with pytest.raises(ValueError, match="status must be one of candidate, approved"):
        lib.search(library, status="nonsense")


def test_search_pages_by_a_cursor_the_last_id_held(library: Session):
    first = lib.search(library, limit=2)
    assert ([p.id for p in first.items], first.next) == ([1, 2], "2")
    second = lib.search(library, after=int(first.next or 0), limit=2)
    assert ([p.id for p in second.items], second.next) == ([3, 4], "4")
    last = lib.search(library, after=4, limit=2)
    assert ([p.id for p in last.items], last.next) == ([5], None)


def test_facets_count_looks_categories_and_statuses(library: Session):
    lib.set_status(library, 1, "candidate")
    f = lib.facets(library)
    assert f.total == 5
    assert {c.name: c.count for c in f.looks} == {"noto": 4, "lucide": 1}
    assert {c.name: c.count for c in f.categories} == {"animals-nature": 4, "food-drink": 1}
    assert {c.name: c.count for c in f.statuses} == {"approved": 4, "candidate": 1}


def test_detail_says_where_a_picture_came_from(library: Session):
    d = lib.detail(library, 1)
    assert (d.name, d.plural, d.tags, d.look, d.look_title) == (
        "cat",
        "cats",
        ["pet", "whiskers"],
        "noto",
        "Noto colour emoji",
    )
    assert (d.licence, d.source_ref, d.origin, d.status, d.decided) == (
        "Apache-2.0",
        "noto:cat",
        "imported",
        "approved",
        None,
    )
    assert d.created.utcoffset() is not None
    assert d.svg_sha256 == lib.digest(lib.svg(library, 1))
    with pytest.raises(KeyError, match="There is no picture 99"):
        lib.detail(library, 99)


def test_approving_and_unapproving_change_the_status_and_when_it_changed(library: Session):
    off = lib.set_status(library, 2, "candidate")
    assert (off.status, off.decided is not None) == ("candidate", True)
    again = lib.set_status(library, 2, "candidate")
    assert again.decided == off.decided  # no change, no new time
    assert lib.set_status(library, 2, "approved").status == "approved"
    with pytest.raises(ValueError, match="status must be one of"):
        lib.set_status(library, 2, "rejected")
    with pytest.raises(KeyError):
        lib.set_status(library, 99, "approved")


def test_png_is_rendered_from_the_svg_at_the_size_asked(library: Session):
    data = lib.png(library, 1, 64)
    assert data[:8] == b"\x89PNG\r\n\x1a\n"
    assert lib.png(library, 1, 64) == data  # deterministic, so a cache in front of it is safe
    assert lib.png(library, 1, 128) != data
    for bad in (15, 1025):
        with pytest.raises(ValueError, match="between 16 and 1024"):
            lib.png(library, 1, bad)
