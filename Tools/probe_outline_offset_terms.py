"""Which term in the shipped `Uma Outlines` group actually moves the shell? Mute one node at a time and measure.

    blender --background --factory-startup --python uma_probe_offset_terms.py -- <pmx> <out.txt>

The group sums two terms into `Set Position.Offset` - a direction term (which the add-on now feeds the game's
exported normal set) and a term along the view ray, `normalize(Position - Camera.Location)`. Reading the graph says
which nodes feed which; it does not say how much of the shell's movement each one causes, and that is the number
that decides whether the "shadow" look is a bug in our wiring or upstream's arithmetic. So: measure the shell's
displacement, then mute one node at a time and measure it again. A node whose muting removes most of the movement is
the term that dominates, and a muted node is trivially reversible.

The shell's vertices are found by material slot (the outline material the group paints with) and matched to the
base mesh with a KD-tree, so the measurement survives `Merge by Distance` and any reordering.
"""
import sys

import addon_utils
import bpy
import numpy as np
from mathutils import kdtree

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
PMX, REPORT = argv[0], argv[1]
lines = []


def say(text=""):
    lines.append(text)
    print(text)


def load():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    addon_utils.enable("bl_ext.blender_org.mmd_tools", default_set=True)
    addon_utils.enable("bl_ext.user_default.uma_addon", default_set=True)
    bpy.ops.mmd_tools.import_model(filepath=PMX, scale=0.08, log_level='ERROR')
    mesh_obj = max((obj for obj in bpy.data.objects if obj.type == 'MESH'),
                   key=lambda item: len(item.data.polygons))
    bpy.ops.object.camera_add(location=(0.35, -3.2, 1.05), rotation=(1.5009, 0.0, 0.1920))
    camera = bpy.context.object
    camera.data.type = 'ORTHO'
    camera.data.ortho_scale = 1.85
    bpy.context.scene.camera = camera
    for candidate in bpy.data.objects:
        candidate.select_set(candidate is mesh_obj)
    bpy.context.view_layer.objects.active = mesh_obj
    print("SHADING %s" % (bpy.ops.uma.apply_shading_with_outlines(),))
    return mesh_obj, camera


def shell_displacement(mesh_obj):
    """(base positions, per-shell-vertex displacement, material index used) - or None."""
    depsgraph = bpy.context.evaluated_depsgraph_get()
    depsgraph.update()
    evaluated = mesh_obj.evaluated_get(depsgraph)
    mesh = evaluated.to_mesh()
    try:
        base = np.array([tuple(vertex.co) for vertex in mesh_obj.data.vertices], dtype=np.float64)
        names = [slot.material.name if slot.material else "" for slot in mesh_obj.material_slots]
        shell_slots = {index for index, name in enumerate(names) if "Outline" in name}
        if not shell_slots:
            return None
        wanted = set()
        for polygon in mesh.polygons:
            if polygon.material_index in shell_slots:
                wanted.update(polygon.vertices)
        positions = np.array([tuple(mesh.vertices[index].co) for index in sorted(wanted)], dtype=np.float64)
        if len(positions) == 0:
            return None
        tree = kdtree.KDTree(len(base))
        for index, coordinate in enumerate(base):
            tree.insert(coordinate, index)
        tree.balance()
        indices = np.array([tree.find(tuple(position))[1] for position in positions], dtype=np.int64)
        return base, positions - base[indices], indices, set(names[index] for index in shell_slots)
    finally:
        evaluated.to_mesh_clear()


def measure(mesh_obj, label, normals, camera, verbose=True):
    found = shell_displacement(mesh_obj)
    if found is None:
        say("   %-40s -> no shell vertices found" % label)
        return None
    base, delta, base_indices, shell_names = found
    length = np.linalg.norm(delta, axis=1)
    moved = length > 1e-6
    if not moved.any():
        say("   %-40s -> shell does not move at all" % label)
        return None
    unit = delta[moved] / length[moved][:, None]
    coherence = float(np.linalg.norm(unit.mean(axis=0)))
    view = base[base_indices[moved]] - camera
    view /= np.where(np.linalg.norm(view, axis=1)[:, None] == 0, 1.0, np.linalg.norm(view, axis=1)[:, None])
    row = ("%-42s shell verts %5d, moving %5.1f%%, mean|d| %.6f, max %.6f, coherence %.3f, "
           "cos(normal) %+.3f, cos(view ray) %+.3f"
           % (label, len(delta), 100.0 * moved.mean(), float(length.mean()), float(length.max()),
              coherence, float((unit * normals[base_indices[moved]]).sum(axis=1).mean()),
              float((unit * view).sum(axis=1).mean())))
    say("   " + row)
    return {"length": float(length.mean()), "coherence": coherence,
            "normal": float((unit * normals[base_indices[moved]]).sum(axis=1).mean()),
            "view": float((unit * view).sum(axis=1).mean()), "moving": float(moved.mean())}


def main():
    mesh_obj, camera_object = load()
    modifier = mesh_obj.modifiers.get("Uma Outlines")
    if modifier is None:
        say("no Uma Outlines modifier")
        return 1
    group = modifier.node_group
    camera = np.array(tuple(camera_object.matrix_world.translation), dtype=np.float64)
    normals = np.array([tuple(vertex.normal) for vertex in mesh_obj.data.vertices], dtype=np.float64)
    normals /= np.where(np.linalg.norm(normals, axis=1)[:, None] == 0, 1.0, np.linalg.norm(normals, axis=1)[:, None])
    say("group %r (%d nodes); camera (%+0.2f, %+0.2f, %+0.2f)" % (group.name, len(group.nodes), *camera))

    say("")
    say("as the add-on leaves it (Every input at its default, camera wired):")
    baseline = measure(mesh_obj, "baseline", normals, camera)

    say("")
    say("the modifier's own switches:")
    for name in ("Use Exported Outline Normals", "Cut Shell At Material Cutouts"):
        item = next((entry for entry in group.interface.items_tree
                     if entry.item_type == 'SOCKET' and entry.in_out == 'INPUT' and entry.name == name), None)
        if item is None:
            continue
        for value in (True, False):
            modifier.properties.inputs[item.identifier]["value"] = value
            measure(mesh_obj, "%s = %s" % (name, value), normals, camera)
        modifier.properties.inputs[item.identifier]["value"] = True

    say("")
    say("muting one node at a time (everything else as the add-on leaves it):")
    candidates = ["Vector Math.005", "Vector Math.009", "Vector Math.001", "Vector Math.002",
                  "Vector Math.007", "Vector Math.008", "Combine XYZ", "Combine XYZ.001",
                  "Merge by Distance", "Math.006", "Math.007"]
    for name in candidates:
        node = group.nodes.get(name)
        if node is None:
            say("   %-42s -> not in this group" % name)
            continue
        node.mute = True
        bpy.context.view_layer.update()
        result = measure(mesh_obj, "mute %r" % name, normals, camera)
        node.mute = False
        bpy.context.view_layer.update()
        if result and baseline:
            share = result["length"] / baseline["length"] if baseline["length"] else 0.0
            say("      -> mean |d| is %+.1f%% of the baseline (%.3f vs %.3f)"
                % (100.0 * (share - 1.0), result["length"], baseline["length"]))

    with open(REPORT, "w", encoding="utf-8") as handle:
        handle.write("\n".join(lines) + "\n")
    print("WROTE %s" % REPORT)
    return 0


if __name__ == "__main__":
    sys.exit(main())
