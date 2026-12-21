import pytest
from sqlalchemy.orm import Session

from etch import library as lib
from etch import specs


def names(
    db: Session, q: str = "", status: str | None = None, look: str | None = None, category: str | None = None
) -> list[str]:
    return [p.name for p in lib.search(db, q=q, status=status, look=look, category=category).items]


def test_search_matches_every_word_in_name_plural_category_or_tags(library: Session):
    assert names(library) == ["cat", "dog", "elephant", "apple", "pine tree"]
    assert names(library, q="ele") == ["elephant"]
    assert names(library, q="DOGS") == ["dog"]
    assert names(library, q="pet") == ["cat", "dog"]
    assert names(library, q="pet bark") == ["dog"]
    assert names(library, q="food") == ["apple"]
    assert names(library, q="nature") == ["cat", "dog", "elephant", "pine tree"]
    assert names(library, q="lephant") == []
    assert names(library, q="zebra") == []
    assert names(library, q="100%") == []


def test_candidate_rejection_replacement_and_immutable_history(library: Session):
    old = lib.detail(library, 1)
    first_bytes = old.svg_sha256
    first_source = old.source_ref
    assert lib.decisions(library, 1) == []

    replacement = specs.put_picture(
        library,
        "cat",
        "noto",
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100"><path d="M10 80L50 20l40 60Z"/></svg>',
        source_ref="generated:test-replacement",
    )
    # Rejecting a later candidate never changes the previous live picture.
    with pytest.raises(ValueError, match="500 characters"):
        lib.reject_picture(library, replacement.id, "x" * 501)
    assert lib.detail(library, replacement.id).status == "candidate"
    assert lib.decisions(library, replacement.id) == []

    with pytest.raises(ValueError, match="NUL"):
        lib.reject_picture(library, replacement.id, "bad\x00note")
    assert lib.detail(library, replacement.id).status == "candidate"
    assert lib.decisions(library, replacement.id) == []

    rejected = lib.reject_picture(library, replacement.id, "Lines overlap the label")
    assert rejected.status == "rejected"
    assert lib.detail(library, old.id).status == "approved"
    assert lib.meta_by_name(library, "cat", "noto").picture_id == old.id
    with pytest.raises(ValueError, match="Only a candidate can be rejected"):
        lib.reject_picture(library, old.id, "Already approved")
    assert lib.detail(library, old.id).svg_sha256 == first_bytes

    # A rejected candidate can be reopened without erasing its decision, then explicitly approved.
    reopened = lib.set_status(library, replacement.id, "candidate")
    assert reopened.status == "candidate"
    now_reopened = lib.decisions(library, replacement.id)
    assert [(event.status, event.note) for event in now_reopened] == [
        ("rejected", "Lines overlap the label"),
        ("candidate", ""),
    ]

    accepted = lib.set_status(library, replacement.id, "approved")
    assert accepted.status == "approved"
    archived = lib.detail(library, old.id)
    assert archived.status == "superseded"
    assert archived.svg_sha256 == first_bytes
    assert archived.source_ref == first_source
    assert archived.created == old.created
    assert lib.meta_by_name(library, "cat", "noto").picture_id == replacement.id
    assert lib.svg(library, replacement.id).startswith("<svg ")
    selected = next(item for item in lib.manifest(library, "noto").items if item.name == "cat")
    assert selected.svg_sha256 == accepted.svg_sha256
    assert [(event.status, event.picture_id) for event in lib.decisions(library, old.id)] == [("superseded", old.id)]
    again = lib.set_status(library, replacement.id, "approved")
    assert again.decided == accepted.decided
    assert len(lib.decisions(library, replacement.id)) == 3
    with pytest.raises(ValueError, match="Only a candidate can be rejected"):
        lib.reject_picture(library, old.id)
    with pytest.raises(ValueError, match="The target status must be one of"):
        lib.set_status(library, old.id, "nonsense")


def test_approval_replaces_old_art_only_after_acceptance_of_each_candidate(library: Session):
    original = lib.detail(library, 1)
    first = specs.put_picture(
        library, "cat", "noto", "<svg xmlns='urn:x'><rect width='1' height='1'/></svg>", source_ref="generated:r1"
    )
    lib.reject_picture(library, first.id, "Was not readable")
    assert lib.meta_by_name(library, "cat").picture_id == original.id
    assert lib.detail(library, first.id).status == "rejected"

    second = specs.put_picture(
        library, "cat", "noto", "<svg xmlns='urn:x'><circle cx='1' cy='1' r='1'/></svg>", source_ref="generated:r2"
    )
    lib.set_status(library, second.id, "approved")
    assert lib.meta_by_name(library, "cat").picture_id == second.id
    assert lib.detail(library, original.id).status == "superseded"
    assert lib.detail(library, first.id).status == "rejected"
    assert [(e.status, e.picture_id) for e in lib.decisions(library, original.id)] == [("superseded", original.id)]

    # Re-approving a previous candidate supersedes the current picture without erasing any earlier state.
    previous = lib.detail(library, second.id)
    lib.set_status(library, original.id, "approved")
    assert lib.meta_by_name(library, "cat").picture_id == original.id
    assert lib.detail(library, second.id).status == "superseded"
    assert lib.detail(library, second.id).svg_sha256 == previous.svg_sha256
    with pytest.raises(ValueError, match="The target status must be one of"):
        lib.set_status(library, original.id, "not-a-state")
    with pytest.raises(ValueError, match="Only a candidate can be rejected"):
        lib.reject_picture(library, original.id, "x" * 501)
    with pytest.raises(KeyError, match="There is no picture 999"):
        lib.decisions(library, 999)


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
