"""`etch models ...`: strata-threedee's commands, ported."""

import json
from pathlib import Path

import pytest
from shapes import a_pack, pack_files

from etch import cli
from etch.solid import health, importer


@pytest.fixture
def checkout(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, db_env: str) -> str:
    """A checkout of the test pack, which is the only pack there is."""
    monkeypatch.setattr(importer, "packs", lambda **_: {"shapes": a_pack()})
    folder = tmp_path / "checkout" / "models"
    folder.mkdir(parents=True)
    for name, data in pack_files().items():
        (folder / name).write_bytes(data)
    return str(tmp_path / "checkout")


def test_packs_are_listed(capsys: pytest.CaptureFixture[str]):
    assert cli.main(["models", "packs"]) == 0
    assert "KayKit Furniture Bits, by Kay Lousberg" in capsys.readouterr().out


def test_import_then_find_and_take_a_model(checkout: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]):
    assert cli.main(["models", "search"]) == 0
    assert "(none)" in capsys.readouterr().out
    assert cli.main(["models", "import", "shapes", "--folder", checkout]) == 0
    assert "shapes: 4 added, 0 replaced, 0 already there" in capsys.readouterr().out
    assert cli.main(["models", "search", "chopped", "carrot"]) == 0
    assert "#2    carrot (chopped)" in capsys.readouterr().out
    assert cli.main(["models", "get", "estate car"]) == 0
    assert json.loads(capsys.readouterr().out)["id"] == 4
    out = tmp_path / "car.glb"
    assert cli.main(["models", "get", "car", "-o", str(out)]) == 0
    assert out.read_bytes()[:4] == b"glTF"
    with pytest.raises(SystemExit, match="no model of 'apple'"):
        cli.main(["models", "get", "apple"])


def test_import_says_what_it_could_not_do(checkout: str, capsys: pytest.CaptureFixture[str]):
    (Path(checkout) / "models" / "car.gltf").write_bytes(b"{}")
    assert cli.main(["models", "import", "--folder", checkout]) == 1
    assert "skipped car: The model has no triangles to draw." in capsys.readouterr().err
    with pytest.raises(SystemExit, match="no pack 'nope'; the packs are shapes"):
        cli.main(["models", "import", "nope"])


def test_check_reports_faults_and_fails_only_for_the_serious(
    checkout: str, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
):
    assert cli.main(["models", "import", "shapes", "--folder", checkout]) == 0
    capsys.readouterr()
    assert cli.main(["models", "check", "--waste"]) == 0
    assert "4 models checked, 0 failed" in capsys.readouterr().out
    bad = health.Finding(check="inside out", severity="fail", message="Faces point inwards.")
    monkeypatch.setattr(health, "check", lambda data, **kw: [bad])
    assert cli.main(["models", "check", "shapes"]) == 1
    out = capsys.readouterr().out
    assert "fail inside out: Faces point inwards." in out
    assert "4 models checked, 4 failed" in out

    # Medium-only failure fails exit status, and --looks / --render / --semantic wire through.
    monkeypatch.setattr(health, "check", lambda data, **kw: [])
    med_bad = health.Finding(check="broken medium level", severity="fail", message="lost -X")
    monkeypatch.setattr(health, "check_level", lambda _full, _med: [med_bad])
    looks_warn = health.Finding(check="bloated light preview", severity="warn", message="light > medium")
    monkeypatch.setattr(health, "check_looks", lambda _: [looks_warn])
    render_bad = health.Finding(check="visual LOD mismatch", severity="fail", message="hole on back")
    monkeypatch.setattr(health, "check_render", lambda _full, _med: [render_bad])
    sem_warn = health.Finding(check="wrong orientation", severity="warn", message="sideways")
    monkeypatch.setattr(health, "check_semantic", lambda *a, **kw: [sem_warn])
    assert cli.main(["models", "check", "--looks", "--render", "--semantic", "shapes"]) == 1
    out2 = capsys.readouterr().out
    assert "fail broken medium level: lost -X" in out2
    assert "warn bloated light preview: light > medium" in out2
    assert "fail visual LOD mismatch: hole on back" in out2
    assert "warn wrong orientation: sideways" in out2

    from strata_python.clients import models as sm

    def fail_down(*a: object, **kw: object) -> list[health.Finding]:
        raise sm.Unavailable("down")

    monkeypatch.setattr(health, "check_semantic", fail_down)
    with pytest.raises(SystemExit, match="strata-models is not reachable"):
        cli.main(["models", "check", "--semantic", "shapes"])

    # JobFailed / ValueError records a failure for that model without stopping remaining checks.
    calls = 0

    def fail_once(*a: object, **kw: object) -> list[health.Finding]:
        nonlocal calls
        calls += 1
        if calls == 1:
            raise sm.JobFailed("bad vlm job")
        if calls == 2:
            raise ValueError("malformed verdict")
        return []

    monkeypatch.setattr(health, "check_level", lambda _full, _med: [])
    monkeypatch.setattr(health, "check_render", lambda _full, _med: [])
    monkeypatch.setattr(health, "check_semantic", fail_once)
    assert cli.main(["models", "check", "--semantic", "shapes"]) == 1
    captured = capsys.readouterr()
    assert calls == 4
    assert "bad vlm job" in captured.err
    assert "malformed verdict" in captured.err
    assert "4 models checked, 2 failed" in captured.out


