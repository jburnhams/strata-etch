import json

import numpy as np
import pytest
from shapes import box
from strata_python.model3d import gltf

from etch.solid import importer, real


def glb(node=None) -> bytes:
    files = box("a", node)
    return gltf.pack(files["a.gltf"], files.__getitem__)


def rigged() -> bytes:
    """The box hung on one joint that doubles it: its own node's place is ignored, as glTF says of a skin."""
    doc, binary = gltf.split_glb(glb())
    at = len(binary)
    joints = np.zeros((24, 4), dtype="u1").tobytes()
    weights = np.tile(np.array([1, 0, 0, 0], dtype="<f4"), (24, 1)).tobytes()
    binary += joints + weights
    for length, start, kind in ((len(joints), at, 5121), (len(weights), at + len(joints), 5126)):
        doc["bufferViews"].append({"buffer": 0, "byteOffset": start, "byteLength": length})
        doc["accessors"].append(
            {"bufferView": len(doc["bufferViews"]) - 1, "componentType": kind, "count": 24, "type": "VEC4"}
        )
    n = len(doc["accessors"])
    doc["meshes"][0]["primitives"][0]["attributes"] |= {"JOINTS_0": n - 2, "WEIGHTS_0": n - 1}
    doc["nodes"] = [
        {"name": "rig", "children": [1, 2]},
        {"mesh": 0, "skin": 0, "scale": [9, 9, 9]},
        {"scale": [2, 2, 2]},
    ]
    doc["skins"] = [{"joints": [2]}]
    doc["buffers"] = [{"byteLength": len(binary)}]
    return gltf.join_glb(doc, binary)


def test_a_model_is_scaled_to_its_height_and_stands_on_the_floor():
    fitted = real.fit(glb({"translation": [5, 5, 5], "scale": [1, 2, 1]}), real.Size("h", 0.5, 3))
    low, high = gltf.Glb(fitted).bounds
    assert low == pytest.approx((-0.125, 0, -0.125))
    assert high == pytest.approx((0.125, 0.5, 0.125))
    doc, _ = gltf.split_glb(fitted)
    assert doc["extensions"]["KHR_implicit_shapes"]["shapes"] == [{"type": "box", "box": {"size": [0.25, 0.5, 0.25]}}]
    model = doc["nodes"][doc["scenes"][0]["nodes"][0]]
    assert model["extensions"]["KHR_physics_rigid_bodies"] == {"motion": {"mass": 3}}
    assert "extensionsRequired" not in doc  # a draft: a reader that does not know it still shows the model
    assert real.fit(glb(), real.Size("h", 0.5, 3)) == real.fit(glb(), real.Size("h", 0.5, 3))


def test_a_round_thing_is_a_bouncing_sphere_and_a_fixed_thing_never_moves():
    doc, _ = gltf.split_glb(real.fit(glb(), real.Size("d", 0.2, 0)))
    assert doc["extensions"]["KHR_implicit_shapes"]["shapes"] == [{"type": "sphere", "sphere": {"radius": 0.1}}]
    assert doc["extensions"]["KHR_physics_rigid_bodies"]["physicsMaterials"] == [real.BOUNCY]
    assert "motion" not in json.dumps(doc)


def test_a_rigged_model_is_measured_where_its_joints_put_it_and_stays_rigged():
    assert gltf.Glb(rigged()).size == pytest.approx((2, 2, 2))
    fitted = real.fit(rigged(), real.Size("l", 4, 1))
    assert gltf.Glb(fitted).size == pytest.approx((4, 4, 4))
    doc, _ = gltf.split_glb(fitted)
    assert 1 in doc["scenes"][0]["nodes"]  # the skinned mesh is a root
    assert doc["nodes"][0]["children"] == [2]


def test_physics_is_not_written_twice():
    with pytest.raises(gltf.ModelError, match="already"):
        real.fit(real.fit(glb(), real.Size("h", 1, 1)), real.Size("h", 1, 1))


@pytest.mark.parametrize("line", ["x 1 1 = a", "h 0 1 = a", "h 1 -1 = a", "h 1 1 = a; a"])
def test_a_wrong_line_of_sizes_is_refused(line: str):
    with pytest.raises(ValueError, match="sizes"):
        real.sizes(line)


