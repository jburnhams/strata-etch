"""Fixtures both suites share. Most come from the strata-python pytest plugin, configured in pyproject.toml: a fresh
home and settings folder for every test (`isolated_env`), no outbound network, `http_server` and `live_app` for real
HTTP, the `fake_*` last-resort doubles, the `integration` marker under tests/integration, and, because the app
declares its database (`[tool.strata-db]`), `db_session`, `db_engine`, `db_url` and `db_env` on a freshly migrated
SQLite copy (or a throwaway Postgres with `--pg`). The sample catalogue and icon sets are in tests/utils/sample.py."""

import json
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sample import Sample, write_sample
from shapes import a_pack, reader
from sqlalchemy.orm import Session
from strata_python.clients.taxonomy import Place
from strata_python.clients.taxonomy_memory import MemoryTaxonomy

# strata-taxonomy's places, as it serves them (a copy of its data).
PLACES = tuple(
    Place.from_json({"name": p["preferred"][0], **p})
    for p in json.loads((Path(__file__).parent / "utils" / "places.json").read_text(encoding="utf-8"))["places"]
    if p["preferred"]
)


@pytest.fixture(autouse=True)
def taxonomy(monkeypatch: pytest.MonkeyPatch) -> Iterator[MemoryTaxonomy]:
    """An empty strata-taxonomy for each test, in this process and over HTTP for a command run as a subprocess."""
    from etch.words import VOCABULARY

    memory = MemoryTaxonomy()
    memory.listed = PLACES
    before = VOCABULARY.client
    VOCABULARY.use(memory)
    with memory.serve() as url:
        monkeypatch.setenv("STRATA_TAXONOMY_URL", url)
        yield memory
    VOCABULARY.use(before)


@pytest.fixture
def client(db_env: str) -> Iterator[TestClient]:
    """The HTTP API on a fresh migrated test database. Used as a context manager so the server's lifespan runs, as
    under uvicorn: the engine is disposed when the test ends (a SQLite file left open cannot be removed on Windows)."""
    from etch.server.app import create_app

    with TestClient(create_app()) as c:
        yield c


@pytest.fixture
def stocked(client: TestClient) -> TestClient:
    """`client` over a library holding `shapes.a_pack()`: ids 1 to 4 are carrot, carrot (chopped), car and car (estate)."""
    from etch import db
    from etch.solid import importer

    with db.session() as s:
        assert importer.load(s, "shapes", a_pack(), reader()).skipped == []
    return client


@pytest.fixture
def library_db(db_session: Session) -> Session:
    """`db_session` holding the same four models."""
    from etch.solid import importer

    assert importer.load(db_session, "shapes", a_pack(), reader()).skipped == []
    return db_session


@pytest.fixture
def sample(tmp_path: Path) -> Sample:
    """The sample catalogue and icon sets, as files in the test's own folder."""
    return write_sample(tmp_path)


@pytest.fixture
def library(db_session: Session, sample: Sample) -> Session:
    """`db_session` with the sample imported: five pictures (four noto, one lucide), all approved, as an import leaves them."""
    from etch.importer import import_flashtap

    import_flashtap(db_session, sample.catalogue, {"noto": sample.noto, "lucide": sample.lucide})
    return db_session
