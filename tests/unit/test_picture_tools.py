"""The `find_picture` and `get_picture` MCP tools, over HTTP as an agent calls them."""

import json
from typing import Any

from fastapi.testclient import TestClient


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
