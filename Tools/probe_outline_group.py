"""Census of the shipped `Uma Outlines` group, and what its displacement actually does to a real character.

    blender --background --factory-startup --python uma_probe_outline_group.py -- <pmx> <out.txt>

Questions, each answered with numbers rather than by reading the graph:

  * what is in the group - every interface socket (name, identifier, type, and what it defaults to), every node,
    every link, and which of those the modifier exposes and what each input currently holds;
  * where the shell actually goes - per vertex, the displacement the modifier produces: how many vertices do not
    move at all, whether the direction is radial (an outline) or one constant translation (a shadow), and how it
    relates to the vertex normal and to the view ray;
  * whether the camera matters - the same measurement with the camera moved far away, and again with `Only Depth
    Offset` flipped. If the displacement tracks the camera, the shell is only right from that one camera, which is
    the defect this whole probe exists to pin down.
"""
import math
import sys

import addon_utils
import bpy
import numpy as np

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
PMX, REPORT = argv[0], argv[1]
lines = []


def say(text=""):
    lines.append(text)
    print(text)


def default_of(item):
    for name in ("default_value", "default_input"):
        try:
            return getattr(item, name)
        except Exception:                                            # noqa: BLE001 - not a property of this type
            continue
    return None


def make_camera(distance_multiplier=1.0):
    bpy.ops.object.camera_add(location=(0.35 * distance_multiplier, -3.2 * distance_multiplier, 1.05),
                              rotation=(math.radians(86.0), 0.0, math.radians(11.0)))
    camera_object = bpy.context.object
    camera_object.data.type = 'ORTHO'
    camera_object.data.ortho_scale = 1.85
    bpy.context.scene.camera = camera_object
    return camera_object


def open_model():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    addon_utils.enable("bl_ext.blender_org.mmd_tools", default_set=True)
    addon_utils.enable("bl_ext.user_default.uma_addon", default_set=True)
    bpy.ops.mmd_tools.import_model(filepath=PMX, scale=0.08, log_level='ERROR')
    mesh_obj = max((obj for obj in bpy.data.objects if obj.type == 'MESH'),
                   key=lambda item: len(item.data.polygons))
    camera_object = make_camera()
    for candidate in bpy.data.objects:
        candidate.select_set(candidate is mesh_obj)
    bpy.context.view_layer.objects.active = mesh_obj
    print("SHADING %s" % (bpy.ops.uma.apply_shading_with_outlines(),))
    return mesh_obj, camera_object


def dump_group(modifier, group):
    say("=" * 110)
    say("THE GROUP: %r - %d nodes, %d links" % (group.name, len(group.nodes), len(group.links)))
    say("=" * 110)
    say("interface (what a modifier can drive):")
    for item in group.interface.items_tree:
        if item.item_type != 'SOCKET' or item.in_out != 'INPUT':
            continue
        try:
            value = modifier.properties.inputs[item.identifier]["value"]
        except Exception as error:                                   # noqa: BLE001
            value = "<%s>" % type(error).__name__
        if isinstance(value, float):
            value = round(value, 6)
        say("  %-40r %-12s %-24s default=%-12r now=%r"
            % (item.name, item.identifier, item.socket_type, default_of(item), value))
    say("")
    say("nodes:")
    for node in group.nodes:
        extras = []
        for name in ("operation", "data_type", "attribute_name", "transform_space", "mode", "domain"):
            value = getattr(node, name, None)
            if isinstance(value, str) and value:
                extras.append("%s=%s" % (name, value))
        for socket in node.inputs:
            if getattr(socket, "is_linked", False):
                continue
            try:
                value = socket.default_value
            except AttributeError:
                continue
            if isinstance(value, bool):
                extras.append("%s=%s" % (socket.name, value))
            elif isinstance(value, (float, int)):
                extras.append("%s=%g" % (socket.name, value))
            elif hasattr(value, "__len__") and not isinstance(value, str) and len(value):
                extras.append("%s=(%s)" % (socket.name, ", ".join("%.3f" % component for component in value)))
            elif isinstance(value, str) and value:
                extras.append("%s=%r" % (socket.name, value))
        material = getattr(node, "material", None)
        if material is not None:
            extras.append("material=%r" % material.name)
        say("  %-34r %-36s %s" % (node.name, node.bl_idname, "; ".join(extras)))
    say("")
    say("links:")
    for link in group.links:
        say("  %-32s %-22s -> %-32s %s"
            % (link.from_node.name, link.from_socket.name, link.to_node.name, link.to_socket.name))


def base_and_shell(mesh_obj, modifier):
    modifier.show_viewport = True
    depsgraph = bpy.context.evaluated_depsgraph_get()
    depsgraph.update()
    evaluated = mesh_obj.evaluated_get(depsgraph)
    mesh = evaluated.to_mesh()
    try:
        positions = np.array([tuple(vertex.co) for vertex in mesh.vertices], dtype=np.float64)
        base_count = len(mesh_obj.data.vertices)
        if positions.shape[0] < base_count:
            return None
        base = np.array([tuple(vertex.co) for vertex in mesh_obj.data.vertices], dtype=np.float64)
        first, last = positions[:base_count], positions[-base_count:]
        shell = first if float(np.abs(first - base).max()) <= float(np.abs(last - base).max()) else last
        return base, shell - base
    finally:
        evaluated.to_mesh_clear()


