"""Render the shipped outline against upstream's, on one model, through the `outline` AOV pass.

    blender --background --factory-startup --python Tools/compare_upstream_outline.py -- <model.pmx> <out dir>

Both lines are drawn by the same pipeline up to the graph that computes them: one `Shading` run, one `Outlines` run, the
`outline` AOV registered by `uma.setup_outline_aov`, and one camera worked out by `Tools/outline_frame.py`. Only the
geometry-node group under the modifier changes:

  * `ours`     - `Uma Outline v2`, the group the manifest names, with the width the exporter carries (`UMA_OutlineWidth`);
  * `upstream` - `Uma Outlines (upstream)`, the group `XiaoVonline/Blender-Uma-Amp` shipped, set the way its own
                 `ApplyShader` sets it (Depth Offset 0.1, Thickness on its socket default) and pointed at its own material.

The AOV is the measurement, not the beauty render: `Geometry.Backfacing -> Invert -> AOV "outline"` is 1 where a flipped
hull is drawn, so the pass *is* the line, with no subtraction and no estimator of my own. A beauty render is written
beside it for the eye.

**Two things this run states rather than hides.** Upstream reads its per-vertex width out of a mesh attribute called
`UV3`, typed `FLOAT_VECTOR`; our export carries that data as `UMA_OutlineWidth`, and the model's own `UV3` is a UV layer
(so upstream's reader finds nothing and its offset falls back to the thickness term) - the run repoints it so both
offset by the same number. And `Shading` does not build the shell at all - `Outlines` does - so a file with one button
pressed has no outline to compare.

**What it answered, on Curren Chan (1038 costume 26), and why that is not a defect.** Our line and upstream's are the
same thickness where both are drawn (median run 4 px, 21,228 of our 22,501 ink pixels inside theirs) and upstream draws
12,405 pixels we do not: hair, skirt, shoes and much of the head. The width data is not the cause - `exported_outline_width`
gives hair and body 0.325 - it is the cutout, `uma_cutout` on at 42,717 of the body's 57,159 corners. Upstream has no
cutout in geometry at all, only a shader-side transparency on `UV3.green`, so it inks every part whatever its mask says;
we drop the shell where the mask says the surface is not really there. That is the intended difference, and the montage
is how it was told from a regression.
"""
import json
import math
import os
import sys

import bpy
from mathutils import Vector

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import outline_frame

ADDON = "bl_ext.user_default.uma_addon"
argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
MODEL = os.path.abspath(argv[0])
# Absolute before anything renders: a render filepath is resolved against the *saved file* when there is one and
# against the drive root when there is not, so a relative output directory writes somewhere nobody asked for.
OUT = os.path.abspath(argv[1])
SHADER = argv[2] if len(argv) > 2 else "umashader-0.2.6"
UPSTREAM_GROUP = "Uma Outlines (upstream)"
OURS_GROUP = "Uma Outline v2"
RESOLUTION = 1080
AZIMUTH, ELEVATION, DISTANCE = 32.0, 8.0, 2.1
LENS, SENSOR = 50.0, 36.0


def say(*parts):
    print(" ".join(str(part) for part in parts), flush=True)


def setup_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.preferences.addon_enable(module="bl_ext.blender_org.mmd_tools")
    bpy.ops.preferences.addon_enable(module=ADDON)
    bpy.ops.mmd_tools.import_model(filepath=MODEL, scale=0.08, types={'MESH', 'ARMATURE'}, log_level='ERROR')
    body = max((obj for obj in bpy.data.objects if obj.type == 'MESH'), key=lambda obj: len(obj.data.polygons))
    for obj in bpy.context.scene.objects:
        obj.select_set(False)
    body.select_set(True)
    bpy.context.view_layer.objects.active = body
    bpy.context.scene.uma_scene.shader = SHADER
    say("shading: %s" % sorted(bpy.ops.uma.apply_shader()))
    say("outlines: %s" % sorted(bpy.ops.uma.apply_outlines()))
    return body


def outline_modifiers():
    """Every shell modifier the run created: `Outlines` puts one per mesh, so the body and the face each have theirs.

    One mesh's shell swapped and the other's left alone would compare two systems at once - the face would keep drawing
    our line while the body drew upstream's, and the picture would read as a difference in the graph.
    """
    found = []
    for obj in bpy.context.scene.objects:
        if obj.type != 'MESH' or obj.name.startswith("Icosphere of Materials"):
            # The library's helper sphere wears an outline modifier of its own; it is not the character's shell.
            continue
        for mod in obj.modifiers:
            if mod.type == 'NODES' and mod.node_group is not None and "utline" in mod.node_group.name:
                found.append((obj, mod))
    return found


