"""Countries by name and code, and the flag import against a real local server standing in for Wikidata and Commons."""

import urllib.parse
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session
from strata_python import http_server as hs
from strata_python.http import Http

from etch import cli, db, flags, library, places

FRANCE_SVG = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 3 2"><path fill="#00f" d="M0 0h3v2H0z"/></svg>'
BAD_SVG = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 3 2"><script>1</script></svg>'


@pytest.mark.parametrize(
    ("query", "iso2"),
    [("France", "FR"), ("fr", "FR"), ("FRA", "FR"), ("the Gambia", "GM"), ("flag of Holland", "NL"), ("UK", "GB"),
     ("Côte d'Ivoire", "CI"), ("Burma", "MM"), ("Niger", "NE")],
)  # fmt: skip
def test_a_country_is_found_by_name_or_code(query: str, iso2: str) -> None:
    assert places.find(query).iso2 == iso2


def test_a_home_nation_is_a_country_and_an_unknown_word_is_not() -> None:
    assert places.find("Wales").type == "constituent country"
    with pytest.raises(KeyError):
        places.find("Narnia")
    with pytest.raises(ValueError, match="say which"):
        places.find("Congo")
    assert len(flags.wanted()) == 193
    assert len(flags.wanted(observers=True)) == 195


def _serve(server: hs.ScriptedServer, files: dict[str, tuple[str, str]]) -> None:
    """`files`: Wikidata id to (file name, SVG)."""

    rows = [
        {"c": {"value": f"http://x/entity/{q}"}, "f": {"value": f"http://x/Special:FilePath/{urllib.parse.quote(n)}"}}
        for q, (n, _) in files.items()
    ]
    pages = []
    for name, svg in files.values():
        path = f"/upload/{urllib.parse.quote(name)}"
        server.route("GET", path, svg.encode())
        meta = {"LicenseShortName": {"value": "Public domain"}, "Artist": {"value": '<a href="//x">A. Author</a>'}}
        page = f"https://commons.wikimedia.org/wiki/File:{name.replace(' ', '_')}"
        info = {"url": server.url + path, "descriptionurl": page, "sha1": f"{len(svg):040d}", "extmetadata": meta}
        pages.append({"title": f"File:{name}", "imageinfo": [info]})
    server.route("GET", "/sparql", {"results": {"bindings": rows}})
    server.route("GET", "/api", {"query": {"pages": pages}})


def _import(session: Session, server: hs.ScriptedServer, *names: str) -> flags.ImportResult:
    return flags.import_flags(
        session,
        flags.wanted(names),
        Http("test", min_interval=0),
        query_url=f"{server.url}/sparql",
        commons_url=f"{server.url}/api",
    )


def test_import_files_candidates_and_only_approved_flags_are_given(
    db_env: str, client: TestClient, http_server: hs.ScriptedServer, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _serve(http_server, {"Q142": ("Flag of France.svg", FRANCE_SVG), "Q183": ("Flag of Germany.svg", BAD_SVG)})
    with db.session() as s:
        result = _import(s, http_server, "France", "Germany", "Japan")
        assert result.added == ["France"]
        assert sorted(f.split(":")[0] for f in result.failed) == ["Germany", "Japan"]
        assert _import(s, http_server, "FR").already_there == ["France"]
        picture = flags.get(s, "France", "candidate").picture_id
    missing = client.get("/api/v1/flags/france")
    assert missing.status_code == 404
    assert "approved" in missing.json()["detail"]

    with db.session() as s:
        library.set_status(s, picture, "approved")
    got = client.get("/api/v1/flags/FRA")
    assert got.text == FRANCE_SVG
    assert got.headers["x-licence"] == "Public domain"
    assert "File:Flag_of_France.svg" in got.headers["link"]
    png = client.get("/api/v1/flags/fr", params={"format": "png", "width": 90})
    assert png.content.startswith(b"\x89PNG")
    meta = client.get("/api/v1/flags/France/meta").json()
    assert (meta["author"], meta["iso3"], meta["country"]) == ("A. Author", "FRA", "France")
    assert client.get("/api/v1/flags/Narnia").status_code == 404

    tool = client.post(
        "/mcp",
        json={"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "get_flag", "arguments": {"country": "France"}}},
        headers={"Accept": "application/json, text/event-stream"},
    )  # fmt: skip
    assert "Public domain" in tool.text

    for name in ("f.svg", "f.png"):
        assert cli.main(["flag", "France", "-o", str(tmp_path / name)]) == 0
    assert (tmp_path / "f.svg").read_text(encoding="utf-8") == FRANCE_SVG
    assert "Public domain" in capsys.readouterr().out
    with pytest.raises(SystemExit):
        cli.main(["flag", "Narnia"])
