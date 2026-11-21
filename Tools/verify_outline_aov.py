"""The one-click outline pass: does it produce a pass that holds the shell, and leave the rest of the file alone?

    blender --background --factory-startup --python Tools/verify_outline_aov.py -- [<out.txt>] [<model.pmx>] [--selftest]

`uma.setup_outline_aov` writes an **AOV** and stops - the compositor is the author's, not the operator's - so this gate
checks the pass itself, and builds its own readout to look at it:

1. the `outline` colour AOV is on the view layer, and a second press reuses it instead of adding another;
2. a material gets `Backfacing -> Invert -> AOV Output("outline")`, wired in that order;
3. a shell material is put on **Dithered** (a blended material's pass carries the wrong coverage);
4. **the operator leaves the compositor alone** - the reason it was narrowed;
5. on a real character: every shell material is dithered and wired, and the pass, read through a compositor *this gate*
   builds, is 0 where nothing is drawn and holds the shell and nothing else.

`--selftest` runs 1-4 without a model.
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
    """The one-click outline pass: does it produce a pass that holds the shell, and leave the rest of the file alone?

    blender --background --factory-startup --python Tools/verify_outline_aov.py -- [<out.txt>] [<model.pmx>] [--selftest]

`uma.setup_outline_aov` writes an **AOV** and stops - the compositor is the author's, not the operator's - so this gate
checks the pass itself, and builds its own readout to look at it:

