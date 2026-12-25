"""What a shared list of words has that no approved picture shows."""

from collections.abc import Callable
from contextlib import AbstractContextManager

import pytest
from fastapi import FastAPI
from sample import Sample, say
from sqlalchemy import select
from sqlalchemy.orm import Session
from strata_python.clients.taxonomy import TaxonomyClient

from etch import cli
from etch.importer import import_flashtap
from etch.models import Picture
from etch.taxonomy import missing


def _item(word: str, meaning: str, group: str, level: str) -> dict[str, object]:
    fields = {"group": group, "level": level}
    return {"id": word, "label": word, "meaning": meaning, "relation": "exact", "fields": fields}


def test_what_the_library_should_show_and_does_not(
    db_session: Session,
    sample: Sample,
    live_app: Callable[..., AbstractContextManager[str]],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
):
    import_flashtap(db_session, sample.catalogue, {"noto": sample.noto, "lucide": sample.lucide})
    say(db_session, "dog", meaning="dog-n")
    app = FastAPI()

    @app.get("/api/v1/lists/key-concepts")
    def wanted() -> dict[str, object]:
        items = [
            _item("puppy", "puppy-n", "animals", "1"),
            _item("hound", "dog-n", "animals", "1"),  # the dog's picture means this
            _item("cat", "cat-n", "animals", "2"),  # the cat has no meaning, so its name counts
            _item("knee", "knee-n", "body", "3"),
        ]
        return {"name": "key-concepts", "version": "v1", "items": items, "meanings": {}}

    with live_app(app) as url:
        wanted_list = TaxonomyClient(url).word_list("key-concepts")

        def gaps(group: str = "", level: int = 0) -> list[str]:
            return [m.word for m in missing(db_session, wanted_list, group=group, level=level).missing]

        assert gaps() == ["puppy", "knee"]
        assert (gaps(level=2), gaps(group="body")) == (["puppy"], ["knee"])
        for p in db_session.scalars(select(Picture)):
            p.status = "candidate"
        db_session.commit()
        assert gaps() == ["puppy", "hound", "cat", "knee"]  # a picture nobody has approved shows nothing yet

        monkeypatch.setenv("STRATA_TAXONOMY_URL", url)
        assert cli.main(["taxonomy", "missing", "--group", "body"]) == 0
        assert capsys.readouterr().out == "1 of the 1 on key-concepts have no approved picture.\n  body (1): knee\n"
        with pytest.raises(SystemExit):
            cli.main(["taxonomy", "missing", "--list", "nope"])
