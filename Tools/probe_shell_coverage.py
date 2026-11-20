"""What the outline shell actually draws over, on one model, from one camera - rendered so a person can judge it.

    blender --background --factory-startup --python Tools/probe_shell_coverage.py -- <model.pmx> <out dir>
            [--view head|full] [--size 700] [--no-alpha-cut]

Three renders per view, from one camera:

* `<view>_shell.png`   - the character with the outline shell, as a user sees it;
* `<view>_noshell.png` - the same frame without the shell (the modifier's `show_render` off);
* `<view>_ink.png`     - the difference, black where the shell drew - the shell's pass isolated by subtraction, the same
  estimator `Tools/render_outline_views.py` and `Tools/compare_outline_renders.py` use on the far side of this comparison.

The question it answers is not "does the line look right" but "*what does the hull cover that the surface should*" -
which is how the Curren Chan lace veil was found: the viewer's outline pass puts 21,571 px of thin rim on that head, and
the shell filled the veil solid.

What that investigation established, and what it did not (Curren Chan 1038 costume 26, `outline_investigation/` beside the
model):

* the ornament is `mtl_chr1038_26_hair_Alpha0` / `_Alpha1` - the game's `AlphaNolineToonHair/TSER` shader, 161 faces
  each, at x 0.09-0.19 / z 1.32-1.49;
* its transparency is **not** a hole in the triple mask: 3.1% of its corners read below 0.5 on
  `tex_chr1038_26_hair_base`, and its diffuse alpha is 1.000 everywhere, so the mask route cannot cut it;
* cutting the shell over those faces changed the ink by **-2 px** - the fill is not the ornament's own hull;
* the add-on shades it with the **same** `Uma Shader` group as plain hair, while the viewer's own surface pass does
  `clip(base.blue - 0.5)` in both its Toon and Outline passes (`Assets/Resources/Materials/UmaShaderBase.shader:89,144`);
* applying that discard to the *surface* materials by hand made the veil opaque black rather than the viewer's lace, so
  the rule as implemented is not yet the game's - the remaining question is what the game's `Alpha*` shader family does
  that `clip(base.b - 0.5)` alone does not.
"""
import math
import os
import sys

import bpy
from mathutils import Vector

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
MODEL, OUT = argv[0], argv[1]


def option(name, default=None):
    return argv[argv.index(name) + 1] if name in argv else default


VIEW = option("--view", "head")
SIZE = int(option("--size", "700"))


def render(path):
    scene = bpy.context.scene
    scene.render.filepath = path
    bpy.ops.render.render(write_still=True)
    if not os.path.exists(path):
        print("MISSING %s" % path)
        return None
    return path


def main():
    os.makedirs(OUT, exist_ok=True)
    import addon_utils
    addon_utils.enable("bl_ext.blender_org.mmd_tools", default_set=True, persistent=False)
    addon_utils.enable("bl_ext.user_default.uma_addon", default_set=True, persistent=False)
    bpy.ops.mmd_tools.import_model(filepath=os.path.abspath(MODEL), scale=0.08,
                                   types={'MESH', 'ARMATURE'}, log_level='ERROR')
    meshes = [obj for obj in bpy.data.objects if obj.type == 'MESH']
    if not meshes:
        print("STOP the import produced no meshes")
        return 2
    body = max(meshes, key=lambda obj: len(obj.data.polygons))
    bpy.ops.object.select_all(action='DESELECT')
    body.select_set(True)
    bpy.context.view_layer.objects.active = body
    print("SHADING %s" % (bpy.ops.uma.apply_shading_with_outlines(),))

    scene = bpy.context.scene
    scene.render.engine = 'BLENDER_EEVEE'
    scene.render.film_transparent = False
    scene.render.use_compositing = False
    scene.render.use_sequencer = False
    scene.render.resolution_x = scene.render.resolution_y = SIZE
    scene.view_settings.view_transform = 'Standard'

    # the frame: the head, or the whole character, by the same rule `render_outline_views.py` uses (up is +Z here)
    low = Vector((1e9, 1e9, 1e9))
    high = Vector((-1e9, -1e9, -1e9))
    for obj in meshes:
        for corner in obj.bound_box:
            world = obj.matrix_world @ Vector(corner)
            for axis in range(3):
                low[axis] = min(low[axis], world[axis])
                high[axis] = max(high[axis], world[axis])
    height = max(high.z - low.z, 1e-4)
    if VIEW == "full":
        target = (low + high) * 0.5
        distance = height * 1.6
    else:
        target = Vector((high.x * 0.02, (low.y + high.y) * 0.5, low.z + height * 0.87))
        distance = height * 0.42

    camera_data = bpy.data.cameras.new("probe_cam")
    camera = bpy.data.objects.new("probe_cam", camera_data)
    scene.collection.objects.link(camera)
    camera_data.lens = 50                      # 39.6 degrees, the viewer's own screenshot lens
    camera_data.sensor_width = 36
    camera.location = target + Vector((0.0, -distance, distance * 0.10))
    camera.rotation_euler = (target - camera.location).to_track_quat('-Z', 'Y').to_euler()
    scene.camera = camera

    world = bpy.data.worlds.new("probe_world")
    world.use_nodes = True
    world.node_tree.nodes["Background"].inputs[0].default_value = (0.5, 0.5, 0.53, 1.0)
    scene.world = world

    shell = next((modifier for modifier in body.modifiers if modifier.type == 'NODES'), None)
    if shell is None:
        print("STOP the shading run put no shell on %s" % body.name)
        return 2
    shell.show_render = True
    bpy.context.view_layer.update()
    with_shell = render(os.path.join(OUT, "%s_shell.png" % VIEW))
    shell.show_render = False
    bpy.context.view_layer.update()
    without = render(os.path.join(OUT, "%s_noshell.png" % VIEW))
    shell.show_render = True
    print("TARGET %s distance %.3f height %.3f" % (tuple(round(v, 3) for v in target), distance, height))
    print("WROTE %s and %s" % (with_shell, without))
    return 0


if __name__ == "__main__":
    sys.exit(main())
