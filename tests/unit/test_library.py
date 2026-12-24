import threading

import pytest
from sqlalchemy import event, select
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session
from strata_python.db.testing import scratch_engine

from etch import library as lib
from etch import specs
from etch.db import PROJECT
from etch.models import Concept, ConceptAlias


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
        origin="imported",
    )
    # Rejecting a later candidate never changes the previous live picture.
    with pytest.raises(ValueError, match="500 characters"):
        lib.reject_picture(library, replacement.id, "x" * 501)
    assert lib.detail(library, replacement.id).status == "candidate"
    assert lib.decisions(library, replacement.id) == []

    with pytest.raises(ValueError, match="500 characters of text"):
        lib.reject_picture(library, replacement.id, "bad\x00note")
    assert lib.detail(library, replacement.id).status == "candidate"
    assert lib.decisions(library, replacement.id) == []

    rejected = lib.reject_picture(library, replacement.id, "Lines overlap the label")
    assert rejected.status == "rejected"
    assert lib.detail(library, old.id).status == "approved"
    assert lib.meta_by_name(library, "cat", "noto").picture_id == old.id
    with pytest.raises(ValueError, match="Only a waiting picture can be rejected"):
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
    with pytest.raises(ValueError, match="Only a waiting picture can be rejected"):
        lib.reject_picture(library, old.id)
    with pytest.raises(ValueError, match="The target status must be one of"):
        lib.set_status(library, old.id, "nonsense")