def test_every_model_of_every_pack_has_a_size_and_no_size_is_left_over():
    table = real.sizes()
    used = set()
    for m in importer.packs().values():
        if m.own_physics:  # made to size, with its own physics
            continue
        for e in m.models:
            assert e.size is not None, (e.name, e.variant)
            used.add(("flag:*", "") if e.name.startswith("flag:") else (e.name, e.variant))
    assert set(table) == used


def test_a_flat_model_cannot_be_given_a_height():
    with pytest.raises(gltf.ModelError, match="flat"):
        real.fit(glb({"scale": [1, 0, 1]}), real.Size("h", 1, 1))


def test_every_flag_shares_one_size():
    table = real.sizes("l 1.5 1 = flag:*\n")
    assert real.size_of(table, "flag:peru", "") == real.Size("l", 1.5, 1)
    assert real.size_of(table, "kite", "") is None


def test_a_skin_with_its_own_inverse_matrices_is_drawn_through_them():
    doc, binary = gltf.split_glb(rigged())
    halve = np.diag([0.5, 0.5, 0.5, 1]).astype("<f4").tobytes()
    doc["bufferViews"].append({"buffer": 0, "byteOffset": len(binary), "byteLength": len(halve)})
    view = len(doc["bufferViews"]) - 1
    doc["accessors"].append({"bufferView": view, "componentType": 5126, "count": 1, "type": "MAT4"})
    doc["skins"][0]["inverseBindMatrices"] = len(doc["accessors"]) - 1
    doc["buffers"] = [{"byteLength": len(binary) + len(halve)}]
    assert gltf.Glb(gltf.join_glb(doc, binary + halve)).size == pytest.approx((1, 1, 1))


def test_a_skinned_mesh_inside_a_part_is_moved_to_the_root():
    doc, binary = gltf.split_glb(rigged())
    doc["nodes"][0]["children"] = [2, 3]
    doc["nodes"].append({"children": [1]})
    fitted, _ = gltf.split_glb(real.fit(gltf.join_glb(doc, binary), real.Size("h", 1, 1)))
    assert "children" not in fitted["nodes"][3]


def test_a_file_with_no_scene_is_fitted_from_its_parentless_nodes():
    doc, binary = gltf.split_glb(glb())
    del doc["scenes"], doc["scene"]
    doc["nodes"] = [{"children": [1]}, doc["nodes"][0]]  # a hierarchy, which is not a loop
    fitted = real.fit(gltf.join_glb(doc, binary), real.Size("h", 2, 1))
    assert gltf.Glb(fitted).size == pytest.approx((2, 2, 2))


def test_joints_under_the_skinned_mesh_still_follow_the_fit():
    doc, binary = gltf.split_glb(rigged())
    doc["nodes"] = [{"mesh": 0, "skin": 0, "children": [1]}, {"scale": [2, 2, 2]}]
    doc["skins"] = [{"joints": [1]}]
    fitted = real.fit(gltf.join_glb(doc, binary), real.Size("h", 1, 1))
    assert gltf.Glb(fitted).size == pytest.approx((1, 1, 1))


def test_every_set_of_joint_weights_counts():
    doc, binary = gltf.split_glb(rigged())
    attributes = doc["meshes"][0]["primitives"][0]["attributes"]
    count = doc["accessors"][attributes["POSITION"]]["count"]
    extra = bytes([1, 0, 0, 0]) * count  # the second set names the second joint, at full weight
    doc["bufferViews"].append({"buffer": 0, "byteOffset": len(binary), "byteLength": len(extra)})
    view = len(doc["bufferViews"]) - 1
    doc["accessors"].append({"bufferView": view, "componentType": 5121, "count": count, "type": "VEC4"})
    attributes |= {"JOINTS_1": len(doc["accessors"]) - 1, "WEIGHTS_1": attributes["WEIGHTS_0"]}
    doc["nodes"].append({"scale": [4, 4, 4]})
    doc["nodes"][0]["children"].append(3)
    doc["skins"][0]["joints"].append(len(doc["nodes"]) - 1)
    doc["buffers"] = [{"byteLength": len(binary) + len(extra)}]
    assert gltf.Glb(gltf.join_glb(doc, binary + extra)).size == pytest.approx((3, 3, 3))  # half of 2, half of 4


def test_a_file_with_no_scene_and_a_loop_says_so():
    doc, binary = gltf.split_glb(glb())
    del doc["scenes"], doc["scene"]
    doc["nodes"] += [{"children": [2]}, {"children": [1]}]
    with pytest.raises(gltf.ModelError, match="loop"):
        gltf.Glb(gltf.join_glb(doc, binary))
