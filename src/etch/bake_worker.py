"""Bakes Infinigen materials onto a model's parts. Not imported by the app: run by `textures.bake` with the Python in
ETCH_INFINIGEN_PYTHON (3.11 with `infinigen` installed, which this project's 3.13 cannot take), as
`bake_worker.py IN.glb OUT.glb SIZE MATERIAL=module:preset[?colour=%23rrggbb&scale=N] ...`."""

# Blender and Infinigen ship no types this Python can read: it is checked by running it (tests/unit/test_textures.py).
# pyright: basic, reportMissingImports=false, reportMissingModuleSource=false, reportAttributeAccessIssue=false
import importlib
import os
import sys
import time
from urllib.parse import parse_qsl

import bpy  # ty: ignore[import-not-found]
import numpy as np
import procfunc as pf  # ty: ignore[import-not-found]

src, out, size = sys.argv[1], sys.argv[2], int(sys.argv[3])
wanted = dict(a.split("=", 1) for a in sys.argv[4:])

start = time.time()
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=src)
scene = bpy.context.scene
scene.render.engine = "CYCLES"
scene.cycles.samples = 4


def repaint(image, colour: str) -> None:
    """`image` in `colour`, keeping where the preset was light and dark. Pixels nothing was baked onto stay."""
    pixels = np.empty(len(image.pixels), dtype=np.float32)
    image.pixels.foreach_get(pixels)
    rgba = pixels.reshape(-1, 4)
    light = rgba[:, :3] @ np.array([0.2126, 0.7152, 0.0722], dtype=np.float32)
    baked = light > 0
    if not baked.any():
        return
    value = colour.lstrip("#")
    target = np.array([int(value[i : i + 2], 16) / 255 for i in (0, 2, 4)], dtype=np.float32)
    rgba[baked, :3] = np.clip(target * (light[baked] / light[baked].mean())[:, None], 0, 1)
    image.pixels.foreach_set(pixels)
    image.update()


def shaders(tree) -> set[str]:
    """The kinds of node in a material, those inside its groups too."""
    found = {n.type for n in tree.nodes}
    for n in tree.nodes:
        if n.type == "GROUP" and n.node_tree:
            found |= shaders(n.node_tree)
    return found


def brightness(image) -> float:
    return sum(image.pixels[:]) - len(image.pixels) / 4  # less the alpha, which is one throughout


def wrap_on_faces(tree) -> None:
    """A preset that draws in the flat (a wall's bricks) reads a point's x and y, so it smears down the other sides of
    a thing. Turn each side's place so that it is drawn as a wall facing that way: along it, then up."""
    for coord in [n for n in tree.nodes if n.type == "TEX_COORD"]:
        used = [link.to_socket for link in coord.outputs["Object"].links]
        if not used:
            continue

        def math(kind, a, b):
            node = tree.nodes.new("ShaderNodeMath")
            node.operation = kind
            tree.links.new(a, node.inputs[0])
            tree.links.new(b, node.inputs[1])
            return node.outputs[0]

        def split(socket):
            node = tree.nodes.new("ShaderNodeSeparateXYZ")
            tree.links.new(socket, node.inputs[0])
            return node.outputs

        def turned(*axes):
            node = tree.nodes.new("ShaderNodeCombineXYZ")
            for i, axis in enumerate(axes):
                tree.links.new(axis, node.inputs[i])
            return node.outputs[0]

        def choose(which, there, here):
            node = tree.nodes.new("ShaderNodeMix")
            node.data_type = "VECTOR"
            tree.links.new(which, node.inputs[0])
            tree.links.new(here, node.inputs[4])
            tree.links.new(there, node.inputs[5])
            return node.outputs[1]

        facing = tree.nodes.new("ShaderNodeVectorMath")
        facing.operation = "ABSOLUTE"
        tree.links.new(coord.outputs["Normal"], facing.inputs[0])
        nx, ny, nz = split(facing.outputs[0])
        x, y, z = split(coord.outputs["Object"])
        east = math("MULTIPLY", math("GREATER_THAN", nx, ny), math("GREATER_THAN", nx, nz))
        north = math("MULTIPLY", math("GREATER_THAN", ny, nx), math("GREATER_THAN", ny, nz))
        place = choose(north, turned(x, z, y), choose(east, turned(y, z, x), turned(x, y, z)))
        for socket in used:
            tree.links.new(place, socket)


