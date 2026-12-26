import io
import zipfile

import pytest
from shapes import a_pack, a_wav, reader
from strata_python.model3d import sound
from strata_python.model3d.export import Options

from etch import cli
from etch.solid import export, importer, library, sounds


@pytest.fixture
def car(db_session, taxonomy) -> int:
    importer.load(db_session, "shapes", a_pack(), reader())
    db_session.commit()
    return library.find(db_session, "car").id


def test_a_sound_is_of_the_thing_and_goes_out_with_the_export(db_session, car: int):
    first = sounds.add(db_session, car, "death", a_wav(), "made for a test", "CC0-1.0")
    assert sounds.add(db_session, car, "death", a_wav(), "made for a test", "CC0-1.0") == first
    (heard,) = library.detail(db_session, car).sounds
    assert (heard.action, heard.clip) == ("death", "")  # the car has no movements
    out = export.of_model(db_session, car, "md2", Options(name="", kind="player"))
    assert "players/car/death1.wav" in out.files
    assert export.of_model(db_session, car, "obj", Options(name="")).files
    sounds.remove(db_session, first)
    assert library.detail(db_session, car).sounds == []


@pytest.mark.parametrize(
    ("change", "why"),
    [
        ({"action": "zorkblat"}, "no sound action"),
        ({"at": -1}, "time"),
        ({"source": " "}, "where the sound came from"),
        ({"data": b"mp3"}, "not a WAV"),
    ],
)
def test_a_sound_that_cannot_be_kept_says_why(db_session, car: int, change: dict, why: str):
    args = {"action": "death", "data": a_wav(), "source": "test", "licence": "CC0-1.0", **change}
    with pytest.raises(ValueError, match=why):
        sounds.add(db_session, car, **args)


def test_a_movement_is_matched_by_its_name():
    assert sounds.animation.clip_for("walk", ["Armature|Cow_Walk"], {}) == 0


def test_a_sound_that_is_no_movement_does_not_break_its_model(db_session, car: int):
    sounds.add(db_session, car, "moo", a_wav(), "test", "CC0-1.0")
    db_session.commit()
    (heard,) = library.instance(db_session, car).sounds
    assert (heard.action, heard.clip) == ("moo", "")
    (matched,) = sounds.of_model(db_session, car, ["Walk", "Cow|Moo"])
    assert matched.clip == "Cow|Moo"


def test_the_server_serves_a_sound(stocked):
    from etch import db

    with db.session() as s:
        sound_id = sounds.add(s, 3, "pain", a_wav(), "test", "CC0-1.0")
        s.commit()
    got = stocked.get(f"/api/sounds/{sound_id}.wav")
    assert got.headers["content-type"] == "audio/wav"
    assert got.content == a_wav()
    assert stocked.get("/api/sounds/999.wav").status_code == 404
    assert stocked.get("/api/models/3").json()["sounds"][0]["id"] == sound_id
    zipped = stocked.get("/api/models/3/export", params={"kind": "player"})
    assert "players/car/pain25_1.wav" in zipfile.ZipFile(io.BytesIO(zipped.content)).namelist()


def test_the_commands_add_list_and_remove(db_env, taxonomy, tmp_path, capsys):
    from etch import db

    with db.session() as s:
        importer.load(s, "shapes", a_pack(), reader())
    (tmp_path / "a.wav").write_bytes(a_wav())
    add = ["models", "sound", "add", "car", "idle", str(tmp_path / "a.wav"), "--source", "test", "--licence", "CC0-1.0"]
    assert cli.main(add) == 0
    assert cli.main(["models", "sound", "list", "car"]) == 0
    assert "(no movement)" in capsys.readouterr().out
    assert cli.main(["models", "sound", "remove", "1"]) == 0
    assert cli.main(["models", "sound", "list", "car"]) == 0
    assert "(none)" in capsys.readouterr().out
    for bad in (
        ["models", "sound", "remove", "9"],
        ["models", "sound", "list", "nothing"],
        [*add[:4], "zorkblat", *add[5:]],
    ):
        with pytest.raises(SystemExit):
            cli.main(bad)


def test_the_export_keeps_each_sounds_time(db_session, car: int):
    sounds.add(db_session, car, "death", a_wav(), "test", "CC0-1.0")
    sounds.add(db_session, car, "death", a_wav(50), "test", "CC0-1.0")  # the other take at the start
    sounds.add(db_session, car, "death", a_wav(), "test", "CC0-1.0", at=1)
    takes = sounds.takes(db_session, car)["death"]
    lengths = [len(sound.read(take)[0]) for take in takes]
    assert lengths == [22150, 22150]  # one second, then the thud, in both takes
