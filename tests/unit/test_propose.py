from collections.abc import Iterator, Sequence

import pytest
from sample import Sample
from sqlalchemy.orm import Session
from strata_python.clients.taxonomy import Colouring

from etch import db, propose
from etch.importer import import_flashtap


def _svg(*rects: tuple[str, int, int]) -> str:
    """Bars across a 100 by 100 page: (fill, top, height)."""
    bars = "".join(f'<rect x="0" y="{y}" width="100" height="{h}" fill="{fill}"/>' for fill, y, h in rects)
    return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100">{bars}</svg>'


ANY = Colouring(1, True)


@pytest.fixture
def library(client: object, sample: Sample) -> Iterator[Session]:
    with db.session() as s:
        import_flashtap(s, sample.catalogue, {"noto": sample.noto, "lucide": sample.lucide})
        yield s


def test_the_colour_that_stands_out_is_the_body_with_its_shades() -> None:
    svg = _svg(("#cc0000", 0, 50), ("#990000", 50, 20), ("#1565c0", 70, 10), ("#222222", 80, 20))
    part, why = propose.part_for(svg, ANY)
    assert part is not None
    assert (part.main, part.any_colour) == (True, True)
    assert (part.default, part.shades, why) == ("#cc0000", ["#990000"], "70%")


def test_nothing_is_offered_when_no_colour_stands_out() -> None:
    assert propose.part_for(_svg(("#cc0000", 0, 50), ("#1565c0", 50, 50)), ANY)[0] is None
    assert propose.part_for(_svg(("#cc0000", 0, 20), ("#222222", 20, 80)), ANY)[0] is None
    assert propose.part_for(_svg(("#222222", 0, 100)), ANY) == (None, "no coloured area")


def test_the_thing_says_which_colours_it_may_be() -> None:
    svg = _svg(("#f2bc1a", 0, 100))
    coin, _ = propose.part_for(svg, Colouring(1, False, ("gold", "silver")))
    assert coin is not None
    assert not coin.any_colour
    assert [c.name for c in coin.colours] == ["gold", "silver"]
    assert propose.part_for(svg, Colouring(1, False)) == (None, "keeps the colour it is drawn in")


def test_applying_declares_all_but_those_left_out(library: Session) -> None:
    found = propose.propose(library, lambda ids: [Colouring(i, True) for i in ids])
    offered = [p.asset_id for p in found if p.part]
    assert len(offered) > 1
    assert "<img" in propose.sheet(found)
    assert propose.apply(library, found, {offered[0]}) == offered[1:]
    again = propose.propose(library, lambda ids: [Colouring(i, True) for i in ids])
    assert [p.asset_id for p in again if p.part] == offered[:1]


def test_no_transaction_is_left_open_while_drawings_are_measured(library: Session) -> None:
    def colouring(ids: Sequence[int]) -> list[Colouring]:
        assert not library.in_transaction()
        return [Colouring(i, True) for i in ids]

    assert propose.propose(library, colouring)


def test_only_what_was_looked_over_is_declared(library: Session) -> None:
    found = propose.propose(library, lambda ids: [Colouring(i, True) for i in ids])
    offered = [p.asset_id for p in found if p.part]
    assert propose.apply(library, found, only={offered[0]}) == offered[:1]


def test_a_shade_of_another_hue_leaves_the_picture_as_drawn() -> None:
    """A red thing with something orange-red on it: close enough to group, too far apart to be sure it is one thing."""
    part, why = propose.part_for(_svg(("#fc513e", 0, 60), ("#e47001", 60, 20)), ANY)
    assert part is None
    assert "differ in hue" in why
