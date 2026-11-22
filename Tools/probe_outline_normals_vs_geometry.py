"""How much the exported outline normal set differs from the mesh's own normals, and where.

    blender --background --factory-startup --python Tools/probe_outline_normals_vs_geometry.py -- <model.pmx> [more ...]

The export writes the game's outline normal set into the pmx's fourth spare UV; the add-on can also push the shell along
the mesh's own normals (what the library group does). Those two choices only differ by the *angle* between the two
fields, so that is what this measures: the angle per mesh corner, overall and per material, and at the seams where the
mesh's own normals are split and the set may not be.

The decode is the add-on's own (`Umashader.point_outline_at_normals`): `UV4.x` and `UV4.y` carry MMD x and y,
`_UV4.x` carries MMD z, and MMD `(x, y, z)` is Blender `(-x, -z, y)`.

Read-only.
"""
import math
import os
import sys

import bpy

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
MODELS = [value for value in argv if not value.startswith("--")]
#: The layer names `mmd_tools` gives the fourth spare UV pair.
LAYER, LAYER_ZW = "UV4", "_UV4"
#: Angles reported as counts, in degrees.
BUCKETS = (10, 20, 30, 45, 90)


def material_index_by_corner(mesh):
    """The material index of each corner's face, as a list."""
    lookup = [0] * len(mesh.loops)
    for polygon in mesh.polygons:
        for index in polygon.loop_indices:
            lookup[index] = polygon.material_index
    return lookup


def percentiles(values, points=(0.5, 0.9, 0.99)):
    if not values:
        return {}
    ordered = sorted(values)
    return {point: ordered[min(len(ordered) - 1, int(point * len(ordered)))] for point in points}


def seam_report(mesh, decoded):
    """Vertices whose own normals are split, and how far each field spreads across that split.

    A split vertex is where the outline most plausibly breaks: the geometry normals jump and the shell tears, while a
    smoothed set would not. Reported as the median spread across the seam for each field, so the two are comparable.
    """
    from mathutils import Vector
    by_vertex = {}
    for index, direction in decoded.items():
        vertex = mesh.loops[index].vertex_index
        by_vertex.setdefault(vertex, []).append((index, Vector(direction)))
    geometry_spread, set_spread, split = [], [], 0
    corners = mesh.corner_normals
    for _vertex, entries in by_vertex.items():
        if len(entries) < 2:
            continue
        normals = [corners[index].vector for index, _direction in entries]
        widest = 0.0
        for i in range(len(normals)):
            for j in range(i + 1, len(normals)):
                dot = max(-1.0, min(1.0, normals[i].dot(normals[j])))
                widest = max(widest, math.degrees(math.acos(dot)))
        if widest <= 20.0:
            continue
        split += 1
        widest_set = 0.0
        for i in range(len(entries)):
            for j in range(i + 1, len(entries)):
                dot = max(-1.0, min(1.0, entries[i][1].dot(entries[j][1])))
                widest_set = max(widest_set, math.degrees(math.acos(dot)))
        geometry_spread.append(widest)
        set_spread.append(widest_set)
    return split, geometry_spread, set_spread


def main():
    import addon_utils
    addon_utils.enable("bl_ext.blender_org.mmd_tools", default_set=True, persistent=False)
    addon_utils.enable("bl_ext.user_default.uma_addon", default_set=True, persistent=False)
    if not MODELS:
        print("no model given: pass a .pmx after `--`")
        return 2
    for path in MODELS:
        print("#### %s" % os.path.basename(path))
        bpy.ops.wm.read_factory_settings(use_empty=True)
        addon_utils.enable("bl_ext.blender_org.mmd_tools", default_set=True, persistent=False)
        addon_utils.enable("bl_ext.user_default.uma_addon", default_set=True, persistent=False)
        bpy.ops.mmd_tools.import_model(filepath=path, scale=0.08, types={'MESH', 'ARMATURE'}, log_level='ERROR')
        meshes = [obj for obj in bpy.data.objects if obj.type == 'MESH']
        body = max(meshes, key=lambda obj: len(obj.data.polygons))
        mesh = body.data
        if mesh.uv_layers.get(LAYER) is None:
            print("   no %s: the model carries no outline normal set" % LAYER)
            continue
        material_of = material_index_by_corner(mesh)
        decoded = {}
        per_corner = []
        empty = 0
        xy, zw = mesh.uv_layers[LAYER], mesh.uv_layers[LAYER_ZW]
        corners = mesh.corner_normals
        for index, (flat, depth) in enumerate(zip(xy.data, zw.data)):
            x, y, z = -flat.uv[0], -depth.uv[0], flat.uv[1]
            length = math.sqrt(x * x + y * y + z * z)
            if length < 1e-6:
                # no direction on this corner: not a disagreement, so it is counted apart rather than as 180 degrees
                empty += 1
                continue
            vector = (x / length, y / length, z / length)
            decoded[index] = vector
            normal = corners[index].vector
            dot = max(-1.0, min(1.0, vector[0] * normal.x + vector[1] * normal.y + vector[2] * normal.z))
            per_corner.append((index, math.degrees(math.acos(dot))))
        values = [value for _index, value in per_corner]
        stats = percentiles(values)
        print("   corners with a direction=%d  empty=%d (%.1f%%)"
              % (len(values), empty, 100.0 * empty / max(1, len(values) + empty)))
        print("   median=%.1f deg  p90=%.1f  p99=%.1f  max=%.1f"
              % (stats[0.5], stats[0.9], stats[0.99], max(values)))
        bands = ((0, 2), (2, 10), (10, 20), (20, 45), (45, 90), (90, 181))
        for low, high in bands:
            count = sum(1 for value in values if low <= value < high)
            print("     %3d..%-3d deg: %6d corner(s)  %5.1f%%"
                  % (low, high, count, 100.0 * count / len(values)))
        by_material = {}
        for index, value in per_corner:
            by_material.setdefault(material_of[index], []).append(value)
        print("   by material (top 8 by corner count):")
        for material, group in sorted(by_material.items(), key=lambda item: -len(item[1]))[:8]:
            group_stats = percentiles(group)
            name = mesh.materials[material].name if material < len(mesh.materials) and mesh.materials[material] else "-"
            print("     %-44s corners=%6d  median=%5.1f  p90=%5.1f  max=%5.1f"
                  % (name[:44], len(group), group_stats[0.5], group_stats[0.9], max(group)))
        split, geometry_spread, set_spread = seam_report(mesh, decoded)
        if split:
            geometry_stats = percentiles(geometry_spread)
            set_stats = percentiles(set_spread)
            print("   split vertices (own normals > 20 deg apart): %d" % split)
            print("     geometry normals spread across the split: median %.1f deg, p90 %.1f, max %.1f"
                  % (geometry_stats[0.5], geometry_stats[0.9], max(geometry_spread)))
            print("     the exported set across the same split:   median %.1f deg, p90 %.1f, max %.1f"
                  % (set_stats[0.5], set_stats[0.9], max(set_spread)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