def paint(target: str, recipe: str, unwrap: str) -> None:
    """One part: its own unwrap and its own three images."""
    named, _, query = recipe.partition("?")
    options = dict(parse_qsl(query))
    module, preset = named.split(":")
    build = getattr(importlib.import_module(f"infinigen2.shaders.{module}"), preset)
    painted = [o for o in scene.objects if o.type == "MESH" and any(m and m.name == target for m in o.data.materials)]
    if not painted:
        sys.exit(f"No mesh is drawn in {target!r}.")

    # One material, built from the point's place in the object, shared by every mesh that is drawn in it.
    holder = bpy.data.objects.new("holder", bpy.data.meshes.new("holder"))
    scene.collection.objects.link(holder)
    place = pf.nodes.shader.coord().object
    if "scale" in options:
        place = place * (1 / float(options["scale"]))
    surface = build(vector=place)
    if not isinstance(surface, pf.Material):  # the granite presets give the shader's parts, not a material
        surface = pf.Material(surface=surface.surface, displacement=surface.displacement)
    pf.ops.object.set_material(pf.MeshObject(holder), surface)
    made = holder.material_slots[0].material
    bpy.data.objects.remove(holder)
    if module == "composites.bricks":
        wrap_on_faces(made.node_tree)

    images = {k: bpy.data.images.new(k, size, size) for k in ("DIFFUSE", "ROUGHNESS", "NORMAL")}
    for k in ("ROUGHNESS", "NORMAL"):
        images[k].colorspace_settings.name = "Non-Color"
    spare = bpy.data.images.new("spare", 4, 4)

    bpy.ops.object.select_all(action="DESELECT")
    for o in painted:
        o.select_set(True)
        bpy.context.view_layer.objects.active = o
        for i, m in enumerate(o.data.materials):
            if m and m.name == target:
                o.data.materials[i] = made
        layer = o.data.uv_layers.new(name=unwrap)
        o.data.uv_layers.active = layer
    # Unwrap only the painted faces, of all the meshes together, so that they share the texture without overlapping.
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.select_all(action="DESELECT")
    for o in painted:
        o.active_material_index = list(o.data.materials).index(made)
        bpy.context.view_layer.objects.active = o
        bpy.ops.object.material_slot_select()
    # A file may give every triangle corners of its own (a ball built in code does). Unwrapped so, each triangle is an
    # island of a few pixels and the surface comes out as a patchwork: join them, keeping the edges that look sharp.
    bpy.ops.mesh.remove_doubles(threshold=1e-5, use_sharp_edge_from_normals=True)
    bpy.ops.uv.smart_project(island_margin=0.01)
    bpy.ops.object.mode_set(mode="OBJECT")

    # Blender bakes every material of a selected mesh, so the others are given somewhere to throw theirs.
    others = {m for o in painted for m in o.data.materials if m and m != made}
    targets = {}
    for m in {made, *others}:
        m.use_nodes = True
        node = m.node_tree.nodes.new("ShaderNodeTexImage")
        m.node_tree.nodes.active = node
        targets[m] = node
        if m != made:
            node.image = spare
    for kind, baking in (("DIFFUSE", {"pass_filter": {"COLOR"}}), ("ROUGHNESS", {}), ("NORMAL", {})):
        targets[made].image = images[kind]
        bpy.ops.object.bake(type=kind, **baking)
        if kind == "DIFFUSE" and "colour" in options:
            repaint(images[kind], options["colour"])
        images[kind].pack()
    # A metal made of glossy shaders has no diffuse colour to bake, and would come out black: its colour is the
    # glossy one. (Not asked of a principled shader, whose glossy colour is the white of its highlight.)
    kinds, metal = shaders(made.node_tree), False
    if "BSDF_GLOSSY" in kinds and "BSDF_PRINCIPLED" not in kinds:
        images["GLOSSY"] = bpy.data.images.new("GLOSSY", size, size)
        targets[made].image = images["GLOSSY"]
        bpy.ops.object.bake(type="GLOSSY", pass_filter={"COLOR"})
        if "colour" in options:
            repaint(images["GLOSSY"], options["colour"])
        images["GLOSSY"].pack()
        if brightness(images["GLOSSY"]) > brightness(images["DIFFUSE"]):
            images["DIFFUSE"], metal = images["GLOSSY"], True
    for m in others:
        m.node_tree.nodes.remove(targets[m])

    flat = bpy.data.materials.new(f"{preset}")
    flat.use_nodes = True
    tree = flat.node_tree
    shader = tree.nodes["Principled BSDF"]
    shader.inputs["Metallic"].default_value = 1.0 if metal else 0.0
    uv = tree.nodes.new("ShaderNodeUVMap")
    uv.uv_map = unwrap

    def texture(kind):
        node = tree.nodes.new("ShaderNodeTexImage")
        node.image = images[kind]
        tree.links.new(uv.outputs["UV"], node.inputs["Vector"])
        return node

    tree.links.new(texture("DIFFUSE").outputs["Color"], shader.inputs["Base Color"])
    tree.links.new(texture("ROUGHNESS").outputs["Color"], shader.inputs["Roughness"])
    bump = tree.nodes.new("ShaderNodeNormalMap")
    bump.uv_map = unwrap
    tree.links.new(texture("NORMAL").outputs["Color"], bump.inputs["Color"])
    tree.links.new(bump.outputs["Normal"], shader.inputs["Normal"])
    for o in painted:
        for i, m in enumerate(o.data.materials):
            if m == made:
                o.data.materials[i] = flat


# A UV map of its own for each: two parts of one mesh would otherwise be read with the first one's unwrap.
for n, (target, recipe) in enumerate(wanted.items()):
    paint(target, recipe, f"baked{n}")
bpy.ops.export_scene.gltf(filepath=out, export_format="GLB", export_image_format="JPEG", export_image_quality=85)
print(f"baked in {time.time() - start:.1f}s")
# Blender as a module can crash while the interpreter shuts down, after the file is written: leave without that.
sys.stdout.flush()
os._exit(0)
