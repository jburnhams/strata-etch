import io
import zipfile

import numpy as np
import pytest
from shapes import a_pack, reader
from strata_python.model3d import md2, pcx
from strata_python.model3d.export import Options

from etch import settings
from etch.solid import export, importer, library


@pytest.fixture
def car(db_session, taxonomy) -> int:
    importer.load(db_session, "shapes", a_pack(), reader())
    db_session.commit()
    return library.find(db_session, "car").id


def test_a_model_goes_out_under_its_own_name(db_session, car: int):
    out = export.of_model(db_session, car, "md2", Options(name="", kind="player"))
    assert len(md2.read(out.files["players/car/tris.md2"]).names) == 198
    assert any("own palette" in n for n in out.notes)


def test_the_palette_setting_is_used_for_quake(db_session, car: int, tmp_path):
    path = tmp_path / "colormap.pcx"
    path.write_bytes(pcx.write(np.zeros((2, 2), np.uint8), bytes(range(256)) * 3))
    settings.SETTINGS.save({"quake2_palette": str(path)})
    out = export.of_model(db_session, car, "md2", Options(name="c"))
    assert not any("own palette" in n for n in out.notes)
    assert export.of_model(db_session, car, "obj", Options(name="c")).files
    settings.SETTINGS.save({"quake2_palette": str(tmp_path / "gone.pcx")})
    with pytest.raises(ValueError, match="cannot be read"):
        export.of_model(db_session, car, "md2", Options(name="c"))


@pytest.mark.parametrize(
    ("words", "folder"), [("car ", "car"), ("flag: France", "flag-france"), ("é", "model"), ("a" * 40, "a" * 24)]
)
def test_a_folder_name_is_made_from_the_words(words: str, folder: str):
    assert export.slug(words) == folder


def test_the_server_answers_with_a_zip(stocked):
    client, car = stocked, 3
    got = client.get(f"/api/models/{car}/export", params={"kind": "monster"})
    assert got.headers["content-disposition"] == 'attachment; filename="car-monster.zip"'
    assert "models/monsters/car/tris.md2" in zipfile.ZipFile(io.BytesIO(got.content)).namelist()
    named = client.get("/api/v1/models/car/export", params={"format": "obj"})
    assert named.headers["content-disposition"] == 'attachment; filename="car-obj.zip"'
    player = client.get(f"/api/models/{car}/export", params={"kind": "player"})
    assert player.headers["content-disposition"] == 'attachment; filename="car-player.zip"'
    assert "car.obj" in zipfile.ZipFile(io.BytesIO(named.content)).namelist()
    assert client.get(f"/api/models/{car}/export", params={"format": "fbx"}).status_code == 400
    assert client.get("/api/models/999/export").status_code == 404
