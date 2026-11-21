"""The one-click outline pass: does it produce a picture that is the shell, and not the character?

    blender --background --factory-startup --python Tools/verify_outline_aov.py -- [<out.txt>] [--selftest]

`uma.setup_outline_aov` exists so a new file can be made testable without rebuilding the AOV graph by hand. This gate
asks five things of the result, all of them measurable and one of them the point of the exercise:

1. **the AOV is on the view layer** and named `outline` - the name the compositor and the comparison scripts look for;
2. **every shell material is Dithered** - a blended material is composited in a later pass and its AOV arrives with the
   wrong coverage, which is what the operator exists to prevent;
3. **each shell material writes it**: `Backfacing -> Invert -> AOV Output('outline')`, wired, not just present;
4. **the compositor has the switch** - a mix labelled `Toggle Outline Pass` whose factor is 0 for the beauty render
   and 1 for the line image;
5. **the two images are of different things**: the line pass is mostly paper (ink under a few percent) and the beauty
   render is not, and the two differ in mean tone.

`--selftest` runs the graph checks with no model: it builds the operator's own compositor into a fresh scene and asserts
the switch exists and moves, which is where the two silent failures were - a `Mix` left at its default 0.5 grey paper,
and a Render Layers node built before the AOV existed, so the socket it wires does not exist.
"""
import os
import sys

import bpy

RESULT = []
SIZE = 400


def say(line):
    print(line)
    RESULT.append(line)


def arguments():
    """`(out file, selftest, model)` from the command line - by *suffix*, not by position.

    By position is how the first version of this passed the report's own `.txt` to the pmx importer and died on
    `File signature is invalid: b'REND'`: `blender --python x.py -- <model> <out.txt>` and `-- <out.txt> <model>`
    are both reasonable orders to type.
    """
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    rest = [value for value in argv if not value.startswith("--")]
    model = next((value for value in rest if value.lower().endswith(".pmx")), None)
    out = next((value for value in rest if not value.lower().endswith(".pmx")), None)
    return out, "--selftest" in argv, model


def load_addon():
    import addon_utils
    addon_utils.enable("bl_ext.blender_org.mmd_tools", default_set=True, persistent=False)
    addon_utils.enable("bl_ext.user_default.uma_addon")
    import importlib
    return importlib.import_module(
        "bl_ext.user_default.uma_addon.uma_addon.addons.uma_addon.operators.OutlineAOV")


def measure(path):
    """Share of the frame that is ink, its mean tone, and how many distinct tones there are (a mask has two).

    The values are **linear**, which is what `Image.pixels` holds: white paper reads 1.0 and the shell's ink 0.23,
    while the PNG that carries the same frame shows about 0.90 and 0.52 because it is sRGB-encoded. The first version
    of this check demanded a mean above 0.9 and failed a correct render at 0.779.
    """
    import numpy as np
    image = bpy.data.images.load(path, check_existing=False)
    pixels = np.empty(len(image.pixels), dtype=np.float32)
    image.pixels.foreach_get(pixels)
    grey = pixels.reshape(-1, 4)[:, :3].mean(axis=1)
    bpy.data.images.remove(image)
    return 100.0 * float((grey < 0.5).mean()), float(grey.mean()), int(len(np.unique(np.round(grey, 3)))), float(grey[0])


