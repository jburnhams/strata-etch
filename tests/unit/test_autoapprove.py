from sqlalchemy import select

from etch import autoapprove, db, importer, motion
from etch.models import Look, Picture, PictureCheck
from etch.specs import put_picture
from etch.tags import Part, Tags

ROUND = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100">'
    '<rect x="10" y="30" width="80" height="30"/><circle cx="50" cy="70" r="15"/></svg>'
)


def _tags(moves: str, pivot: tuple[float, float]) -> Tags:
    return Tags(
        parts=[
            Part(name="body", moves="body", elements=[0]),
            Part.model_validate({"name": "part", "moves": moves, "elements": [1], "parent": "body", "pivot": pivot}),
        ]
    )


def test_a_wheel_about_its_centre_passes() -> None:
    assert autoapprove.why_passes(ROUND, _tags("wheel", (50, 70)))


def test_a_wheel_about_the_wrong_point_waits() -> None:
    assert autoapprove.why_passes(ROUND, _tags("wheel", (20, 70))) == ""


def test_a_swinging_part_waits_for_a_person() -> None:
    assert autoapprove.why_passes(ROUND, _tags("hinge", (50, 70))) == ""


def test_nothing_moving_passes() -> None:
    assert autoapprove.why_passes(ROUND, Tags(parts=[Part(name="body", moves="body", elements=[0, 1])]))


def test_the_strip_is_three_panels() -> None:
    assert motion.strip(ROUND, _tags("wheel", (50, 70)), 64).startswith(b"\x89PNG")


def _candidate(s, svg: str) -> int:
    if "vivid" not in {k.name for k in s.scalars(select(Look))}:
        importer.add_look(s, "vivid", "vivid", "", "")
    return put_picture(s, "cart", "vivid", svg, status="candidate").id


def test_only_the_first_sound_picture_of_a_concept_is_approved() -> None:
    with db.session() as s:
        first, second = (_candidate(s, ROUND.replace('r="15"', f'r="{r}"')) for r in (15, 16))
        s.add(PictureCheck(picture_id=first, model="m", verdict="unclear"))
        s.commit()
        assert [(p.kind, p.id) for p in autoapprove.sweep(s)] == [("picture", first)]
        assert s.get_one(Picture, first).status == "approved"
        assert s.get_one(Picture, second).status == "candidate"


def test_a_picture_that_looks_like_something_else_waits() -> None:
    with db.session() as s:
        found = _candidate(s, ROUND)
        s.add(PictureCheck(picture_id=found, model="m", verdict="looks-like-other"))
        s.commit()
        assert autoapprove.sweep(s) == []
