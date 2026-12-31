import io
from pathlib import Path
from types import SimpleNamespace

import pytest
from PIL import Image
from sqlalchemy import select
from strata_python.model3d.builder import MaterialSpec, SceneBuilder

from etch import autoapprove, cli, db, importer, motion, tags, verdicts
from etch.models import Look, MaterialLook, ModelProduct, PartTags, Picture, PictureCheck, PictureDecision
from etch.solid import health
from etch.solid import importer as models
from etch.solid import library as solid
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
    made = Image.open(io.BytesIO(motion.strip(ROUND, _tags("wheel", (20, 70)), 64)))
    assert made.size == (3 * 64 + 16, 64)
    rest, turned = (made.crop((x, 0, x + 64, 64)).tobytes() for x in (0, 72))
    assert rest != turned


def _candidate(s, svg: str) -> int:
    if "vivid" not in {k.name for k in s.scalars(select(Look))}:
        importer.add_look(s, "vivid", "vivid", "", "")
    return put_picture(s, "cart", "vivid", svg, status="candidate").id


def test_only_the_first_sound_picture_of_a_concept_is_approved() -> None:
    with db.session() as s:
        first, second = (_candidate(s, ROUND.replace('r="15"', f'r="{r}"')) for r in (15, 16))
        s.add_all(PictureCheck(picture_id=p, model="m", verdict="unclear") for p in (first, second))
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


def test_a_clean_wheel_set_is_approved_once_and_not_over_a_decision() -> None:
    wheel = _tags("wheel", (50, 70))
    with db.session() as s:
        picture = _candidate(s, ROUND)
        first = tags.propose(s, picture, tags.TagsIn(tags=wheel)).id
        assert [p.id for p in autoapprove.moving_parts(s, apply=False)] == [first]
        assert s.get_one(PartTags, first).status == "candidate"
        assert [p.id for p in autoapprove.moving_parts(s, only=first)] == [first]
        row = s.get_one(PartTags, first)
        assert row.status == "approved"
        assert row.note.startswith(autoapprove.PREFIX)
        tags.propose(s, picture, tags.TagsIn(tags=wheel))
        assert autoapprove.moving_parts(s) == []


def test_a_dry_run_changes_nothing(capsys) -> None:
    with db.session() as s:
        picture = _candidate(s, ROUND)
        s.add(PictureCheck(picture_id=picture, model="m", verdict="matches"))
        s.commit()
    assert cli.main(["auto-approve", "--dry-run"]) == 0
    assert "1 would be approved" in capsys.readouterr().out
    with db.session() as s:
        assert s.get_one(Picture, picture).status == "candidate"


def test_the_first_look_of_a_material_is_approved() -> None:
    with db.session() as s:
        concept = s.get_one(Picture, _candidate(s, ROUND)).concept_id
        one, two = (
            MaterialLook(concept_id=concept, colour=c, metallic=0, roughness=0.5) for c in ("#aa0000", "#00aa00")
        )
        s.add_all([one, two])
        s.commit()
        assert [p.id for p in autoapprove.material_looks(s)] == [one.id]
        assert (one.status, two.status) == ("approved", "candidate")


def test_strata_agent_is_not_told_of_an_automatic_approval() -> None:
    with db.session() as s:
        picture = s.get_one(Picture, _candidate(s, ROUND))
        verdicts.note(s, picture, PictureDecision(asset_id=picture.id, status="approved", note="", actor="auto"))
        assert not s.new