def test_auto_approve_semantic_flag(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    from etch import autoapprove

    seen: list[tuple[bool, bool]] = []

    def fake_sweep(_db: object, *, apply: bool = True, semantic: bool = False) -> list[autoapprove.Passed]:
        seen.append((apply, semantic))
        return []

    monkeypatch.setattr(autoapprove, "sweep", fake_sweep)
    assert cli.main(["auto-approve", "--dry-run", "--semantic"]) == 0
    assert seen == [(False, True)]
    assert "0 would be approved" in capsys.readouterr().out


def test_a_folder_is_one_packs(monkeypatch: pytest.MonkeyPatch):
    with pytest.raises(SystemExit, match="name the one pack"):
        cli.main(["models", "import", "--folder", "."])


def test_import_reads_github_unless_told_otherwise(checkout: str, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(importer, "from_github", lambda m: importer.from_folder(m, checkout))
    assert cli.main(["models", "import"]) == 0


def test_a_model_is_written_out_for_quake(checkout: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]):
    assert cli.main(["models", "import", "shapes", "--folder", checkout]) == 0
    assert cli.main(["models", "export", "car", "--kind", "player", "-o", str(tmp_path / "baseq2")]) == 0
    assert (tmp_path / "baseq2" / "players" / "car" / "tris.md2").is_file()
    assert "198 frames" in capsys.readouterr().out
    out = tmp_path / "car.zip"
    assert cli.main(["models", "export", "car", "--format", "obj", "--as", "beetle", "-o", str(out)]) == 0
    assert out.is_file()
    # Matched on what was said, so a flag the parser stopped knowing cannot pass as a refusal.
    for wrong, said in (
        (["apple"], "apple"),
        (["car", "--clip", "run"], "--clip"),
        (["car", "--clip", "run=Fly"], "Fly"),
        (["car", "--like", "gone.md2"], "gone.md2"),
    ):
        capsys.readouterr()
        with pytest.raises(SystemExit) as stopped:
            cli.main(["models", "export", *wrong, "-o", str(out)])
        refusal = f"{stopped.value}{capsys.readouterr().err}"
        assert said in refusal
        assert "unrecognized arguments" not in refusal


def test_a_picture_in_a_look(checkout: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.delenv("ETCH_BLENDER_PYTHON", raising=False)
    assert cli.main(["models", "import", "shapes", "--folder", checkout]) == 0
    out = tmp_path / "car.png"
    assert cli.main(["models", "still", "car", "--look", "flat", "-o", str(out)]) == 0
    assert out.read_bytes()[:4] == b"\x89PNG"
    with pytest.raises(SystemExit, match="Blender"):
        cli.main(["models", "still", "car", "--look", "realistic", "-o", str(out)])


def test_seed_taxonomy_cli(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]):
    from strata_python.client import Rejected, Unavailable

    from etch.solid import real

    monkeypatch.setattr(
        real,
        "seed_taxonomy_sizes",
        lambda client, **kw: real.SeedReport(
            matched=2, seeded=1, skipped_measured=1, skipped_wildcards=1, missing=["x"]
        ),
    )
    assert cli.main(["models", "seed-taxonomy"]) == 0
    assert "would seed 1 world records" in capsys.readouterr().out
    assert cli.main(["models", "seed-taxonomy", "--apply"]) == 0
    assert "seeded 1 world records" in capsys.readouterr().out

    def fail_down(*_a: object, **_kw: object) -> real.SeedReport:
        raise Unavailable("down")

    monkeypatch.setattr(real, "seed_taxonomy_sizes", fail_down)
    with pytest.raises(SystemExit, match="is unavailable"):
        cli.main(["models", "seed-taxonomy"])

    def fail_rejected(*_a: object, **_kw: object) -> real.SeedReport:
        raise Rejected(400, "bad")

    monkeypatch.setattr(real, "seed_taxonomy_sizes", fail_rejected)
    with pytest.raises(SystemExit, match="rejected sizes"):
        cli.main(["models", "seed-taxonomy"])
