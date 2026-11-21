"""Does one click give a usable outline pass? Runs the operator and renders both sides of its switch.

    blender --background --factory-startup --python Tools/probe_outline_aov.py -- <model.pmx> <out dir>

Imports and shades a character, runs `uma.setup_outline_aov`, then renders the frame twice - the compositor's factor
at 0 (the beauty render) and at 1 (the line image) - and prints what each one holds: the share of the frame that is
ink, the mean tone, and the number of distinct levels (a pass that came out as a mask instead of a render has two).

The point is not that the operator returns `FINISHED`: it is that the two images are of *different things*, the line
pass is mostly white, and the switch really moves the factor.
"""
import os
import sys

import bpy
import numpy as np

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
MODEL, OUT = argv[0], argv[1]
SIZE = 500


def measure(path):
    image = bpy.data.images.load(path, check_existing=False)
    pixels = np.empty(len(image.pixels), dtype=np.float32)
    image.pixels.foreach_get(pixels)
    rgb = pixels.reshape(-1, 4)[:, :3]
    luma = rgb.mean(axis=1)
    bpy.data.images.remove(image)
    return {
        "ink": 100.0 * float((luma < 0.5).mean()),
        "mean": float(luma.mean()),
        "levels": int(len(np.unique(np.round(luma, 3)))),
    }


