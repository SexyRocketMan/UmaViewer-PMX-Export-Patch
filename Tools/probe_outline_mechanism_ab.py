"""The same character, with the shell pushed three ways, rendered from one camera so the pictures can be compared.

    blender --background --factory-startup --python Tools/probe_outline_mechanism_ab.py -- <model.pmx> [<out-folder>]

The three mechanisms:
  1. `exported` - along the game's outline normal set (the add-on's own path, `Use Exported Outline Normals` = 1);
  2. `own-0`    - along the mesh's own normals with the depth offset at 0 (the library's view-ray term alone: what
                 setting the modifier's depth offset to 0 gives);
  3. `own-0.1`  - along the mesh's own normals with the library's shipped depth offset.

Reported as pixels differing per pair, plus one amplified diff image per pair, so a difference that a reader cannot see
at a glance still has a number.
"""
import os
import sys

import bpy
import numpy as np
from mathutils import Vector

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
rest = [value for value in argv if not value.startswith("--")]
MODEL = rest[0] if rest else None
OUT = rest[1] if len(rest) > 1 else os.path.join(os.environ.get("TEMP", "."), "uma_mechanism")
#: `--head` frames the head instead of the whole figure, so a render can sit beside a viewer `-ShotView face`.
HEAD = "--head" in argv
SIZE = 640
#: The modifier input the library group exposes as its depth offset, and the switch the add-on adds to the copy.
DEPTH_OFFSET_INPUT = "Depth Offset"
SWITCH = "Use Exported Outline Normals"


def shade(path):
    """Import and shade the model, then frame the head from a camera of our own."""
    import addon_utils
    addon_utils.enable("bl_ext.blender_org.mmd_tools", default_set=True, persistent=False)
    addon_utils.enable("bl_ext.user_default.uma_addon", default_set=True, persistent=False)
    bpy.ops.mmd_tools.import_model(filepath=path, scale=0.08, types={'MESH', 'ARMATURE'}, log_level='ERROR')
    meshes = [obj for obj in bpy.data.objects if obj.type == 'MESH']
    body = max(meshes, key=lambda obj: len(obj.data.polygons))
    bpy.ops.object.select_all(action='DESELECT')
    body.select_set(True)
    bpy.context.view_layer.objects.active = body
    bpy.ops.uma.apply_shading_with_outlines()

    scene = bpy.context.scene
    scene.render.engine = 'BLENDER_EEVEE'
    scene.render.resolution_x = scene.render.resolution_y = SIZE
    scene.render.film_transparent = False
    world = scene.world or bpy.data.worlds.new("World")
    scene.world = world
    world.use_nodes = True
    background = world.node_tree.nodes.get("Background")
    if background is not None:
        background.inputs["Color"].default_value = (0.5, 0.5, 0.5, 1.0)
    low = Vector((min(c[0] for c in body.bound_box), min(c[1] for c in body.bound_box),
                  min(c[2] for c in body.bound_box)))
    high = Vector((max(c[0] for c in body.bound_box), max(c[1] for c in body.bound_box),
                   max(c[2] for c in body.bound_box)))
    centre, height = (low + high) * 0.5, high.z - low.z
    if HEAD:
        target = Vector((centre.x, centre.y, low.z + height * 0.90))
        bpy.ops.object.camera_add(location=(target.x, target.y - height * 0.30, target.z))
        lens = 70.0
    else:
        target = Vector((centre.x, centre.y, low.z + height * 0.62))
        bpy.ops.object.camera_add(location=(target.x, target.y - height * 0.95, target.z))
        lens = 50.0
    camera = bpy.context.object
    camera.data.lens = lens
    camera.rotation_euler = (target - camera.location).to_track_quat('-Z', 'Y').to_euler()
    scene.camera = camera
    for obj in bpy.data.objects:
        for modifier in getattr(obj, "modifiers", []):
            if modifier.type == 'NODES' and modifier.node_group is not None:
                for item in modifier.node_group.interface.items_tree:
                    if item.item_type == 'SOCKET' and item.in_out == 'INPUT' and item.name == "Camera":
                        item.default_value = camera
    return body


