"""Putting files together: each thing written once, and moves that go on meaning what they did."""

import numpy as np
import pytest
from shapes import boxed
from strata_python.model3d import gltf
from strata_python.model3d.gltf import Glb

from etch.solid.compose import Placed, compose


def test_a_file_placed_often_is_held_once_and_turned_about_its_own_middle():
    one = boxed()
    whole = Glb(compose({"a": one}, [Placed("a", "first"), Placed("a", "second", (5, 0, 0), 90)], "pair"))
    assert [len(whole.doc[k]) for k in ("meshes", "materials", "images", "textures")] == [1, 1, 1, 1]
    assert whole.doc["nodes"][-1]["name"] == "pair"
    assert whole.triangles == 24
    low, high = whole.bounds
    assert np.allclose((low, high), ((0, 0, -1), (6, 1, 1)))  # +X turned a quarter about Y is -Z
    # The same picture in two files is one picture.
    other = boxed(node={"scale": [2, 1, 1]})
    assert len(Glb(compose({"a": one, "b": other}, [Placed("a", "a"), Placed("b", "b")], "x")).doc["images"]) == 1


def test_moves_of_one_name_play_together_and_the_short_one_goes_round():
    there = [(0.0, (0, 0, 0)), (0.5, (0, 1, 0)), (1.0, (0, 0, 0))]
    slow = [(t * 2.1, v) for t, v in there]
    whole = Glb(
        compose({"a": boxed({"idle": there}), "b": boxed({"idle": slow})}, [Placed("a", "a"), Placed("b", "b")], "x")
    )
    assert whole.clips == [("idle", pytest.approx(2.1))]
    heights = np.array([[s.points[:, 1].min() for s in whole.posed(0, 2.1 * t)] for t in (0, 0.25, 0.5, 0.75, 1)])
    assert sorted(map(tuple, heights.T.round(3).tolist())) == [(0, 0.5, 1, 0.5, 0), (0, 1, 0, 1, 0)]


def test_a_move_that_ends_elsewhere_is_played_once_and_holds():
    opens = [(0.0, (0, 0, 0)), (1.0, (0, 1, 0))]
    longer = [(0.0, (0, 0, 0)), (3.0, (0, 2, 0))]
    whole = Glb(
        compose({"a": boxed({"go": opens}), "b": boxed({"go": longer})}, [Placed("a", "a"), Placed("b", "b")], "x")
    )
    assert sorted(round(s.points[:, 1].min(), 3) for s in whole.posed(0, 1.5)) == [1, 1]
    assert sorted(round(s.points[:, 1].min(), 3) for s in whole.posed(0, 3)) == [1, 2]


def test_a_move_can_be_renamed_and_turned_round():
    up = boxed({"go": [(0.0, (0, 0, 0)), (0.25, (0, 1, 0)), (1.0, (0, 2, 0))]})
    whole = Glb(compose({"a": up}, [Placed("a", "a", moves={"go": "back"}, backwards=("go",))], "x"))
    assert whole.clips == [("back", 1.0)]
    assert [round(whole.posed(0, t)[0].points[:, 1].min(), 3) for t in (0, 0.75, 1)] == [2, 1, 0]


def test_a_thing_stands_as_its_move_begins_and_the_moves_that_say_nothing_of_that_are_unchanged():
    body = boxed({"idle": [(0.0, (0, 3, 0)), (1.0, (0, 3, 0))]}, node={"translation": [0, 7, 0]})
    doc, binary = gltf.split_glb(body)
    doc["animations"].append(
        {
            "name": "grow",
            "samplers": doc["animations"][0]["samplers"],
            "channels": [{"sampler": 0, "target": {"node": 0, "path": "scale"}}],
        }
    )
    source = Glb(gltf.join_glb(doc, binary))
    whole = Glb(compose({"a": gltf.join_glb(doc, binary)}, [Placed("a", "a", standing="idle")], "x"))
    assert whole.surfaces[0].points[:, 1].min() == 3
    assert [name for name, _ in whole.clips] == ["idle", "grow"]
    for i in (0, 1):
        assert np.allclose(whole.posed(i, 0.5)[0].points, source.posed(i, 0.5)[0].points)


