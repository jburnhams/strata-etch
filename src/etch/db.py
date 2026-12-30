"""Where the records are. `STRATA_DB_URL` or `ETCH_DATABASE_URL` names a database (the shared Postgres in a deployment);
with neither, a SQLite file in the app's home folder (`~/.etch/etch.db`, moved with ETCH_HOME), so a checkout runs with
nothing to set up. The server opens it through `strata_python.db.web.add_database`; the CLI through `session()`."""

from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path

from sqlalchemy import inspect, make_url
from sqlalchemy.orm import Session
from strata_python.db import Project, local_url
from strata_python.db.config import url_for
from strata_python.db.engine import connect

from etch import settings

# Found by walking up from this file to src/etch/strata-db.toml, so an installed wheel finds it too.
PROJECT = Project.load(__file__)


def default_url() -> str:
    """The SQLite fallback, read each time it is needed, so a test's or a run's ETCH_HOME is followed."""
    return local_url(settings.SETTINGS)


@contextmanager
def peek() -> Generator[Session | None]:
    """A session for only looking: nothing is created or migrated. None where there is no database with packs yet."""
    url = url_for(PROJECT.app, PROJECT.schema, default=default_url())
    if url.startswith("sqlite") and not Path(make_url(url).database or "").exists():
        yield None
        return
    engine = connect(url)
    try:
        if not inspect(engine).has_table("packs"):
            yield None
            return
        with Session(engine) as s:
            yield s
    finally:
        engine.dispose()


@contextmanager
def session() -> Generator[Session]:
    """A session on the migrated database, for one CLI command (the server keeps one engine for its life instead)."""
    engine = PROJECT.open(default=default_url())
    try:
        with Session(engine) as s:
            yield s
    finally:
        engine.dispose()
