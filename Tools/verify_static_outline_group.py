"""Does the static outline group draw the same shell as the nodes the add-on injects? Measured, not argued.

    # 1. the baseline comes from a file the add-on shaded the old way (one session, captured before any edit)
    blender -b --factory-startup --python Tools/verify_static_outline_group.py -- --emit baseline.json \
        --blueprint <shaded.blend>
    # 2. the same file with the library's own group swapped in, and again with the exported set switched off
    blender -b --factory-startup --python Tools/verify_static_outline_group.py -- --emit static.json \
        --blueprint <shaded.blend> --static
    blender -b --factory-startup --python Tools/verify_static_outline_group.py -- --emit control.json \
        --blueprint <shaded.blend> --static --normals-off
    # 3. compare
    python Tools/verify_static_outline_group.py --compare baseline.json static.json control.json

Why one process per configuration: a geometry-nodes modifier's result is not re-evaluated when a socket value or a
node's input changes later in the same background session (measured: moving a base vertex by 0.5 leaves the evaluated
mesh identical, and only a structural change such as removing the modifier refreshes it). Reconfiguring inside one run
therefore compares a value against itself, so every measurement gets its own Blender.

What is compared: every evaluated vertex position and every polygon's material index, exactly. The third file is the
**control** - with `Use Exported Outline Normals` off the shell must *differ*, because a comparison that cannot come
out unequal proves nothing (a sub-group that silently reads nothing would leave a plausible-looking shell).
"""
import json
import os
import sys

try:
    import bpy
except ModuleNotFoundError:      # `--compare` runs under plain python, where there is no bpy and none is needed
    bpy = None

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_LIBRARY = os.path.normpath(os.path.join(
    HERE, "..", "..", "uma_addon_agemasen", "uma_addon", "addons", "uma_addon", "operators", "shaders",
    "Umashaders.blend"))
GROUP = "Uma Outlines"
NORMALS_SWITCH = "Use Exported Outline Normals"
WIDTH_ATTRIBUTE = "UMA_OutlineWidth"
SLOT_ATTRIBUTE = "uma_shell_slot"


def say(*parts):
    print("[ab]", *parts, flush=True)


def _entry(modifier, identifier):
    """Blender 5.2 keeps a modifier's socket values in `properties.inputs`, one ID-property group each."""
    inputs = getattr(getattr(modifier, "properties", None), "inputs", None)
    if inputs is None:
        return None
    entry = getattr(inputs, identifier, None)
    if entry is None:
        try:
            entry = inputs[identifier]
        except (KeyError, TypeError):
            return None
    return entry


def set_value(modifier, identifier, value):
    entry = _entry(modifier, identifier)
    if entry is None:
        return False
    try:
        entry["value"] = value
        return True
    except (TypeError, KeyError):
        pass
    if hasattr(entry, "value"):
        setattr(entry, "value", value)
        return True
    return False


def get_value(modifier, identifier, default=None):
    entry = _entry(modifier, identifier)
    if entry is None:
        return default
    try:
        return entry["value"]
    except (TypeError, KeyError):
        return getattr(entry, "value", default)


def outline_modifiers():
    for obj in bpy.data.objects:
        for modifier in obj.modifiers:
            # `Uma Outlines` and `Uma Outline v2` both count: the manifest names which one a build uses, and this
            # harness has to measure whichever it gets.
            if modifier.type == 'NODES' and modifier.node_group is not None \
                    and modifier.node_group.name.startswith("Uma Outline"):
                yield obj, modifier


def static_group():
    """The library's group, identified by its switches - the blueprint carries a shipped one of the same name."""
    return next((group for group in bpy.data.node_groups
                 if group.bl_idname == 'GeometryNodeTree' and GROUP in group.name
                 and any(item.item_type == 'SOCKET' and item.name == NORMALS_SWITCH
                         for item in group.interface.items_tree)), None)


def snapshot(obj):
    depsgraph = bpy.context.evaluated_depsgraph_get()
    depsgraph.update()
    evaluated = obj.evaluated_get(depsgraph)
    data = evaluated.to_mesh()
    # The material a face wears, **by name**: two runs can append the same materials in a different order, and an
    # index comparison would then report every face as changed while the picture is identical.
    names = [slot.material.name if slot.material is not None else "" for slot in obj.material_slots]
    result = {
        "eval_verts": len(data.vertices),
        "positions": [round(value, 6) for vertex in data.vertices for value in vertex.co],
        "face_materials": [names[polygon.material_index] if polygon.material_index < len(names) else "?"
                           for polygon in data.polygons],
    }
    evaluated.to_mesh_clear()
    return result