def test_a_curved_move_keeps_its_curve_either_way():
    keys = [(0.0, (0, 0, 0)), (1.0, (0, 0, 0))]
    doc, binary = gltf.split_glb(boxed({"hop": keys}))
    # In, value, out for each key: it leaves the ground at 4 m/s and lands as fast.
    rows = np.array([(0, 0, 0), (0, 0, 0), (0, 4, 0), (0, -4, 0), (0, 0, 0), (0, 0, 0)], "<f4").tobytes()
    doc["bufferViews"].append({"buffer": 0, "byteOffset": len(binary), "byteLength": len(rows)})
    doc["accessors"].append({"bufferView": len(doc["bufferViews"]) - 1, "componentType": 5126, "count": 6, "type": "VEC3"})  # fmt: skip
    doc["animations"][0]["samplers"][0] |= {"output": len(doc["accessors"]) - 1, "interpolation": "CUBICSPLINE"}
    doc["buffers"][0]["byteLength"] = len(binary) + len(rows)
    hop = gltf.join_glb(doc, binary + rows)
    long = boxed({"hop": [(0.0, (0, 0, 0)), (2.0, (0, 0, 0))]})
    for placed in (Placed("a", "a"), Placed("a", "a", backwards=("hop",))):
        whole = Glb(compose({"a": hop, "b": long}, [placed, Placed("b", "b", (9, 0, 0))], "x"))
        for t in (0.5, 1.5):  # twice round in the other's two seconds
            assert max(s.points[:, 1].min() for s in whole.posed(0, t)) == pytest.approx(1)


def test_lamps_and_shiny_layers_come_too_and_behaviour_does_not():
    doc, binary = gltf.split_glb(boxed())
    doc["materials"][0]["extensions"] = {"KHR_materials_clearcoat": {"clearcoatTexture": {"index": 0}}}
    doc["extensions"] = {
        "KHR_lights_punctual": {"lights": [{"type": "point"}]},
        "KHR_physics_rigid_bodies": {"physicsMaterials": []},
    }
    doc["nodes"][0]["extensions"] = {
        "KHR_lights_punctual": {"light": 0},
        "KHR_physics_rigid_bodies": {"motion": {"mass": 1}},
    }
    doc["extensionsRequired"] = ["KHR_physics_rigid_bodies"]
    whole = Glb(compose({"a": gltf.join_glb(doc, binary)}, [Placed("a", "a")], "x")).doc
    assert whole["extensionsUsed"] == ["KHR_lights_punctual", "KHR_materials_clearcoat"]
    assert "extensionsRequired" not in whole
    assert whole["extensions"]["KHR_lights_punctual"]["lights"] == [{"type": "point"}]


def test_what_would_be_lost_from_sight_is_refused():
    with pytest.raises(ValueError, match="EXT_mesh_gpu_instancing"):
        compose({"a": boxed(extensionsRequired=["EXT_mesh_gpu_instancing"])}, [Placed("a", "a")], "x")


def test_the_same_request_is_the_same_bytes():
    files = {"a": boxed({"idle": [(0.0, (0, 0, 0)), (1.0, (0, 0, 0))]})}
    placed = [Placed("a", "a"), Placed("a", "b", (1, 0, 0))]
    assert compose(files, placed, "x") == compose(files, placed, "x")


def skinned() -> bytes:
    """The moving box as a skinned body: its corners all follow a bone, and the bone is what `idle` moves."""
    doc, binary = gltf.split_glb(boxed({"idle": [(0.0, (0, 1, 0)), (1.0, (0, 3, 0)), (2.0, (0, 1, 0))]}))
    data = bytearray(binary)
    blocks = [(np.zeros((24, 4), "<u2"), 5123, "VEC4"), (np.tile([1, 0, 0, 0], (24, 1)).astype("<f4"), 5126, "VEC4")]
    blocks.append((np.eye(4, dtype="<f4").reshape(1, 16), 5126, "MAT4"))
    first = len(doc["accessors"])
    for rows, component, kind in blocks:
        doc["bufferViews"].append({"buffer": 0, "byteOffset": len(data), "byteLength": rows.nbytes})
        doc["accessors"].append(
            {"bufferView": len(doc["bufferViews"]) - 1, "componentType": component, "count": len(rows), "type": kind}
        )
        data += rows.tobytes()
    doc["meshes"][0]["primitives"][0]["attributes"] |= {"JOINTS_0": first, "WEIGHTS_0": first + 1}
    doc["nodes"] = [{"name": "bone"}, {"name": "body", "mesh": 0, "skin": 0}]
    doc["skins"] = [{"joints": [0], "skeleton": 0, "inverseBindMatrices": first + 2}]
    doc["scenes"] = [{"nodes": [0, 1]}]
    doc["buffers"] = [{"byteLength": len(data)}]
    return gltf.join_glb(doc, bytes(data))


def test_two_of_a_skinned_body_have_a_skeleton_each_and_both_go_on_moving():
    placed = [Placed("a", "one", (0, 0, 0), standing="idle"), Placed("a", "two", (5, 0, 0), 90, standing="idle")]
    whole = Glb(compose({"a": skinned()}, placed, "pair"))
    assert len(whole.doc["meshes"]) == 1
    joints = [tuple(skin["joints"]) for skin in whole.doc["skins"]]
    assert len(set(joints)) == 2
    for pose, height in ((whole.surfaces, 1), (whole.posed(0, 1.0), 3), (whole.posed(0, 1.5), 2)):
        points = np.concatenate([s.points for s in pose])
        assert np.allclose((points.min(axis=0), points.max(axis=0)), ((0, height, -1), (6, height + 1, 1)), atol=1e-4)
