"""Everything waiting for approval, and what a picture has besides its drawing."""

from fastapi.testclient import TestClient

from etch import db, tags
from etch.models import Model, Picture, Sound
from etch.server.app import create_app
from tests.unit.test_animation import BODY, RIG, picture
from tests.unit.test_tags import CART, parts


def _waiting(client: TestClient) -> dict[str, int]:
    return {k["kind"]: k["waiting"] for k in client.get("/api/review").json()}


def _ids(client: TestClient, **asked: str) -> list[int]:
    return [p["id"] for p in client.get("/api/pictures", params=asked).json()["items"]]


def test_the_newest_parts_wait_and_the_library_can_be_narrowed_by_them():
    cart = picture("cart")
    with TestClient(create_app()) as client:
        with db.session() as s:
            s.get_one(Picture, cart).svg = CART
            s.commit()
            tags.propose(s, cart, tags.TagsIn(tags=parts()))
            newest = tags.propose(s, cart, tags.TagsIn(tags=parts(), source="person")).id
        assert _waiting(client)["parts"] == 1
        page = client.get("/api/review/parts").json()
        assert [i["id"] for i in page["items"]] == [newest]
        assert page["items"][0]["detail"] == "front (wheel), back (wheel). Proposed by person."
        assert page["next"] is None
        assert _ids(client, moving="yes") == [cart]
        assert _ids(client, moving="no") == []
        assert _ids(client, recolour="yes", moving="yes") == []
        assert _ids(client, animated="no", sound="no", physics="no") == [cart]
        assert _ids(client, recolour="yes") == []
        with db.session() as s:
            owned = s.get_one(Picture, cart)
            owned.parts = [{"id": "body", "default": "#ff0000"}]
            concept = owned.concept_id
            s.add(Sound(concept_id=concept, action="bounce", sha256="0" * 64, source="test", licence="CC0-1.0"))
            s.commit()
        assert _ids(client, recolour="yes") == [cart]
        assert _ids(client, recolour="no") == []
        assert _ids(client, sound="yes") == [cart]
        assert client.post(f"/api/review/parts/{newest}", json={"action": "reject"}).status_code == 204
        assert _waiting(client)["parts"] == 0


def test_every_kind_has_a_queue_that_pages_and_an_unknown_one_is_a_404():
    with TestClient(create_app()) as client:
        for kind in _waiting(client):
            assert client.get(f"/api/review/{kind}").json()["items"] == []
        assert client.get("/api/review/nothing").status_code == 404
        first, second = picture("ball"), picture("kite")
        with db.session() as s:
            for i in (first, second):
                s.get_one(Picture, i).status = "candidate"
            s.commit()
        page = client.get("/api/review/pictures", params={"limit": 1}).json()
        assert [i["id"] for i in page["items"]] == [first]
        rest = client.get("/api/review/pictures", params={"after": page["next"]}).json()
        assert [i["id"] for i in rest["items"]] == [second]
        assert client.post(f"/api/review/pictures/{first}", json={"action": "approve"}).status_code == 204
        assert client.post(f"/api/review/pictures/{second}", json={"action": "reject"}).status_code == 204
        assert _waiting(client)["pictures"] == 0


def test_animations_are_queued_and_decided(client: TestClient):
    ball = picture()
    client.put(f"/api/pictures/{ball}/rig", json=RIG.model_dump())
    client.put(f"/api/assets/{ball}/physics", json=BODY.model_dump())
    made = client.post("/api/animations", json={"picture_id": ball, "name": "bounce"}).json()
    [item] = client.get("/api/review/animations").json()["items"]
    assert (item["title"], item["src"]) == ("bounce", f"/api/animations/{made['id']}/svg")
    assert _ids(client, animated="yes", physics="yes") == [ball]
    assert client.post(f"/api/review/animations/{made['id']}", json={"action": "reject"}).status_code == 204
    assert _waiting(client)["animations"] == 0
    assert _ids(client, animated="yes") == []


def test_models_and_sounds_are_queued_and_decided(stocked: TestClient):
    with db.session() as s:
        s.get_one(Model, 1).status = "candidate"
        concept = s.get_one(Model, 1).concept_id
        sounds = [
            Sound(concept_id=concept, action=a, sha256="0" * 64, source="test", licence="CC0-1.0", status="candidate")
            for a in ("bounce", "walk")
        ]
        s.add_all(sounds)
        s.commit()
        first, second = (x.id for x in sounds)
    [model] = stocked.get("/api/review/models").json()["items"]
    assert model["preview"] == "model"
    assert model["src"] == "/api/models/1/model.glb"
    assert stocked.post("/api/review/models/1", json={"action": "approve"}).status_code == 204
    queued = stocked.get("/api/review/sounds").json()["items"]
    assert [i["id"] for i in queued] == [first, second]
    assert stocked.post(f"/api/review/sounds/{first}", json={"action": "approve"}).status_code == 204
    assert stocked.post(f"/api/review/sounds/{second}", json={"action": "reject"}).status_code == 204
    assert _waiting(stocked) == {"pictures": 0, "parts": 0, "animations": 0, "models": 0, "materials": 0, "sounds": 0}
