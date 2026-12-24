"""The `find_picture` and `get_picture` MCP tools, over HTTP as an agent calls them."""

import json
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from etch.models import Look, Picture
from etch.picture_tools import SaveVariantIn, save_variant_of


def call(client: TestClient, tool: str, **args: Any) -> dict[str, Any]:
    body = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": tool, "arguments": args}}
    return client.post("/mcp", json=body).json()["result"]


def answer(result: dict[str, Any]) -> dict[str, Any]:
    assert not result.get("isError"), result
    return json.loads(result["content"][0]["text"])


def test_only_approved_pictures_are_handed_out(client: TestClient):
    filed = client.post("/api/v1/drawings", json={"kind": "ten_frame", "params": {"count": 3}, "save": True}).json()
    handle = f"#{filed['picture_id']}"
    assert call(client, "get_picture", picture=handle)["isError"]
    assert answer(call(client, "find_picture", description="frame"))["library"] == []
    client.post(f"/api/pictures/{filed['picture_id']}/approve")
    found = answer(call(client, "find_picture", description="frame"))["library"]
    assert [p["picture"] for p in found] == [handle]
    got = answer(call(client, "get_picture", picture=handle))
    assert got["width"] > 0
    assert "svg" not in got
    assert answer(call(client, "get_picture", picture=handle, svg=True))["svg"].startswith("<svg")
    assert answer(call(client, "get_picture", picture=filed["name"]))["picture"] == handle


def test_drawn_and_missing_pictures(client: TestClient):
    words = "a clock showing half past two"
    assert answer(call(client, "find_picture", description=words))["drawn_from_code"] == words
    clock = answer(call(client, "get_picture", picture=words, svg=True))
    assert clock["alt"] == "half past two"
    assert clock["attribution"] == "Drawn by Etch from strata-react."
    assert clock["svg"].startswith("<svg")
    assert answer(call(client, "get_picture", picture="a map of Italy"))["name"] == "map:italy"
    assert "draw it yourself" in answer(call(client, "find_picture", description="unicorn"))["nothing_found"]
    assert call(client, "get_picture", picture="unicorn")["isError"]


def approved(client: TestClient) -> str:
    body = {"kind": "ten_frame", "params": {"count": 3}, "save": True}
    handle = client.post("/api/v1/drawings", json=body).json()["picture_id"]
    client.post(f"/api/pictures/{handle}/approve")
    return f"#{handle}"


def test_an_edit_is_kept_as_a_candidate_variant(client: TestClient):
    source = approved(client)
    edit = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 4 4"><rect width="4" height="4"/></svg>'
    saved = answer(call(client, "save_variant", picture=source, svg=edit, tags=["sitting"]))
    assert saved["status"] == "candidate"
    assert saved["tags"] == ["sitting"]
    assert answer(call(client, "save_variant", picture=source, svg=edit, tags=["sitting"])) == saved
    assert call(client, "save_variant", picture=saved["picture"], svg=edit, tags=["x"])["isError"]
    assert call(client, "save_variant", picture="fox", svg=edit, tags=["x"])["isError"]
    bad = edit.replace("<rect", "<script/><rect")
    assert call(client, "save_variant", picture=source, svg=bad, tags=["x"])["isError"]


def test_an_edit_of_an_imported_picture_keeps_the_credit(library: Session):
    fox = library.scalars(select(Picture).join(Look).where(Look.name == "noto")).first()
    assert fox is not None
    edit = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 4 4"><circle r="2"/></svg>'
    args = SaveVariantIn(picture=f"#{fox.id}", svg=edit, tags=["sitting"])
    saved = save_variant_of(library, args)
    look = library.scalars(select(Look).where(Look.name == "noto-edited")).one()
    assert "Edited by Etch." in look.attribution
    assert saved["status"] == "candidate"