def graph_checks(module):
    """The compositor half, with no model: a fresh scene, the operator's own graph, and the switch must move."""
    checks = []
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    import addon_utils
    addon_utils.enable("bl_ext.user_default.uma_addon", default_set=True, persistent=False)
    created, name = module.register_aov(bpy.context.view_layer)
    checks.append(("the view layer carries the %r AOV" % module.AOV_NAME,
                   name == module.AOV_NAME, "created" if created else "found"))
    node, factor = module.compositor_toggle(scene, bpy.context.view_layer)
    if node is None:
        return checks + [("the compositor gets a switch", False,
                          "compositor_toggle returned nothing - the Render Layers node has no %r socket"
                          % module.AOV_NAME)]
    labels = [(other.label or other.name) for other in scene.compositing_node_group.nodes]
    checks.append(("the compositor gets a switch labelled %r" % module.TOGGLE_LABEL,
                   node.label == module.TOGGLE_LABEL and factor is not None,
                   "nodes: %s" % ", ".join(labels)))
    # the polarity the protocol promises, read back rather than assumed
    values = []
    for value in (0.0, 1.0):
        factor.default_value = value
        values.append(float(factor.default_value))
    checks.append(("the switch sets 0 for the beauty render and 1 for the line image",
                   values == [0.0, 1.0], "factor read back %s" % values))
    # and the paper: white and black are *constants* on the line mix, so neither the AOV's own alpha nor a node default
    # (0.5 grey, which is what a Mix starts at) can decide what the sheet looks like
    line = scene.compositing_node_group.nodes.get(module.NODE_PREFIX + " Line")
    paper = module.mix_socket(line, "A") if line is not None else None
    ink = module.mix_socket(line, "B") if line is not None else None
    colours = (tuple(round(value, 2) for value in paper.default_value) if paper is not None else None,
               tuple(round(value, 2) for value in ink.default_value) if ink is not None else None)
    checks.append(("the sheet is white paper and black ink by construction",
                   colours == ((1.0, 1.0, 1.0, 1.0), (0.0, 0.0, 0.0, 1.0)),
                   "line mix A=%s B=%s" % colours))
    return checks


def fixture_checks(module, model_path):
    """With a model: shade it, run the operator, render both sides of the switch and measure them."""
    import numpy as np
    checks = []
    say("MODEL %r" % model_path)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    import addon_utils
    addon_utils.enable("bl_ext.blender_org.mmd_tools", default_set=True, persistent=False)
    addon_utils.enable("bl_ext.user_default.uma_addon", default_set=True, persistent=False)
    bpy.ops.mmd_tools.import_model(filepath=os.path.abspath(model_path), scale=0.08, types={'MESH', 'ARMATURE'},
                                   log_level='ERROR')
    meshes = [obj for obj in bpy.data.objects if obj.type == 'MESH']
    if not meshes:
        return [("the model imports", False, "no mesh objects")]
    body = max(meshes, key=lambda obj: len(obj.data.polygons))
    bpy.ops.object.select_all(action='DESELECT')
    body.select_set(True)
    bpy.context.view_layer.objects.active = body
    bpy.ops.uma.apply_shading_with_outlines()
    result = bpy.ops.uma.setup_outline_aov()
    checks.append(("the operator runs", result == {'FINISHED'}, "%s" % (result,)))

    shells = module.shell_materials(bpy.context)
    methods = sorted({str(getattr(material, "surface_render_method", "")) for material in shells})
    checks.append(("every shell material is dithered", bool(shells) and methods == ["DITHERED"],
                   "%d shell material(s), methods %s" % (len(shells), methods)))
    wired = [material.name for material in shells
             if (material.node_tree and material.node_tree.nodes.get(module.NODE_PREFIX + " Output") is not None
                 and material.node_tree.nodes[module.NODE_PREFIX + " Output"].inputs["Color"].is_linked)]
    checks.append(("every shell material writes the AOV",
                   bool(shells) and len(wired) == len(shells),
                   "%d of %d wired: %s" % (len(wired), len(shells), ", ".join(wired[:3]))))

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
    from mathutils import Vector
    low = Vector([min(corner[axis] for corner in body.bound_box) for axis in range(3)])
    high = Vector([max(corner[axis] for corner in body.bound_box) for axis in range(3)])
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

    node = scene.compositing_node_group.nodes.get(module.NODE_PREFIX + " Toggle")
    factor = next((socket for socket in node.inputs if socket.name == "Factor" and socket.type == 'VALUE'), None)
    found = {}
    for value, label in ((0.0, "beauty"), (1.0, "line")):
        factor.default_value = value
        path = os.path.join(os.path.expanduser("~"), "AppData", "Local", "Temp", "uma_outline_aov_%s.png" % label)
        scene.render.filepath = path
        bpy.ops.render.render(write_still=True)
        found[label] = measure(path)
        say("RENDER %-6s factor %.0f  ink %.2f%%  mean %.3f  levels %d  corner %.3f"
            % (label, value, found[label][0], found[label][1], found[label][2], found[label][3]))
    # the saved PNG goes through the scene's view transform (AgX by default), so an absolute "paper is 1.0" test is
    # wrong: measured, pure white paper reads 0.769 once it has been through AgX and back to linear. What is true
    # whatever the transform is the *share* of the frame that is light, and that the two passes are different pictures.
    checks.append(("the line pass is a sheet of paper with ink on it, not the character",
                   found["line"][0] < 3.0 and (100.0 - found["line"][0]) > 95.0
                   and found["line"][1] > found["beauty"][1] + 0.1,
                   "line pass: %.2f%% of the frame is light, ink %.2f%% (the beauty render: ink %.2f%%)"
                   % (100.0 - found["line"][0], found["line"][0], found["beauty"][0])))
    checks.append(("the switch changes the picture",
                   abs(found["line"][1] - found["beauty"][1]) > 0.05,
                   "mean tone differs by %.3f" % abs(found["line"][1] - found["beauty"][1])))
    # the AOV holds 0 where no material writes it - which is what lets an invert make the paper white
    output = next(other for other in scene.compositing_node_group.nodes if other.bl_idname == "NodeGroupOutput")
    for link in list(scene.compositing_node_group.links):
        if link.to_node.bl_idname == "NodeGroupOutput":
            scene.compositing_node_group.links.remove(link)
    scene.compositing_node_group.links.new(
        scene.compositing_node_group.nodes[module.NODE_PREFIX + " Render Layers"].outputs[module.AOV_NAME],
        output.inputs[0])
    path = os.path.join(os.path.expanduser("~"), "AppData", "Local", "Temp", "uma_outline_aov_raw.png")
    scene.render.filepath = path
    bpy.ops.render.render(write_still=True)
    image = bpy.data.images.load(path, check_existing=False)
    pixels = np.empty(len(image.pixels), dtype=np.float32)
    image.pixels.foreach_get(pixels)
    grey = pixels.reshape(-1, 4)[:, :3].mean(axis=1)
    bpy.data.images.remove(image)
    corner = float(grey[0])
    checks.append(("the AOV is 0 where nothing is drawn", corner < 0.01, "corner reads %.3f" % corner))
    return checks


