"""What direction is the shell actually moving, vertex by vertex? Compare it against everything we can name.

    blender --background --factory-startup --python uma_probe_offset_field.py -- <pmx> <out.txt>

The gate says the mechanism is right on a grid, and the real character still moves as one vector (coherence
0.934) while agreeing with neither the view ray (-0.036) nor the vertex normal (+0.096). So the displacement is
some third field, and the only way to name it is to correlate it against every candidate at once, and to print the
dominant directions with their counts.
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
    bpy.context.scene.camera = bpy.context.object
    for candidate in bpy.data.objects:
        candidate.select_set(candidate is mesh_obj)
    bpy.context.view_layer.objects.active = mesh_obj
    print("SHADING %s" % (bpy.ops.uma.apply_shading_with_outlines(),))
    return mesh_obj


def exported_per_vertex(mesh_obj):
    """The exported set, per vertex, in the mesh's frame, from UV4/_UV4 with the measured mapping."""
    mesh = mesh_obj.data
    xy = mesh.uv_layers.get("UV4")
    zw = mesh.uv_layers.get("_UV4")
    if xy is None:
        return None
    out = np.zeros((len(mesh.vertices), 3))
    seen = np.zeros(len(mesh.vertices), dtype=bool)
    for index, loop in enumerate(mesh.loops):
        vertex = loop.vertex_index
        if seen[vertex]:
            continue
        x, y = xy.data[index].uv
        z = zw.data[index].uv[0] if zw is not None else 0.0
        out[vertex] = (-x, -z, y)
        seen[vertex] = True
    return out


def width_per_vertex(mesh_obj):
    attribute = mesh_obj.data.attributes.get("UMA_OutlineWidth")
    if attribute is None:
        return None
    values = [0.0] * (len(attribute.data) * 3)
    attribute.data.foreach_get("vector", values)
    per_corner = np.array(values).reshape(-1, 3)[:, 1]
    out = np.zeros(len(mesh_obj.data.vertices))
    for polygon in mesh_obj.data.polygons:
        for loop in polygon.loop_indices:
            out[mesh_obj.data.loops[loop].vertex_index] = per_corner[loop]
    return out


def main():
    mesh_obj = load()
    group = mesh_obj.modifiers["Uma Outlines"].node_group
    say("group %r, %d nodes" % (group.name, len(group.nodes)))
    say("our nodes: %s" % [node.name for node in group.nodes if node.name.startswith("UMA_OutlineNormals")])

    depsgraph = bpy.context.evaluated_depsgraph_get()
    depsgraph.update()
    evaluated = mesh_obj.evaluated_get(depsgraph)
    mesh = evaluated.to_mesh()
    try:
        base = np.array([tuple(vertex.co) for vertex in mesh_obj.data.vertices])
        positions = np.array([tuple(vertex.co) for vertex in mesh.vertices])
    finally:
        evaluated.to_mesh_clear()
    tree = kdtree.KDTree(len(base))
    for index, coordinate in enumerate(base):
        tree.insert(coordinate, index)
    tree.balance()
    pairs = [(tree.find(tuple(position))[1], tree.find(tuple(position))[2]) for position in positions]
    indices = np.array([pair[0] for pair in pairs])
    distances = np.array([pair[1] for pair in pairs])
    moving = distances > 1e-6
    delta = positions[moving] - base[indices[moving]]
    where = indices[moving]
    say("evaluated %d vertices, %d of them away from the surface" % (len(positions), int(moving.sum())))

    length = np.linalg.norm(delta, axis=1)
    unit = delta / length[:, None]
    mean_vector = unit.mean(axis=0)
    say("mean unit vector (%+0.3f, %+0.3f, %+0.3f), |mean| %.3f" % (*mean_vector, np.linalg.norm(mean_vector)))
    say("mean |d| %.6f, min %.6f, max %.6f" % (length.mean(), length.min(), length.max()))

    normals = np.array([tuple(vertex.normal) for vertex in mesh_obj.data.vertices])
    normals /= np.where(np.linalg.norm(normals, axis=1)[:, None] == 0, 1, np.linalg.norm(normals, axis=1)[:, None])
    candidates = {"vertex normal": normals[where]}
    exported = exported_per_vertex(mesh_obj)
    if exported is not None:
        lengths = np.linalg.norm(exported[where], axis=1)
        candidates["exported set"] = exported[where] / np.where(lengths[:, None] == 0, 1, lengths[:, None])
    candidates["outward from origin"] = base[where] / np.where(
        np.linalg.norm(base[where], axis=1)[:, None] == 0, 1, np.linalg.norm(base[where], axis=1)[:, None])
    camera = np.array(tuple(bpy.context.scene.camera.matrix_world.translation))
    view = base[where] - camera
    candidates["view ray"] = -view / np.linalg.norm(view, axis=1)[:, None]
    say("")
    for name, field in candidates.items():
        say("  mean cosine to %-22s %+0.3f" % (name, float((unit * field).sum(axis=1).mean())))

    widths = width_per_vertex(mesh_obj)
    if widths is not None:
        w = widths[where]
        say("")
        say("  width of the displaced vertices: mean %.4f; |d| / width mean %.5f (the offset constant would be "
            "Thickness x scale = %.5f)" % (w.mean(), float((length / np.where(w == 0, 1, w)).mean()),
                                           0.35 * 0.03))
        correlation = np.corrcoef(w, length)[0, 1] if len(w) > 2 and np.std(w) > 0 else float("nan")
        say("  correlation between width and |d|: %+0.3f" % correlation)

    # the dominant directions, so a fixed vector can be named rather than guessed at
    rounded = np.round(unit, 2)
    unique, counts = np.unique(rounded, axis=0, return_counts=True)
    order = np.argsort(counts)[::-1][:5]
    say("")
    say("  most common displacement directions:")
    for index in order:
        say("    (%+0.2f, %+0.2f, %+0.2f) x %d" % (*unique[index], counts[index]))

    with open(REPORT, "w", encoding="utf-8") as handle:
        handle.write("\n".join(lines) + "\n")
    print("WROTE %s" % REPORT)
    return 0


if __name__ == "__main__":
    sys.exit(main())