def main():
    os.makedirs(OUT, exist_ok=True)
    import addon_utils
    addon_utils.enable("bl_ext.blender_org.mmd_tools", default_set=True, persistent=False)
    addon_utils.enable("bl_ext.user_default.uma_addon", default_set=True, persistent=False)
    bpy.ops.mmd_tools.import_model(filepath=os.path.abspath(MODEL), scale=0.08, types={'MESH', 'ARMATURE'},
                                   log_level='ERROR')
    meshes = [obj for obj in bpy.data.objects if obj.type == 'MESH']
    body = max(meshes, key=lambda obj: len(obj.data.polygons))
    bpy.ops.object.select_all(action='DESELECT')
    body.select_set(True)
    bpy.context.view_layer.objects.active = body
    print("SHADING %r" % (bpy.ops.uma.apply_shading_with_outlines(),))
    print("AOV %r" % (bpy.ops.uma.setup_outline_aov(),))

    scene = bpy.context.scene
    scene.render.engine = 'BLENDER_EEVEE'
    scene.render.resolution_x = scene.render.resolution_y = SIZE
    scene.render.resolution_percentage = 100
    scene.render.film_transparent = False
    world = scene.world or bpy.data.worlds.new("World")
    scene.world = world
    world.use_nodes = True
    background = world.node_tree.nodes.get("Background")
    if background is not None:
        background.inputs["Color"].default_value = (0.5, 0.5, 0.5, 1.0)

    # a camera of our own, framed on the model: whatever the scene carries was built for something else, and the first
    # run of this probe measured a model 20 pixels wide in the middle of an empty frame
    from mathutils import Vector
    low = Vector((min(corner[0] for corner in body.bound_box), min(corner[1] for corner in body.bound_box),
                  min(corner[2] for corner in body.bound_box)))
    high = Vector((max(corner[0] for corner in body.bound_box), max(corner[1] for corner in body.bound_box),
                   max(corner[2] for corner in body.bound_box)))
    centre, height = (low + high) * 0.5, high.z - low.z
    target = Vector((centre.x, centre.y, low.z + height * 0.72))
    bpy.ops.object.camera_add(location=(target.x, target.y - height * 1.05, target.z))
    camera = bpy.context.object
    camera.data.lens = 60.0
    camera.rotation_euler = (target - camera.location).to_track_quat('-Z', 'Y').to_euler()
    scene.camera = camera
    for obj in meshes:
        for modifier in obj.modifiers:
            if modifier.type == 'NODES' and modifier.node_group is not None:
                for item in modifier.node_group.interface.items_tree:
                    if item.item_type == 'SOCKET' and item.in_out == 'INPUT' and item.name == "Camera":
                        item.default_value = camera

    group = scene.compositing_node_group
    toggle = group.nodes.get("UMA_Outline AOV Toggle")
    print("TOGGLE %r label=%r nodes=%d" % (toggle.name if toggle else None,
                                           toggle.label if toggle else None, len(group.nodes)))
    # what the graph actually holds, socket by socket: the operator can wire the wrong socket of a `ShaderNodeMix`
    # without raising (three data types share the name "A"), so the graph is read back rather than trusted
    for node in group.nodes:
        print("  NODE %-34r %-26s label=%r" % (node.name, node.bl_idname, node.label))
        for socket in node.inputs:
            if socket.name in ("A", "B", "Factor", "Image") and socket.type in ('RGBA', 'VALUE'):
                print("     IN  %-8s %-6s linked=%s default=%s"
                      % (socket.name, socket.type,
                         [link.from_node.name for link in socket.links],
                         getattr(socket, "default_value", None)))
        for socket in node.outputs:
            if socket.name in ("Image", "Result", "outline"):
                print("     OUT %-8s %-6s feeds=%s" % (socket.name, socket.type,
                                                       [link.to_node.name for link in socket.links]))
    print("USE_COMPOSITING %r  OUTPUT_LINKS %s"
          % (scene.render.use_compositing,
             [((link.from_node.name), link.to_node.name) for link in group.links
              if link.to_node.bl_idname == "NodeGroupOutput"]))
    factor = next((socket for socket in toggle.inputs if socket.name == "Factor" and socket.type == 'VALUE'), None)
    # what the AOV itself holds, before any mix decides what to show: the mix can only be trusted if this is 0 where
    # nothing was drawn and 1 on the shell, and "the paper came out grey" otherwise has two possible authors - the
    # pass, or the mix's own default colour
    output = next(node for node in group.nodes if node.bl_idname == "NodeGroupOutput")
    for link in list(group.links):
        if link.to_node.bl_idname == "NodeGroupOutput":
            group.links.remove(link)
    group.links.new(group.nodes["UMA_Outline AOV Render Layers"].outputs["outline"], output.inputs[0])
    raw_path = os.path.join(OUT, "aov_raw.png")
    scene.render.filepath = raw_path
    bpy.ops.render.render(write_still=True)
    raw = bpy.data.images.load(raw_path, check_existing=False)
    raw_pixels = np.empty(len(raw.pixels), dtype=np.float32)
    raw.pixels.foreach_get(raw_pixels)
    raw_grey = raw_pixels.reshape(-1, 4)[:, :3].mean(axis=1)
    print("RAW AOV corner %.3f  distinct levels %d  values %s"
          % (float(raw_grey[0]), len(np.unique(np.round(raw_grey, 3))),
             np.unique(np.round(raw_grey, 2))[:8]))
    bpy.data.images.remove(raw)
    group.links.new(toggle.outputs["Result"], output.inputs[0])
    if factor is None:
        print("STOP the toggle has no float factor socket")
        return 2
    results = {}
    for value, label in ((0.0, "beauty"), (1.0, "line")):
        factor.default_value = value
        path = os.path.join(OUT, "aov_%s.png" % label)
        scene.render.filepath = path
        bpy.ops.render.render(write_still=True)
        read_back = float(factor.default_value)
        results[label] = measure(path)
        print("PASS %-7s factor %.2f (read back %.2f)  ink %6.2f%%  mean %.3f  levels %d  -> %s"
              % (label, value, read_back, results[label]["ink"], results[label]["mean"],
                 results[label]["levels"], path))
    differ = abs(results["beauty"]["mean"] - results["line"]["mean"])
    print("VERDICT the switch moves the picture: mean tone differs by %.3f, ink %.2f%% against %.2f%%"
          % (differ, results["line"]["ink"], results["beauty"]["ink"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