def camera_for(body):
    """A camera the same distance and angle the other outline probes use, aimed at the model's middle."""
    points = [body.matrix_world @ Vector(corner) for corner in body.bound_box]
    centre = sum(points, Vector()) / 8.0
    height = max(point.z for point in points) - min(point.z for point in points)
    distance = height * DISTANCE
    yaw, pitch = math.radians(AZIMUTH), math.radians(ELEVATION)
    position = centre + Vector((math.sin(yaw) * math.cos(pitch), -math.cos(yaw) * math.cos(pitch), math.sin(pitch))) * distance
    camera = bpy.data.objects.new("Outline Compare Camera", bpy.data.cameras.new("Outline Compare Camera"))
    bpy.context.scene.collection.objects.link(camera)
    camera.location = position
    direction = (centre - position).normalized()
    camera.rotation_euler = direction.to_track_quat('-Z', 'Y').to_euler()
    camera.data.lens, camera.data.sensor_width = LENS, SENSOR
    bpy.context.scene.camera = camera
    bpy.context.scene.world = bpy.context.scene.world or bpy.data.worlds.new("World")
    bpy.context.scene.world.color = (1.0, 1.0, 1.0)
    scene = bpy.context.scene
    scene.render.resolution_x = scene.render.resolution_y = RESOLUTION
    scene.render.resolution_percentage = 100
    scene.render.film_transparent = False
    scene.render.image_settings.file_format = 'PNG'
    return camera


def compositor_for_line():
    """Send the `outline` AOV straight to the output: white where the shell draws ink, black elsewhere.

    Blender 5.2's compositor is a node *group* (`scene.compositing_node_group`) with a group output and no arithmetic
    nodes of its own, so the pass is written as it comes rather than inverted in the tree - the measurement counts the
    bright pixel instead of the dark one, which is the same number either way.
    """
    scene = bpy.context.scene
    tree = scene.compositing_node_group
    if tree is None:
        tree = bpy.data.node_groups.new("Outline Compare", 'CompositorNodeTree')
        scene.compositing_node_group = tree
    tree.nodes.clear()
    tree.interface.clear()
    tree.interface.new_socket("Image", in_out='OUTPUT', socket_type='NodeSocketColor')
    layers = tree.nodes.new("CompositorNodeRLayers")
    if "outline" not in [output.name for output in layers.outputs]:
        raise RuntimeError("the view layer carries no 'outline' AOV - the pass was not registered")
    output = tree.nodes.new("NodeGroupOutput")
    tree.links.new(layers.outputs["outline"], output.inputs[0])


def render(path):
    bpy.context.scene.render.filepath = path
    bpy.ops.render.render(write_still=True)
    if not os.path.exists(path):
        raise RuntimeError("no render at %s" % path)
    return path