def emit(argv):
    out = argv[argv.index("--emit") + 1]
    blueprint = argv[argv.index("--blueprint") + 1] if "--blueprint" in argv else None
    shade = argv[argv.index("--shade") + 1] if "--shade" in argv else None
    library = argv[argv.index("--library") + 1] if "--library" in argv else DEFAULT_LIBRARY
    use_static = "--static" in argv
    normals_off = "--normals-off" in argv

    if shade:
        # `--shade` is the end-to-end configuration: the add-on runs against the library as it is on disk, so this
        # measures what a user gets, not a hand-made swap.
        import addon_utils
        for module in ("bl_ext.blender_org.mmd_tools", "bl_ext.user_default.uma_addon"):
            addon_utils.enable(module, default_set=True, handle_error=None)
        bpy.ops.mmd_tools.import_model(filepath=shade, scale=0.08)
        mesh = max([obj for obj in bpy.data.objects if obj.type == 'MESH' and obj.data.uv_layers],
                   key=lambda obj: len(obj.data.vertices))
        bpy.ops.object.select_all(action='DESELECT')
        mesh.select_set(True)
        bpy.context.view_layer.objects.active = mesh
        bpy.ops.uma.apply_shading_with_outlines()
    else:
        bpy.ops.wm.open_mainfile(filepath=blueprint)
    if use_static:
        with bpy.data.libraries.load(library, link=False) as (source, target):
            target.node_groups = [name for name in source.node_groups
                                  if name == GROUP or name.startswith("Uma Outline |")]
        if static_group() is None:
            raise SystemExit("the library's %r carries no switches: run "
                             "build_static_outline_group.py --write first" % GROUP)

    captured = {}
    for obj, modifier in outline_modifiers():
        # Only a shell the add-on built is compared: the library ships a demo object whose modifier points at the
        # library group with no per-model data behind it, and it is not part of this equivalence.
        layers = [layer.name for layer in obj.data.uv_layers]
        attributes = [attribute.name for attribute in obj.data.attributes]
        if SLOT_ATTRIBUTE not in attributes and WIDTH_ATTRIBUTE not in attributes:
            say("%s: skipped, it carries none of the outline's own data" % obj.name)
            continue
        if use_static:
            static = static_group()
            values = {}
            for item in modifier.node_group.interface.items_tree:
                if item.item_type == 'SOCKET' and item.in_out == 'INPUT':
                    value = get_value(modifier, item.identifier)
                    if value is not None:
                        values[item.name] = value
            modifier.node_group = static
            for item in static.interface.items_tree:
                if item.item_type == 'SOCKET' and item.in_out == 'INPUT' and item.name in values:
                    set_value(modifier, item.identifier, values[item.name])
            # The switches follow the mesh's own data, which is what the add-on will do: a mesh that never got the
            # attribute must not be cut, or dropped, by the nodes that read it.
            layers = [layer.name for layer in obj.data.uv_layers]
            attributes = [attribute.name for attribute in obj.data.attributes]
            wanted = {
                "Cut Shell At Material Cutouts": SLOT_ATTRIBUTE in attributes,
                "No Shell On Transparent Materials": True,
                NORMALS_SWITCH: "UV4" in layers and not normals_off,
                "Use Exported Width": WIDTH_ATTRIBUTE in attributes,
            }
            for item in static.interface.items_tree:
                if item.item_type == 'SOCKET' and item.name in wanted:
                    set_value(modifier, item.identifier, wanted[item.name])
            say("%s: switches %s" % (obj.name, wanted))
        captured[obj.name] = snapshot(obj)
        say("%s: %d vertices, %d faces" % (obj.name, captured[obj.name]["eval_verts"],
                                           len(captured[obj.name]["face_materials"])))
    with open(out, "w", encoding="utf-8") as handle:
        json.dump(captured, handle)
    say("wrote", out)
    return 0


def same_geometry(expected, actual):
    """`(identical, detail)`: every position to 1e-6 and every polygon's material index equal."""
    if expected["eval_verts"] != actual["eval_verts"]:
        return False, "%d vertices against %d" % (actual["eval_verts"], expected["eval_verts"])
    worst, worst_at = 0.0, -1
    for index in range(0, len(expected["positions"]), 3):
        delta = max(abs(expected["positions"][index + axis] - actual["positions"][index + axis])
                    for axis in range(3))
        if delta > worst:
            worst, worst_at = delta, index // 3
    faces = sum(1 for left, right in zip(expected["face_materials"], actual["face_materials"]) if left != right)
    return (worst <= 1e-6 and faces == 0,
            "%d vertices, worst position delta %.7f%s, %d of %d faces on another material"
            % (actual["eval_verts"], worst, "" if worst_at < 0 else " (vertex %d)" % worst_at,
               faces, len(expected["face_materials"])))


def compare(argv):
    """`argv` is what follows `--compare`: the baseline first, then every measured file."""
    paths = [argument for argument in argv if argument.endswith(".json")]
    if len(paths) < 2:
        raise SystemExit("--compare needs a baseline and at least one measured file, in that order")
    data = {}
    for path in paths:
        with open(path, encoding="utf-8") as handle:
            data[path] = json.load(handle)
    baseline_path, measured_paths = paths[0], paths[1:]
    failures = []
    checks = 0
    for path in measured_paths:
        # A `control*` file is the run that *must* differ - the switch that proves the comparison can fail.
        control = os.path.basename(path).startswith("control")
        for name, expected in data[baseline_path].items():
            actual = data[path].get(name)
            checks += 1
            if actual is None:
                failures.append("%s: missing from %s" % (name, path))
                continue
            identical, detail = same_geometry(expected, actual)
            ok = identical != control
            say("%s  %-24s %-12s %s" % ("PASS" if ok else "FAIL", name, os.path.basename(path), detail))
            if not ok:
                failures.append("%s: %s %s" % (name, os.path.basename(path),
                                                "does not match the baseline" if not control
                                                else "matches the baseline, so the comparison cannot fail"))
    say("%d comparison(s), %d failure(s)" % (checks, len(failures)))
    for failure in failures:
        say("  " + failure)
    return 1 if failures else 0


def main(argv):
    if "--compare" in argv:
        return compare(argv[argv.index("--compare") + 1:])
    if "--emit" in argv:
        return emit(argv)
    raise SystemExit(__doc__)


if __name__ == "__main__":
    # Blender hands its arguments after `--`; plain python takes everything after the script name.
    _argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    sys.exit(main(_argv))