def main():
    out, selftest, model = arguments()
    module = None
    try:
        module = load_addon()
    except Exception as error:                                  # noqa: BLE001 - reported, not raised
        say("CHECK %-62s FAIL   the operator's module did not import: %s: %s"
            % ("the add-on's OutlineAOV module imports", type(error).__name__, error))
        return 1
    checks = []
    # the model first, the graph afterwards: `fixture_checks` resets the file, and resetting *between* two
    # `addon_utils.enable` calls leaves mmd_tools' importer reading a stale file - measured, it reported
    # `File signature is invalid: b'REND'` for a pmx that every other probe imports, with the right path printed
    if not selftest:
        if model is None:
            say("CHECK %-62s FAIL   no model given: pass one after `--`, or use --selftest"
                % "the operator can be measured on a real character")
        else:
            checks += fixture_checks(module, model)
    checks += graph_checks(module)
    for name, passed, detail in checks:
        say("CHECK %-62s %s   %s" % (name, "PASS" if passed else "FAIL", detail))
    # Refuse to write the report anywhere that is not a text file. The first version of this took the first positional
    # argument as the report and the second as the model, so `-- <model.pmx>` wrote twelve lines of `CHECK` over a
    # 6.9 MB pmx - the argument parse is fixed, and this is the belt: a report is a `.txt`/`.md`/`.log`, not a model.
    if out:
        if not os.path.splitext(out)[1].lower() in (".txt", ".md", ".log"):
            say("REFUSED to write the report to %r - that is not a .txt/.md/.log, and this tool overwrote a model "
                "with one report already" % out)
            return 1
        with open(out, "w", encoding="utf-8") as handle:
            handle.write("\n".join(RESULT) + "\n")
    return 0 if all(passed for _name, passed, _detail in checks) else 1


if __name__ == "__main__":
    sys.exit(main())
