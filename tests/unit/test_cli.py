import importlib
import json
from collections.abc import Callable
from contextlib import AbstractContextManager
from pathlib import Path

import pytest
from fastapi import FastAPI
from sample import Sample

from etch import cli
from etch.server import app as server_app


def test_doctor_success_and_missing_module(capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch):
    assert cli.main(["doctor"]) == 0
    assert "sqlalchemy" in capsys.readouterr().out

    real_import = importlib.import_module

    def fake_import(name: str):
        if name == "uvicorn":
            raise ImportError("no uvicorn")
        return real_import(name)

    monkeypatch.setattr(importlib, "import_module", fake_import)
    assert cli.main(["doctor"]) == 1
    assert "MISSING  uvicorn" in capsys.readouterr().out


def test_import_then_search_approve_and_unapprove(capsys: pytest.CaptureFixture[str], db_env: str, sample: Sample):
    args = ["import", "flashtap", str(sample.catalogue), "--noto", str(sample.noto), "--lucide", str(sample.lucide)]
    assert cli.main(args) == 0
    assert "5 pictures added (5 new concepts), 0 already there, skipped 1" in capsys.readouterr().out
    assert cli.main([*args, "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["already_there"] == 5

    assert cli.main(["search", "pet"]) == 0
    out = capsys.readouterr().out
    assert "cat" in out
    assert "dog" in out
    assert "elephant" not in out
    assert cli.main(["search", "--limit", "2"]) == 0
    assert "more: raise --limit above 2" in capsys.readouterr().out
    assert cli.main(["search", "zebra"]) == 0
    assert "no pictures found" in capsys.readouterr().out
    assert cli.main(["search", "pine", "--json", "--look", "lucide", "--status", "approved"]) == 0
    assert [p["name"] for p in json.loads(capsys.readouterr().out)["items"]] == ["pine tree"]

    assert cli.main(["unapprove", "1"]) == 0
    assert "#1 cat (noto) is now candidate" in capsys.readouterr().out
    assert cli.main(["approve", "1", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["status"] == "approved"
    with pytest.raises(SystemExit, match="There is no picture 99"):
        cli.main(["approve", "99"])


def test_import_refuses_what_it_cannot_read(db_env: str, sample: Sample, tmp_path: Path):
    with pytest.raises(SystemExit, match="Give at least one icon set"):
        cli.main(["import", "flashtap", str(sample.catalogue)])
    with pytest.raises(SystemExit, match="Cannot read"):
        cli.main(["import", "flashtap", str(tmp_path / "nope.json"), "--noto", str(sample.noto)])


def test_request_and_requests(capsys: pytest.CaptureFixture[str], db_env: str, sample: Sample):
    importing = [
        "import",
        "flashtap",
        str(sample.catalogue),
        "--noto",
        str(sample.noto),
        "--lucide",
        str(sample.lucide),
    ]
    assert cli.main(importing) == 0
    capsys.readouterr()
    assert cli.main(["requests"]) == 0
    assert "no requests yet" in capsys.readouterr().out
    assert cli.main(["request", "unicorn", "--note", "for a story"]) == 0
    assert "request #1 for 'unicorn': open" in capsys.readouterr().out
    assert cli.main(["request", "cat", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["state"] == "answered"
    assert cli.main(["requests"]) == 0
    assert "unicorn" in capsys.readouterr().out
    assert cli.main(["requests", "--json"]) == 0
    assert len(json.loads(capsys.readouterr().out)["items"]) == 2
    with pytest.raises(SystemExit, match="Say what the picture should show"):
        cli.main(["request", " "])


def test_set_serve_and_openapi_commands(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch, tmp_path: Path
):
    assert cli.main(["set", "default_look"]) == 0
    assert "default_look = noto" in capsys.readouterr().out
    assert cli.main(["set", "default_look", "lucide"]) == 0
    assert "default_look = lucide" in capsys.readouterr().out
    with pytest.raises(SystemExit, match="unknown setting"):
        cli.main(["set", "bad_key", "val"])

    called: list[list[str]] = []
    monkeypatch.setattr(server_app, "main", lambda argv: called.append(argv))
    assert cli.main(["serve", "--host", "0.0.0.0", "--port", "9000"]) == 0
    assert called == [["--host", "0.0.0.0", "--port", "9000"]]

    out = tmp_path / "openapi.json"
    assert cli.main(["openapi", "-o", str(out)]) == 0
    assert '"/api/pictures/facets"' in out.read_text(encoding="utf8")


def test_cli_reject_and_decision_history(capsys: pytest.CaptureFixture[str], db_env: str, sample: Sample):
    assert (
        cli.main(
            ["import", "flashtap", str(sample.catalogue), "--noto", str(sample.noto), "--lucide", str(sample.lucide)]
        )
        == 0
    )
    with pytest.raises(SystemExit, match="Only a waiting picture can be rejected"):
        cli.main(["reject", "1"])
    assert cli.main(["decisions", "1"]) == 0
    assert "no recorded decisions" in capsys.readouterr().out

    assert cli.main(["unapprove", "1"]) == 0
    with pytest.raises(SystemExit, match="500 characters"):
        cli.main(["reject", "1", "--note", "x" * 501])
    assert cli.main(["reject", "1", "--note", "Label overlap"]) == 0
    assert "#1 cat (noto) is now rejected" in capsys.readouterr().out
    assert cli.main(["decisions", "1", "--json"]) == 0
    events = json.loads(capsys.readouterr().out)
    assert [event["status"] for event in events] == ["candidate", "rejected"]
    assert events[-1]["actor"] == "operator"
    assert events[-1]["note"] == "Label overlap"
    assert cli.main(["decisions", "1"]) == 0
    assert "Label overlap" in capsys.readouterr().out

    assert cli.main(["unapprove", "1"]) == 0
    assert cli.main(["approve", "1", "--json"]) == 0
    capsys.readouterr()
    assert cli.main(["decisions", "1", "--json"]) == 0
    events = json.loads(capsys.readouterr().out)
    assert [event["status"] for event in events] == ["candidate", "rejected", "candidate", "approved"]
    with pytest.raises(SystemExit, match="There is no picture 99"):
        cli.main(["decisions", "99"])


def test_taxonomy_load_with_no_file_asks_strata_taxonomy(
    capsys: pytest.CaptureFixture[str],
    db_env: str,
    sample: Sample,
    live_app: Callable[..., AbstractContextManager[str]],
    monkeypatch: pytest.MonkeyPatch,
):
    cli.main(["import", "flashtap", str(sample.catalogue), "--noto", str(sample.noto), "--lucide", str(sample.lucide)])
    row = {"name": "dog", "heading": "dog", "subject_group": "animal"}
    dog = {"id": "1", "label": "dog", "fields": row, "meaning": "dog-n", "relation": "exact"}
    key = {"id": "k", "label": "spoon", "fields": {"group": "kitchen", "level": "1"}}
    lists = {"pictures": [dog], "words": [{**dog, "label": "hound", "fields": {}}], "key-concepts": [key]}
    app = FastAPI()

    @app.get("/api/v1/lists")
    def names() -> list[dict[str, object]]:
        return [{"name": n, "domain": "d", "items": 1, "version": "v7"} for n in lists]

    @app.get("/api/v1/lists/{name}")
    def one(name: str) -> dict[str, object]:
        return {"name": name, "version": "v7", "items": lists[name]}

    with live_app(app) as url:
        monkeypatch.setenv("STRATA_TAXONOMY_URL", url)
        capsys.readouterr()
        assert cli.main(["taxonomy", "load"]) == 0
        said = capsys.readouterr().out
        assert "taxonomy v7: 1 concepts updated" in said
        assert "1 everyday words find a picture by what they mean." in said
        assert cli.main(["taxonomy", "merge"]) == 0
        capsys.readouterr()
        assert cli.main(["taxonomy", "coverage"]) == 0
        assert "level 1: 0 of 1 covered\nmissing:\n  kitchen: spoon" in capsys.readouterr().out
        assert cli.main(["taxonomy", "coverage", "--level", "2", "--json"]) == 0
        assert json.loads(capsys.readouterr().out) == {"version": "v7", "levels": [], "missing": {}}
    monkeypatch.setenv("STRATA_TAXONOMY_URL", "http://127.0.0.1:1")
    monkeypatch.setattr("time.sleep", lambda s: None)
    with pytest.raises(SystemExit, match="is not reachable"):
        cli.main(["taxonomy", "load"])
    with pytest.raises(SystemExit, match="is not reachable"):
        cli.main(["taxonomy", "coverage"])


def test_taxonomy_load_command(capsys: pytest.CaptureFixture[str], db_env: str, sample: Sample, tmp_path: Path):
    cli.main(["import", "flashtap", str(sample.catalogue), "--noto", str(sample.noto), "--lucide", str(sample.lucide)])
    capsys.readouterr()
    f = tmp_path / "c.csv"
    f.write_text("name,heading,plural,subject_group\ncat,cat,cats,animal\nzebra,zebra,,animal\n", encoding="utf-8")
    assert cli.main(["taxonomy", "load", str(f), "--version", "t1"]) == 0
    out = capsys.readouterr().out
    assert "1 concepts updated" in out
    assert "match no concept (zebra)" in out
    assert "etch embed" in out
    assert cli.main(["taxonomy", "load", str(f), "--version", "t1", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["unchanged"] == 1
    with pytest.raises(SystemExit, match="Cannot read"):
        cli.main(["taxonomy", "load", str(tmp_path / "none.csv")])