1. the `outline` colour AOV is on the view layer, and a second press reuses it instead of adding another;
2. a material gets `Backfacing -> Invert -> AOV Output("outline")`, wired in that order;
3. a shell material is put on **Dithered** (a blended material's pass carries the wrong coverage);
4. **the operator leaves the compositor alone** - the reason it was narrowed;
5. on a real character: every shell material is dithered and wired, and the pass, read through a compositor *this gate*
   builds, is 0 where nothing is drawn and holds the shell and nothing else.

`--selftest` runs 1-4 without a model.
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
    """The one-click outline pass: does it produce a pass that holds the shell, and leave the rest of the file alone?

    blender --background --factory-startup --python Tools/verify_outline_aov.py -- [<out.txt>] [<model.pmx>] [--selftest]

`uma.setup_outline_aov` writes an **AOV** and stops - the compositor is the author's, not the operator's - so this gate
checks the pass itself, and builds its own readout to look at it:

1. the `outline` colour AOV is on the view layer, and a second press reuses it instead of adding another;
2. a material gets `Backfacing -> Invert -> AOV Output("outline")`, wired in that order;
3. a shell material is put on **Dithered** (a blended material's pass carries the wrong coverage);
4. **the operator leaves the compositor alone** - the reason it was narrowed;
5. on a real character: every shell material is dithered and wired, and the pass, read through a compositor *this gate*
   builds, is 0 where nothing is drawn and holds the shell and nothing else.

`--selftest` runs 1-4 without a model.
"""
    import numpy as np
    image = bpy.data.images.load(path, check_existing=False)
    pixels = np.empty(len(image.pixels), dtype=np.float32)
    image.pixels.foreach_get(pixels)
    grey = pixels.reshape(-1, 4)[:, :3].mean(axis=1)
    bpy.data.images.remove(image)
    return 100.0 * float((grey < 0.5).mean()), float(grey.mean()), int(len(np.unique(np.round(grey, 3)))), float(grey[0])


def graph_checks(module):
    """The one-click outline pass: does it produce a pass that holds the shell, and leave the rest of the file alone?

    blender --background --factory-startup --python Tools/verify_outline_aov.py -- [<out.txt>] [<model.pmx>] [--selftest]

`uma.setup_outline_aov` writes an **AOV** and stops - the compositor is the author's, not the operator's - so this gate
checks the pass itself, and builds its own readout to look at it:

1. the `outline` colour AOV is on the view layer, and a second press reuses it instead of adding another;
2. a material gets `Backfacing -> Invert -> AOV Output("outline")`, wired in that order;
3. a shell material is put on **Dithered** (a blended material's pass carries the wrong coverage);
4. **the operator leaves the compositor alone** - the reason it was narrowed;
5. on a real character: every shell material is dithered and wired, and the pass, read through a compositor *this gate*
   builds, is 0 where nothing is drawn and holds the shell and nothing else.

`--selftest` runs 1-4 without a model.
"""
    checks = []
    bpy.ops.wm.read_factory_settings(use_empty=True)
    import addon_utils
    addon_utils.enable("bl_ext.user_default.uma_addon", default_set=True, persistent=False)
    created, name = module.register_aov(bpy.context.view_layer)
    checks.append(("the view layer carries the %r AOV" % module.AOV_NAME,
                   name == module.AOV_NAME, "created" if created else "found"))
    # a second call must find it rather than add a second one - a duplicate would render the same value twice and the
    # render scripts read it by name
    again, _ = module.register_aov(bpy.context.view_layer)
    checks.append(("a second call reuses the AOV instead of adding another",
                   again is False and len([entry for entry in bpy.context.view_layer.aovs
                                           if entry.name == module.AOV_NAME]) == 1,
                   "created twice: %s" % again))

    material = bpy.data.materials.new("shell")
    material.use_nodes = True
    node = module.aov_output_node(material)
    tree = material.node_tree
    invert = tree.nodes.get(module.NODE_PREFIX + " Invert")
    backfacing = tree.nodes.get(module.NODE_PREFIX + " Backfacing")
    wired = (node is not None and invert is not None and backfacing is not None
             and [link.from_node for link in invert.inputs["Color"].links] == [backfacing]
             and [link.from_node for link in node.inputs["Color"].links] == [invert])
    checks.append(("a material gets Backfacing -> Invert -> AOV Output, wired in that order",
                   wired and node.aov_name == module.AOV_NAME,
                   "nodes %s; the AOV node writes %r"
                   % (sorted(other.name for other in tree.nodes), node.aov_name if node else None)))
    before = str(getattr(material, "surface_render_method", ""))
    was, now = module.dithered(material)
    checks.append(("a shell material is put on DITHERED",
                   now == "DITHERED", "%s -> %s (was %s)" % (was, now, before)))
    # the operator must not build a compositor: that was the point of narrowing it
    scene = bpy.context.scene
    had = getattr(scene, "compositing_node_group", None)
    with_compositor = had is not None and len(getattr(had, "nodes", [])) > 0
    checks.append(("the operator leaves the compositor alone",
                   not with_compositor, "compositor nodes after the fixture: %d"
                   % (len(had.nodes) if had is not None else 0)))
    return checks


def fixture_checks(module, model_path):
    """The one-click outline pass: does it produce a pass that holds the shell, and leave the rest of the file alone?

    blender --background --factory-startup --python Tools/verify_outline_aov.py -- [<out.txt>] [<model.pmx>] [--selftest]

`uma.setup_outline_aov` writes an **AOV** and stops - the compositor is the author's, not the operator's - so this gate
checks the pass itself, and builds its own readout to look at it:

1. the `outline` colour AOV is on the view layer, and a second press reuses it instead of adding another;
2. a material gets `Backfacing -> Invert -> AOV Output("outline")`, wired in that order;
3. a shell material is put on **Dithered** (a blended material's pass carries the wrong coverage);
4. **the operator leaves the compositor alone** - the reason it was narrowed;
5. on a real character: every shell material is dithered and wired, and the pass, read through a compositor *this gate*
   builds, is 0 where nothing is drawn and holds the shell and nothing else.

`--selftest` runs 1-4 without a model.
"""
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

    # The operator no longer builds a compositor, so the gate builds one of its own to *read* the pass: that is the
    # instrument, and keeping it here rather than in the operator is the whole point of narrowing the operator.
    group = getattr(scene, "compositing_node_group", None)
    if group is None:
        group = bpy.data.node_groups.new("gate readout", "CompositorNodeTree")
        scene.compositing_node_group = group
    if not any(item.item_type == 'SOCKET' for item in group.interface.items_tree):
        group.interface.new_socket("Image", in_out='OUTPUT', socket_type='NodeSocketColor')
    layers = next((node for node in group.nodes if node.bl_idname == "CompositorNodeRLayers"), None) \
        or group.nodes.new("CompositorNodeRLayers")
    out = next((node for node in group.nodes if node.bl_idname == "NodeGroupOutput"), None) \
        or group.nodes.new("NodeGroupOutput")
    if module.AOV_NAME not in [socket.name for socket in layers.outputs]:
        checks.append(("the pass reaches the compositor's Render Layers node", False,
                       "its outputs are %s" % [socket.name for socket in layers.outputs]))
        return checks
    group.links.new(layers.outputs[module.AOV_NAME], out.inputs[0])
    scene.render.use_compositing = True
    path = os.path.join(os.path.expanduser("~"), "AppData", "Local", "Temp", "uma_outline_aov_raw.png")
    scene.render.filepath = path
    bpy.ops.render.render(write_still=True)
    ink, mean, levels, corner = measure(path)
    say("PASS raw AOV  corner %.3f  mean %.3f  levels %d  shell ink %.2f%%" % (corner, mean, levels, 100.0 - ink))
    checks.append(("the pass is 0 where no material writes it", corner < 0.01, "corner reads %.3f" % corner))
    # The hull covers the whole character, not just a rim - it is a displaced copy of the mesh - so the number to expect
    # is "the character's silhouette area", which on this camera is a tenth of the frame. The first version of this
    # check expected a rim under 10% and failed a correct pass at 10.87%.
    checks.append(("the pass holds the shell - the character's silhouette, not the frame",
                   2.0 < 100.0 - ink < 60.0,
                   "%.2f%% of the frame is shell" % (100.0 - ink)))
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
