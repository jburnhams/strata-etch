"""strata-threedee's library brought into Etch: its records (as its own migrations made them) and its files."""

import datetime
from pathlib import Path

import pytest
from shapes import a_pack, a_wav, reader
from sqlalchemy import Boolean, Column, DateTime, Float, Integer, MetaData, String, Table, create_engine, select, update
from strata_python.files import BlobStore

from etch import cli, settings
from etch.models import Concept, Model, Pack, PictureDecision, Sound
from etch.solid import adopt, importer

WHEN = datetime.datetime(2026, 12, 20, 9, 30, tzinfo=datetime.UTC)


def _table(meta: MetaData, name: str, **columns: type) -> Table:
    return Table(name, meta, Column("id", Integer, primary_key=True), *(Column(k, v) for k, v in columns.items()))


class Old:
    """A strata-threedee library in `folder`: one approved car with a decision and a sound."""

    def __init__(self, folder: Path) -> None:
        self.url = f"sqlite:///{folder / 'threedee.db'}"
        self.files = str(folder / "models")
        store = BlobStore(self.files)
        self.glb = store.put(b"a car", ".glb")
        self.wav = store.put(a_wav(), ".wav")
        meta = MetaData()
        text = String
        _table(meta, "packs", slug=text, title=text, author=text, licence=text, home=text, revision=text)
        _table(meta, "concepts", ref=Integer)
        _table(
            meta, "models", concept_id=Integer, status=text, tags=text, preferred=Boolean, source_ref=text,
            created=DateTime, decided=DateTime, pack_id=Integer, sha256=text, author=text, source=text,
            size_bytes=Integer, triangles=Integer, width=Float, height=Float, depth=Float, real_size=Boolean,
        )  # fmt: skip
        _table(meta, "decisions", asset_id=Integer, status=text, note=text, actor=text, created=DateTime)
        _table(meta, "sounds", concept_id=Integer, action=text, at=Float, sha256=text, source=text, licence=text)
        self.tables = meta.tables
        self.engine = create_engine(self.url)
        meta.create_all(self.engine)
        with self.engine.begin() as c:
            c.execute(
                meta.tables["packs"].insert(),
                {
                    "id": 1,
                    "slug": "old",
                    "title": "Old",
                    "author": "A",
                    "licence": "CC0-1.0",
                    "home": "h",
                    "revision": "r",
                },
            )
            c.execute(meta.tables["concepts"].insert(), {"id": 9, "ref": 4242})
            c.execute(
                meta.tables["models"].insert(),
                {
                    "id": 7, "concept_id": 9, "status": "approved", "tags": "red", "preferred": True, "source_ref": "car.glb", "created": WHEN,
                    "decided": WHEN, "pack_id": 1, "sha256": self.glb, "author": "A", "source": "s", "size_bytes": 5, "triangles": 1,
                    "width": 1.0, "height": 2.0, "depth": 3.0, "real_size": True,
                },
            )  # fmt: skip
            c.execute(
                meta.tables["decisions"].insert(),
                {"id": 1, "asset_id": 7, "status": "approved", "note": "good", "actor": "operator", "created": WHEN},
            )
            c.execute(
                meta.tables["sounds"].insert(),
                {
                    "id": 1,
                    "concept_id": 9,
                    "action": "death",
                    "at": 0.5,
                    "sha256": self.wav,
                    "source": "s",
                    "licence": "CC0-1.0",
                },
            )

    def change(self, table: str, **values: object) -> None:
        with self.engine.begin() as c:
            c.execute(update(self.tables[table]).values(**values))


@pytest.fixture
def old(tmp_path: Path):
    made = Old(tmp_path)
    yield made
    made.engine.dispose()


def test_everything_comes_across_once_and_keeps_its_old_number(db_session, old: Old):
    r = adopt.adopt(db_session, old.url, old.files)
    assert (r.added, r.updated, r.decisions, r.sounds, r.files, r.missing) == (1, 0, 1, 1, 2, [])
    m = db_session.scalar(select(Model))
    assert (m.legacy_id, m.status, m.tags, m.preferred, m.source_ref, m.origin) == (
        7,
        "approved",
        "red",
        True,
        "car.glb",
        "imported",
    )
    assert db_session.get(Concept, m.concept_id).ref == 4242
    assert db_session.get(Pack, m.pack_id).slug == "old"
    assert settings.model_files().read(m.sha256, ".glb") == b"a car"
    assert db_session.scalar(select(PictureDecision)).asset_id == m.id
    adopted_sound = db_session.scalar(select(Sound))
    assert (adopted_sound.concept_id, adopted_sound.status) == (m.concept_id, "approved")
    again = adopt.adopt(db_session, old.url, old.files)
    assert (again.added, again.updated, again.decisions, again.sounds, again.files) == (0, 0, 0, 0, 0)


def test_a_later_decision_there_is_taken_on_the_next_run(db_session, old: Old):
    adopt.adopt(db_session, old.url, old.files)
    old.change("models", status="rejected", preferred=False)
    assert adopt.adopt(db_session, old.url, old.files).updated == 1
    m = db_session.scalar(select(Model))
    assert (m.status, m.preferred) == ("rejected", False)


def test_a_model_etch_had_already_imported_is_the_same_model(db_session, taxonomy, old: Old):
    importer.load(db_session, "shapes", a_pack(), reader())
    here = db_session.scalars(select(Model)).first()
    old.change("packs", slug="shapes")
    old.change("models", source_ref=here.source_ref, sha256=here.sha256, status="rejected")
    BlobStore(old.files).put(settings.model_files().read(here.sha256, ".glb"), ".glb")
    count = len(db_session.scalars(select(Model)).all())
    r = adopt.adopt(db_session, old.url, old.files)
    assert (r.added, r.updated) == (0, 1)
    assert (here.legacy_id, here.status) == (7, "rejected")
    assert len(db_session.scalars(select(Model)).all()) == count


def test_a_missing_or_wrong_file_is_said(db_session, old: Old):
    Path(BlobStore(old.files).path(old.wav, ".wav")).unlink()
    Path(BlobStore(old.files).path(old.glb, ".glb")).write_bytes(b"not the car")
    with pytest.raises(ValueError, match="not the file"):
        adopt.adopt(db_session, old.url, old.files)
    Path(BlobStore(old.files).path(old.glb, ".glb")).unlink()
    r = adopt.adopt(db_session, old.url, old.files)
    assert [Path(p).suffix for p in r.missing] == [".glb", ".wav"]


def test_the_command_reads_the_old_apps_home_and_can_only_look(db_env, old: Old, tmp_path: Path, monkeypatch, capsys):
    for name in ("THREEDEE_DATABASE_URL", "STRATA_DB_URL"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("THREEDEE_HOME", str(tmp_path))
    assert cli.main(["models", "adopt", "--dry-run"]) == 0
    assert "1 models would be added" in capsys.readouterr().out
    assert cli.main(["models", "adopt"]) == 0
    assert "1 models added" in capsys.readouterr().out
    Path(BlobStore(old.files).path(old.wav, ".wav")).unlink()
    Path(settings.model_files().path(old.wav, ".wav")).unlink()
    assert cli.main(["models", "adopt", "--from", old.url, "--files", old.files]) == 1
    assert "missing" in capsys.readouterr().err