def test_a_model_with_a_surface_inside_out_waits(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    from strata_python.model3d import health as shared_health

    builder = SceneBuilder()
    builder.define_material(MaterialSpec("m", "#888888"))
    builder.mesh(builder.add_node("box"), "m").add_beveled_box((0.0, 0.5, 0.0), (1.0, 1.0, 1.0), 0.05)
    file = tmp_path / "box.glb"
    file.write_bytes(builder.to_glb(physics_static=False))
    monkeypatch.setattr(solid, "glb_path", lambda sha256: str(file))
    model = SimpleNamespace(sha256="x")
    with db.session() as s:
        assert autoapprove._model_passes(s, model, True)
        monkeypatch.setattr(
            shared_health,
            "inside_out",
            lambda doc, binary: [health.Finding(check="inside out", severity="fail", message="inwards")],
        )
        assert autoapprove._model_passes(s, model, True) == ""


def test_a_model_with_bloat_or_broken_medium_waits(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    from strata_python.model3d import health as shared_health

    builder = SceneBuilder()
    builder.define_material(MaterialSpec("m", "#888888"))
    builder.mesh(builder.add_node("box"), "m").add_beveled_box((0.0, 0.5, 0.0), (1.0, 1.0, 1.0), 0.05)
    file = tmp_path / "box.glb"
    file.write_bytes(builder.to_glb(physics_static=False))
    monkeypatch.setattr(solid, "glb_path", lambda sha256: str(file))
    model = SimpleNamespace(sha256="x")
    with db.session() as s:
        # Cold-cache dry run must not write any cached medium GLB or lock file.
        cache_dir = tmp_path / "cache"
        cache_dir.mkdir()
        monkeypatch.setattr(solid.settings, "cache_dir", lambda: str(cache_dir))
        assert autoapprove._model_passes(s, model, False)
        assert list(cache_dir.iterdir()) == []
        assert autoapprove._model_passes(s, model, True)
        monkeypatch.setattr(
            health,
            "check_level",
            lambda full, med: [health.Finding(check="broken medium level", severity="fail", message="lost -X")],
        )
        assert autoapprove._model_passes(s, model, True) == ""
        monkeypatch.setattr(health, "check_level", lambda full, med: [])
        monkeypatch.setattr(
            shared_health,
            "bloat",
            lambda doc, binary, model=None: [
                health.Finding(check="many triangles", severity="warn", message="120,000 tris")
            ],
        )
        assert autoapprove._model_passes(s, model, True) == ""
        monkeypatch.setattr(shared_health, "bloat", lambda doc, binary, model=None: [])
        monkeypatch.setattr(
            health,
            "check_render",
            lambda full, med: [health.Finding(check="blank render", severity="fail", message="blank")],
        )
        assert autoapprove._model_passes(s, model, True) == ""


def test_scale_and_semantic_checks_gate_auto_approve(monkeypatch: pytest.MonkeyPatch) -> None:
    from strata_python.clients import models as sm

    from etch.models import Model

    builder = SceneBuilder()
    builder.define_material(MaterialSpec("m", "#888888"))
    builder.mesh(builder.add_node("box"), "m").add_beveled_box((0.0, 0.5, 0.0), (1.0, 1.0, 1.0), 0.05)
    glb = builder.to_glb(physics_static=False)
    with db.session() as s:
        mid = models.submit(s, name="lamp", variant="", category="object", source="test", key="lamp1", glb=glb)
        model = s.get_one(Model, mid)

        # Scale warning holds back real_size models.
        monkeypatch.setattr(
            health,
            "check_scale",
            lambda *a, **kw: [health.Finding(check="unexpected size", severity="warn", message="way too big")],
        )
        assert autoapprove._model_passes(s, model, True) == ""
        monkeypatch.setattr(health, "check_scale", lambda *a, **kw: [])

        # Cached semantic findings (fail or warn) block even when semantic=False, matching semantic=True.
        monkeypatch.setattr(
            health,
            "cached_semantic",
            lambda *a, **kw: [health.Finding(check="wrong object", severity="fail", message="not a lamp")],
        )
        assert autoapprove._model_passes(s, model, True, semantic=False) == ""
        monkeypatch.setattr(
            health,
            "cached_semantic",
            lambda *a, **kw: [health.Finding(check="wrong orientation", severity="warn", message="sideways")],
        )
        assert autoapprove._model_passes(s, model, True, semantic=False) == ""
        monkeypatch.setattr(health, "cached_semantic", lambda *a, **kw: None)

        # semantic=True rejects on VLM Unavailable, VLM finding, and approves when VLM is clean.
        def fail_down(*a: object, **kw: object) -> list[health.Finding]:
            raise sm.Unavailable("down")

        monkeypatch.setattr(health, "check_semantic", fail_down)
        assert autoapprove._model_passes(s, model, True, semantic=True) == ""
        monkeypatch.setattr(
            health,
            "check_semantic",
            lambda *a, **kw: [health.Finding(check="wrong orientation", severity="warn", message="sideways")],
        )
        assert autoapprove._model_passes(s, model, True, semantic=True) == ""
        monkeypatch.setattr(health, "check_semantic", lambda *a, **kw: [])
        assert "semantic" in autoapprove._model_passes(s, model, True, semantic=True)


def test_a_real_products_model_waits_for_a_person() -> None:
    builder = SceneBuilder()
    builder.define_material(MaterialSpec("m", "#888888"))
    builder.mesh(builder.add_node("box"), "m").add_beveled_box((0.0, 0.5, 0.0), (1.0, 1.0, 1.0), 0.05)
    glb = builder.to_glb(physics_static=False)
    with db.session() as s:
        made, bought = (
            models.submit(s, name=name, variant="", category="object", source="test", key=name, glb=glb)
            for name in ("lamp", "stool")
        )
        s.add(ModelProduct(asset_id=bought, source="abo", data={}))
        s.commit()
        assert [(p.kind, p.id) for p in autoapprove.sweep(s)] == [("model", made)]
