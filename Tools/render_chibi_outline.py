"""Render a fixed chibi with its outlines, so the line is looked at rather than inferred.

    blender --background --factory-startup --python Tools/render_chibi_outline.py -- <mini.pmx> <out.png>
        [--route nodes|solid-abc|solid-one|none] [--frame body|head] [--res N]

Imports a mini, runs `Fix mini`, gives the parts their chibi outline, frames the model with an orthographic camera
sized to its own bounds and renders once with EEVEE.

`--route` picks the mechanism, because the shell a part receives is the thing under discussion:

- `nodes` - the direction group, which is what `Outlines` builds now;
- `solid-abc` - `Solidify` behind the three weld classes, reached by making the direction group and the baked shell
  both decline;
- `solid-one` - `Solidify` behind a **single** `5e-4` weld, the mechanism the reported ribbon defects were drawn with;
- `none` - the imported model with no outline at all, so a mark in the picture can be told from a texture.

`--frame head` tightens the camera onto the top of the model, where ribbons and hair strands are: a defect across a
5 mm ribbon is a couple of pixels in a full-body shot and plain in a close-up.
"""
import math
import sys

import addon_utils
import bpy
from mathutils import Vector

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
MINI, OUT = argv[0], argv[1]
RESOLUTION = 900


def option(name, default):
    if name not in argv:
        return default
    return argv[argv.index(name) + 1]


ROUTE = option("--route", "nodes")
#: A manifest id to run `Shading` with before rendering. A mini's overlay sheets - cheek, brows, mouth - are the parts
#: this makes visible: they are drawn by a different material from the face around them, so a picture is the only
#: honest report of what a run did to them.
SHADE = option("--shade", None)
if SHADE is not None and "--route" not in argv:
    ROUTE = "none"                       # shading on its own: the line is a separate question and a separate flag
FRAME = option("--frame", "body")
RESOLUTION = int(option("--res", str(RESOLUTION)))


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
    """An orthographic camera in front of the model, scaled to its own bounds (or to the top of them)."""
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
    if FRAME == "head":
        band = (high.z - low.z) * 0.42
        centre = Vector((centre.x, centre.y, high.z - band / 2.0))
        size = max(high.x - low.x, band)

    bpy.ops.object.camera_add(location=(centre.x, low.y - 3.0, centre.z),
                              rotation=(math.radians(90.0), 0.0, 0.0))
    camera = bpy.context.object
    camera.data.type = 'ORTHO'
    camera.data.ortho_scale = size * 1.25
    bpy.context.scene.camera = camera

    bpy.ops.object.light_add(type='SUN', location=(centre.x + 1.5, low.y - 2.0, high.z + 2.0),
                             rotation=(math.radians(55.0), 0.0, math.radians(30.0)))
    bpy.context.object.data.energy = 4.0


def force_solidify(one_weld):
    """Make the parts take `Solidify`, and pick which weld sits in front of it.

    The direction group and the baked shell both decline, which is the sequence `outline_mini` itself walks when a part
    cannot take them; `one_weld` then replaces whatever welds `add_mini_weld` built with the single `5e-4` one.
    """
    import importlib
    operators = importlib.import_module("bl_ext.user_default.uma_addon.uma_addon.addons.uma_addon.operators"
                                        ".AddonOperators")
    mini_outline = importlib.import_module("bl_ext.user_default.uma_addon.uma_addon.addons.uma_addon.operators"
                                           ".MiniOutline")

    def decline(*_args, **_kwargs):
        raise RuntimeError("route solid")

    mini_outline.outline_group = decline
    mini_outline.bake_shell = lambda *_args, **_kwargs: False
    return operators, mini_outline


def welded_one(meshes, operators):
    """Replace each part's welds with a single `5e-4` one in front of its `Solidify` - the pre-fix mechanism."""
    count = 0
    for obj in meshes:
        solidify = obj.modifiers.get(operators.FIXMINI_OUTLINE_MODIFIER)
        if solidify is None or solidify.type != 'SOLIDIFY':
            continue
        for modifier in [item for item in obj.modifiers if item.type == 'WELD']:
            obj.modifiers.remove(modifier)
        weld = obj.modifiers.new(name="Mini Outline Weld", type='WELD')
        weld.mode = 'ALL'
        weld.merge_threshold = 5e-4
        try:
            weld.loop_merge_type = 'ALL'
        except (AttributeError, TypeError):
            pass
        # `add_mini_weld` puts the welds first; keep that order so Solidify still sees a closed surface.
        obj.modifiers.move(obj.modifiers.find(weld.name), 0)
        count += 1
    print("ONE WELD on %d part(s)" % count)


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

    operators = None
    if ROUTE in {"solid-abc", "solid-one"}:
        operators, _outline = force_solidify(ROUTE == "solid-one")
    if SHADE is not None:
        # The library has to be appended before anything can be shaded with it, and that is the operator's job - so the
        # scene names the shader and one part is selected, which is what its poll insists on.
        bpy.context.scene.uma_scene.shader = SHADE
        for obj in bpy.context.view_layer.objects:
            obj.select_set(False)
        target = sorted(parts, key=lambda item: item.name)[0]
        target.select_set(True)
        bpy.context.view_layer.objects.active = target
        print("SHADING %s" % (bpy.ops.uma.apply_shader(),))
    if ROUTE != "none":
        for obj in bpy.context.view_layer.objects:
            obj.select_set(obj in parts)
        bpy.context.view_layer.objects.active = sorted(parts, key=lambda item: item.name)[0]
        print("OUTLINES %s" % (bpy.ops.uma.apply_outlines(),))
    if ROUTE == "solid-one":
        welded_one(parts, operators)

    frame(parts)
    bpy.context.scene.render.filepath = OUT
    bpy.ops.render.render(write_still=True)
    print("RENDER %s" % OUT)
    return 0


if __name__ == "__main__":
    sys.exit(main())
