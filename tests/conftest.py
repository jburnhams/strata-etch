"""Fixtures both suites share. Most come from the strata-python pytest plugin, configured in pyproject.toml: a fresh
home and settings folder for every test (`isolated_env`), no outbound network, `http_server` and `live_app` for real
HTTP, the `fake_*` last-resort doubles, the `integration` marker under tests/integration, and, because the app
declares its database (`[tool.strata-db]`), `db_session`, `db_engine`, `db_url` and `db_env` on a freshly migrated
SQLite copy (or a throwaway Postgres with `--pg`). The sample catalogue and icon sets are in tests/utils/sample.py."""

import contextlib
import json
import threading
import urllib.parse
from collections.abc import Generator, Iterator
from dataclasses import asdict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sample import Sample, write_sample
from shapes import a_pack, reader
from sqlalchemy.orm import Session
from strata_python.clients.taxonomy import ConceptName, ListItem, Material, Place, Rejected, WordList
from strata_python.clients.taxonomy_memory import MemoryTaxonomy
from strata_python.model3d import animation

# strata-taxonomy's places, as it serves them (a copy of its data).
PLACES = tuple(
    Place.from_json({"name": p["preferred"][0], **p})
    for p in json.loads((Path(__file__).parent / "utils" / "places.json").read_text(encoding="utf-8"))["places"]
    if p["preferred"]
)

_FAMILIES = {
    "idle": "locomotion",
    "walk": "locomotion",
    "run": "locomotion",
    "jump": "locomotion",
    "crouch": "locomotion",
    "attack": "interaction",
    "pain": "vocalisation",
    "death": "vocalisation",
}


def default_sound_actions() -> WordList:
    """The 8 animation actions plus game/animal sound actions matching taxonomies' `sound-actions.csv`."""
    entries: list[tuple[str, str, str, str]] = [
        (a, a, _FAMILIES.get(a, "interaction"), "") for a in animation.ACTIONS
    ] + [
        ("moo", "moo", "vocalisation", "low"),
        ("quack", "quack", "vocalisation", ""),
        ("bark", "bark", "vocalisation", "woof"),
        ("croak", "croak", "vocalisation", "ribbit"),
        ("bounce", "bounce", "impact", "boing rebound"),
        ("pop", "pop", "impact", "burst"),
        ("splash", "splash", "impact", "splatter"),
        ("merge", "merge", "interaction", "combine"),
        ("chime", "chime", "music", "ding"),
        ("celebrate", "celebrate", "music", "fanfare win"),
    ]
    return WordList(
        name="sound-actions",
        version="test-v1",
        items=tuple(
            ListItem(
                id=aid,
                label=word,
                status="candidate",
                fields={"id": aid, "word": word, "family": family, "aliases": aliases, "audioset_id": ""},
            )
            for aid, word, family, aliases in entries
        ),
        meanings={},
    )


class TestTaxonomy(MemoryTaxonomy):
    """`MemoryTaxonomy` with `word_lists` served in-process and over HTTP (`GET /api/v1/lists/<name>`)."""

    def __init__(self) -> None:
        super().__init__()
        self.listed = PLACES
        self.made_of: tuple[Material, ...] = ()
        self.word_lists: dict[str, WordList] = {"sound-actions": default_sound_actions()}

    def materials(self, family: str = "") -> tuple[Material, ...]:
        return tuple(m for m in self.made_of if not family or m.family == family)

    def word_list(self, name: str) -> WordList:
        self.concepts_version()
        if name not in self.word_lists:
            raise Rejected(404, f"There is no list called {name}.")
        return self.word_lists[name]

    @contextlib.contextmanager
    def serve(self) -> Generator[str]:
        memory = self

        class Handler(BaseHTTPRequestHandler):
            def _answer(self, value: Any, status: int = 200) -> None:
                body = json.dumps(value).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self) -> None:
                path = self.path.split("?", 1)[0]
                if path == "/api/v1/concepts/version":
                    return self._answer({"version": memory.number})
                if path == "/api/v1/concepts":
                    book = memory.concepts()
                    return self._answer({"version": book.version, "concepts": [asdict(c) for c in book.concepts]})
                if path == "/api/v1/materials":
                    return self._answer([asdict(m) for m in memory.materials()])
                if path == "/api/v1/colours":
                    return self._answer([asdict(c) for c in memory.colours()])
                if path == "/api/v1/places":
                    return self._answer([asdict(p) for p in memory.places()])
                if path.startswith("/api/v1/lists/"):
                    name = urllib.parse.unquote(path.removeprefix("/api/v1/lists/"))
                    try:
                        wl = memory.word_list(name)
                    except Rejected as e:
                        return self._answer({"detail": str(e)}, status=404)
                    return self._answer(
                        {
                            "name": wl.name,
                            "version": wl.version,
                            "items": [
                                {
                                    "id": i.id,
                                    "label": i.label,
                                    "status": i.status,
                                    "names": [{"kind": k, "text": t} for k, t in i.names],
                                    "fields": dict(i.fields),
                                    "meaning": i.meaning,
                                    "relation": i.relation,
                                    "also": list(i.also),
                                }
                                for i in wl.items
                            ],
                            "meanings": {},
                        }
                    )
                return self.send_error(404)

            def do_POST(self) -> None:
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                if self.path == "/api/v1/understand":
                    return self._answer(asdict(memory.understand(body.pop("request"), **body)))
                parts = self.path.strip("/").split("/")[3:]
                if not parts:
                    names = [ConceptName(**n) for n in body.pop("names", [])]
                    made = memory.ensure_concept(body.pop("name"), names=names, **body)
                    return self._answer({"concept": asdict(made.concept), "tags": made.tags, "created": made.created})
                if parts[1:] == ["names"]:
                    return self._answer(asdict(memory.add_concept_name(int(parts[0]), ConceptName(**body))))
                if parts[1:] == ["merge"]:
                    return self._answer(asdict(memory.merge_concepts(int(parts[0]), body["other"], body["tags"])))
                return self.send_error(404)

            def do_PATCH(self) -> None:
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                self._answer(asdict(memory.change_concept(int(self.path.rsplit("/", 1)[1]), **body)))

            def log_message(self, format: str, *args: Any) -> None:
                pass

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_address[1]}"
        finally:
            server.shutdown()
            server.server_close()
            thread.join()


@pytest.fixture(autouse=True)
def taxonomy(monkeypatch: pytest.MonkeyPatch) -> Iterator[TestTaxonomy]:
    """An empty strata-taxonomy for each test, in this process and over HTTP for a command run as a subprocess."""
    from etch import colours
    from etch.words import VOCABULARY, reset_sound_actions_cache

    memory = TestTaxonomy()
    before = VOCABULARY.client
    VOCABULARY.use(memory)
    reset_sound_actions_cache()
    colours.clear_names_cache()
    with memory.serve() as url:
        monkeypatch.setenv("STRATA_TAXONOMY_URL", url)
        yield memory
    VOCABULARY.use(before)
    reset_sound_actions_cache()
    colours.clear_names_cache()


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