def stats(label, base, delta, normals, camera, widths=None):
    length = np.linalg.norm(delta, axis=1)
    moved = length > 1e-6
    say("")
    say("-- %s" % label)
    say("   %d vertices, %d moved (%.1f%%), %d still (%.1f%%), mean |d| %.6f, max %.6f"
        % (len(base), int(moved.sum()), 100.0 * moved.mean(), int((~moved).sum()),
           100.0 * (~moved).mean(), float(length.mean()), float(length.max())))
    if not moved.any():
        return None
    unit = delta[moved] / length[moved][:, None]
    mean_direction = unit.mean(axis=0)
    say("   direction: mean unit (%+0.3f, %+0.3f, %+0.3f), |mean| %.3f  [1.0 = one translation, 0.0 = radial]"
        % (mean_direction[0], mean_direction[1], mean_direction[2], float(np.linalg.norm(mean_direction))))
    say("   mean cosine to +Z %.3f, to the vertex normal %.3f"
        % (float(unit[:, 2].mean()), float((unit * normals[moved]).sum(axis=1).mean())))
    if camera is not None:
        view = base[moved] - camera
        view /= np.where(np.linalg.norm(view, axis=1)[:, None] == 0, 1.0, np.linalg.norm(view, axis=1)[:, None])
        cosine = (unit * view).sum(axis=1)
        say("   mean cosine to the view ray %.3f; %.1f%% of moved vertices within 10 degrees of it"
            % (float(cosine.mean()), 100.0 * float((cosine > 0.985).mean())))
    if widths is not None:
        zero = np.asarray(widths) <= 1e-9
        say("   corners with zero width %.1f%%; of the still vertices, %.1f%% have zero width"
            % (100.0 * float(zero.mean()),
               100.0 * float(np.all(zero.reshape(base_count_shape(base), -1), axis=1).mean())
               if base_count_shape(base) == len(zero.reshape(1, -1)[0]) else -1.0))
    histogram = np.histogram(length[moved], bins=8)
    say("   |d| histogram, bins %s" % ", ".join("%.4f" % edge for edge in histogram[1]))
    say("      %s" % ", ".join(str(int(count)) for count in histogram[0]))
    return unit, length


def base_count_shape(base):
    return len(base)


def corner_widths(mesh_obj):
    import importlib
    shading = importlib.import_module(
        "bl_ext.user_default.uma_addon.uma_addon.addons.uma_addon.operators.Umashader")
    widths, why = shading.exported_outline_width(mesh_obj)
    if widths is None:
        say("   (no widths: %s)" % why)
        return None
    return np.array(widths, dtype=np.float64)


def find_input(group, *needles):
    for item in group.interface.items_tree:
        if item.item_type != 'SOCKET' or item.in_out != 'INPUT':
            continue
        if all(needle.lower() in item.name.lower() for needle in needles):
            return item
    return None


def main():
    mesh_obj, camera_object = open_model()
    modifier = mesh_obj.modifiers.get("Uma Outlines")
    if modifier is None:
        say("no Uma Outlines modifier")
        return 1
    group = modifier.node_group
    dump_group(modifier, group)

    camera = np.array(tuple(camera_object.matrix_world.translation), dtype=np.float64)
    normals = np.array([tuple(vertex.normal) for vertex in mesh_obj.data.vertices], dtype=np.float64)
    normals /= np.where(np.linalg.norm(normals, axis=1)[:, None] == 0, 1.0, np.linalg.norm(normals, axis=1)[:, None])
    say("")
    say("camera at (%+0.3f, %+0.3f, %+0.3f)" % tuple(camera))
    widths = corner_widths(mesh_obj)

    results = {}
    for label, value in (("Only Depth Offset = True", True), ("Only Depth Offset = False", False)):
        item = find_input(group, "only", "depth")
        if item is None:
            say("no 'Only Depth Offset' input")
            break
        modifier.properties.inputs[item.identifier]["value"] = value
        outcome = base_and_shell(mesh_obj, modifier)
        if outcome is None:
            say("could not read the evaluated mesh")
            continue
        base, delta = outcome
        measured = stats(label, base, delta, normals, camera, widths)
        if measured:
            results[label] = (base, delta)

    # does the camera matter? the same group, the same model, the camera pushed 30x further away
    if results:
        item = find_input(group, "only", "depth")
        if item is not None:
            modifier.properties.inputs[item.identifier]["value"] = True
        near = results.get("Only Depth Offset = True")
        camera_object.location = tuple(camera * 30.0)
        bpy.context.view_layer.update()
        outcome = base_and_shell(mesh_obj, modifier)
        far_camera = np.array(tuple(camera_object.matrix_world.translation), dtype=np.float64)
        if outcome and near:
            base, delta = outcome
            measured = stats("the same shell, camera 30x further away (%.1f, %.1f, %.1f)"
                             % tuple(far_camera), base, delta, normals, far_camera, widths)
            if measured:
                moved = np.linalg.norm(near[1], axis=1) > 1e-6
                change = np.linalg.norm(delta - near[1], axis=1)
                say("   against the near-camera shell: mean |change| %.6f, max %.6f, %.1f%% of moved vertices "
                    "differ by more than 10%% of their own displacement"
                    % (float(change[moved].mean()), float(change[moved].max()),
                       100.0 * float((change[moved] > 0.1 * np.linalg.norm(near[1][moved], axis=1)).mean())))
        camera_object.location = tuple(camera)

    with open(REPORT, "w", encoding="utf-8") as handle:
        handle.write("\n".join(lines) + "\n")
    print("WROTE %s" % REPORT)
    return 0


if __name__ == "__main__":
    sys.exit(main())