def test_approval_replaces_old_art_only_after_acceptance_of_each_candidate(library: Session):
    original = lib.detail(library, 1)
    first = specs.put_picture(
        library,
        "cat",
        "noto",
        "<svg xmlns='urn:x'><rect width='1' height='1'/></svg>",
        source_ref="generated:r1",
        origin="imported",
    )
    lib.reject_picture(library, first.id, "Was not readable")
    assert lib.meta_by_name(library, "cat").picture_id == original.id
    assert lib.detail(library, first.id).status == "rejected"

    second = specs.put_picture(
        library,
        "cat",
        "noto",
        "<svg xmlns='urn:x'><circle cx='1' cy='1' r='1'/></svg>",
        source_ref="generated:r2",
        origin="imported",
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
    with pytest.raises(ValueError, match="Only a waiting picture can be rejected"):
        lib.reject_picture(library, original.id, "x" * 501)
    with pytest.raises(KeyError, match="There is no picture 999"):
        lib.decisions(library, 999)


def test_sqlite_concurrent_reviews_serialize_before_the_first_read(tmp_path):
    # Hold the first committed approval at its real commit until the second session reaches its first UPDATE. This
    # proves admission waits, rather than taking a snapshot now and failing to promote it later. Only the scheduling
    # hooks are instrumented: both production functions and their real SQLAlchemy/SQLite transactions still run.
    engine, returns, errors = _overlapping_reviews(tmp_path, reject=True)
    assert errors[0] is None
    assert isinstance(errors[1], ValueError)
    assert str(errors[1]) == "Only a waiting picture can be rejected; this one is approved."
    accepted = returns[0]
    assert accepted is not None
    assert (accepted.id, accepted.status) == (1, "approved")
    assert accepted.svg_sha256 == lib.digest(SVG)
    with Session(engine) as db:
        assert db.get(lib.Picture, 1).svg == SVG
        assert db.get(lib.Picture, 1).svg_sha256 == accepted.svg_sha256
        assert db.get(lib.Picture, 1).source_ref == "race:original"
        assert db.get(lib.Picture, 1).spec_id is None
        assert db.get(lib.Picture, 1).regions is None
        assert db.get(lib.Picture, 1).status == "approved"
        events = db.scalars(lib.select(lib.PictureDecision)).all()
        assert [(row.asset_id, row.status, row.note) for row in events] == [(1, "approved", "")]
        assert lib.decisions(db, 1)[0].created == accepted.decided
    engine.dispose()


def test_sqlite_overlapping_approvals_have_one_identity_and_one_decision(tmp_path):
    engine, returns, errors = _overlapping_reviews(tmp_path, reject=False)
    assert errors == [None, None]
    assert [picture.id for picture in returns if picture is not None] == [1, 1]
    assert {picture.status for picture in returns if picture is not None} == {"approved"}
    assert {picture.decided for picture in returns if picture is not None} == {returns[0].decided}
    assert {picture.svg_sha256 for picture in returns if picture is not None} == {lib.digest(SVG)}
    with Session(engine) as db:
        assert db.get(lib.Picture, 1).status == "approved"
        assert len(db.scalars(lib.select(lib.PictureDecision)).all()) == 1
    engine.dispose()


SVG = '<svg xmlns="http://www.w3.org/2000/svg"><rect width="1" height="1"/></svg>'


@pytest.fixture
def pg_engine(db_engine: Engine, db_backend: str) -> Engine:
    """These row-lock races need real PostgreSQL; the plugin's explicit `--pg` switch supplies only a throwaway one."""
    if db_backend != "postgres":
        pytest.skip("requires a real throwaway PostgreSQL server; run with --pg")
    assert db_engine.dialect.name == "postgresql"
    return db_engine


@pytest.mark.parametrize("candidate_status", ["approved", "rejected"])
def test_postgres_candidate_and_winner_reviews_share_group_first_admission(
    pg_engine: Engine, db_session: Session, candidate_status: str
):
    # Two different pictures previously inverted Concept/Picture locks: accept p1 + reopen current p2 could deadlock.
    name, look_name = "map:pg-race", "review-race"
    db_session.add(lib.Look(name=look_name, title="Review race", licence="TEST"))
    brief = specs.save_spec(db_session, name, specs.PictureSpec(kind="map", labels=["Wales"], alt="Wales"))
    regions = [specs.PictureRegion(id="outline", label="Outline", shape="rect", x0=0.1, y0=0.2, x1=0.8, y1=0.9)]
    candidate = specs.put_picture(
        db_session,
        name,
        look_name,
        "<svg xmlns='urn:p1'><rect/></svg>",
        spec_version=1,
        regions=regions,
        source_ref="race:candidate",
    )
    winner = specs.put_picture(
        db_session,
        name,
        look_name,
        "<svg xmlns='urn:p2'><circle/></svg>",
        spec_version=1,
        regions=regions,
        status="approved",
        source_ref="race:winner",
    )
    db_session.commit()
    original = {
        p.id: (p.svg, p.svg_sha256, p.concept_id, p.look_id, p.source_ref, p.spec_id, p.regions)
        for p in (candidate, winner)
    }
    original_ids = (candidate.id, winner.id)
    original_brief = brief.body

    current = threading.local()
    first_at_commit = threading.Event()
    competing_group_attempt = threading.Event()
    statements: dict[int, list[str]] = {0: [], 1: []}
    returns: list[lib.PictureDetail | None] = [None, None]
    errors: list[BaseException | None] = [None, None]

    @event.listens_for(pg_engine, "before_cursor_execute")
    def observe_group_lock(conn, cursor, statement: str, parameters, context, executemany):
        index = getattr(current, "worker", None)
        if index is not None and " FOR UPDATE" in statement:
            statements[index].append(statement)
            if index == 1 and "FROM concepts" in statement:
                # Hold the candidate until the other transaction has actually reached its group lock. Under the
                # previous order it already holds Picture 2 here and blocks on Concept; the candidate's pending
                # supersession of Picture 2 then completes the real database deadlock cycle.
                competing_group_attempt.set()

    def review(index: int) -> None:
        current.worker = index
        try:
            with Session(pg_engine) as db:
                if index == 0:

                    @event.listens_for(db, "before_commit", once=True)
                    def hold_candidate(_: Session):
                        first_at_commit.set()
                        assert competing_group_attempt.wait(timeout=20)

                    returns[0] = (
                        lib.set_status(db, original_ids[0], "approved")
                        if candidate_status == "approved"
                        else lib.reject_picture(db, original_ids[0], "Do not use")
                    )
                else:
                    assert first_at_commit.wait(timeout=20)
                    returns[1] = lib.set_status(db, original_ids[1], "candidate")
        except BaseException as error:
            errors[index] = error

    workers = [threading.Thread(target=review, args=(index,)) for index in (0, 1)]
    try:
        for worker in workers:
            worker.start()
        for worker in workers:
            worker.join(timeout=30)
            assert not worker.is_alive()
    finally:
        event.remove(pg_engine, "before_cursor_execute", observe_group_lock)
    assert errors == [None, None]
    assert competing_group_attempt.is_set()
    for locked in statements.values():
        # The first OF clause excludes the joined picture, so this is a real observed lock order, not an assumption
        # about the PostgreSQL planner or a preliminary plain read of Picture.
        assert "JOIN pictures" in locked[0]
        assert "FOR UPDATE OF concepts" in locked[0]
        assert "FOR UPDATE OF pictures" not in locked[0]
        assert locked[1].startswith("SELECT pictures.")
        assert locked[1].rstrip().endswith("FOR UPDATE")

    with Session(pg_engine) as db:
        invalid = specs.put_picture(
            db, name, look_name, "<svg xmlns='urn:bad'><path/></svg>", source_ref="race:invalid-note"
        )
        db.commit()
        with pytest.raises(ValueError, match="500 characters"):
            lib.reject_picture(db, invalid.id, "x" * 501)
    with Session(pg_engine) as db:
        assert lib.detail(db, invalid.id).status == "candidate"
        assert lib.decisions(db, invalid.id) == []

    assert returns[0] is not None
    assert returns[1] is not None
    assert [p.id for p in returns if p is not None] == list(original_ids)
    assert [p.status for p in returns if p is not None] == [candidate_status, "candidate"]
    assert [p.svg_sha256 for p in returns if p is not None] == [original[p.id][1] for p in returns if p is not None]
    spec_id = original[original_ids[0]][5]
    assert spec_id == brief.id
    with Session(pg_engine) as db:
        assert [(row.id, row.status) for row in db.scalars(lib.select(lib.Picture).order_by(lib.Picture.id))] == [
            (original_ids[0], candidate_status),
            (original_ids[1], "candidate"),
            (invalid.id, "candidate"),
        ]
        for picture_id, expected in original.items():
            p = db.get(lib.Picture, picture_id)
            assert p is not None
            assert (p.svg, p.svg_sha256, p.concept_id, p.look_id, p.source_ref, p.spec_id, p.regions) == expected
        assert db.get(lib.PictureSpecRecord, spec_id).body == original_brief
        assert [(row.status, row.note) for row in lib.decisions(db, original_ids[0])] == [
            (("approved", "") if candidate_status == "approved" else ("rejected", "Do not use"))
        ]
        expected_winner = [("candidate", "")]
        if candidate_status == "approved":
            expected_winner.insert(0, ("superseded", f"Superseded by picture {original_ids[0]}."))
        assert [(row.status, row.note) for row in lib.decisions(db, original_ids[1])] == expected_winner
        if candidate_status == "approved":
            # p2 was first superseded by p1, then reopened; p1 remains the selected immutable master.
            assert lib.meta_by_name(db, name, look_name).picture_id == original_ids[0]
        else:
            with pytest.raises(KeyError, match="no approved picture"):
                lib.meta_by_name(db, name, look_name)


def _overlapping_reviews(tmp_path, *, reject: bool):
    """Schedule the first real write behind the first real commit, without substituting database behavior."""
    from pathlib import Path

    engine = scratch_engine("sqlite+pysqlite:///" + str(Path(tmp_path) / "reviews.db"))
    PROJECT.upgrade(engine)
    with Session(engine) as db:
        db.add_all([lib.Concept(name="race"), lib.Look(name="lucide", title="Lucide", licence="ISC")])
        db.flush()
        db.add(
            lib.Picture(
                concept_id=1,
                look_id=1,
                svg=SVG,
                svg_sha256=lib.digest(SVG),
                origin="generated",
                source_ref="race:original",
            )
        )
        db.commit()
    current = threading.local()
    first_commit = threading.Event()
    competing_write = threading.Event()
    release_commit = threading.Event()
    statements: dict[int, list[str]] = {0: [], 1: []}
    returns: list[lib.PictureDetail | None] = [None, None]
    errors: list[BaseException | None] = [None, None]

    @event.listens_for(engine, "before_cursor_execute")
    def mark_competing_write(conn, cursor, statement: str, parameters, context, executemany):
        index = getattr(current, "worker", None)
        if index is not None:
            statements[index].append(statement)
        if index == 1 and statement.startswith("UPDATE") and not competing_write.is_set():
            assert first_commit.is_set()
            competing_write.set()
            release_commit.set()

    def run(index: int) -> None:
        current.worker = index
        try:
            with Session(engine) as db:
                db.info["worker"] = index
                if index == 0:
                    # This transaction-local listener disappears with the session; no global test hook remains behind.
                    @event.listens_for(db, "before_commit", once=True)
                    def hold_first_commit(_: Session):
                        first_commit.set()
                        assert competing_write.wait(timeout=10)
                        release_commit.wait(timeout=10)
                else:
                    assert first_commit.wait(timeout=10)
                returns[index] = (
                    lib.reject_picture(db, 1, "hold") if reject and index == 1 else lib.set_status(db, 1, "approved")
                )
        except BaseException as error:
            errors[index] = error

    workers = [threading.Thread(target=run, args=(index,)) for index in (0, 1)]
    try:
        for worker in workers:
            worker.start()
        for worker in workers:
            worker.join(timeout=15)
            assert not worker.is_alive()
        for statements_for_worker in statements.values():
            assert statements_for_worker
            assert statements_for_worker[0].startswith("UPDATE")
        assert competing_write.is_set()
    finally:
        event.remove(engine, "before_cursor_execute", mark_competing_write)
    return engine, returns, errors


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


def test_search_finds_another_name_and_a_picture_s_own_tags(library: Session):
    cat = library.scalars(select(Concept).where(Concept.name == "cat")).one()
    library.add(ConceptAlias(concept_id=cat.id, text="moggy", source="merged"))
    library.commit()
    assert [p.name for p in lib.search(library, "moggy").items] == ["cat"]
