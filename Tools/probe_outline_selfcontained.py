"""Does the outline shell work on a character nobody shaded with our shader?

    blender --background --factory-startup --python Tools/probe_outline_selfcontained.py -- <model.pmx> <out dir>
            [--view head|full] [--size 700]

`apply_outlines` on its own - no `apply_shading`, so every surface material is whatever the pmx import made of it
(mmd_tools' own, wearing no group of ours at all). The question is whether the shell still finds the three things it
needs: the exported normal set (a pmx layer), the width attribute (a pmx edge weight x vertex colour), and the mask a
material discards on (a `triple=` token naming an image, which needs no shading of ours).

Renders `<view>_shell.png` and `<view>_noshell.png` beside a line that says what was cut, because "the shell was
built" and "the shell was built and cut in the right places" are different claims.
"""
import os
import sys

import bpy

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
MODEL, OUT = argv[0], argv[1]
VIEW = argv[argv.index("--view") + 1] if "--view" in argv else "head"
SIZE = int(argv[argv.index("--size") + 1]) if "--size" in argv else 700


def render(path):
    scene = bpy.context.scene
    scene.render.filepath = path
    bpy.ops.render.render(write_still=True)
    return path if os.path.exists(path) else None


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
    print("SURFACE the character wears %d material(s), none of them shaded by this add-on: %s"
          % (len(body.material_slots), ", ".join(sorted(slot.material.name for slot in body.material_slots
                                                       if slot.material is not None))[:200]))
    result = bpy.ops.uma.apply_outlines()
    print("OUTLINES %s" % (result,))

    scene = bpy.context.scene
    scene.render.engine = 'BLENDER_EEVEE'
    scene.render.film_transparent = False
    scene.render.use_compositing = False
    scene.render.resolution_x = scene.render.resolution_y = SIZE
    scene.render.resolution_percentage = 100
    world = scene.world or bpy.data.worlds.new("World")
    scene.world = world
    world.use_nodes = True
    background = world.node_tree.nodes.get("Background")
    if background is not None:
        background.inputs["Color"].default_value = (0.5, 0.5, 0.5, 1.0)
        background.inputs["Strength"].default_value = 1.0

    shell = [modifier for modifier in body.modifiers
             if modifier.type == 'NODES' and modifier.node_group is not None
             and "Outline" in modifier.node_group.name]
    if not shell:
        print("STOP no outline modifier was built")
        return 2
    print("MODIFIER %r -> %r" % (shell[0].name, shell[0].node_group.name))
    mesh = body.data
    print("ATTRIBUTES %s" % (sorted(attribute.name for attribute in mesh.attributes),))
    print("UV LAYERS %s" % (sorted(layer.name for layer in mesh.uv_layers),))

    # the camera: the head from the front, in the same place `probe_shell_coverage.py` puts it
    import math
    from mathutils import Vector
    low = Vector((min(corner[0] for corner in body.bound_box), min(corner[1] for corner in body.bound_box),
                   min(corner[2] for corner in body.bound_box)))
    high = Vector((max(corner[0] for corner in body.bound_box), max(corner[1] for corner in body.bound_box),
                   max(corner[2] for corner in body.bound_box)))
    centre = (low + high) * 0.5
    height = high.z - low.z
    target = Vector((centre.x, centre.y, low.z + height * (0.93 if VIEW == "head" else 0.55)))
    distance = height * (0.30 if VIEW == "head" else 1.4)
    bpy.ops.object.camera_add(location=(target.x, target.y - distance, target.z))
    camera = bpy.context.object
    camera.data.lens = 85.0
    direction = target - camera.location
    camera.rotation_euler = direction.to_track_quat('-Z', 'Y').to_euler()
    scene.camera = camera
    for modifier in shell:
        for item in modifier.node_group.interface.items_tree:
            if item.item_type == 'SOCKET' and item.in_out == 'INPUT' and item.name == "Camera":
                item.default_value = camera

    render(os.path.join(OUT, "%s_shell.png" % VIEW))
    for modifier in shell:
        modifier.show_render = False
    render(os.path.join(OUT, "%s_noshell.png" % VIEW))
    print("DONE %s/%s_shell.png and _noshell.png" % (OUT, VIEW))
    return 0


if __name__ == "__main__":
    sys.exit(main())
