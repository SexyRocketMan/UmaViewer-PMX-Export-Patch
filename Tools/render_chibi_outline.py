"""Render a fixed chibi with its outlines, so the line is looked at rather than inferred.

    blender --background --factory-startup --python Tools/render_chibi_outline.py -- <mini.pmx> <out.png>

Imports a mini, runs `Fix mini` then `Outlines`, frames the model with an orthographic camera sized to its own bounds
and renders it once with EEVEE. Two runs settle what no number can: the chibi's own `Solidify` shell, which is a
textured model with a dark line, against the library group forced back on, which is a **white model**. The group is
forced by setting `AddonOperators.MINI_OUTLINE_USE_LIBRARY_GROUP = True`; the add-on's `docs/MINI_UMA.md` carries the
measurement behind that choice and `Tools/verify_outline_routing.py` the check that asks the faces rather than the slot
list.
"""
import math
import sys

import addon_utils
import bpy
from mathutils import Vector

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
MINI, OUT = argv[0], argv[1]
RESOLUTION = 900


def enable():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    addon_utils.enable("bl_ext.blender_org.mmd_tools", default_set=True, handle_error=None)
    addon_utils.enable("bl_ext.user_default.uma_addon", default_set=True, handle_error=None)


def scene_setup():
    scene = bpy.context.scene
    engines = {item.identifier for item in scene.render.bl_rna.properties['engine'].enum_items}
    scene.render.engine = 'BLENDER_EEVEE_NEXT' if 'BLENDER_EEVEE_NEXT' in engines else 'BLENDER_EEVEE'
    scene.render.resolution_x = scene.render.resolution_y = RESOLUTION
    scene.render.film_transparent = False
    scene.render.image_settings.file_format = 'PNG'
    for holder in (getattr(scene, "eevee", None), getattr(scene, "render", None)):
        if holder is not None and hasattr(holder, "taa_render_samples"):
            holder.taa_render_samples = 32
    world = bpy.data.worlds.new("world")
    world.use_nodes = True
    world.node_tree.nodes["Background"].inputs[0].default_value = (0.35, 0.36, 0.40, 1.0)
    scene.world = world


def frame(meshes):
    """An orthographic camera in front of the model, scaled to its own bounds."""
    lows, highs = [], []
    for obj in meshes:
        for corner in obj.bound_box:
            point = obj.matrix_world @ Vector(corner)
            lows.append(point)
            highs.append(point)
    low = Vector((min(item.x for item in lows), min(item.y for item in lows), min(item.z for item in lows)))
    high = Vector((max(item.x for item in highs), max(item.y for item in highs), max(item.z for item in highs)))
    centre = (low + high) / 2.0
    size = max(high.x - low.x, high.z - low.z)

    bpy.ops.object.camera_add(location=(centre.x, low.y - 3.0, centre.z),
                              rotation=(math.radians(90.0), 0.0, 0.0))
    camera = bpy.context.object
    camera.data.type = 'ORTHO'
    camera.data.ortho_scale = size * 1.25
    bpy.context.scene.camera = camera

    bpy.ops.object.light_add(type='SUN', location=(centre.x + 1.5, low.y - 2.0, high.z + 2.0),
                             rotation=(math.radians(55.0), 0.0, math.radians(30.0)))
    bpy.context.object.data.energy = 4.0


def main():
    enable()
    scene_setup()
    bpy.ops.mmd_tools.import_model(filepath=MINI, scale=0.08, types={'MESH', 'ARMATURE'}, log_level='ERROR')
    meshes = [obj for obj in bpy.data.objects if obj.type == 'MESH']
    body = max(meshes, key=lambda obj: len(obj.data.polygons))
    for obj in bpy.data.objects:
        obj.select_set(False)
    body.select_set(True)
    bpy.context.view_layer.objects.active = body
    print("FIX MINI %s" % (bpy.ops.uma.fixmini(),))

    root = body
    while root.parent is not None:
        root = root.parent
    parts, stack = [], [root]
    while stack:
        obj = stack.pop()
        if obj.type == 'MESH':
            parts.append(obj)
        stack.extend(obj.children)
    for obj in bpy.context.view_layer.objects:
        obj.select_set(obj in parts)
    bpy.context.view_layer.objects.active = sorted(parts, key=lambda item: item.name)[0]
    print("OUTLINES %s" % (bpy.ops.uma.apply_outlines(),))

    frame(parts)
    bpy.context.scene.render.filepath = OUT
    bpy.ops.render.render(write_still=True)
    print("RENDER %s" % OUT)
    return 0


if __name__ == "__main__":
    sys.exit(main())