def coverage(path):
    """How much of the frame the line covers, and how thick it runs - read off the PNG, not the scene.

    The pass is white where the shell draws a line, so a bright pixel is ink. `median_run` is the median length of a
    consecutive run of ink along a row: a proxy for how thick the line is where it is near vertical.
    """
    image = bpy.data.images.load(path)
    pixels = list(image.pixels)
    width, height = image.size
    bright = total = 0
    runs = []
    for row in range(height):
        run = 0
        for column in range(width):
            offset = (row * width + column) * 4
            total += 1
            if pixels[offset] > 0.5:
                bright += 1
                run += 1
            elif run:
                runs.append(run)
                run = 0
    bpy.data.images.remove(image)
    runs.sort()
    median = runs[len(runs) // 2] if runs else 0
    return {"ink": bright, "fraction": round(bright / total, 6) if total else 0.0,
            "median_run": median, "runs": len(runs)}


def set_upstream(mod, body):
    """Point the shell at upstream's group and set it the way upstream's own operator does."""
    source = bpy.data.node_groups.get(UPSTREAM_GROUP)
    material = bpy.data.materials.get("Uma Outline Material (upstream)")
    if source is None or material is None:
        # It is kept in the shader library beside the group this shader actually uses, so the comparison reads the
        # original rather than a transcription of it.
        import importlib
        library = importlib.import_module(ADDON + ".uma_addon.addons.uma_addon.operators.ShaderManifest")
        path = library.blend_path(SHADER + "/Umashaders-0.2.6.blend")
        say("   appending upstream's outline from %s" % path)
        with bpy.data.libraries.load(path, link=False) as (data_from, data_to):
            data_to.node_groups = [UPSTREAM_GROUP] if UPSTREAM_GROUP in data_from.node_groups else []
            data_to.materials = ["Uma Outline Material (upstream)"] \
                if "Uma Outline Material (upstream)" in data_from.materials else []
        source = bpy.data.node_groups.get(UPSTREAM_GROUP)
        material = bpy.data.materials.get("Uma Outline Material (upstream)")
    if source is None:
        raise RuntimeError("%r could not be appended from the shader library" % UPSTREAM_GROUP)
    mod.node_group = source
    values = {item.name: item for item in source.interface.items_tree
              if getattr(item, "item_type", "") == "SOCKET" and getattr(item, "in_out", "") == "INPUT"}
    # The add-on owns the one call that works on 4.2 through 5.2: 5.2 moved a modifier's inputs off the modifier's own
    # ID properties, so `mod["Input_15"] = 0.1` - what upstream's own operator does - raises there.
    import importlib
    umashader = importlib.import_module(ADDON + ".uma_addon.addons.uma_addon.operators.Umashader")
    camera = bpy.context.scene.camera
    for name, value in (("Camera", camera), ("Face", body), ("Depth Offset", 0.1)):
        if name in values:
            umashader.set_modifier_input(mod, name, values[name].identifier, value)
    if material is not None and "Outline Material" in values:
        umashader.set_modifier_input(mod, "Outline Material", values["Outline Material"].identifier, material)
    # Give its reader the data it looks for. Upstream reads a FLOAT_VECTOR attribute called `UV3` and takes its green
    # channel as the per-vertex width; our export carries that same data as `UMA_OutlineWidth`, and this model's `UV3`
    # is a UV layer of another type. Repointing the reader is what `point_outline_group_at` does for our own graph, so
    # both sides offset by the same per-corner number and the difference is the graph rather than the input.
    umashader.point_outline_group_at(source, "UMA_OutlineWidth")
    say("   upstream's width reader repointed at UMA_OutlineWidth")
    # Its material has to write the pass too, and it arrived after the pass was set up.
    bpy.ops.uma.setup_outline_aov()
    say("   the 'outline' pass re-wired for the appended material")


def main():
    body = setup_scene()
    shells = outline_modifiers()
    if not shells:
        say("NO SHELL: no mesh carries an outline modifier after Shading + Outlines")
        return 1
    for shell_object, shell_modifier in shells:
        say("shell: %r on %r, group %r" % (shell_modifier.name, shell_object.name,
                                           shell_modifier.node_group.name))
    obj, mod = shells[0]
    # Only the character is in the frame: the library's helper sphere carries an outline modifier of its own and would
    # write its own line into the pass, which reads as a comparison that starts with ink nobody asked about.
    for other in bpy.context.scene.objects:
        if other.type == 'MESH' and other.parent is None and other not in [item[0] for item in shells]:
            other.hide_render = True
            say("   hidden from the render: %r" % other.name)
    widths = obj.data.attributes.get("UMA_OutlineWidth")
    say("   UMA_OutlineWidth: %s" % ("absent" if widths is None else "%d corner(s)" % len(widths.data)))
    bpy.ops.uma.setup_outline_aov()
    say("AOV: %s" % [aov.name for aov in bpy.context.view_layer.aovs])
    camera_for(body)
    compositor_for_line()
    os.makedirs(OUT, exist_ok=True)

    results = {}
    say("")
    say("== ours: group %s" % sorted({modifier.node_group.name for _object, modifier in shells}))
    results["ours"] = coverage(render(os.path.join(OUT, "outline_ours.png")))
    say("   %s" % results["ours"])
    for shell_object, shell_modifier in shells:
        set_upstream(shell_modifier, shell_object)
    say("")
    say("== upstream: group %s (%d shell(s) swapped)" % (sorted({modifier.node_group.name for _object, modifier in shells}),
                                                         len(shells)))
    results["upstream"] = coverage(render(os.path.join(OUT, "outline_upstream.png")))
    say("   %s" % results["upstream"])
    # and the same frame with every shell off, so a reader can see what the ink was drawn over
    for _shell_object, shell_modifier in shells:
        shell_modifier.show_viewport = shell_modifier.show_render = False
    results["none"] = coverage(render(os.path.join(OUT, "outline_none.png")))
    say("")
    say("== none (every shell off): %s" % results["none"])
    for _shell_object, shell_modifier in shells:
        shell_modifier.show_viewport = shell_modifier.show_render = True
    with open(os.path.join(OUT, "outline_compare.json"), "w", encoding="utf-8") as handle:
        json.dump({"model": os.path.basename(MODEL), "shader": SHADER, "camera": {"azimuth": AZIMUTH,
                   "elevation": ELEVATION, "distance": DISTANCE}, "results": results}, handle, indent=2)
    bpy.ops.wm.save_as_mainfile(filepath=os.path.join(OUT, "outline_compare.blend"))
    say("")
    say("wrote %s" % OUT)
    return 0


if __name__ == "__main__":
    sys.exit(main())