def set_mechanism(body, exported, depth):
    """Point every shell on the body at one mechanism: the exported set or the mesh's own normals, and a depth offset.

    Both values are written as **per-modifier** inputs. In Blender 5.2 the group's interface default is only a
    fallback: a modifier that already carries a value keeps it, so setting the interface socket changes nothing (the
    first version of this probe did exactly that and rendered the same picture three times).
    """
    import importlib
    umashader = importlib.import_module(
        "bl_ext.user_default.uma_addon.uma_addon.addons.uma_addon.operators.Umashader")
    changed = 0
    for modifier in body.modifiers:
        group = getattr(modifier, "node_group", None)
        if modifier.type != 'NODES' or group is None or "Outline" not in group.name:
            continue
        for item in group.interface.items_tree:
            if item.item_type != 'SOCKET' or item.in_out != 'INPUT':
                continue
            if item.name == SWITCH:
                changed += 1 if umashader.set_modifier_input(modifier, SWITCH, item.identifier,
                                                             bool(exported)) else 0
            elif item.name == DEPTH_OFFSET_INPUT:
                changed += 1 if umashader.set_modifier_input(modifier, item.name, item.identifier,
                                                             float(depth)) else 0
    return changed


def shot(path):
    scene = bpy.context.scene
    scene.render.filepath = path
    bpy.ops.render.render(write_still=True)
    image = bpy.data.images.load(path, check_existing=False)
    buffer = np.empty(len(image.pixels), dtype=np.float32)
    image.pixels.foreach_get(buffer)
    bpy.data.images.remove(image)
    return buffer.reshape(SIZE, SIZE, 4)[:, :, :3]


def save_diff(difference, path):
    """An amplified diff map: white where nothing changed, darker as the change grows."""
    grey = np.clip(difference.max(axis=2) * 4.0, 0.0, 1.0)
    out = np.ones((SIZE, SIZE, 4), dtype=np.float32)
    for channel in range(3):
        out[:, :, channel] = 1.0 - grey
    image = bpy.data.images.new(os.path.basename(path), width=SIZE, height=SIZE, alpha=True)
    image.pixels.foreach_set(out.reshape(-1))
    image.filepath_raw = path
    image.file_format = 'PNG'
    image.save()
    bpy.data.images.remove(image)


def use_mesh_normals_for_our_formula(body):
    """Keep the add-on's offset formula and feed it the **mesh's own** normals: the direction-only experiment.

    Turning the switch off is not this experiment - it falls back to the library's shipped arithmetic (a view-ray
    slide, 78% of the shell's movement, with `Thickness` and `Depth Offset` documented as inert). This relinks the one
    vector the add-on's formula multiplies by to a mesh normal, so magnitude and formula are identical between the two
    runs and the only difference is the direction.
    """
    changed = 0
    for modifier in body.modifiers:
        group = getattr(modifier, "node_group", None)
        if modifier.type != 'NODES' or group is None or "Outline" not in group.name:
            continue
        offset = group.nodes.get("UMA_OutlineNormals Offset")
        if offset is None:
            continue
        normal = group.nodes.new("GeometryNodeInputNormal")
        normal.name = "PROBE Mesh Normal"
        normalise = group.nodes.new("ShaderNodeVectorMath")
        normalise.name = "PROBE Mesh Normal Normalised"
        normalise.operation = 'NORMALIZE'
        group.links.new(normal.outputs[0], normalise.inputs[0])
        for link in list(offset.inputs[0].links):
            group.links.remove(link)
        group.links.new(normalise.outputs[0], offset.inputs[0])
        changed += 1
    return changed


def main():
    if MODEL is None:
        print("no model given: pass a .pmx after `--`")
        return 2
    os.makedirs(OUT, exist_ok=True)
    body = shade(MODEL)
    runs = {}
    order = (("exported", True, 0.1), ("own-0", False, 0.0), ("own-0.1", False, 0.1))
    for name, exported, depth in order:
        changed = set_mechanism(body, exported, depth)
        path = os.path.join(OUT, "%s.png" % name)
        runs[name] = shot(path)
        print("SHOT %-9s set_mechanism changed %d input(s) -> %s" % (name, changed, path))
    # last, because it edits the group: the same formula driven by the mesh's own normals
    relinked = use_mesh_normals_for_our_formula(body)
    path = os.path.join(OUT, "own-formula.png")
    runs["own-formula"] = shot(path)
    print("SHOT %-9s relinked %d shell group(s) -> %s" % ("own-formula", relinked, path))
    names = list(runs)
    for one in range(len(names)):
        for other in range(one + 1, len(names)):
            left, right = names[one], names[other]
            difference = np.abs(runs[left] - runs[right])
            differing = int((difference.max(axis=2) > 0).sum())
            path = os.path.join(OUT, "diff_%s_vs_%s.png" % (left, right))
            save_diff(difference, path)
            print("DIFF %-9s vs %-9s  %6d of %d pixel(s)  worst %.3f  %s"
                  % (left, right, differing, SIZE * SIZE, float(difference.max()), path))
    return 0


if __name__ == "__main__":
    sys.exit(main())
