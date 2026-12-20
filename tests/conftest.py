"""Fixtures both suites share. Most come from the strata-python pytest plugin, configured in pyproject.toml: a fresh
home and settings folder for every test (`isolated_env`), no outbound network, `http_server` and `live_app` for real
HTTP, the `fake_*` last-resort doubles, the `integration` marker under tests/integration, and, because the app
declares its database (`[tool.strata-db]`), `db_session`, `db_engine`, `db_url` and `db_env` on a freshly migrated
SQLite copy (or a throwaway Postgres with `--pg`). The sample catalogue and icon sets are in tests/utils/sample.py."""

from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sample import Sample, write_sample
from sqlalchemy.orm import Session


@pytest.fixture
def client(db_env: str) -> Iterator[TestClient]:
    """The HTTP API on a fresh migrated test database. Used as a context manager so the server's lifespan runs, as
    under uvicorn: the engine is disposed when the test ends (a SQLite file left open cannot be removed on Windows)."""
    from etch.server.app import create_app

    with TestClient(create_app()) as c:
        yield c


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
